"""知识库文档异步处理：上传落盘 -> 状态机(pending/processing/ready/failed) -> 后台队列解析
-> 分块 -> 写 kb_chunks + Chroma -> kb_version+1 -> 重建 BM25。

全部 CPU/IO 密集工作在 asyncio.to_thread 线程池；Chroma 写入由内部锁串行。
"""
import asyncio
import hashlib
import json
import logging
import uuid
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.config import settings
from ..core.models import KbChunk, KbDocument
from .parsing import parse_and_chunk
from .runtime import bump_kb_version, runtime

logger = logging.getLogger(__name__)


class DocumentService:
    def __init__(self):
        self._queue: asyncio.Queue[int] = asyncio.Queue()
        self._worker: asyncio.Task | None = None
        self._processing: set[int] = set()

    # ---------- 生命周期 ----------

    def start(self) -> None:
        if self._worker is None:
            self._worker = asyncio.create_task(self._worker_loop(), name="document-worker")

    async def shutdown(self) -> None:
        if self._worker is not None:
            self._worker.cancel()
            try:
                await self._worker
            except asyncio.CancelledError:
                pass
            self._worker = None

    async def recover_pending(self, db: AsyncSession) -> None:
        """启动时把遗留 processing 重置为 pending 重新入队。"""
        rows = (await db.execute(
            select(KbDocument.id).where(KbDocument.status.in_(["pending", "processing"]))
        )).scalars().all()
        if not rows:
            return
        for doc_id in rows:
            doc = await db.get(KbDocument, doc_id)
            if doc:
                doc.status = "pending"
                doc.error_message = None
                await self._queue.put(doc_id)
        await db.commit()
        logger.info("启动恢复：%d 个文档重新入队", len(rows))

    # ---------- 队列 ----------

    async def enqueue(self, doc_id: int) -> None:
        await self._queue.put(doc_id)

    async def _worker_loop(self) -> None:
        while True:
            doc_id = await self._queue.get()
            if doc_id in self._processing:
                continue
            self._processing.add(doc_id)
            try:
                await self._process_one(doc_id)
            except Exception:  # noqa: BLE001 - worker 永不退出
                logger.exception("文档 %d 处理异常", doc_id)
            finally:
                self._processing.discard(doc_id)

    async def _process_one(self, doc_id: int) -> None:
        async with SessionFactory() as db:
            doc = await db.get(KbDocument, doc_id)
            if doc is None or doc.status not in ("pending", "processing"):
                return
            doc.status = "processing"
            doc.error_message = None
            await db.commit()

            file_path = Path(settings.upload_dir) / doc.stored_name
            try:
                # 1) 解析 + 分块（线程池）
                chunks, parser_info = await asyncio.to_thread(parse_and_chunk, file_path, doc.file_type)

                # 2) 写 kb_chunks + 生成 chroma_id
                new_chunks = []
                for seq, c in enumerate(chunks, start=1):
                    new_chunks.append(KbChunk(
                        document_id=doc.id,
                        seq=seq,
                        content=c["content"],
                        char_count=len(c["content"]),
                        chroma_id=str(uuid.uuid4()),
                        metadata_json=json.dumps(c["metadata"], ensure_ascii=False),
                    ))
                db.add_all(new_chunks)
                await db.flush()

                # 3) 向量化（线程池）+ Chroma 写入
                texts = [c.content for c in new_chunks]
                embeddings = await asyncio.to_thread(runtime.embedding.embed_texts, texts)
                # Chroma metadata 值不接受 None（str/int/float/bool 标量），
                # 非 Excel 文档无 product_name 时不能写入 None，必须跳过该键
                metadatas = []
                for c in new_chunks:
                    m = json.loads(c.metadata_json or "{}")
                    meta: dict = {"doc_id": doc.id, "chunk_id": c.id, "filename": doc.filename}
                    if m.get("product_name"):
                        meta["product_name"] = m["product_name"]
                    meta["source_type"] = m.get("source_type", doc.file_type)
                    metadatas.append(meta)
                await runtime.vector_store.add(
                    ids=[c.chroma_id for c in new_chunks],
                    documents=texts,
                    metadatas=metadatas,
                    embeddings=embeddings,
                )

                # 4) 更新文档状态
                doc.status = "ready"
                doc.chunk_count = len(new_chunks)
                doc.total_chars = sum(c.char_count for c in new_chunks)
                doc.parser_info = json.dumps(parser_info, ensure_ascii=False)
                doc.error_message = None
                await db.commit()

                # 5) 版本号 +1（缓存失效）并异步重建 BM25
                await bump_kb_version(db)
                await runtime.load_bm25_from_db(db, await _get_version_after_bump(db))
                logger.info("文档 %d(%s) 入库完成: %d 块", doc.id, doc.filename, len(new_chunks))

            except Exception as exc:  # noqa: BLE001 - 失败状态落库
                await db.rollback()
                doc = await db.get(KbDocument, doc_id)
                if doc:
                    doc.status = "failed"
                    doc.error_message = str(exc)[:1000]
                    await db.commit()
                logger.warning("文档 %d(%s) 处理失败: %s", doc_id, doc.filename, exc)

    # ---------- 删除 ----------

    async def delete_document(self, db: AsyncSession, doc_id: int) -> None:
        """删除文档：DB 级联删除 chunks + Chroma 删除 + kb_version+1 + 重建 BM25。"""
        await runtime.vector_store.delete_doc(doc_id)
        await db.execute(delete(KbChunk).where(KbChunk.document_id == doc_id))
        doc = await db.get(KbDocument, doc_id)
        if doc:
            await db.delete(doc)
        await db.commit()
        await bump_kb_version(db)
        await runtime.load_bm25_from_db(db, await _get_version_after_bump(db))


async def _get_version_after_bump(db: AsyncSession) -> int:
    from .runtime import get_kb_version
    return await get_kb_version(db)


from ..core.db import SessionLocal as SessionFactory

document_service = DocumentService()
