"""压测执行器：阶段机 + 虚拟用户循环 + SSE 事件级指标。

场景（免费额度版）：
  s2a 系统吞吐（C 池预植缓存，零外部 API，100 并发 SSE+DB）
  s2c 检索链路（D 池生僻题，fixed-embedding 零 API，Chroma/BM25/RRF 100 并发）
  s3  LLM 排队小样本（A 池固定题，每请求真实 LLM，3/5 并发档 + 预算护栏）
  s4  会话 CRUD（新建/列表/分页/改名/反馈/删除，零 API）

用法：backend/.venv/Scripts/python.exe scripts/loadtest/runner.py --scene s2a --stage 100
                                       # 只跑某场景；--stage 只跑对应档（如 100 → 100 并发档）
"""
import argparse
import asyncio
import json
import random
import statistics
import sys
import time
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import httpx
from httpx_sse import aconnect_sse

import config
from config import (MAX_LLM_CALLS, PER_REQ_HARDLIMIT, POOL_A, POOL_C,
                    REQUEST_TIMEOUT)

USERS = config.load_users()


# ---------- SSE 单次问答 ----------

async def ask(client: httpx.AsyncClient, user: dict, question: str) -> dict:
    """单次流式问答 + 事件级时间戳。返回记录 dict（永不抛网络异常，错误进桶）。"""
    rec = {"q": question[:40], "user": user["username"], "t_send": time.perf_counter()}
    t_first, t_done, t_end = None, None, None
    done_info, err = None, None
    http = 200
    try:
        async with aconnect_sse(
            client, "POST", f"{config.BASE}/api/chat/stream",
            headers={"Authorization": f"Bearer {user['access']}"},
            json={"message": question, "session_id": None},
        ) as sse:
            if sse.response.status_code == 401:
                # token 过期：refresh 一次并重试
                refreshed = await _refresh(client, user)
                if not refreshed:
                    return {**rec, "err": "TOKEN_EXPIRED"}
                return await ask(client, user, question)
            if sse.response.status_code != 200:
                http = sse.response.status_code
                body = (await sse.response.aread()).decode("utf-8", errors="replace")
                return {**rec, "err": f"HTTP_{http}",
                        "err_detail": body[:120], "t_end": time.perf_counter()}
            async with asyncio.timeout(PER_REQ_HARDLIMIT):
                async for ev in sse.aiter_sse():
                    if ev.event == "delta" and t_first is None:
                        t_first = time.perf_counter()
                    elif ev.event == "done":
                        t_done = time.perf_counter()
                        done_info = ev.json()
                    elif ev.event == "error":
                        err = ev.json().get("code")
    except asyncio.TimeoutError:
        return {**rec, "err": "CLIENT_HARD_TIMEOUT", "t_end": time.perf_counter()}
    except (httpx.ReadTimeout, httpx.ConnectTimeout, httpx.ConnectError) as e:
        return {**rec, "err": type(e).__name__, "t_end": time.perf_counter()}
    except Exception as e:  # noqa: BLE001
        return {**rec, "err": f"EXC_{type(e).__name__}", "t_end": time.perf_counter()}

    t_end = time.perf_counter()
    rec.update(
        ok=done_info is not None and err is None,
        err=err or None,
        ttfb_ms=int((t_first - rec["t_send"]) * 1000) if t_first else None,
        server_ms=done_info.get("duration_ms") if done_info else None,
        total_ms=int((t_end - rec["t_send"]) * 1000),
    )
    return rec


async def _refresh(client: httpx.AsyncClient, user: dict) -> bool:
    try:
        r = await client.post(f"{config.BASE}/api/auth/refresh", json={"refresh_token": user["refresh"]})
        if r.status_code != 200:
            return False
        data = r.json()
        user["access"], user["refresh"] = data["access_token"], data["refresh_token"]
        return True
    except Exception:  # noqa: BLE001
        return False


# ---------- 虚拟用户 worker（会话模式） ----------

