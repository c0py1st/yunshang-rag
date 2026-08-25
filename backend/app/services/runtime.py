"""全局运行时组件容器：vector_store / bm25 / embedding / cache / reranker / pipeline。

由 main.py lifespan 初始化；document_service 与 chat 管线共享。
"""
import logging
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.config import settings
from ..core.models import AppSetting, KbChunk
from ..rag.bm25_index import BM25Index
from ..rag.embedding import EmbeddingProvider, create_embedding_provider
from ..rag.hybrid_retriever import HybridRetriever
from ..rag.reranker import DashScopeReranker
from ..rag.retrieval_cache import RetrievalCache
from ..rag.vector_store import AsyncVectorStore

logger = logging.getLogger(__name__)


async def get_setting(db: AsyncSession, key: str, default: str = "") -> str:
    row = await db.get(AppSetting, key)
    return row.value if row else default


async def set_setting(db: AsyncSession, key: str, value: str) -> None:
    row = await db.get(AppSetting, key)
    if row is None:
        db.add(AppSetting(key=key, value=value))
    else:
        row.value = value


async def get_kb_version(db: AsyncSession) -> int:
    try:
        return int(await get_setting(db, "kb_version", "0"))
    except (TypeError, ValueError):
        return 0


async def bump_kb_version(db: AsyncSession) -> int:
    """知识库内容变更后 +1，使检索缓存整体失效。"""
    current = await get_kb_version(db)
    await set_setting(db, "kb_version", str(current + 1))
    await db.commit()
    logger.info("kb_version -> %d", current + 1)
    return current + 1


class Runtime:
    def __init__(self):
        self.vector_store: Optional[AsyncVectorStore] = None
        self.bm25 = BM25Index()
        self.embedding: Optional[EmbeddingProvider] = None
        self.cache = RetrievalCache(lru_size=settings.cache_lru_size)
        self.reranker: Optional[DashScopeReranker] = None
        self.hybrid_retriever: Optional[HybridRetriever] = None

    def init(self) -> None:
        """创建组件（启动时调用；embedding 惰性实例化以免缺失 key 直接崩溃）。"""
        self.vector_store = AsyncVectorStore(settings.vector_dir, settings.embedding_model)
        self.embedding = create_embedding_provider()
        if settings.rerank_enabled:
            self.reranker = DashScopeReranker(
                api_key=settings.dashscope_api_key,
                base_url=settings.dashscope_base_url,
                model=settings.rerank_model,
                top_n=settings.rerank_top_n,
            )
        self.hybrid_retriever = HybridRetriever(
            vector_store=self.vector_store,
            bm25=self.bm25,
            embedding=self.embedding,
            cache=self.cache,
            reranker=self.reranker if settings.rerank_enabled else None,
        )

    async def load_bm25_from_db(self, db: AsyncSession, version: int) -> None:
        """从 kb_chunks 全量重建 BM25（后台线程执行）。"""
        rows = (await db.execute(
            select(KbChunk.id, KbChunk.content, KbChunk.metadata_json)
        )).all()
        parsed = []
        import json

        for cid, content, meta_json in rows:
            product_name = None
            if meta_json:
                try:
                    product_name = json.loads(meta_json).get("product_name")
                except json.JSONDecodeError:
                    pass
            parsed.append((cid, content, product_name))
        await self.bm25.rebuild(parsed, version)
        logger.info("BM25 索引加载完成: version=%d, %d 块", version, len(parsed))

    async def validate(self, db: AsyncSession) -> None:
        if self.vector_store is None:
            return
        try:
            await self.vector_store.validate()
        except ValueError as exc:
            logger.error("向量库校验失败: %s", exc)
            raise


runtime = Runtime()
