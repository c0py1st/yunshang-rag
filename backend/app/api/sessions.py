"""会话管理 API：列表 / 新建 / 重命名 / 删除 / 消息游标分页。"""
from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import delete, func, select

from ..core.deps import DbSession, NormalUser
from ..core.models import ChatMessage, ChatSession
from ..schemas.auth import MessageOut
from ..schemas.chat import SessionCreate, SessionOut, SessionUpdate

router = APIRouter(prefix="/sessions", tags=["sessions"])


async def _get_owned_session(db: DbSession, session_id: int, user_id: int) -> ChatSession:
    session = await db.get(ChatSession, session_id)
    if session is None or session.user_id != user_id:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "会话不存在"})
    return session


@router.get("", response_model=list[SessionOut], summary="会话列表（按最近消息倒序）")
async def list_sessions(user: NormalUser, db: DbSession, page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200)):
    """会话列表：仅返回当前用户自己的会话（user_id 过滤，防越权）。"""
    stmt = (
        select(ChatSession)
        .where(ChatSession.user_id == user.id)
        .order_by(ChatSession.last_message_at.desc(), ChatSession.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    sessions = (await db.scalars(stmt)).all()
    return [SessionOut.model_validate(s) for s in sessions]


@router.post("", response_model=SessionOut, summary="新建会话")
async def create_session(body: SessionCreate, user: NormalUser, db: DbSession):
    """新建会话：标题为空时用默认文案。"""
    session = ChatSession(
        user_id=user.id,
        title=(body.title or "").strip() or "新会话",
    )
    db.add(session)
    await db.commit()
    await db.refresh(session)
    return SessionOut.model_validate(session)


@router.patch("/{session_id}", response_model=SessionOut, summary="重命名会话")
async def rename_session(session_id: int, body: SessionUpdate, user: NormalUser, db: DbSession):
    """重命名会话（仅归属人可操作）。"""
    session = await _get_owned_session(db, session_id, user.id)
    session.title = body.title.strip()
    await db.commit()
    await db.refresh(session)
    return SessionOut.model_validate(session)


@router.delete("/{session_id}", summary="删除会话（级联删除消息）")
async def delete_session(session_id: int, user: NormalUser, db: DbSession):
    """删除会话：DB 外键 ondelete=CASCADE 级联删除消息。"""
    session = await _get_owned_session(db, session_id, user.id)
    await db.delete(session)
    await db.commit()
    return {"ok": True}


@router.get("/{session_id}/messages", response_model=list[MessageOut], summary="消息游标分页（上滑加载）")
async def list_messages(
    session_id: int,
    user: NormalUser,
    db: DbSession,
    before_seq: int | None = Query(None, ge=1, description="取 seq 小于该值的消息"),
    limit: int = Query(50, ge=1, le=200),
):
    """消息游标分页：向上翻页（before_seq 游标 + seq 降序），返回后由前端反转。"""
    await _get_owned_session(db, session_id, user.id)
    stmt = (
        select(ChatMessage)
        .where(ChatMessage.session_id == session_id)
    )
    if before_seq is not None:
        stmt = stmt.where(ChatMessage.seq < before_seq)
    stmt = stmt.order_by(ChatMessage.seq.desc()).limit(limit)
    messages = (await db.scalars(stmt)).all()
    # 倒序返回，由前端反转；按 seq 降序保证稳定分页
    messages.reverse()
    result = []
    for m in messages:
        out = MessageOut.model_validate(m)
        if m.citations_json:
            import json
            try:
                out.citations = json.loads(m.citations_json)
            except json.JSONDecodeError:
                out.citations = None
        result.append(out)
    return result