async def worker(scene: str, client: httpx.AsyncClient, user: dict, idx: int,
                 start: float, deadline: float, shared: dict) -> None:
    """每个 worker 一个虚拟用户：直到档截止或全局预算到。"""
    rng = random.Random(42 + idx)
    while time.perf_counter() < deadline and not shared.get("stop"):
        if shared["llm_calls"] >= MAX_LLM_CALLS and scene == "s3":
            shared["stop"] = True
            break
        if scene == "s2a":
            q = POOL_C[idx % len(POOL_C)]
        elif scene == "s2c":
            q = config.D_TEMPLATE.format(rng.randint(10, 99), rng.randint(10, 999))
        elif scene == "s3":
            q = rng.choice(POOL_A)
        else:  # s4 由 run_stage 直接处理
            return
        rec = await ask(client, user, q)
        if scene == "s3" and rec.get("ok"):
            shared["llm_calls"] += 1
        shared["records"].append(rec)
        # 轻微交错：避免所有 worker 完全同拍（更接近真实）
        await asyncio.sleep(0)


# ---------- S4 会话 CRUD ----------

async def s4_user(client: httpx.AsyncClient, user: dict, shared: dict) -> None:
    h = {"Authorization": f"Bearer {user['access']}"}
    try:
        t0 = time.perf_counter()
        r = await client.post(f"{config.BASE}/api/sessions", headers=h, json={})
        rec = {"op": "create_session", "http": r.status_code, "total_ms": int((time.perf_counter() - t0) * 1000)}
        if r.status_code != 200:
            rec["err"] = f"HTTP_{r.status_code}"
            shared["records"].append(rec)
            return
        sid = r.json()["id"]
        t0 = time.perf_counter()
        r2 = await client.get(f"{config.BASE}/api/sessions/{sid}/messages", headers=h)
        shared["records"].append({**rec, "op": "list_messages", "http": r2.status_code,
                                  "total_ms": int((time.perf_counter() - t0) * 1000)})
        # 60% 场景附带改名/删除
        if random.random() < 0.6:
            t0 = time.perf_counter()
            r3 = await client.patch(f"{config.BASE}/api/sessions/{sid}", headers=h,
                                    json={"title": f"压测-{user['username']}"})
            shared["records"].append({**rec, "op": "rename", "http": r3.status_code,
                                      "total_ms": int((time.perf_counter() - t0) * 1000)})
        if random.random() < 0.4:
            t0 = time.perf_counter()
            r4 = await client.delete(f"{config.BASE}/api/sessions/{sid}", headers=h)
            shared["records"].append({**rec, "op": "delete", "http": r4.status_code,
                                      "total_ms": int((time.perf_counter() - t0) * 1000)})
        else:
            # 保留会话清单（list endpoints over many users）
            t0 = time.perf_counter()
            r5 = await client.get(f"{config.BASE}/api/sessions", headers=h)
            shared["records"].append({**rec, "op": "list_sessions", "http": r5.status_code,
                                      "total_ms": int((time.perf_counter() - t0) * 1000)})
    except Exception as e:  # noqa: BLE001
        shared["records"].append({"op": "exc", "err": type(e).__name__})


# ---------- 档执行 ----------

async def run_stage(scene: str, conc: int, dur: int, rounds: int, out_path: Path) -> dict:
    shared: dict = {"records": [], "llm_calls": 0, "stop": False}
    async with httpx.AsyncClient(timeout=httpx.Timeout(connect=10, read=REQUEST_TIMEOUT, write=60, pool=60)) as c:
        start = time.perf_counter()
        deadline = start + dur
        if scene == "s4":
            await asyncio.gather(*[s4_user(c, USERS[i % len(USERS)], shared) for i in range(conc)])
        else:
            await asyncio.gather(*[
                worker(scene, c, USERS[i % len(USERS)], i, start, deadline, shared)
                for i in range(conc)
            ])
        elapsed = time.perf_counter() - start
    # 原始记录持久化（每请求一条 JSONL）
    with out_path.open("w", encoding="utf-8") as f:
        for r in shared["records"]:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    if scene == "s3":
        print(f"  (LLM 预算消耗 {shared['llm_calls']}/{MAX_LLM_CALLS})", flush=True)
    return _aggregate(scene, shared["records"], conc, dur, elapsed)


