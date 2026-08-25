"""分块策略。

场景 A：Excel 商品信息表 —— 按商品/SKU 行切分为语义完整的块（非纯字符切分）：
  定位表头 -> 识别商品键列 -> 同商品多行聚合为一块 -> 渲染 "列名: 值" 结构化文本
  -> 超长块按行折半切分，子块首行重复商品标识行（保证自包含）

场景 B：普通文本 —— 中文分隔符递归切分。
"""
import logging
from collections import Counter
from typing import Any

from langchain_text_splitters import RecursiveCharacterTextSplitter

from ..core.config import settings

logger = logging.getLogger(__name__)

# 商品键列关键词（用于识别哪一列是商品标识）
_KEY_COL_KEYWORDS = ("sku", "货号", "商品名", "产品名", "产品", "商品", "型号", "item", "product")
# 子块标识行保留的列关键词
_HEADER_ID_KEYWORDS = ("商品", "sku", "货号", "型号", "价格", "product", "price")
# 合并单元格填充值关键词：表头常见的非数据词
_NON_HEADER_WORDS = {"序号", "备注", "说明", "单位", "数量", "库存", "是否", "日期", "图片", "图片链接", "主图", "详情图"}

_MAX_HEADER_SCAN_ROWS = 15


def _render_row(header: list[str], row: list[str]) -> str:
    """将一行渲染为 '列名: 值' 结构（跳过空值，列名与值均去重防合并单元格重复）。"""
    parts: list[str] = []
    seen = set()
    for h, v in zip(header, row):
        h = h.strip()
        v = v.strip()
        if not h or not v:
            continue
        key = f"{h}|{v}"
        if key in seen:
            continue
        seen.add(key)
        parts.append(f"{h}: {v}")
    return "\n".join(parts)


def _find_header_row(rows: list[list[str]], max_scan: int = _MAX_HEADER_SCAN_ROWS) -> int | None:
    """前 N 行中找表头：非空占比 > 50% 且行内不重复（表头通常唯一性强）。"""
    for idx, row in enumerate(rows[:max_scan]):
        non_empty = [c for c in row if c.strip()]
        if not non_empty:
            continue
        ratio = len(non_empty) / max(len(row), 1)
        unique_ratio = len(set(non_empty)) / len(non_empty)
        if ratio > 0.5 and unique_ratio > 0.5:
            return idx
    return None


def _find_key_col(header: list[str], rows: list[list[str]]) -> int | None:
    """识别商品键列：优先列名含关键词；否则选非空率高且唯一值占比高的文本列。"""
    for idx, h in enumerate(header):
        hl = h.strip().lower()
        if any(kw in hl for kw in _KEY_COL_KEYWORDS):
            return idx
    # 兜底：非空率 > 0.6 且唯一值占比 > 0.6 的列
    n = len(rows)
    if n:
        best, best_score = None, -1.0
        for idx, h in enumerate(header):
            if h.strip() in _NON_HEADER_WORDS:
                continue
            values = [r[idx].strip() for r in rows if idx < len(r)]
            non_empty = [v for v in values if v]
            if not non_empty:
                continue
            non_empty_ratio = len(non_empty) / max(len(values), 1)
            unique_ratio = len(set(non_empty)) / len(non_empty)
            # 纯数字列（价格/数量）不作商品键
            if all(v.replace(".", "").replace("-", "").isdigit() for v in non_empty[:50]):
                continue
            score = non_empty_ratio * 0.5 + unique_ratio * 0.5
            if score > best_score:
                best, best_score = idx, score
        return best
    return None


