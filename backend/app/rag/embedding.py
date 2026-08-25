"""Embedding 抽象：主走阿里云百炼 OpenAI 兼容接口，备选本地 sentence-transformers。

Provider 均为同步实现（内部可批量），由异步层包 to_thread 调用。
"""
import logging
from typing import Protocol

from ..core.config import settings

logger = logging.getLogger(__name__)


class EmbeddingProvider(Protocol):
    model_name: str

    def embed_texts(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, query: str) -> list[float]: ...


class DashScopeEmbedding:
    """阿里云百炼 text-embedding-v3（OpenAI 兼容 /embeddings）。"""

    def __init__(self, api_key: str, base_url: str, model: str, batch_size: int = 32):
        from openai import OpenAI

        self._client = OpenAI(api_key=api_key, base_url=base_url, timeout=60, max_retries=3)
        self.model_name = model
        self.batch_size = batch_size

    def _embed(self, inputs: list[str]) -> list[list[float]]:
        resp = self._client.embeddings.create(model=self.model_name, input=inputs)
        resp = sorted(resp.data, key=lambda d: d.index)
        return [d.embedding for d in resp]

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        results: list[list[float]] = []
        for i in range(0, len(texts), self.batch_size):
            results.extend(self._embed(texts[i:i + self.batch_size]))
        return results

    def embed_query(self, query: str) -> list[float]:
        return self._embed([query])[0]


class LocalBgeEmbedding:
    """本地 sentence-transformers bge-small-zh（CPU 兜底，懒加载模型）。"""

    def __init__(self, model: str = "BAAI/bge-small-zh-v1.5"):
        self.model_name = model
        self._model = None
        self._cache: dict[str, list[float]] = {}

    def _ensure_model(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self.model_name)
            logger.info("本地 embedding 模型加载完成: %s", self.model_name)

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        self._ensure_model()
        missing = [t for t in texts if t not in self._cache]
        if missing:
            vecs = self._model.encode(missing, normalize_embeddings=True, show_progress_bar=False)
            for t, v in zip(missing, vecs):
                self._cache[t] = v.tolist()
        return [self._cache[t] for t in texts]

    def embed_query(self, query: str) -> list[float]:
        return self.embed_texts([query])[0]


class LocalBgeSmallEmbedding(LocalBgeEmbedding):
    """别名：与配置 embedding_provider=local 匹配。"""


def create_embedding_provider() -> EmbeddingProvider:
    provider = settings.embedding_provider
    if provider == "local":
        return LocalBgeEmbedding()
    return DashScopeEmbedding(
        api_key=settings.dashscope_api_key,
        base_url=settings.dashscope_base_url,
        model=settings.embedding_model,
        batch_size=settings.embedding_batch_size,
    )
