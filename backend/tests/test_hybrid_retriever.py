"""rag.hybrid_retriever：向量+BM25+RRF 融合、缓存、兜底、rerank 升降级（全部 mock 召回源）。

Fake 组件注入，不做任何 Chroma/embedding 真实调用。
"""
import json

import pytest

from app.core.config import settings
from app.core.models import KbChunk, KbDocument
from app.rag.bm25_index import BM25Index
from app.rag.hybrid_retriever import HybridRetriever
from app.rag.retrieval_cache import RetrievalCache


class FakeVectorStore:
    """模拟 Chroma query：ids/distances/metadatas 结构。"""

    def __init__(self, hits):
        # hits: list[(chroma_id, chunk_id, distance)]
        self.hits = hits

    async def query(self, query_embedding, n_results):
        return {
            "ids": [[h[0] for h in self.hits]],
            "metadatas": [[{"chunk_id": h[1]} for h in self.hits]],
            "distances": [[h[2] for h in self.hits]],
        }


class FakeBM25:
    def __init__(self, hits):
        self.hits = hits  # list[(chunk_id, score)]

    async def search(self, query, top_k):
        return self.hits


class FakeEmbedding:
    def embed_query(self, query):
        return [0.1, 0.2, 0.3]


async def _seed_chunks(db_factory):
    async with db_factory() as db:
        doc = KbDocument(filename="商品表.xlsx", stored_name="a.xlsx", file_type="xlsx",
                         file_size=1, sha256="x" * 64, status="ready")
        db.add(doc)
        await db.flush()
        for i, chroma in [(1, "c1"), (2, "c2"), (3, "c3")]:
            db.add(KbChunk(document_id=doc.id, seq=i, content=f"片段内容{i}",
                           char_count=10, chroma_id=chroma,
                           metadata_json=json.dumps({"product_name": f"商品{i}"}, ensure_ascii=False)))
        await db.commit()


def _make_retriever(vector_hits, bm25_hits, reranker=None):
    return HybridRetriever(
        vector_store=FakeVectorStore(vector_hits),
        bm25=FakeBM25(bm25_hits),
        embedding=FakeEmbedding(),
        cache=RetrievalCache(lru_size=10),
        reranker=reranker,
    )


class TestRRF:
    @pytest.mark.asyncio
    async def test_rrf_merge_order_and_chunk_lookup(self, db_factory, db_session):
        await _seed_chunks(db_factory)
        retriever = _make_retriever(
            vector_hits=[("c1", 1, 0.2), ("c2", 2, 0.3)],   # sims 0.8 / 0.7
            bm25_hits=[(2, 5.0), (3, 4.0)],
        )
        result = await retriever.retrieve(db_session, "小米手环", kb_version=1, use_cache=False)
        ids = [h.chunk_id for h in result.hits]
        # RRF: chunk2 = 2/(60+1) 最高；chunk1/3 同为 1/(60+1)，按插入顺序 1 在前
        assert ids == [2, 1, 3]
        # 回源组装正确（含文档名与 metadata）
        assert result.hits[0].filename == "商品表.xlsx"
        assert result.hits[0].product_name == "商品2"
        assert result.vector_top_similarity == pytest.approx(0.8)
        assert result.rerank_used is False

    @pytest.mark.asyncio
    async def test_cached_second_call_skips_recall(self, db_factory, db_session):
        await _seed_chunks(db_factory)
        called = {"b": 0}

        class CountingBM25(FakeBM25):
            async def search(self, query, top_k):
                called["b"] += 1
                return await super().search(query, top_k)

        retriever = _make_retriever([("c1", 1, 0.2)], [])
        retriever.bm25 = CountingBM25([(2, 1.0)])
        r1 = await retriever.retrieve(db_session, "手环", kb_version=1)
        assert r1.cache_hit is False
        r2 = await retriever.retrieve(db_session, "手环", kb_version=1)
        assert r2.cache_hit is True
        assert called["b"] == 1, "缓存命中时不应重新召回"

    @pytest.mark.asyncio
    async def test_no_hit_low_vector_and_no_bm25(self, db_factory, db_session, tmp_ctx):
        await _seed_chunks(db_factory)
        retriever = _make_retriever(vector_hits=[("c1", 1, 0.9)], bm25_hits=[])  # sim=0.1 < 0.35
        result = await retriever.retrieve(db_session, "能炒菜吗", kb_version=1, use_cache=False)
        assert result.no_hit is True
        assert result.vector_top_similarity == pytest.approx(0.1)

    @pytest.mark.asyncio
    async def test_keyword_hit_rescues_low_vector(self, db_factory, db_session):
        """SKU 精确匹配由 BM25 召回，不受向量阈值误杀（no_hit 需 BM25 无命中）。"""
        await _seed_chunks(db_factory)
        retriever = _make_retriever(vector_hits=[("c1", 1, 0.9)], bm25_hits=[(2, 9.0)])
        result = await retriever.retrieve(db_session, "UGREEN-65W-GAN", kb_version=1, use_cache=False)
        assert result.no_hit is False
        # RRF 两路 rank0 同分时按插入序 [1,2]，BM25 强命中块必须在结果中兜住
        assert {h.chunk_id for h in result.hits} >= {1, 2}


class TestRerank:
    class FakeReranker:
        def __init__(self, ranked=None, exc=None):
            self.ranked = ranked or []
            self.exc = exc

        def rerank(self, query, documents):
            if self.exc:
                raise self.exc
            return self.ranked

    @pytest.mark.asyncio
    async def test_rerank_reorders_hits(self, db_factory, db_session, monkeypatch):
        await _seed_chunks(db_factory)
        monkeypatch.setattr(settings, "rerank_enabled", True)
        # merged 为 [2,1,3]，rerank 选 idx1（原 docs[1]=chunk1）优先
        retriever = _make_retriever(
            vector_hits=[("c1", 1, 0.2), ("c2", 2, 0.3)],
            bm25_hits=[(2, 5.0), (3, 4.0)],
            reranker=self.FakeReranker(ranked=[(1, 0.99)]),
        )
        result = await retriever.retrieve(db_session, "手环", kb_version=1, use_cache=False)
        assert result.rerank_used is True
        assert result.hits[0].chunk_id == 1

    @pytest.mark.asyncio
    async def test_rerank_failure_falls_back_to_rrf(self, db_factory, db_session, monkeypatch):
        await _seed_chunks(db_factory)
        monkeypatch.setattr(settings, "rerank_enabled", True)
        retriever = _make_retriever(
            vector_hits=[("c1", 1, 0.2), ("c2", 2, 0.3)],
            bm25_hits=[(2, 5.0)],
            reranker=self.FakeReranker(exc=RuntimeError("api down")),
        )
        result = await retriever.retrieve(db_session, "手环", kb_version=2, use_cache=False)
        # 静默回退 RRF，不中断
        assert result.rerank_used is False
        assert result.hits, "回退后仍有结果"

    @pytest.mark.asyncio
    async def test_rerank_disabled_skips(self, db_factory, db_session, monkeypatch):
        await _seed_chunks(db_factory)
        monkeypatch.setattr(settings, "rerank_enabled", False)
        retriever = _make_retriever(
            vector_hits=[("c1", 1, 0.2), ("c2", 2, 0.3)],
            bm25_hits=[],
            reranker=self.FakeReranker(ranked=[(1, 0.99)]),
        )
        result = await retriever.retrieve(db_session, "手环", kb_version=3, use_cache=False)
        assert result.rerank_used is False
        assert result.hits[0].chunk_id == 1  # RRF 排序第一
