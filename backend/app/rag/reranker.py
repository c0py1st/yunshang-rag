"""可选重排：阿里云百炼 rerank（原生 DashScope 文本重排序接口）。

注意：百炼 compatible-mode 下无 OpenAI 兼容 /reranks 端点（404），
必须走原生接口 POST https://dashscope.aliyuncs.com/api/v1/services/rerank/text-rerank/text-rerank。
失败抛异常，由 hybrid_retriever 捕获并静默回退 RRF 排序。
"""
import logging

import httpx

logger = logging.getLogger(__name__)

_RERANK_URL = "https://dashscope.aliyuncs.com/api/v1/services/rerank/text-rerank/text-rerank"


class DashScopeReranker:
    def __init__(self, api_key: str, base_url: str, model: str, top_n: int = 6):
        self.api_key = api_key
        self.model = model
        self.top_n = top_n

    def rerank(self, query: str, documents: list[str]) -> list[tuple[int, float]]:
        """返回 [(原documents索引, relevance_score)]，按分数降序。"""
        if not documents:
            return []
        resp = httpx.post(
            _RERANK_URL,
            headers={"Authorization": f"Bearer {self.api_key}"},
            json={
                "model": self.model,
                "input": {"query": query, "documents": documents[:500]},
                "parameters": {"top_n": min(self.top_n, len(documents))},
            },
            timeout=60,
        )
        resp.raise_for_status()
        data = resp.json()
        results = (data.get("output") or {}).get("results", [])
        ranked = sorted(
            ((int(r["index"]), float(r["relevance_score"])) for r in results),
            key=lambda x: x[1],
            reverse=True,
        )
        return ranked