def _pct(vals: list[float], p: float) -> float | None:
    if not vals:
        return None
    vals = sorted(vals)
    idx = min(len(vals) - 1, max(0, int(len(vals) * p)))
    return vals[idx]


def _aggregate(scene: str, records: list[dict], conc: int, dur: int, elapsed: float) -> dict:
    qa = [r for r in records if "q" in r]
    ok = [r for r in qa if r.get("ok")]
    errs: dict[str, int] = {}
    for r in qa:
        if r.get("err"):
            errs[r["err"]] = errs.get(r["err"], 0) + 1
    summaries = {
        "scene": scene, "conc": conc, "dur_s": dur, "elapsed_s": round(elapsed, 1),
        "requests": len(qa), "ok": len(ok),
        "err_buckets": errs,
        "ttfb_ms": {"p50": _pct([r["ttfb_ms"] for r in ok if r.get("ttfb_ms")], 0.50),
                    "p95": _pct([r["ttfb_ms"] for r in ok if r.get("ttfb_ms")], 0.95),
                    "p99": _pct([r["ttfb_ms"] for r in ok if r.get("ttfb_ms")], 0.99)},
        "e2e_ms": {"p50": _pct([r["total_ms"] for r in ok], 0.50),
                   "p95": _pct([r["total_ms"] for r in ok], 0.95),
                   "p99": _pct([r["total_ms"] for r in ok], 0.99)},
        "server_ms": {"p50": _pct([r["server_ms"] for r in ok if r.get("server_ms")], 0.50),
                      "p95": _pct([r["server_ms"] for r in ok if r.get("server_ms")], 0.95)},
        "throughput_rps": round(len(qa) / elapsed, 2),
    }
    if scene == "s4":
        summaries.pop("ttfb_ms", None)
        summaries.pop("e2e_ms", None)
        summaries.pop("server_ms", None)
    return summaries


def _fmt(s: dict) -> str:
    if s["scene"] == "s4":
        return (f"[s4 @{s['conc']}] req={s['requests']} ok={s['ok']} "
                f"{s['elapsed_s']}s err={s['err_buckets']}")
    return (f"[{s['scene']} @{s['conc']}] req={s['requests']} ok={s['ok']} "
            f"ttfb_p50={s['ttfb_ms']['p50']}ms p95={s['ttfb_ms']['p95']}ms | "
            f"e2e_p95={s['e2e_ms']['p95']}ms | server_p95={s['server_ms']['p95']}ms | "
            f"thr={s['throughput_rps']}rps | err={s['err_buckets']}")


# ---------- 主入口 ----------

async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scene", default="s2a", choices=["s2a", "s2c", "s3", "s4"])
    parser.add_argument("--stage", type=int, default=None, help="只跑匹配 conc 的单个档")
    parser.add_argument("--speed", type=float, default=1.0, help="时长加速系数（调试用）")
    args = parser.parse_args()

    out_dir = config.OUT_DIR / f"run_{args.scene}_{int(time.time())}"
    out_dir.mkdir(parents=True, exist_ok=True)
    results = []
    for stage in config.STAGES[args.scene]:
        if args.stage is not None and stage["conc"] != args.stage:
            continue
        dur = int(stage["dur"] / args.speed) if args.speed else stage["dur"]
        print(f"▶ {args.scene} @{stage['conc']} 并发，窗口 {dur}s ...", flush=True)
        raw = out_dir / f"raw_{args.scene}_{stage['conc']}.jsonl"
        s = await run_stage(args.scene, stage["conc"], dur, stage["rounds"], raw)
        results.append(s)
        print("  " + _fmt(s), flush=True)
        (out_dir / "summary.jsonl").open("a", encoding="utf-8").write(json.dumps(s, ensure_ascii=False) + "\n")
    print(f"\n✓ {args.scene} 完成，汇总已写入 {out_dir / 'summary.jsonl'}")


if __name__ == "__main__":
    asyncio.run(main())
