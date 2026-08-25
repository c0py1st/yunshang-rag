"""rag.citations：引用角标提取/校验/卡片构建。

注：ChunkHit 用 SimpleNamespace 轻量模拟（模块只读属性，无 isinstance 检查）。
"""
from types import SimpleNamespace

from app.rag.citations import (build_citations_json, citations_to_json,
                               extract_citations, format_context)


def make_hit(idx, doc_id=1, filename="商品表.xlsx", product_name=None):
    return SimpleNamespace(
        chunk_id=100 + idx, chroma_id=f"c{idx}", content=f"片段内容{idx}",
        score=0.9, doc_id=doc_id, filename=filename, product_name=product_name,
        page=None, sheet="商品表", source_type="excel",
    )


class TestExtractCitations:
    def test_halfwidth_brackets(self):
        clean, cited = extract_citations("价格是289元[1]。", max_idx=3)
        assert "[1]" in clean
        assert cited == {1}

    def test_chinese_brackets(self):
        """模型可能直接复用上下文【n】格式，需兼容。"""
        clean, cited = extract_citations("价格为289元【2】。", max_idx=3)
        assert cited == {2}
        assert "【2】" in clean

    def test_illegal_index_removed(self):
        """超出上下文范围的编号必须删除（防编造引用）。"""
        clean, cited = extract_citations("价格[9]未知", max_idx=3)
        assert cited == set()
        assert "[9]" not in clean

    def test_multiple_and_duplicate(self):
        clean, cited = extract_citations("支持NFC[1]，支持公交卡[1]，参数[2]。[3]", max_idx=3)
        assert cited == {1, 2, 3}

    def test_empty_text(self):
        clean, cited = extract_citations("", max_idx=5)
        assert clean == "" and cited == set()


class TestCitationsJson:
    def test_build_cards_sorted_by_idx(self):
        hits = [make_hit(i) for i in range(1, 6)]
        cards = build_citations_json(hits, {3, 1})
        assert [c["idx"] for c in cards] == [1, 3]
        card = cards[0]
        assert card["filename"] == "商品表.xlsx"
        assert card["chunk_id"] == 101
        assert "片段内容1" in card["excerpt"]
        assert card["product_name"] is None

    def test_build_skips_out_of_range(self):
        cards = build_citations_json([make_hit(1)], {1, 99})
        assert len(cards) == 1 and cards[0]["idx"] == 1

    def test_citations_to_json_roundtrip(self):
        import json

        hits = [make_hit(1, product_name="小米手环9")]
        cards = build_citations_json(hits, {1})
        data = json.loads(citations_to_json(cards))
        assert data[0]["product_name"] == "小米手环9"


class TestFormatContext:
    def test_numbered_context(self):
        hits = [make_hit(1), make_hit(2)]
        ctx = format_context(hits)
        assert ctx == "【1】片段内容1\n\n【2】片段内容2"
