"""混合检索：向量（Chroma）+ BM25 双路召回 -> RRF 融合 -> 可选 rerank -> 回源组装。

阈值兜底：向量 top1 相似度低于 min_score_threshold 且 BM25 无命中 -> 判定无相关片段
（不调用 LLM，诚实兜底），但 SKU/型号这类精确匹配（BM25 强命中）不受向量阈值误杀。
"""
import asyncio
import json
import logging
import time

from sqlalchemy import select

from ..core.config import settings
from ..core.models import KbChunk, KbDocument, KbRetrievalLog
from .bm25_index import BM25Index, normalize_query
from .retrieval_cache import RetrievalCache
from .vector_store import AsyncVectorStore

logger = logging.getLogger(__name__)

_RRF_K = 60  # 经典 RRF 常数


class ChunkHit:
    """单条检索命中：chunk 原文 + 元数据（文档/页/表/商品名）+ RRF 融合后分数。"""
    __slots__ = ("chunk_id", "chroma_id", "content", "score", "doc_id", "filename",
                 "product_name", "page", "sheet", "source_type", "metadata")

    def __init__(self, chunk_id: int, chroma_id: str, content: str, score: float, doc_id: int,
                 filename: str, product_name: str | None = None, page: int | None = None,
                 sheet: str | None = None, source_type: str = "text", metadata: dict | None = None):
        self.chunk_id = chunk_id
        self.chroma_id = chroma_id
        self.content = content
        self.score = score
        self.doc_id = doc_id
        self.filename = filename
        self.product_name = product_name
        self.page = page
        self.sheet = sheet
        self.source_type = source_type
        self.metadata = metadata or {}


class RetrieveResult:
    """检索结果：hits 有序列表 + 是否无命中触发兜底 + 统计信息。"""
    def __init__(self, hits: list[ChunkHit], no_hit: bool, vector_top_similarity: float | None,
                 rerank_used: bool = False, cache_hit: bool = False, latency_ms: int = 0):
        self.hits = hits
        self.no_hit = no_hit
        self.vector_top_similarity = vector_top_similarity
        self.rerank_used = rerank_used
        self.cache_hit = cache_hit
        self.latency_ms = latency_ms


