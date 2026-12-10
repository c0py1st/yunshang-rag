"""问答管线：检索 -> 上下文组装 -> 历史 -> LLM 流式生成 -> 引用校验 -> SSE 事件。

以异步生成器产出 SSE 事件 dict：{"type": "meta|citations|delta|done|error", "data": {...}}
落库在 done 之前完成（done 事件发出即代表持久化成功）。
"""
import asyncio
import logging
import time
from typing import AsyncIterator

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.config import settings
from ..core.models import ChatMessage, ChatSession, User, utcnow
from ..schemas.auth import MessageOut
from ..services.history import load_recent_messages, maybe_summarize, render_history
from ..services.runtime import get_kb_version, runtime
from .citations import build_citations_json, citations_to_json, extract_citations, format_context
from .prompts import PROMPT

logger = logging.getLogger(__name__)

# 兜底话术：知识库无命中
NO_HIT_REPLY = "未在知识库中找到相关信息，建议您咨询人工客服。"


def create_chat_model():
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(
        model=settings.llm_model,
        api_key=settings.dashscope_api_key,
        base_url=settings.dashscope_base_url,
        temperature=settings.llm_temperature,
        max_tokens=settings.llm_max_tokens,
        streaming=True,
        timeout=120,
        max_retries=2,
    )


class _SemaphorePool:
    """进程级 LLM 并发限流信号量。"""

    def __init__(self):
        self._sem = asyncio.Semaphore(settings.llm_max_concurrency)

    async def __aenter__(self):
        await self._sem.acquire()

    async def __aexit__(self, *exc):
        self._sem.release()


llm_semaphore = _SemaphorePool()


def _sse(event: str, data: dict) -> dict:
    return {"type": event, "data": data}


