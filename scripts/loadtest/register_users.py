"""批量注册压测用户（load_u001..u100），tokens 落盘供 runner 复用。

用法：backend/.venv/Scripts/python.exe scripts/loadtest/register_users.py [数量]
"""
import asyncio
import json
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import httpx

BASE = "http://127.0.0.1:8001"
N = int(sys.argv[1]) if len(sys.argv) > 1 else 100
OUT = Path(__file__).resolve().parent / "out" / "users.json"


async def main() -> None:
    users = []
    async with httpx.AsyncClient(timeout=60) as c:
        for batch_start in range(1, N + 1, 10):
            batch = list(range(batch_start, min(batch_start + 10, N + 1)))
            results = await asyncio.gather(*[
                c.post(f"{BASE}/api/auth/register",
                       json={"username": f"load_u{i:03d}", "password": f"Load@2026{i:03d}"})
                for i in batch
            ], return_exceptions=True)
            for i, r in zip(batch, results):
                if isinstance(r, Exception) or r.status_code != 200:
                    body = r.text[:120] if not isinstance(r, Exception) else str(r)
                    # 重名（409）时改走登录拉 token
                    if not isinstance(r, Exception) and r.status_code == 409:
                        login = await c.post(f"{BASE}/api/auth/login",
                                             json={"username": f"load_u{i:03d}", "password": f"Load@2026{i:03d}"})
                        data = login.json()
                        users.append({"username": f"load_u{i:03d}", "password": f"Load@2026{i:03d}",
                                      "access": data["access_token"], "refresh": data["refresh_token"]})
                        continue
                    print(f"⚠️ u{i:03d} 注册失败: {body}")
                    continue
                data = r.json()
                users.append({"username": f"load_u{i:03d}", "password": f"Load@2026{i:03d}",
                              "access": data["access_token"], "refresh": data["refresh_token"]})
            print(f"  {batch_start}-{batch_start+len(batch)-1} 完成，累计 {len(users)}")
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(users, ensure_ascii=False), encoding="utf-8")
        print(f"✓ 完成 {len(users)} 用户，tokens 已写入 {OUT}")


if __name__ == "__main__":
    asyncio.run(main())
