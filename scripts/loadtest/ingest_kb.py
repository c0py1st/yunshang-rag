"""大样本库入库：admin 上传种子文件到隔离实例并轮询 ready。

用法：backend/.venv/Scripts/python.exe scripts/loadtest/ingest_kb.py
"""
import asyncio
import sys
import time
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import httpx

BASE = "http://127.0.0.1:8001"
GEN_DIR = Path(__file__).resolve().parent / "out" / "generated"
FILES = ["seed_products.xlsx", "seed_manual.md"]


async def main() -> None:
    async with httpx.AsyncClient(timeout=120) as c:
        # 登录 admin（隔离实例无强制改密）
        login = await c.post(f"{BASE}/api/auth/login", json={"username": "admin", "password": "123456"})
        login.raise_for_status()
        token = login.json()["access_token"]
        h = {"Authorization": f"Bearer {token}"}

        T0 = time.perf_counter()
        for f in FILES:
            path = GEN_DIR / f
            with open(path, "rb") as fp:
                resp = await c.post(f"{BASE}/api/admin/documents/upload", headers=h,
                                    files={"files": (f, fp)})
            if resp.status_code != 200:
                print(f"⚠️ 上传失败 {f}: {resp.status_code} {resp.text[:200]}")
                continue
            print(f"✓ 上传 {f} -> doc_id={resp.json()['id']}")

        # 轮询状态
        prev = None
        while True:
            docs = (await c.get(f"{BASE}/api/admin/documents", headers=h)).json()
            summary = [(d["id"], d["filename"], d["status"], d["chunk_count"]) for d in docs]
            if summary != prev:
                print("  状态:", ", ".join(f"{d[0]}:{d[2]}({d[3]}块)" for d in summary))
                prev = summary
            if all(d[2] == "ready" for d in summary) and summary:
                print(f"✓ 全部入库完成，耗时 {time.perf_counter()-T0:.0f}s")
                stats = (await c.get(f"{BASE}/api/admin/stats", headers=h)).json()
                print(f"  chunk_count={stats['chunk_count']} total_chars={stats['total_chars']}")
                return
            if any(d[2] == "failed" for d in summary):
                print("⛔ 有文档处理失败")
                return
            await asyncio.sleep(5)


if __name__ == "__main__":
    asyncio.run(main())
