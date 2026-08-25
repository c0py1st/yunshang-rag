"""问答 API：SSE 流式 + 消息反馈。"""
import asyncio
import json
import logging

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from ..core.deps import DbSession, NormalUser
from ..core.models import ChatMessage, ChatSession
from ..rag.pipeline import chat_pipeline
from ..schemas.chat import ChatRequest, FeedbackRequest
from ..services.history import get_message_count

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/chat", tags=["chat"])

SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


async def _with_heartbeat(agen, interval: int = 30):
    """包装异步生成器：空闲超过 interval 秒时输出 ': ping' 心跳行，防代理超时断连。"""
    it = agen.__aiter__()
    pending: asyncio.Task | None = None
    while True:
        if pending is None:
            pending = asyncio.ensure_future(it.__anext__())
        try:
            done, _ = await asyncio.wait({pending}, timeout=interval)
        except asyncio.CancelledError:
            pending.cancel()
            raise
        if done:
            try:
                event = pending.result()
            except StopAsyncIteration:
                return
            pending = None
            yield f"event: {event['type']}\ndata: {json.dumps(event['data'], ensure_ascii=False)}\n\n"
        else:
            yield ": ping\n\n"


@router.post("/stream", summary="SSE 流式问答")
async def chat_stream(body: ChatRequest, user: NormalUser, db: DbSession):
    """SSE 流式问答：校验会话归属后流式转发 pipeline 事件；流中异常兜底为 error 事件。"""
    if not body.message.strip():
        raise HTTPException(status_code=400, detail={"code": "EMPTY_MESSAGE", "message": "消息不能为空"})

    # 校验会话归属（存在时）
    if body.session_id is not None:
        session = await db.get(ChatSession, body.session_id)
        if session is None or session.user_id != user.id:
            raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "会话不存在"})

    # 独立 db session：SSE 长连接期间持有自己的会话（依赖注入的 session 在响应后关闭）
    from ..core.db import SessionLocal

    async def gen():
        async with SessionLocal() as sse_db:
            try:
                async for event in _with_heartbeat(chat_pipeline.stream(sse_db, user, body.session_id, body.message.strip())):
                    yield event
            except asyncio.CancelledError:
                logger.info("SSE 连接中断（客户端断开）")
                raise
            except Exception as exc:  # noqa: BLE001 - 流中异常兜底
                logger.exception("流式问答异常: %s", exc)
                yield f"event: error\ndata: {json.dumps({'code': 'INTERNAL', 'message': '服务异常，请稍后重试'}, ensure_ascii=False)}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream", headers=SSE_HEADERS)


@router.post("/messages/{message_id}/feedback", summary="回答反馈（点赞/点踩）")
async def message_feedback(message_id: int, body: FeedbackRequest, user: NormalUser, db: DbSession):
    """回答反馈：仅助手消息可评价，且必须属于当前用户（归属校验）。"""
    msg = await db.get(ChatMessage, message_id)
    if msg is None or msg.role != "assistant":
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "消息不存在"})
    session = await db.get(ChatSession, msg.session_id)
    if session is None or session.user_id != user.id:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "消息不存在"})
    from ..core.models import utcnow

    if body.feedback == 0:
        msg.feedback = None
        msg.feedback_at = None
    else:
        msg.feedback = body.feedback
        msg.feedback_at = utcnow()
    await db.commit()
    return {"ok": True}
