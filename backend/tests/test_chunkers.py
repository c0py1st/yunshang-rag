"""rag.chunkers：Excel 商品行语义切块（核心逻辑）+ 文本递归切块。"""
import openpyxl

from app.rag.chunkers import (chunk_excel_sheets, chunk_text_blocks,
                              _find_header_row, _find_key_col, _render_row)


def _make_xlsx(tmp_path, name="test.xlsx"):
    p = tmp_path / name
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "商品表"
    return p, wb, ws


class TestExcelChunking:
    def test_same_product_multiple_rows_grouped(self, tmp_path):
        """同商品多规格行聚合为一块（本系统核心差异点）。"""
        p, wb, ws = _make_xlsx(tmp_path)
        ws.merge_cells("A1:D1")
        ws["A1"] = "云商商品盘点表"  # 目录行（非表头，应被跳过）
        for col, h in enumerate(["商品名称", "SKU", "价格", "库存"], start=1):
            ws.cell(row=2, column=col, value=h)
        ws.cell(row=3, column=1, value="小米手环9")
        ws.cell(row=3, column=2, value="XM9-01")
        ws.cell(row=3, column=3, value=249)
        ws.cell(row=3, column=4, value=100)
        ws.cell(row=4, column=1, value="小米手环9")
        ws.cell(row=4, column=2, value="XM9-02")  # 同商品第二规格
        ws.cell(row=4, column=3, value=259)
        ws.cell(row=4, column=4, value=80)
        wb.save(p)

        from app.rag.loaders import load_excel

        blocks, info = load_excel(p)
        chunks = chunk_excel_sheets(blocks)
        assert len(chunks) == 1, "同一商品的两行应聚合为一块"
        assert "价格: 249" in chunks[0]["content"] and "价格: 259" in chunks[0]["content"]
        meta = chunks[0]["metadata"]
        assert meta["product_name"] == "小米手环9"
        assert meta["row_range"] == [3, 4]
        assert meta["source_type"] == "excel"

    def test_oversized_product_split_with_id_header(self, tmp_path):
        """超长商品块折半切分，子块首行重复标识行（SKU/价格），保证自包含。"""
        p, wb, ws = _make_xlsx(tmp_path)
        for col, h in enumerate(["商品名称", "SKU", "价格", "描述"], start=1):
            ws.cell(row=1, column=col, value=h)
        long_desc = "这是一段很长的商品描述" * 60  # ~780 字
        ws.cell(row=2, column=1, value="长描述商品")
        ws.cell(row=2, column=2, value="LONG-1")
        ws.cell(row=2, column=3, value=999)
        ws.cell(row=2, column=4, value=long_desc)
        wb.save(p)

        from app.rag.loaders import load_excel

        blocks, _ = load_excel(p)
        chunks = chunk_excel_sheets(blocks, max_chars=400)
        assert len(chunks) >= 2, "超长块应拆为多个子块"
        for c in chunks:
            assert "SKU: LONG-1" in c["content"], "子块首行应含 SKU 标识"
            assert "价格: 999" in c["content"], "子块首行应含价格标识"

    def test_no_header_fallback_per_row(self):
        """无表头退化：每行一块。"""
        blocks = [{"sheet": "S", "rows": [
            ["a", "", "", ""],
            ["", "b", "", ""],
            ["", "", "c", ""],
        ]}]
        chunks = chunk_excel_sheets(blocks)
        assert len(chunks) == 3

    def test_key_col_detection_prefers_named_column(self,
                                                   ):
        header = ["备注", "商品名称", "价格", "数量"]
        rows = [["", "手环A", "199", "3"], ["", "电视机", "2999", "1"]]
        assert _find_key_col(header, rows) == 1

    def test_render_row_skips_empty(self):
        text = _render_row(["商品", "价格", ""], ["手环A", "199", ""])
        assert "商品: 手环A" in text and "价格: 199" in text
        assert "NULL" not in text

    def test_header_row_detection_skips_title_rows(self):
        rows = [
            ["云商盘点表", "", "", ""],  # 单值行，非表头
            ["商品名称", "SKU", "价格", "库存"],
            ["手环A", "A1", "199", "1"],
        ]
        assert _find_header_row(rows) == 1


class TestTextChunking:
    def test_chinese_text_split(self):
        text = "小米手环9支持心率监测、睡眠监测、60Hz高刷以及21天超长续航。" * 30
        chunks = chunk_text_blocks([{"text": text, "page": 3}])
        assert len(chunks) >= 2
        assert all(c["metadata"]["page"] == 3 for c in chunks)
        # 第一块不超过 chunk_size（600）
        assert all(len(c["content"]) <= 600 for c in chunks)

    def test_empty_block_skipped(self):
        assert chunk_text_blocks([{"text": ""}, {"text": "  "}]) == []
        assert chunk_text_blocks([]) == []

    def test_short_text_single_chunk(self):
        chunks = chunk_text_blocks([{"text": "小米手环9售价289元。"}])
        assert len(chunks) == 1
        assert "289" in chunks[0]["content"]
