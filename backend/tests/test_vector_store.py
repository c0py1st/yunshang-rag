"""rag.vector_store：Chroma 写入/查询（临时目录，不碰生产 data/vector_store）。

防回归点：Chroma metadata 值不接受 None —— 非 Excel 文档（无 product_name）
写入时必须跳过 None 键（此前导致所有 TXT/PDF/Word 上传失败）。
"""
import pytest

from app.rag.vector_store import AsyncVectorStore


@pytest.fixture()
def store(tmp_ctx):
    return AsyncVectorStore(tmp_ctx / "vector_store", embedding_model="test-embedding-v3")


class TestAsyncVectorStore:
    @pytest.mark.asyncio
    async def test_add_without_product_name_succeeds(self, store):
        """无 product_name 键（TXT/PDF/Word 场景）不抛 MetadataValue 错误。"""
        meta = {"doc_id": 1, "chunk_id": 1, "filename": "尺码推荐.txt", "source_type": "text"}
        await store.add(
            ids=["t1"],
            documents=["请根据身高体重视推荐尺码：160cm穿M码"],
            metadatas=[meta],  # 关键：不能含 {"product_name": None}
            embeddings=[[0.1, 0.2, 0.3]],
        )
        assert await store.count() == 1

    @pytest.mark.asyncio
    async def test_query_finds_chunk(self, store):
        await store.add(
            ids=["q1"],
            documents=["小米手环9 NFC版售价289元，支持NFC公交卡"],
            metadatas=[{"doc_id": 2, "chunk_id": 5, "filename": "商品表.xlsx",
                        "product_name": "小米手环9 NFC版", "source_type": "excel"}],
            embeddings=[[1.0, 0.0, 0.0]],
        )
        raw = await store.query([0.9, 0.0, 0.0], n_results=1)
        assert raw["ids"][0][0] == "q1"
        assert raw["metadatas"][0][0]["chunk_id"] == 5

    @pytest.mark.asyncio
    async def test_delete_doc(self, store):
        await store.add(
            ids=["d1", "d2"],
            documents=["文档A片段1", "文档B片段1"],
            metadatas=[{"doc_id": 1, "chunk_id": 1, "filename": "a.txt", "source_type": "text"},
                       {"doc_id": 2, "chunk_id": 2, "filename": "b.txt", "source_type": "text"}],
            embeddings=[[0.1, 0.2], [0.2, 0.1]],
        )
        deleted = await store.delete_doc(1)
        assert deleted == 1
        assert await store.count() == 1

    @pytest.mark.asyncio
    async def test_validate_passes(self, store):
        await store.validate()  # metadata 中 embedding_model 一致，不抛异常
