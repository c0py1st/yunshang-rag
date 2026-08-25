"""rag.bm25_index：查询归一化 + rank_bm25 中文/SKU 检索。"""
import asyncio

import pytest

from app.rag.bm25_index import BM25Index, normalize_query


class TestNormalizeQuery:
    def test_fullwidth_to_halfwidth(self):
        assert normalize_query("售价２８９元") == "售价289元"  # 全角数字转半角
        assert normalize_query("ＮＦＣ版") == "nfc版"  # 全角字母转半角 + 小写

    def test_punctuation_removed(self):
        assert normalize_query("支持NFC吗？(测试)") == normalize_query("支持NFC吗 测试")

    def test_case_and_whitespace(self):
        assert normalize_query("  MIUI 系统  ") == normalize_query("miui 系统")

    def test_english_sku_preserved(self):
        q = normalize_query("UGREEN-65W-GAN 充电器")
        assert "ugreen" in q and "65w" in q and "gan" in q


ROWS = [
    # (chunk_id, content, product_name)
    (1, "商品名称: 小米手环9 NFC版\nSKU: XM9-NFC\n价格(元): 289\n商品卖点: 支持NFC公交卡", "小米手环9 NFC版"),
    (2, "商品名称: 绿联65W氮化镓充电器\nSKU: UGREEN-65W-GAN\n价格(元): 89\n卖点: PD3.0/QC4+", "绿联65W氮化镓充电器"),
    (3, "商品名称: 公牛插座6位总控\n价格(元): 49.9\n售后: 质保10年", "公牛插座6位总控"),
]


class TestBM25Index:
    async def _index(self):
        bm = BM25Index()
        await bm.rebuild(ROWS, version=1)
        return bm

    @pytest.mark.asyncio
    async def test_rebuild_and_chinese_query(self):
        bm = await self._index()
        hits = await bm.search("小米手环支持NFC吗", top_k=5)
        assert hits and hits[0][0] == 1, "中文语义查询应命中手环块"
        assert hits[0][1] > 0

    @pytest.mark.asyncio
    async def test_sku_exact_match(self):
        """SKU 精确词（含数字连字符）应被用户词典保留并命中。"""
        bm = await self._index()
        hits = await bm.search("UGREEN-65W-GAN", top_k=5)
        assert hits and hits[0][0] == 2

    @pytest.mark.asyncio
    async def test_unrelated_query_no_hit(self):
        bm = await self._index()
        hits = await bm.search("今天天气怎么样", top_k=5)
        # 无关查询不应强行召回（BM25 全部 0 分时为空）
        assert hits == []

    @pytest.mark.asyncio
    async def test_empty_corpus_search(self):
        bm = BM25Index()
        await bm.rebuild([], version=0)  # 空语料不抛异常
        assert await bm.search("任何词", 5) == []

    @pytest.mark.asyncio
    async def test_version_tracked(self):
        bm = await self._index()
        assert bm.version == 1