def chunk_excel_sheets(blocks: list[dict], max_chars: int = 800) -> list[dict]:
    """Excel 商品表分块。blocks: [{sheet, rows: [[...]]}] -> [{content, metadata}]"""
    chunks: list[dict] = []
    for blk in blocks:
        sheet_name = blk["sheet"]
        rows = blk["rows"]
        if not rows:
            continue
        header_idx = _find_header_row(rows)
        if header_idx is None:
            # 无表头：退化策略，每行一块
            logger.info("sheet[%s] 未找到表头，按行切块", sheet_name)
            for r_i, row in enumerate(rows, start=1):
                line = " | ".join(c for c in row if c.strip())
                if line:
                    chunks.append({"content": line, "metadata": {"source_type": "excel", "sheet": sheet_name, "row_range": [r_i, r_i]}})
            continue

        header = rows[header_idx]
        data_rows = rows[header_idx + 1:]
        key_col = _find_key_col(header, data_rows)
        if key_col is None:
            key_col = 0

        # 按键列分组：同商品多行聚合（如多规格行）
        grouped: list[dict] = []  # {"key": str, "rows": [(row_idx, row)]}
        order: list[str] = []
        index_map: dict[str, int] = {}
        for r_i, row in enumerate(data_rows, start=header_idx + 2):  # 真实 Excel 行号（1 基）
            if key_col >= len(row) or not row[key_col].strip():
                continue
            key = row[key_col].strip()
            if key not in index_map:
                index_map[key] = len(grouped)
                order.append(key)
                grouped.append({"key": key, "rows": []})
            grouped[index_map[key]]["rows"].append((r_i, row))

        if not grouped:
            logger.warning("sheet[%s] 无有效商品数据行", sheet_name)
            continue

        for grp in grouped:
            product_name = grp["key"]
            all_rows = grp["rows"]
            first_r, last_r = all_rows[0][0], all_rows[-1][0]

            # 渲染全部行
            rendered: list[tuple[int, str]] = []  # (row_idx, text)
            for r_i, row in all_rows:
                text = _render_row(header, row)
                if text:
                    rendered.append((r_i, text))
            if not rendered:
                continue

            # 若单块超长，按行折半切分；单行本身超长时按字符切片（商品描述长文本场景）
            seq_chunks: list[str] = []
            cur: list[str] = []
            cur_len = 0
            for _, text in rendered:
                need = len(text)
                if cur and cur_len + need > max_chars:
                    seq_chunks.append("\n".join(cur))
                    cur, cur_len = [], 0
                if need > max_chars:  # 单行超长：此时 cur 必为空（否则上面已 flush）
                    for i in range(0, len(text), max_chars):
                        piece = text[i:i + max_chars]
                        if piece:
                            seq_chunks.append(piece)
                    continue
                cur.append(text)
                cur_len += need
            if cur:
                seq_chunks.append("\n".join(cur))

            id_header = _render_id_header(header, all_rows[0][1]) if len(seq_chunks) > 1 else ""
            for sc in seq_chunks:
                final_content = f"{id_header}\n{sc}" if id_header else sc
                chunks.append({
                    "content": final_content,
                    "metadata": {
                        "source_type": "excel",
                        "sheet": sheet_name,
                        "row_range": [first_r, last_r],
                        "product_name": product_name,
                    },
                })
    return chunks


def _render_id_header(header: list[str], first_row: list[str]) -> str:
    """渲染商品标识行（商品键列 + 价格列），供子块自包含。"""
    lines: list[str] = []
    seen_cols: set[int] = set()
    for c_i, h in enumerate(header):
        hl = h.strip()
        if not hl or c_i in seen_cols:
            continue
        if any(kw in hl.lower() for kw in _HEADER_ID_KEYWORDS):
            seen_cols.add(c_i)
            val = first_row[c_i].strip() if c_i < len(first_row) else ""
            if val:
                lines.append(f"{hl}: {val}")
    return "\n".join(lines)


def chunk_text_blocks(blocks: list[dict]) -> list[dict]:
    """普通文本递归切分（中文分隔符优先）。blocks: [{text, page, heading}]"""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
        separators=["\n\n", "\n", "。", "；", "！", "？", "，", " ", ""],
        keep_separator="end",
    )
    chunks: list[dict] = []
    for blk in blocks:
        text = blk.get("text", "").strip()
        if not text:
            continue
        pieces = splitter.split_text(text)
        for piece in pieces:
            piece = piece.strip()
            if not piece:
                continue
            metadata: dict[str, Any] = {"source_type": "text"}
            if blk.get("page") is not None:
                metadata["page"] = blk["page"]
            if blk.get("heading"):
                metadata["heading"] = blk["heading"]
            chunks.append({"content": piece, "metadata": metadata})
    return chunks
