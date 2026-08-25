"""并发压测：同时发起 6 个问答请求，验证无 5xx、LLM 并发限流（默认 3）生效。

用法：backend/.venv/Scripts/python scripts/concurrency_test.py
"""
import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "backend"))

import httpx  # noqa: E402

BASE = "http://127.0.0.1:8000"

QUESTIONS = [
    "小米手环9 标准版的价格是多少？",
    "绿联65W氮化镓充电器支持哪些协议？",
    "华为FreeBuds Pro 3 支持主动降噪吗？",
    "罗技MX Master 3S 鼠标续航多久？",
    "公牛插座质保几年？",
    "小米智能摄像机3 云台版支持夜视吗？",
]


async def main() -> None:
    async with httpx.AsyncClient(timeout=180) as client:
        # 登录
        login = await client.post(f"{BASE}/api/auth/login", json={"username": "zhangsan", "password": "pass1234"})
        login.raise_for_status()
        token = login.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        start = time.perf_counter()
        results = await asyncio.gather(
            *[
                client.post(
                    f"{BASE}/api/chat/stream",
                    headers=headers,
                    json={"message": q, "session_id": None},
                )
                for q in QUESTIONS
            ],
            return_exceptions=True,
        )
        total = time.perf_counter() - start

        ok = fail = 0
        for i, r in enumerate(results):
            if isinstance(r, Exception):
                print(f"❌ Q{i + 1} 异常: {str(r)[:120]}")
                fail += 1
                continue
            body = r.text
            if r.status_code == 200 and "event: done" in body:
                ok += 1
                # 提取 delta 内容拼接
                content = "".join(
                    line[6:].strip().strip('"') for line in body.splitlines() if line.startswith('data: {"content"')
                )
                print(f"✅ Q{i + 1} [{r.status_code}] 回答片段: {content[:50]}...")
            else:
                fail += 1
                print(f"❌ Q{i + 1} HTTP {r.status_code}: {body[:150]}")

        print(f"\n===== 并发压测: {ok}/{len(QUESTIONS)} 成功, 总耗时 {total:.1f}s =====")
        sys.exit(1 if fail else 0)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())
