"""初始化数据库：建表 + 预置管理员 admin/123456（首次登录强制改密）。

用法（在 backend 目录下执行）：
    ../.venv/Scripts/python ../scripts/init_db.py   或
    .venv/Scripts/python scripts/init_db.py
    python scripts/init_db.py --reset-admin   # 重置 admin 为默认密码（忘记密码时）
"""
import asyncio
import sys
from pathlib import Path

# Windows GBK 控制台兼容
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# 使 backend 可导入
BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import settings  # noqa: E402
from app.core.db import engine  # noqa: E402
from app.core.models import Base, User  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.services.runtime import set_setting  # noqa: E402


async def main() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    from app.core.db import SessionLocal

    async with SessionLocal() as db:
        from sqlalchemy import select

        reset_admin = "--reset-admin" in sys.argv
        admin = await db.scalar(select(User).where(User.username == "admin"))
        if reset_admin and admin is not None:
            admin.password_hash = hash_password(settings.admin_default_password)
            admin.must_change_password = settings.force_admin_password_change
            admin.token_version += 1  # 使旧 token 全部失效
            await db.commit()
            print(f"✓ 管理员密码已重置为: {settings.admin_default_password}（首次登录将强制修改密码）")
            return

        if admin is None:
            db.add(User(
                username="admin",
                password_hash=hash_password(settings.admin_default_password),
                is_admin=True,
                must_change_password=settings.force_admin_password_change,
            ))
            await db.commit()
            print(f"✓ 已创建管理员: admin / {settings.admin_default_password}"
                  + ("（首次登录将强制修改密码）" if settings.force_admin_password_change else ""))
        else:
            print("✓ 管理员 admin 已存在，跳过")

        # 运行时默认设置
        defaults = {"kb_version": "0", "rerank_enabled": "1" if settings.rerank_enabled else "0",
                    "min_score_threshold": str(settings.min_score_threshold)}
        for k, v in defaults.items():
            await set_setting(db, k, v)
        await db.commit()
        print("✓ 默认设置已写入")

    print(f"✓ 数据库就绪: {settings.database_url}")


if __name__ == "__main__":
    asyncio.run(main())
