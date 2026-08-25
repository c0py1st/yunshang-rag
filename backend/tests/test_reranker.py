"""rag.reranker：百炼 rerank 请求格式与结果解析（mock httpx，不发真实请求）。"""
import httpx
import pytest

from app.rag.reranker import DashScopeReranker, _RERANK_URL


class TestDashScopeReranker:
    def test_request_format_and_sort(self, monkeypatch):
        captured = {}

        class FakeResp:
            def raise_for_status(self):
                pass

            def json(self):
                return {"output": {"results": [
                    {"index": 2, "relevance_score": 0.5},
                    {"index": 0, "relevance_score": 0.95},
                    {"index": 1, "relevance_score": 0.3},
                ]}, "usage": {"total_tokens": 100}}

        def fake_post(url, headers=None, json=None, timeout=None):
            captured["url"] = url
            captured["body"] = json
            captured["auth"] = headers.get("Authorization")
            return FakeResp()

        monkeypatch.setattr(httpx, "post", fake_post)

        r = DashScopeReranker(api_key="test-key", base_url="https://x.com/v1",
                              model="qwen3-rerank", top_n=3)
        ranked = r.rerank("手环支持NFC吗", ["文档A", "文档B", "文档C"])

        # 请求格式：原生 text-rerank 端点 + input 结构 + 鉴权头
        assert captured["url"] == _RERANK_URL
        assert captured["auth"] == "Bearer test-key"
        assert captured["body"]["model"] == "qwen3-rerank"
        assert captured["body"]["input"]["query"] == "手环支持NFC吗"
        assert captured["body"]["input"]["documents"] == ["文档A", "文档B", "文档C"]

        # 结果按 relevance_score 降序
        assert ranked == [(0, 0.95), (2, 0.5), (1, 0.3)]

    def test_empty_documents_returns_empty(self, monkeypatch):
        r = DashScopeReranker("k", "https://x.com/v1", "qwen3-rerank", 6)
        assert r.rerank("q", []) == []

    def test_api_error_propagates(self, monkeypatch):
        """rerank 失败应抛异常（由上层 hybrid_retriever 回退 RRF）。"""

        def fake_post(*a, **kw):
            raise httpx.HTTPStatusError("500", request=httpx.Request("POST", _RERANK_URL),
                                        response=httpx.Response(500))

        monkeypatch.setattr(httpx, "post", fake_post)
        r = DashScopeReranker("k", "https://x.com/v1", "qwen3-rerank", 6)
        with pytest.raises(httpx.HTTPStatusError):
            r.rerank("q", ["doc"])
