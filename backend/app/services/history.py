"""会话历史上下文管理：最近 N 条窗口 + 超阈值时 LLM 摘要压缩。"""
import logging

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.config import settings
from ..core.models import ChatMessage, ChatSession

logger = logging.getLogger(__name__)


async def load_recent_messages(db: AsyncSession, session_id: int, limit: int = None) -> list[ChatMessage]:
    """按 seq 取最近 limit 条消息（升序返回）。"""
    limit = limit or settings.max_history_messages
    stmt = (
        select(ChatMessage)
        .where(ChatMessage.session_id == session_id)
        .order_by(ChatMessage.seq.desc())
        .limit(limit)
    )
    messages = (await db.scalars(stmt)).all()
    return list(reversed(messages))


async def get_message_count(db: AsyncSession, session_id: int) -> int:
    return (await db.scalar(
        select(func.count(ChatMessage.id)).where(ChatMessage.session_id == session_id)
    )) or 0


async def maybe_summarize(db: AsyncSession, session: ChatSession, llm) -> str | None:
    """当会话消息数超过阈值时，把窗口前历史压缩为摘要（失败静默降级）。返回当前摘要。"""
    total = await get_message_count(db, session.id)
    if total <= settings.history_summary_threshold:
        return session.summary

    # 取最早 total - window 条消息
    window = settings.max_history_messages
    earliest = (
        await db.scalars(
            select(ChatMessage)
            .where(ChatMessage.session_id == session.id)
            .order_by(ChatMessage.seq.asc())
            .limit(max(total - window, 0))
        )
    ).all()
    if not earliest:
        return session.summary

    try:
        from langchain_core.messages import HumanMessage, SystemMessage
        from ..rag.prompts import SUMMARY_PROMPT

        history_text = "\n".join(f"{m.role}: {m.content[:300]}" for m in earliest)
        resp = await llm.ainvoke([
            SystemMessage(content=SUMMARY_PROMPT.format(max_chars=settings.history_summary_chars, history=history_text)),
            HumanMessage(content="请生成摘要。"),
        ])
        summary = (resp.content or "").strip()
        session.summary = summary
        await db.commit()
        logger.info("会话 %d 历史已压缩为摘要（%d 条 -> %d 字）", session.id, len(earliest), len(summary))
        return summary
    except Exception as exc:  # noqa: BLE001 - 摘要失败不影响主链路
        logger.warning("会话 %d 摘要压缩失败，降级为仅窗口: %s", session.id, exc)
        return session.summary


def render_history(messages: list[ChatMessage], max_chars: int = 3000) -> str:
    """渲染最近对话（控制总长度）。"""
    lines = []
    total = 0
    for m in reversed(messages):
        line = f"{'用户' if m.role == 'user' else '客服'}: {m.content[:300]}"
        total += len(line)
        if total > max_chars:
            break
        lines.append(line)
    return "\n".join(reversed(lines))
