"""文档加载器：按文件类型将原始文件解析为文本（含结构信息）。

PDF -> PyMuPDF（纯 wheel 无系统依赖，page 进元数据）
DOCX -> python-docx 自定义遍历（段落与表格按文档顺序交替，表格渲染为 "行首格: 其余格"）
XLSX -> openpyxl（data_only 取公式缓存值）
XLS  -> xlrd
CSV  -> csv 模块（utf-8-sig -> gbk 探测）
TXT/MD -> 原生读取 + charset-normalizer 编码探测（拦截乱码）
"""
import csv
import logging
from pathlib import Path

import charset_normalizer

logger = logging.getLogger(__name__)

# 允许上传的扩展名（白名单）
ALLOWED_EXTENSIONS = {"pdf", "docx", "xlsx", "xls", "csv", "md", "txt"}


class ParseError(Exception):
    """解析失败（信息会写入文档 error_message，状态置 failed）。"""


def load_pdf(path: Path) -> tuple[list[dict], dict]:
    """返回 (blocks, parser_info)，block = {"text", "page"}。"""
    import fitz  # pymupdf

    doc = fitz.open(path)
    pages = doc.page_count
    blocks: list[dict] = []
    total_text = 0
    for page_no in range(pages):
        text = doc[page_no].get_text("text").strip()
        total_text += len(text)
        if text:
            blocks.append({"text": text, "page": page_no + 1})
    doc.close()
    if total_text == 0:
        raise ParseError("PDF 无文本层（可能为扫描件），当前版本不支持 OCR，请上传带文本的 PDF")
    return blocks, {"pages": pages}


def load_docx(path: Path) -> tuple[list[dict], dict]:
    import docx

    d = docx.Document(str(path))
    blocks: list[dict] = []
    body = d.element.body
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    for child in body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            para = Paragraph(child, d)
            text = para.text.strip()
            if text:
                blocks.append({"text": text, "heading": para.style.name if para.style else None, "page": None})
        elif tag == "tbl":
            table = Table(child, d)
            for row in table.rows:
                cells = [c.text.strip().replace("\n", " ") for c in row.cells]
                # 去重相邻重复单元格（合并单元格在 docx 中会重复）
                deduped = [cells[0]] + [c for i, c in enumerate(cells[1:], start=1) if c != cells[i - 1]]
                if any(deduped):
                    blocks.append({"text": " | ".join(deduped), "page": None})
    if not blocks:
        raise ParseError("Word 文档解析结果为空（未读取到段落或表格内容）")
    return blocks, {"paragraphs": len(blocks)}


def _read_xlsx(path: Path) -> dict[str, list[list[str]]]:
    """读取 xlsx 全部 sheet 为二维字符串表（合并单元格填充、公式取缓存值）。"""
    from openpyxl import load_workbook

    wb = load_workbook(path, data_only=True, read_only=False)
    sheets: dict[str, list[list[str]]] = {}
    for ws in wb.worksheets:
        # 合并单元格 -> 左上角值填充
        merged_map: dict[tuple[int, int], tuple[int, int]] = {}
        for rng in ws.merged_cells.ranges:
            min_row, min_col, max_row, max_col = rng.min_row, rng.min_col, rng.max_row, rng.max_col
            anchor = (min_row, min_col)
            for r in range(min_row, max_row + 1):
                for c in range(min_col, max_col + 1):
                    merged_map[(r, c)] = anchor
        rows: list[list[str]] = []
        for row in ws.iter_rows():
            vals: list[str] = []
            for cell in row:
                if (cell.row, cell.column) in merged_map:
                    ar, ac = merged_map[(cell.row, cell.column)]
                    val = ws.cell(row=ar, column=ac).value
                else:
                    val = cell.value
                vals.append("" if val is None else str(val).strip())
            if any(vals):  # 跳过全空行
                rows.append(vals)
        sheets[ws.title] = rows
    return sheets


def _read_xls(path: Path) -> dict[str, list[list[str]]]:
    import xlrd

    wb = xlrd.open_workbook(str(path))
    sheets: dict[str, list[list[str]]] = {}
    for ws in wb.sheets():
        rows: list[list[str]] = []
        for r in range(ws.nrows):
            vals = ["" if v is None else str(v).strip() for v in ws.row_values(r)]
            if any(vals):
                rows.append(vals)
        if rows:
            sheets[ws.name] = rows
    return sheets


def load_excel(path: Path) -> tuple[list[dict], dict]:
    """读取 Excel，返回 (blocks, parser_info)。block = {"text", "sheet", "row_range", "product_name"}。"""
    ext = path.suffix.lower()
    sheets = _read_xlsx(path) if ext == ".xlsx" else _read_xls(path)
    if not sheets:
        raise ParseError("Excel 文件没有可读取的数据行")
    # 分块由 chunkers.chunk_excel_sheets 完成（按商品行语义切块）
    blocks = [
        {"text": "", "sheet": name, "rows": rows}
        for name, rows in sheets.items()
    ]
    parser_info = {
        "sheets": list(sheets.keys()),
        "rows": sum(len(r) for r in sheets.values()),
    }
    return blocks, parser_info


def load_csv(path: Path) -> tuple[list[dict], dict]:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "gbk", "utf-8"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ParseError("CSV 编码无法识别（尝试了 utf-8/gbk），请转换为 UTF-8 后重试")
    rows = list(csv.reader(text.splitlines()))
    rows = [[c.strip() for c in row] for row in rows if any(c.strip() for c in row)]
    if not rows:
        raise ParseError("CSV 没有可读取的数据行")
    blocks = [{"text": "", "sheet": Path(path.name).stem, "rows": rows}]
    return blocks, {"rows": len(rows)}


def load_text(path: Path) -> tuple[list[dict], dict]:
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        detected = charset_normalizer.from_bytes(raw).best()
        if detected is None or detected.encoding is None:
            raise ParseError("文本编码无法识别，请转换为 UTF-8 后重试")
        text = detected.output_text  # 已修复乱码
    # 乱码探测：替换字符过多说明解码错误
    if text.count("�") > max(3, len(text) * 0.01):
        raise ParseError("文本内容包含大量乱码字符，编码可能不正确")
    if not text.strip():
        raise ParseError("文本文件为空")
    return [{"text": text.strip(), "page": None}], {"chars": len(text)}


def load_file(path: Path, file_type: str) -> tuple[list[dict], dict]:
    """统一入口：按类型分发。返回 (blocks, parser_info)。"""
    loader = {
        "pdf": load_pdf,
        "docx": load_docx,
        "xlsx": load_excel,
        "xls": load_excel,
        "csv": load_csv,
        "md": load_text,
        "txt": load_text,
    }[file_type]
    return loader(path)
