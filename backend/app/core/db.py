"""SQLAlchemy async engine + SQLite WAL 优化。"""
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from .config import DATA_DIR, settings

# 确保数据目录存在（SQLite/Chroma/上传文件均在其下）
DATA_DIR.mkdir(parents=True, exist_ok=True)

engine = create_async_engine(
    settings.database_url,
    echo=False,
    connect_args={"check_same_thread": False},
    # SSE 流式场景：每条流全程持有 1 连接（会话落库），默认池(5+10)会被 100 并发
    # 流式耗尽 -> TimeoutError / 500。按单 worker 100+ 并发 SSE 预设容量。
    pool_size=20,
    max_overflow=90,
)


@event.listens_for(engine.sync_engine, "connect")
def _set_sqlite_pragma(dbapi_connection, _connection_record):
    """SQLite 连接级优化：WAL 提升并发读写、NORMAL 平衡持久性、busy_timeout 防锁冲突。"""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.execute("PRAGMA busy_timeout=15000")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA journal_size_limit=67108864")
    cursor.close()


SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def get_db():
    """FastAPI 依赖：每请求一个会话。"""
    async with SessionLocal() as session:
        yield session
