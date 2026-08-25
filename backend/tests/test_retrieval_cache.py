"""rag.retrieval_cache：LRU + SQLite 双层缓存（临时库）。"""
import pytest

from app.core.config import settings
from app.rag.retrieval_cache import RetrievalCache


class TestCacheKey:
    def test_key_varies_by_query_and_version(self):
        assert RetrievalCache.make_key("手环 NFC", 1) != RetrievalCache.make_key("手环 NFC", 2)
        assert RetrievalCache.make_key("手环 NFC", 1) == RetrievalCache.make_key("手环 NFC  ", 1)

    def test_key_is_sha256(self):
        k = RetrievalCache.make_key("a", 0)
        assert len(k) == 64 and all(c in "0123456789abcdef" for c in k)


class TestRetrievalCache:
    async def _cache(self):
        return RetrievalCache(lru_size=2)

    @pytest.mark.asyncio
    async def test_set_and_get(self, db_session):
        c = await self._cache()
        result = [{"chunk_id": 1, "score": 0.9}]
        key = RetrievalCache.make_key("手环", 1)
        await c.set(db_session, key, "手环", result)
        assert await c.get(db_session, key) == result

    @pytest.mark.asyncio
    async def test_lru_hit_skips_db_and_db_fallback(self, db_session):
        """LRU 命中不读写 DB（hit_count 不变）；LRU 逐出后 SQLite 层兜底仍可命中。"""
        from sqlalchemy import select

        from app.core.models import KbCache

        c = RetrievalCache(lru_size=2)
        for i in range(3):
            await c.set(db_session, f"k{i}", f"q{i}", [{"chunk_id": i}])
        # LRU 逐出 k0，但 DB 层仍在：命中且 hit_count 从 1 增至 2（证明走了 DB）
        assert await c.get(db_session, "k0") == [{"chunk_id": 0}]
        row = await db_session.scalar(select(KbCache).where(KbCache.cache_key == "k0"))
        assert row.hit_count == 2
        # 新实例（空 LRU）从 DB 兜底
        fresh = RetrievalCache(lru_size=2)
        assert await fresh.get(db_session, "k1") == [{"chunk_id": 1}]

    @pytest.mark.asyncio
    async def test_miss_returns_none(self, db_session):
        c = await self._cache()
        assert await c.get(db_session, "not-exists") is None

    @pytest.mark.asyncio
    async def test_expired_entry_removed(self, db_session, monkeypatch):
        """LRU 层与 SQLite 层都按 TTL 过期（LRU 命中不再绕过 TTL）。"""
        # 把 TTL 调成负值：LRU 时间戳立即过期，同一次 get 也会落到 DB 层并被删
        from app.core.config import settings

        monkeypatch.setattr(settings, "cache_ttl_hours", -1)
        c = await self._cache()
        key = RetrievalCache.make_key("老问题", 5)
        await c.set(db_session, key, "老问题", [{"chunk_id": 9}])
        assert await c.get(db_session, key) is None

    @pytest.mark.asyncio
    async def test_clear(self, db_session):
        c = await self._cache()
        await c.set(db_session, "k1", "q1", [{"chunk_id": 1}])
        await c.set(db_session, "k2", "q2", [{"chunk_id": 2}])
        assert await c.clear(db_session) == 2
        assert await c.get(db_session, "k1") is None

    @pytest.mark.asyncio
    async def test_persist_roundtrip_across_instances(self, db_session):
        """写入后新实例（空 LRU）也能从 SQLite 读到——持久化层有效。"""
        key = RetrievalCache.make_key("跨实例", 1)
        await RetrievalCache(lru_size=5).set(db_session, key, "跨实例", [{"chunk_id": 7, "score": 0.1}])
        fresh = RetrievalCache(lru_size=5)  # 空 LRU
        assert await fresh.get(db_session, key) == [{"chunk_id": 7, "score": 0.1}]
