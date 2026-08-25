"""检索结果缓存：进程内 LRU + SQLite 持久表（TTL 24h）。

缓存键 = sha256(normalize_query + kb_version)，文档增删使 kb_version 变化 -> 整体自动失效。
只缓存 chunk_id + 分数（原文回源 kb_chunks）。
"""
import hashlib
import json
import logging
import time
from collections import OrderedDict

from sqlalchemy import delete, select

from ..core.config import settings
from ..core.models import KbCache

logger = logging.getLogger(__name__)


class RetrievalCache:
    def __init__(self, lru_size: int = 200):
        self._lru: OrderedDict[str, tuple[list[dict], float]] = OrderedDict()  # (result, monotonic ts)
        self._lru_size = lru_size

    @staticmethod
    def make_key(query: str, kb_version: int) -> str:
        from .bm25_index import normalize_query

        return hashlib.sha256(f"{normalize_query(query)}:{kb_version}".encode()).hexdigest()

    async def get(self, db, key: str) -> list[dict] | None:
        entry = self._lru.get(key)
        if entry is not None:
            result, ts = entry
            if (time.monotonic() - ts) <= settings.cache_ttl_hours * 3600:
                self._lru.move_to_end(key)
                return result
            self._lru.pop(key, None)  # LRU 层过期：作为 miss 交给 DB 层（DB 也过期则删除）
        row = await db.scalar(select(KbCache).where(KbCache.cache_key == key))
        if row is None:
            return None
        # TTL 校验
        from ..core.models import utcnow

        if (utcnow() - row.last_hit_at).total_seconds() > settings.cache_ttl_hours * 3600:
            await db.delete(row)
            await db.commit()
            return None
        row.hit_count += 1
        row.last_hit_at = utcnow()
        await db.commit()
        try:
            result = json.loads(row.result_json)
        except json.JSONDecodeError:
            return None
        self._set_lru(key, result)
        return result

    async def set(self, db, key: str, query: str, result: list[dict]) -> None:
        row = await db.scalar(select(KbCache).where(KbCache.cache_key == key))
        if row is None:
            row = KbCache(cache_key=key, query=query, result_json=json.dumps(result, ensure_ascii=False))
            db.add(row)
        else:
            row.result_json = json.dumps(result, ensure_ascii=False)
        await db.commit()
        self._set_lru(key, result)

    def _set_lru(self, key: str, result: list[dict]) -> None:
        self._lru[key] = (result, time.monotonic())
        self._lru.move_to_end(key)
        while len(self._lru) > self._lru_size:
            self._lru.popitem(last=False)

    async def clear(self, db) -> int:
        self._lru.clear()
        result = await db.execute(delete(KbCache))
        await db.commit()
        logger.info("检索缓存已清空（LRU + SQLite）")
        return result.rowcount
