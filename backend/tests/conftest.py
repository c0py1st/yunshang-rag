"""测试基础设施。

关键隔离策略：
- SQLite 使用临时目录（绝不写生产 backend/data/app.db）
- 通过替换 app.core.db 的全局 engine/SessionLocal 指向临时库（get_db 运行时解析全局名，因此生效）
- Chroma/embedding 等外部组件不经 conftest 初始化（测试按需 mock）
"""
import sys
import tempfile
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture()
def tmp_ctx(monkeypatch):
    """临时数据目录 + 阻断生产配置。"""
    tmp = Path(tempfile.mkdtemp(prefix="kb_test_"))
    from app.core.config import settings

    monkeypatch.setattr(settings, "database_url", f"sqlite+aiosqlite:///{tmp}/test.db")
    monkeypatch.setattr(settings, "vector_dir", str(tmp / "vector_store"))
    return tmp


@pytest.fixture()
async def db_factory(tmp_ctx):
    """建临时库并替换全局 engine/SessionLocal。返回 async_sessionmaker。"""
    import app.core.db as dbmod
    from app.core.models import Base

    url = f"sqlite+aiosqlite:///{tmp_ctx}/test.db"
    engine = create_async_engine(url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    dbmod.engine = engine
    dbmod.SessionLocal = SessionLocal
    yield SessionLocal
    await engine.dispose()


@pytest.fixture()
async def db_session(db_factory):
    """单次测试会话（自动 commit/rollback 由测试手动控制）。"""
    async with db_factory() as session:
        yield session


@pytest.fixture()
def seed_user(db_factory):
    """预置一个普通用户（密码 pass1234），返回 dict。"""
    import asyncio

    from sqlalchemy import select

    from app.core.models import User
    from app.core.security import hash_password

    async def _create(username="tester", password="pass1234", is_admin=False, must_change=False):
        async with db_factory() as db:
            user = User(
                username=username,
                password_hash=hash_password(password),
                is_admin=is_admin,
                must_change_password=must_change,
            )
            db.add(user)
            await db.commit()
            await db.refresh(user)
            return {"id": user.id, "username": username, "password": password}

    return _create
