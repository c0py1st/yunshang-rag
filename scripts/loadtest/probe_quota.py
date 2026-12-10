"""P0.5 配额探查：实测免费额度下的真实 LLM 行为（T_L / 临界并发 / 429-超时模式）。

阶梯：1 → 3 → 5 并发。产出：T_L 均值、各档成功率、超时/429 模式判断。
用法：backend/.venv/Scripts/python.exe scripts/loadtest/probe_quota.py
"""
import asyncio
import json
import random
import sys
import time
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import httpx
from httpx_sse import aconnect_sse

BASE = "http://127.0.0.1:8001"
USERS = json.loads(Path(__file__).resolve().parent.joinpath("out/users.json").read_text(encoding="utf-8"))

# B 池模板词（命中知识库、调用真实 LLM；每题轮换保证新鲜）
TOPICS = ["小米手环的续航表现如何", "氮化镓充电器支持哪些快充协议", "扫地机器人怎么选",
          "插座的安全门设计", "乳胶枕的透气性", "摄像头夜视效果", "酸奶机的发酵功能", "台灯的护眼参数"]


async def ask(c: httpx.AsyncClient, token: str, question: str) -> dict:
    """单次 SSE 问答，返回耗时统计（客户端 TTFB / 全程 / done 事件信息）。"""
    t0 = time.perf_counter()
    t_first = None
    done_info = None
    err = None
    async with aconnect_sse(
        c, "POST", f"{BASE}/api/chat/stream",
        headers={"Authorization": f"Bearer {token}"},
        json={"message": question, "session_id": None},
    ) as sse:
        if sse.response.status_code != 200:
            return {"ok": False, "http": sse.response.status_code, "text": (await sse.response.aread())[:200]}
        async for ev in sse.aiter_sse():
            if ev.event == "delta" and t_first is None:
                t_first = time.perf_counter()
            elif ev.event == "done":
                done_info = ev.json()
            elif ev.event == "error":
                err = ev.json()
    return {"ok": done_info is not None and err is None,
            "ttfb_ms": int((t_first - t0) * 1000) if t_first else None,
            "total_ms": int((time.perf_counter() - t0) * 1000),
            "server_ms": done_info.get("duration_ms") if done_info else None,
            "err": err}


async def run_level(c, token, concurrency: int, n_questions: int) -> list[dict]:
    results = await asyncio.gather(*[
        ask(c, token, random.choice(TOPICS))
        for _ in range(n_questions)
    ])
    return results


async def main() -> None:
    token = USERS[0]["access"]
    async with httpx.AsyncClient(timeout=180) as c:
        print("== 档 1: 单用户串行 2 题（基线 T_L） ==")
        r1 = await run_level(c, token, 1, 2)
        tls = [r["server_ms"] for r in r1 if r.get("ok") and r.get("server_ms")]
        print(f"  {r1}")
        print(f"  ≈ T_L = {tls}")

        for conc, nq in [(3, 3), (5, 5)]:
            print(f"== 档 {conc}: {conc} 并发 {nq} 题 ==")
            t0 = time.perf_counter()
            res = await run_level(c, token, conc, nq)
            ok = sum(1 for r in res if r.get("ok"))
            print(f"  成功 {ok}/{nq} | 墙钟 {time.perf_counter()-t0:.1f}s")
            for r in res:
                print(f"    ok={r.get('ok')} ttfb={r.get('ttfb_ms')}ms total={r.get('total_ms')}ms server={r.get('server_ms')}ms err={r.get('err')}")
            if ok < nq:
                print("  ⚠️ 存在失败：观察是否 429/超时模式（免费额度临界）")
                sys.exit(0)


if __name__ == "__main__":
    asyncio.run(main())