class ChatPipeline:
    def __init__(self):
        self._llm = None
        self._llm_plain = None

    def _get_llm(self):
        if self._llm is None:
            self._llm = create_chat_model()
        return self._llm

    async def stream(self, db: AsyncSession, user: User, session_id: int | None, question: str) -> AsyncIterator[dict]:
        """主入口。session_id 为 None 时自动建会话。"""
        start = time.perf_counter()
        session = await self._get_or_create_session(db, user, session_id)

        # 1) 检索
        kb_version = await get_kb_version(db)
        retr = await runtime.hybrid_retriever.retrieve(
            db, question, kb_version, session_id=session.id, use_cache=True
        )

        # 2) 无命中兜底：不调用 LLM
        if retr.no_hit or not retr.hits:
            await self._persist_pair(db, session, user, question, NO_HIT_REPLY, [])
            yield _sse("meta", {"session_id": session.id})
            yield _sse("citations", {"citations": []})
            yield _sse("delta", {"content": NO_HIT_REPLY})
            yield _sse("done", {"message_id": None, "usage": None, "duration_ms": int((time.perf_counter() - start) * 1000), "appended_sources": False})
            return

        # 3) 组装上下文与历史
        context = format_context(retr.hits)
        history_msgs = await load_recent_messages(db, session.id)
        history_text = render_history(history_msgs)
        summary = await maybe_summarize(db, session, self._get_llm())
        prompt_value = PROMPT.invoke({
            "context": context,
            "summary": summary or "无",
            "history": history_text or "无",
            "question": question,
            "n": len(retr.hits),
        })

        # 4) 落用户消息（在调用 LLM 前，保证 UI 立即显示）
        # 只 flush 不 commit：与助手消息合并为单次事务提交，降低 100 并发下的写锁竞争
        user_msg, next_seq = await self._persist_user_message(db, session, user, question)
        yield _sse("meta", {"session_id": session.id, "message_id": user_msg.id, "message_seq": next_seq})

        # 5) 引用先发（编号在生成前已确定）
        cards = build_citations_json(retr.hits, set(range(1, len(retr.hits) + 1)))
        yield _sse("citations", {"citations": cards})

        # 6) LLM 流式生成
        content_parts: list[str] = []
        try:
            async with llm_semaphore:
                async for chunk in self._llm.astream(prompt_value):
                    piece = getattr(chunk, "content", None)
                    if piece:
                        content_parts.append(piece)
                        yield _sse("delta", {"content": piece})
        except Exception as exc:  # noqa: BLE001 - LLM 失败：返回错误事件
            logger.error("LLM 流式生成失败: %s", exc)
            yield _sse("error", {"code": "LLM_ERROR", "message": "模型调用失败，请稍后重试"})
            await self._mark_user_message_failed(db, user_msg)
            return

        full_text = "".join(content_parts).strip()
        if not full_text:
            yield _sse("error", {"code": "LLM_EMPTY", "message": "模型未返回内容，请重试"})
            await self._mark_user_message_failed(db, user_msg)
            return

        # 7) 引用校验 + 落库
        clean_text, cited = extract_citations(full_text, len(retr.hits))
        final_cards = build_citations_json(retr.hits, cited)
        appended = len(final_cards) == 0 and bool(retr.hits)  # 注意: and 短路返回操作数, 必须转 bool
        assistant_msg = ChatMessage(
            session_id=session.id, role="assistant", content=clean_text, seq=next_seq + 1,
            citations_json=citations_to_json(final_cards),
            model=settings.llm_model,
            token_in=0, token_out=0,
        )
        db.add(assistant_msg)
        session.message_count += 2
        session.last_message_at = utcnow()
        await db.commit()
        await db.refresh(assistant_msg)

        yield _sse("done", {
            "message_id": assistant_msg.id,
            "usage": {"prompt_tokens": None, "completion_tokens": None},
            "duration_ms": int((time.perf_counter() - start) * 1000),
            "appended_sources": appended,
        })
        yield _sse("feedback_prompt", {})
        logger.info("问答完成 session=%d q=%s len=%d cites=%d", session.id, question[:30], len(clean_text), len(final_cards))

    # ---------- 内部 ----------

    async def _get_or_create_session(self, db: AsyncSession, user: User, session_id: int | None) -> ChatSession:
        if session_id is not None:
            session = await db.get(ChatSession, session_id)
            if session is None or session.user_id != user.id:
                raise PermissionError("会话不存在")
            return session
        session = ChatSession(user_id=user.id, title="新会话")
        db.add(session)
        await db.commit()
        await db.refresh(session)
        return session

    async def _persist_user_message(self, db: AsyncSession, session: ChatSession, user: User, question: str):
        seq = session.message_count + 1
        msg = ChatMessage(session_id=session.id, role="user", content=question, seq=seq)
        db.add(msg)
        if session.title == "新会话" and question:
            session.title = question[:20]
        session.message_count += 1
        session.last_message_at = utcnow()
        await db.flush()  # 只 flush 拿 id；commit 与助手消息合并（见 stream 步骤 7）
        await db.refresh(msg)
        return msg, seq

    async def _mark_user_message_failed(self, db: AsyncSession, user_msg: ChatMessage) -> None:
        # 若生成失败但用户消息已 flush 未提交：整体回滚（保持会话一致性，零残留写事务）
        try:
            await db.rollback()
        except Exception:  # noqa: BLE001 - 回滚失败不阻断错误上报
            logger.warning("回滚失败的消息流（用户消息未持久化）")

    async def _persist_pair(self, db, session, user, question, reply, cards):
        seq = session.message_count + 1
        db.add(ChatMessage(session_id=session.id, role="user", content=question, seq=seq))
        db.add(ChatMessage(session_id=session.id, role="assistant", content=reply, seq=seq + 1,
                           citations_json=citations_to_json(cards), model=settings.llm_model))
        session.message_count += 2
        session.last_message_at = utcnow()
        if session.title == "新会话" and question:
            session.title = question[:20]
        await db.commit()


chat_pipeline = ChatPipeline()
