"""C 池缓存预植：直接写隔离实例 kb_cache（result_json='[]' → no_hit 兜底 → 零 LLM）。

key 构造与 app 检索缓存完全一致：sha256(normalize_query(query) + ":" + kb_version)。
用法：backend/.venv/Scripts/python.exe scripts/loadtest/seed_cache.py
"""
import hashlib
import os
import sqlite3
import sys
import time
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from config import POOL_C, OUT_DIR, BASE  # noqa: E402

_LOADTEST_DB = Path(__file__).resolve().parent.parent.parent / "backend-loadtest" / "data" / "app.db"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "backend-loadtest"))
from app.rag.bm25_index import normalize_query  # noqa: E402


def main() -> None:
    if not _LOADTEST_DB.exists():
        print(f"⛔ 隔离实例数据库不存在: {_LOADTEST_DB}")
        sys.exit(1)
    conn = sqlite3.connect(str(_LOADTEST_DB))
    conn.execute("PRAGMA busy_timeout=5000")
    cur = conn.cursor()
    cur.execute("SELECT value FROM app_settings WHERE key='kb_version'")
    row = cur.fetchone()
    kb_version = int(row[0]) if row else 0
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    n = 0
    for q in POOL_C:
        key = hashlib.sha256(f"{normalize_query(q)}:{kb_version}".encode()).hexdigest()
        cur.execute(
            "INSERT OR REPLACE INTO kb_cache (cache_key, query, result_json, hit_count, created_at, last_hit_at) "
            "VALUES (?, ?, '[]', 1, ?, ?)",
            (key, q, now, now),
        )
        n += 1
    conn.commit()
    cur.execute("SELECT COUNT(*) FROM kb_cache")
    print(f"✓ C 池预植完成: {n} 题写入 kb_cache（kb_version={kb_version}），现共 {cur.fetchone()[0]} 行")
    conn.close()


if __name__ == "__main__":
    main()
