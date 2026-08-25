"""管理员统计与运行时设置 API。"""
import logging

from fastapi import APIRouter
from sqlalchemy import func, select

from ..core.config import settings
from ..core.deps import AdminUser, DbSession
from ..core.models import (ChatMessage, ChatSession, KbChunk, KbDocument,
                           KbRetrievalLog, User)
from ..schemas.kb import SettingsOut, SettingsUpdate, StatsOut
from ..services.runtime import get_kb_version, runtime, set_setting

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/admin", tags=["kb-admin"])


@router.get("/stats", response_model=StatsOut, summary="知识库与系统统计")
async def stats(user: AdminUser, db: DbSession):
    """统计：文档/分块/用户/会话/问答量 + 检索命中率与平均延迟。"""
    doc_count = (await db.scalar(select(func.count(KbDocument.id)))) or 0
    ready_docs = (await db.scalar(select(func.count(KbDocument.id)).where(KbDocument.status == "ready"))) or 0
    chunk_count = (await db.scalar(select(func.count(KbChunk.id)))) or 0
    total_chars = (await db.scalar(select(func.coalesce(func.sum(KbChunk.char_count), 0)))) or 0
    user_count = (await db.scalar(select(func.count(User.id)))) or 0
    session_count = (await db.scalar(select(func.count(ChatSession.id)))) or 0
    question_count = (await db.scalar(select(func.count(ChatMessage.id)).where(ChatMessage.role == "user"))) or 0

    from ..core.models import utcnow as _utc
    from datetime import timedelta

    week_ago = _utc() - timedelta(days=7)
    qa_7d = (await db.scalar(
        select(func.count(ChatMessage.id)).where(ChatMessage.role == "user", ChatMessage.created_at >= week_ago)
    )) or 0

    total_retr = (await db.scalar(select(func.count(KbRetrievalLog.id)))) or 0
    cache_hits = (await db.scalar(select(func.count(KbRetrievalLog.id)).where(KbRetrievalLog.cache_hit == True))) or 0  # noqa: E712
    avg_latency = (await db.scalar(select(func.avg(KbRetrievalLog.latency_ms)))) or None

    return StatsOut(
        document_count=doc_count,
        ready_document_count=ready_docs,
        chunk_count=chunk_count,
        total_chars=total_chars,
        total_users=user_count,
        total_sessions=session_count,
        total_questions=question_count,
        qa_last_7_days=qa_7d,
        retrieval_count=total_retr,
        cache_hit_rate=(cache_hits / total_retr) if total_retr else None,
        avg_latency_ms=float(avg_latency) if avg_latency else None,
        kb_version=await get_kb_version(db),
    )


@router.get("/settings", response_model=SettingsOut, summary="运行时设置")
async def get_settings(user: AdminUser, db: DbSession):
    """读取运行时设置（当前生效配置 + 知识库版本号）。"""
    from ..services.runtime import get_setting

    return SettingsOut(
        embedding_model=settings.embedding_model,
        embedding_provider=settings.embedding_provider,
        rerank_enabled=settings.rerank_enabled,
        min_score_threshold=settings.min_score_threshold,
        kb_version=await get_kb_version(db),
        chunk_size=settings.chunk_size,
        vector_top_k=settings.vector_top_k,
        final_top_k=settings.final_top_k,
        llm_model=settings.llm_model,
    )


@router.put("/settings", response_model=SettingsOut, summary="修改运行时设置")
async def update_settings(body: SettingsUpdate, user: AdminUser, db: DbSession):
    """修改运行时设置：写入 app_settings 并同步重建/关闭 reranker。"""
    if body.rerank_enabled is not None:
        settings.rerank_enabled = body.rerank_enabled
        await set_setting(db, "rerank_enabled", "1" if body.rerank_enabled else "0")
        # 重建 reranker
        if body.rerank_enabled:
            from ..rag.reranker import DashScopeReranker

            runtime.reranker = DashScopeReranker(
                api_key=settings.dashscope_api_key,
                base_url=settings.dashscope_base_url,
                model=settings.rerank_model,
                top_n=settings.rerank_top_n,
            )
            if runtime.hybrid_retriever:
                runtime.hybrid_retriever.reranker = runtime.reranker
        else:
            runtime.reranker = None
            if runtime.hybrid_retriever:
                runtime.hybrid_retriever.reranker = None
    if body.min_score_threshold is not None:
        settings.min_score_threshold = body.min_score_threshold
        await set_setting(db, "min_score_threshold", str(body.min_score_threshold))
    await db.commit()
    logger.info("管理员修改运行时设置: rerank=%s threshold=%s", body.rerank_enabled, body.min_score_threshold)
    return await get_settings(user=user, db=db)


@router.post("/cache/clear", summary="清空检索缓存")
async def clear_cache(user: AdminUser, db: DbSession):
    deleted = await runtime.cache.clear(db)
    return {"ok": True, "deleted": deleted}
