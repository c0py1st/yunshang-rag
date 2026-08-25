"""引用映射：上下文编号【n】<-> 回答中 [n] 角标 <-> 引用卡片数据。"""
import json
import logging
import re

from .hybrid_retriever import ChunkHit

logger = logging.getLogger(__name__)

# 兼容半角 [n] 与中文括号 【n】（模型可能直接复用上下文编号格式）
_CITE_RE = re.compile(r"[\[\【](\d+)[\]\】]")


def format_context(hits: list[ChunkHit]) -> str:
    """将命中块编号为 【1】..【n】 上下文文本。"""
    return "\n\n".join(f"【{i + 1}】{h.content}" for i, h in enumerate(hits))


def extract_citations(text: str, max_idx: int) -> tuple[str, set[int]]:
    """校验/清理回答中的 [n] 角标：非法编号（超出上下文范围）删除。返回 (clean_text, 合法编号集合)。"""
    cited: set[int] = set()

    def _repl(m: re.Match) -> str:
        n = int(m.group(1))
        if 1 <= n <= max_idx:
            cited.add(n)
            return m.group(0)
        return ""  # 模型编造了不存在的编号 -> 删除

    clean = _CITE_RE.sub(_repl, text)
    return clean, cited


def build_citations_json(hits: list[ChunkHit], cited_idx: set[int]) -> list[dict]:
    """由合法角标集合构建引用卡片数据（写入 chat_messages.citations_json）。"""
    cards: list[dict] = []
    for idx in sorted(cited_idx):
        if 1 <= idx <= len(hits):
            h = hits[idx - 1]
            cards.append({
                "idx": idx,
                "chunk_id": h.chunk_id,
                "doc_id": h.doc_id,
                "filename": h.filename,
                "excerpt": h.content[:200],
                "product_name": h.product_name,
                "page": h.page,
                "sheet": h.sheet,
                "source_type": h.source_type,
            })
    return cards


def citations_to_json(cards: list[dict]) -> str:
    return json.dumps(cards, ensure_ascii=False)
