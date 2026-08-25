"""FastAPI 应用入口：路由注册、CORS、生命周期（建表/恢复任务/预加载）、静态托管。"""
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .core.config import BASE_DIR, settings
from .core.db import SessionLocal, engine
from .core.logging import setup_logging
from .core.models import Base

setup_logging()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 1) 建表
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # 2) 组件初始化 + 校验
    from .services.runtime import get_kb_version, runtime

    async with SessionLocal() as db:
        runtime.init()
        try:
            await runtime.validate(db)
        except ValueError:
            logger.error("向量库与嵌入模型不匹配，请检查 .env 配置或重建索引")
        kb_version = await get_kb_version(db)
        await runtime.load_bm25_from_db(db, kb_version)

    # 3) 文档任务恢复
    from .services.document_service import document_service

    async with SessionLocal() as db:
        await document_service.recover_pending(db)
    document_service.start()

    logger.info("服务启动完成: LLM=%s embedding=%s/%s rerank=%s kb_version=%d",
                settings.llm_model, settings.embedding_provider, settings.embedding_model,
                settings.rerank_model if settings.rerank_enabled else "off", kb_version)
    yield
    await document_service.shutdown()


app = FastAPI(title="电商知识库问答系统", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

from .api import admin_stats, auth, chat, kb_admin, sessions  # noqa: E402

app.include_router(auth.router, prefix="/api")
app.include_router(sessions.router, prefix="/api")
app.include_router(chat.router, prefix="/api")
app.include_router(kb_admin.router, prefix="/api")
app.include_router(admin_stats.router, prefix="/api")


@app.get("/api/health", tags=["system"])
async def health():
    return {"status": "ok"}


# 生产模式：托管前端构建产物（frontend/dist），SPA 路由回退到 index.html
_dist = Path(BASE_DIR).parent / "frontend" / "dist"
if _dist.is_dir():
    app.mount("/assets", StaticFiles(directory=str(_dist / "assets")), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa_fallback(full_path: str):
        if full_path.startswith("api/"):
            return JSONResponse(status_code=404, content={"detail": "Not Found"})
        candidate = _dist / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(_dist / "index.html")
