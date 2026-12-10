"""Chroma 持久化向量库封装。

约定：Chroma 只存 chroma_id/document(原文)/短 metadata；原文事实源始终是 SQLite kb_chunks。
写入必须全局串行（Chroma 单写者限制），查询无需锁。
"""
import asyncio
import logging
from pathlib import Path

import chromadb

logger = logging.getLogger(__name__)

COLLECTION_NAME = "kb_chunks"


class AsyncVectorStore:
    def __init__(self, path: str | Path, embedding_model: str):
        self._path = str(path)
        self._client = chromadb.PersistentClient(path=self._path)
        self._write_lock = asyncio.Lock()
        self._collection = self._client.get_or_create_collection(
            COLLECTION_NAME,
            metadata={"hnsw:space": "cosine", "embedding_model": embedding_model},
        )
        self.embedding_model = embedding_model

    def _ensure_model_match(self) -> None:
        meta = self._collection.metadata or {}
        stored = meta.get("embedding_model")
        if stored and stored != self.embedding_model:
            raise ValueError(
                f"向量库由模型 [{stored}] 构建，当前配置为 [{self.embedding_model}]，"
                "请在管理页执行重建索引后再查询"
            )

    async def add(self, ids: list[str], documents: list[str], metadatas: list[dict], embeddings: list[list[float]]) -> None:
        # Chroma 单次 add 有上限（约 5461 条，超出抛 ValueError），按批写入；锁按批获取
        batch_size = 2000
        for i in range(0, len(ids), batch_size):
            async with self._write_lock:
                await asyncio.to_thread(
                    self._collection.add,
                    ids=ids[i:i + batch_size],
                    documents=documents[i:i + batch_size],
                    metadatas=metadatas[i:i + batch_size],
                    embeddings=embeddings[i:i + batch_size],
                )

    async def delete_doc(self, doc_id: int) -> int:
        async with self._write_lock:
            result = await asyncio.to_thread(self._collection.delete, where={"doc_id": doc_id})
            # chromadb 1.x delete(where=...) 返回 {"deleted": N}
            return int((result or {}).get("deleted", 0))

    async def delete_by_ids(self, ids: list[str]) -> None:
        if not ids:
            return
        async with self._write_lock:
            await asyncio.to_thread(self._collection.delete, ids=ids)

    async def query(self, query_embedding: list[float], n_results: int) -> dict:
        """返回 chromadb query 原始结果（ids/distances/metadatas/documents）。"""
        self._ensure_model_match()
        return await asyncio.to_thread(
            self._collection.query,
            query_embeddings=[query_embedding],
            n_results=n_results,
            include=["distances", "metadatas", "documents"],
        )

    async def count(self) -> int:
        return await asyncio.to_thread(self._collection.count)

    async def validate(self) -> None:
        """启动时校验 collection 与嵌入模型一致。"""
        self._ensure_model_match()
        logger.info("向量库校验通过: collection=%s, count=%d", COLLECTION_NAME, await self.count())
