"""解析编排：loader + chunker 组合，产出统一 chunk 列表。"""
import logging
from pathlib import Path

from ..core.config import settings
from ..rag.chunkers import chunk_excel_sheets, chunk_text_blocks
from ..rag.loaders import load_file

logger = logging.getLogger(__name__)


def parse_and_chunk(file_path: Path, file_type: str) -> tuple[list[dict], dict]:
    """解析文件并分块。返回 (chunks, parser_info)。

    chunk = {"content": str, "metadata": dict}，metadata 含 source_type/sheet/row_range/
    product_name/page/heading 等，写入 kb_chunks.metadata_json 并同步进 Chroma。
    """
    blocks, parser_info = load_file(file_path, file_type)
    if file_type in ("xlsx", "xls", "csv"):
        chunks = chunk_excel_sheets(blocks, max_chars=settings.excel_chunk_max_chars)
    else:
        chunks = chunk_text_blocks(blocks)
    logger.info("解析完成 type=%s chunks=%d info=%s", file_type, len(chunks), parser_info)
    return chunks, parser_info
