"""隔离压测实例初始化：建表 + 预置 admin（无强制改密，供压测脚本登录管理 API）。

用法：backend/.venv/Scripts/python.exe scripts/loadtest/init_admin.py
注意：本脚本操作 backend-loadtest/ 实例数据库，绝不触碰生产 backend/data/。
"""
import asyncio
import sys
from pathlib import Path

_LOADTEST_DIR = Path(__file__).resolve().parent.parent.parent / "backend-loadtest"
sys.path.insert(0, str(_LOADTEST_DIR))  # 关键：app 包从隔离实例解析

# 强制设定（防止误跑指向生产库）
import os

os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_LOADTEST_DIR / 'data' / 'app.db'}"


async def main() -> None:
    from sqlalchemy import select

    from app.core.db import SessionLocal, engine  # 隔离实例
    from app.core.models import Base, User
    from app.core.security import hash_password

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with SessionLocal() as db:
        admin = await db.scalar(select(User).where(User.username == "admin"))
        if admin is None:
            db.add(User(username="admin", password_hash=hash_password("123456"),
                        is_admin=True, must_change_password=False))  # 压测用：不强制改密
            await db.commit()
            print("✓ 隔离实例 admin 已创建（123456，无强制改密）")
        else:
            print("✓ 隔离实例 admin 已存在")
    print(f"✓ 隔离实例数据库: {_LOADTEST_DIR / 'data' / 'app.db'}")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())
