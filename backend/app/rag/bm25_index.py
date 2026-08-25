"""BM25 关键词索引（rank_bm25 + jieba），与向量检索互补，重点覆盖 SKU/型号等精确词。

说明：曾尝试 bm25s，但其在 Windows/Python 3.14 上 retrieve 存在 ragged 数组 bug，
故改用纯 Python 的 rank_bm25（中小规模知识库线性扫描毫秒级，API 稳定）。

索引常驻内存；kb_version 变更时由 document_service 触发重建。单进程内使用。
"""
import asyncio
import logging
import re
from typing import Optional

import jieba
from rank_bm25 import BM25Okapi

logger = logging.getLogger(__name__)

_FULLWIDTH_MAP = {ord(c): ord(c) - 0xFEE0 for c in "！＂＃＄％＆＇（）＊＋，－．／：；＜＝＞？＠［＼］＾＿｀｛｜｝～"}
# 全角数字/拉丁字母 -> 半角（中文输入法常见输入 ２８９ / ＮＦＣ 等）
_FULLWIDTH_MAP.update({0xFF10 + i: 0x30 + i for i in range(10)})   # ０-９ -> 0-9
_FULLWIDTH_MAP.update({0xFF21 + i: 0x41 + i for i in range(26)})   # Ａ-Ｚ -> A-Z
_FULLWIDTH_MAP.update({0xFF41 + i: 0x61 + i for i in range(26)})   # ａ-ｚ -> a-z
_PUNCT_RE = re.compile(r"[^\w一-鿿]+", re.UNICODE)


def normalize_query(query: str) -> str:
    """归一化：全角转半角、去标点、小写、压缩空白。缓存键与 BM25 共用。"""
    q = query.translate(_FULLWIDTH_MAP)
    q = _PUNCT_RE.sub(" ", q).lower()
    return re.sub(r"\s+", " ", q).strip()


class BM25Index:
    def __init__(self):
        self._index: Optional[BM25Okapi] = None
        self._chunk_ids: list[int] = []
        self._version = -1  # 与 kb_version 对齐，用于懒重建
        self._lock = asyncio.Lock()

    @staticmethod
    def _tokenize(text: str) -> list[str]:
        """jieba 搜索模式分词。"""
        return [t for t in jieba.cut_for_search(text) if t.strip()]

    def _rebuild_sync(self, rows: list[tuple[int, str, str | None]]) -> None:
        """rows: [(chunk_id, content, product_name)]"""
        corpus: list[str] = []
        custom_words: set[str] = set()
        for _cid, content, product_name in rows:
            corpus.append(content)
            if product_name:
                custom_words.add(product_name)
        for word in custom_words:
            jieba.add_word(word)  # 商品名/SKU 注入用户词典，提升精确词命中

        if not corpus:
            self._index = None
            self._chunk_ids = []
            return

        tokenized_corpus = [self._tokenize(doc) for doc in corpus]
        self._index = BM25Okapi(tokenized_corpus)
        self._chunk_ids = [cid for cid, _, _ in rows]
        logger.info("BM25 索引重建完成: %d 块", len(corpus))

    async def rebuild(self, rows: list[tuple[int, str, str | None]], version: int) -> None:
        """全量重建（后台调用）。rows: [(chunk_id, content, product_name)]"""
        async with self._lock:
            await asyncio.to_thread(self._rebuild_sync, rows)
            self._version = version

    def _search_sync(self, query: str, top_k: int) -> list[tuple[int, float]]:
        if self._index is None:
            return []
        scores = self._index.get_scores(self._tokenize(query))
        ranked = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
        pairs = []
        for i in ranked[:top_k]:
            if scores[i] > 0:
                pairs.append((self._chunk_ids[i], float(scores[i])))
        return pairs

    async def search(self, query: str, top_k: int) -> list[tuple[int, float]]:
        """返回 [(chunk_id, score)]，按分数降序。"""
        async with self._lock:
            return await asyncio.to_thread(self._search_sync, query, top_k)

    @property
    def version(self) -> int:
        return self._version
