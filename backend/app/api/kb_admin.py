"""知识库管理 API（仅管理员）：上传/列表/详情/分块/重试/删除。"""
import hashlib
import json
import logging
import uuid
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from sqlalchemy import func, select

from ..core.config import settings
from ..core.deps import AdminUser, DbSession
from ..core.models import KbChunk, KbDocument
from ..rag.loaders import ALLOWED_EXTENSIONS
from ..schemas.kb import ChunkOut, DocumentOut
from ..services.document_service import document_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/admin/documents", tags=["kb-admin"])


def _chunk_out(chunk: KbChunk) -> ChunkOut:
    meta = {}
    if chunk.metadata_json:
        try:
            meta = json.loads(chunk.metadata_json)
        except json.JSONDecodeError:
            meta = {}
    return ChunkOut(id=chunk.id, seq=chunk.seq, content=chunk.content,
                    char_count=chunk.char_count, metadata=meta)


@router.post("/upload", response_model=DocumentOut, summary="上传文档（多文件）")
async def upload_documents(files: list[UploadFile] = File(...), user: AdminUser = None, db: DbSession = None):
    """上传文档：白名单+大小校验 -> sha256 去重 -> uuid 重命名落盘 -> 入队后台解析。"""
    if not files:
        raise HTTPException(status_code=400, detail={"code": "NO_FILE", "message": "未选择文件"})

    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)

    created: list[KbDocument] = []
    errors: list[dict] = []

    for upload in files:
        ext = (Path(upload.filename).suffix or "").lstrip(".").lower()
        if ext not in ALLOWED_EXTENSIONS:
            errors.append({"filename": upload.filename, "error": f"不支持的文件类型 .{ext}"})
            continue
        content = await upload.read()
        if len(content) > settings.max_upload_size_mb * 1024 * 1024:
            errors.append({"filename": upload.filename, "error": f"文件超过 {settings.max_upload_size_mb}MB 限制"})
            continue
        sha = hashlib.sha256(content).hexdigest()
        dup = await db.scalar(select(KbDocument).where(KbDocument.sha256 == sha))
        if dup:
            errors.append({"filename": upload.filename, "error": "内容已存在（重复上传）"})
            continue

        stored_name = f"{uuid.uuid4().hex}.{ext}"
        (upload_dir / stored_name).write_bytes(content)

        doc = KbDocument(
            filename=upload.filename,
            stored_name=stored_name,
            file_type=ext,
            file_size=len(content),
            sha256=sha,
            status="pending",
            created_by=user.id,
        )
        db.add(doc)
        created.append(doc)

    await db.commit()
    for doc in created:
        await db.refresh(doc)
        await document_service.enqueue(doc.id)

    return_docs = [DocumentOut.model_validate(d) for d in created]
    # 返回结构：直接返回单个或错误列表；此处返回最后一个成功文档以保持响应模型简单
    # 实际前端会逐文件上传，单文件响应即可
    if created and not errors:
        return return_docs[0]
    if created and errors:
        raise HTTPException(status_code=207, detail={"code": "PARTIAL", "documents": [d.model_dump() for d in return_docs], "errors": errors})
    raise HTTPException(status_code=400, detail={"code": "UPLOAD_FAILED", "errors": errors})


@router.get("", response_model=list[DocumentOut], summary="文档列表")
async def list_documents(
    user: AdminUser, db: DbSession,
    status: str | None = Query(None, pattern="^(pending|processing|ready|failed)$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
):
    """文档列表：按创建时间倒序分页，可按状态过滤。"""
    stmt = select(KbDocument).order_by(KbDocument.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    if status:
        stmt = stmt.where(KbDocument.status == status)
    docs = (await db.scalars(stmt)).all()
    result = []
    for d in docs:
        out = DocumentOut.model_validate(d)
        if d.parser_info:
            try:
                out.parser_info = json.loads(d.parser_info)
            except json.JSONDecodeError:
                out.parser_info = None
        result.append(out)
    return result


@router.get("/{doc_id}", response_model=DocumentOut, summary="文档详情")
async def get_document(doc_id: int, user: AdminUser, db: DbSession):
    """文档详情：解析 parser_info JSON 后返回。"""
    doc = await db.get(KbDocument, doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "文档不存在"})
    out = DocumentOut.model_validate(doc)
    if doc.parser_info:
        try:
            out.parser_info = json.loads(doc.parser_info)
        except json.JSONDecodeError:
            out.parser_info = None
    return out


@router.get("/{doc_id}/chunks", response_model=dict, summary="分块查看（分页+关键词）")
async def list_chunks(
    doc_id: int, user: AdminUser, db: DbSession,
    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
    keyword: str | None = Query(None, max_length=100),
):
    """分块查看：分页+按内容关键词过滤（LIKE 参数绑定）。"""
    doc = await db.get(KbDocument, doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "文档不存在"})
    stmt = select(KbChunk).where(KbChunk.document_id == doc_id)
    count_stmt = select(func.count(KbChunk.id)).where(KbChunk.document_id == doc_id)
    if keyword:
        like = f"%{keyword}%"
        stmt = stmt.where(KbChunk.content.like(like))
        count_stmt = count_stmt.where(KbChunk.content.like(like))
    total = (await db.scalar(count_stmt)) or 0
    chunks = (await db.scalars(
        stmt.order_by(KbChunk.seq.asc()).offset((page - 1) * page_size).limit(page_size)
    )).all()
    return {"total": total, "items": [_chunk_out(c) for c in chunks]}


@router.post("/{doc_id}/retry", response_model=DocumentOut, summary="失败文档重新处理")
async def retry_document(doc_id: int, user: AdminUser, db: DbSession):
    """失败文档重试：仅 failed/pending 状态可入队重跑。"""
    doc = await db.get(KbDocument, doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "文档不存在"})
    if doc.status not in ("failed", "pending"):
        raise HTTPException(status_code=400, detail={"code": "BAD_STATE", "message": "仅失败或待处理文档可重试"})
    doc.status = "pending"
    doc.error_message = None
    await db.commit()
    await document_service.enqueue(doc.id)
    return DocumentOut.model_validate(doc)


@router.delete("/{doc_id}", summary="删除文档（级联删向量与分块）")
async def delete_document(doc_id: int, user: AdminUser, db: DbSession):
    """删除文档：等待处理中任务结束 -> 删落盘文件 -> DB 级联删分块与向量。"""
    doc = await db.get(KbDocument, doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "文档不存在"})
    if doc.status in ("processing", "pending"):
        # 等待队列处理完成再删除，避免竞态
        for _ in range(50):
            doc = await db.get(KbDocument, doc_id)
            if doc is None or doc.status not in ("processing", "pending"):
                break
            import asyncio
            await asyncio.sleep(0.2)
        doc = await db.get(KbDocument, doc_id)
        if doc is None:
            return {"ok": True}
    # 物理删除落盘文件
    try:
        (Path(settings.upload_dir) / doc.stored_name).unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("删除落盘文件失败: %s", exc)
    await document_service.delete_document(db, doc_id)
    logger.info("管理员删除文档 %d(%s)", doc_id, doc.filename)
    return {"ok": True}