class HybridRetriever:
    def __init__(self, vector_store: AsyncVectorStore, bm25: BM25Index,
                 embedding, cache: RetrievalCache, reranker=None):
        self.vector_store = vector_store
        self.bm25 = bm25
        self.embedding = embedding
        self.cache = cache
        self.reranker = reranker

    async def retrieve(self, db, query: str, kb_version: int, session_id: int | None = None,
                       use_cache: bool = True) -> RetrieveResult:
        """混合检索主入口：缓存 -> 向量+BM25 并行召回 -> RRF 融合 -> 可选 rerank -> 回源组装。"""
        start = time.perf_counter()
        cache_hit = False

        # 1) 缓存
        if use_cache:
            cache_key = RetrievalCache.make_key(query, kb_version)
            cached = await self.cache.get(db, cache_key)
            if cached is not None:
                hits = await self._load_hits(db, [(c["chunk_id"], c["score"]) for c in cached])
                cache_hit = True
                return self._finish(db, query, kb_version, session_id, hits, None, False, True, start)

        # 2) 双路召回（并行）
        vector_task = asyncio.create_task(self._vector_recall(query))
        bm25_task = asyncio.create_task(self._bm25_recall(query))

        vector_ranked, vector_similarities = await vector_task
        bm25_ranked = await bm25_task

        if not vector_ranked and not bm25_ranked:
            # 双路均无召回：知识库确实无相关信息（触发兜底话术）
            return self._finish(db, query, kb_version, session_id, [], None, False, False, start, no_hit=True)

        # 3) RRF 融合
        rrf_scores: dict[int, float] = {}
        for rank, (cid, _) in enumerate(vector_ranked):
            rrf_scores[cid] = rrf_scores.get(cid, 0.0) + 1.0 / (_RRF_K + rank + 1)
        for rank, (cid, _) in enumerate(bm25_ranked):
            rrf_scores[cid] = rrf_scores.get(cid, 0.0) + 1.0 / (_RRF_K + rank + 1)
        merged = sorted(rrf_scores.items(), key=lambda x: x[1], reverse=True)[: settings.vector_top_k]

        # 4) 可选 rerank
        rerank_used = False
        reranker_enabled = settings.rerank_enabled and self.reranker is not None
        if reranker_enabled and merged:
            hits = await self._load_hits(db, merged)
            try:
                ranked = await asyncio.to_thread(
                    self.reranker.rerank,
                    query,
                    [h.content for h in hits],
                )
                selected_idx = [i for i, _ in ranked][: settings.rerank_top_n]
                hits = [hits[i] for i in selected_idx]
                rerank_used = True
            except Exception as exc:  # noqa: BLE001 - rerank 失败静默回退 RRF
                logger.warning("rerank 失败，回退 RRF 排序: %s", exc)
                hits = hits[: settings.final_top_k]
        else:
            hits = await self._load_hits(db, merged[: settings.final_top_k])

        # 5) 写缓存
        if use_cache:
            await self.cache.set(db, cache_key, query,
                                 [{"chunk_id": h.chunk_id, "score": h.score} for h in hits])

        vector_top_similarity = max(vector_similarities) if vector_similarities else None
        no_hit = (vector_top_similarity is not None and vector_top_similarity < settings.min_score_threshold
                  and not bm25_ranked)
        return self._finish(db, query, kb_version, session_id, hits, vector_top_similarity,
                            rerank_used, cache_hit, start, no_hit=no_hit)

    # ---------- 内部 ----------

    async def _vector_recall(self, query: str) -> tuple[list[tuple[int, float]], list[float]]:
        try:
            q_vec = await asyncio.to_thread(self.embedding.embed_query, query)
            raw = await self.vector_store.query(q_vec, settings.vector_top_k)
        except Exception as exc:  # noqa: BLE001 - 向量路失败降级为纯 BM25
            logger.warning("向量召回失败，降级 BM25: %s", exc)
            return [], []
        ids = raw.get("ids", [[]])
        metadatas = raw.get("metadatas", [[]])
        distances = raw.get("distances", [[]])
        chroma_ids = ids[0] if ids else []
        metas = metadatas[0] if metadatas else []
        dists = distances[0] if distances else []
        pairs: list[tuple[int, float]] = []
        similarities: list[float] = []
        # chroma_id -> chunk_id 映射在写入时已存入 metadata
        for chroma_id, meta, dist in zip(chroma_ids, metas, dists):
            cid = (meta or {}).get("chunk_id")
            if cid is None:
                continue
            sim = 1.0 - float(dist)  # cosine 距离 -> 相似度
            pairs.append((int(cid), sim))
            similarities.append(sim)
        return pairs, similarities

    async def _bm25_recall(self, query: str) -> list[tuple[int, float]]:
        return await self.bm25.search(normalize_query(query), settings.bm25_top_k)

    async def _load_hits(self, db, pairs: list[tuple[int, float]]) -> list[ChunkHit]:
        if not pairs:
            return []
        ids = [cid for cid, _ in pairs]
        stmt = (
            select(KbChunk, KbDocument.filename, KbDocument.file_type)
            .join(KbDocument, KbChunk.document_id == KbDocument.id)
            .where(KbChunk.id.in_(ids))
        )
        rows = (await db.execute(stmt)).all()
        by_id = {r[0].id: r for r in rows}
        hits: list[ChunkHit] = []
        for cid, score in pairs:
            row = by_id.get(cid)
            if row is None:
                continue
            chunk, filename, file_type = row
            meta = {}
            if chunk.metadata_json:
                try:
                    meta = json.loads(chunk.metadata_json)
                except json.JSONDecodeError:
                    meta = {}
            hits.append(ChunkHit(
                chunk_id=chunk.id,
                chroma_id=chunk.chroma_id,
                content=chunk.content,
                score=score,
                doc_id=chunk.document_id,
                filename=filename,
                product_name=meta.get("product_name"),
                page=meta.get("page"),
                sheet=meta.get("sheet"),
                source_type=meta.get("source_type", file_type or "text"),
                metadata=meta,
            ))
        return hits

    def _finish(self, db, query: str, kb_version: int, session_id: int | None,
                hits: list[ChunkHit], vector_top_similarity: float | None,
                rerank_used: bool, cache_hit: bool, start: float, no_hit: bool = False) -> RetrieveResult:
        latency = int((time.perf_counter() - start) * 1000)
        top_score = hits[0].score if hits else None
        db.add(KbRetrievalLog(
            session_id=session_id,
            query=query[:500],
            kb_version=kb_version,
            final_chunk_ids=json.dumps([h.chunk_id for h in hits]),
            top_score=top_score,
            rerank_used=rerank_used,
            cache_hit=cache_hit,
            latency_ms=latency,
        ))
        # 日志落库由调用方在提交事务时一并 commit
        return RetrieveResult(
            hits=hits,
            no_hit=no_hit,
            vector_top_similarity=vector_top_similarity,
            rerank_used=rerank_used,
            cache_hit=cache_hit,
            latency_ms=latency,
        )
