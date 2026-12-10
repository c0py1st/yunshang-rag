# SSE 并发压测

用真实 SSE 客户端打自己的服务，量化不同并发档下的吞吐、延迟和错误率。这一轮压测直接驱动了 `chat/db/pipeline/vector_store` 四处改动（见 commit `abc7ed7`）。

## 场景

| 场景 | 内容 | 外部 API 消耗 |
|------|------|--------------|
| `s2a` | 系统吞吐：C 池问题全部命中预植缓存，走完整 SSE + DB 落库链路 | 零（不调 LLM） |
| `s2c` | 检索链路：D 池生僻题，`fixed` 哈希向量 + Chroma + BM25 + RRF | 零 embedding；若开 Rerank 会调真实重排接口 |
| `s3` | LLM 排队小样本：A 池固定题，每请求真实调用 qwen-plus | 有，受额度护栏限制 |
| `s4` | 会话 CRUD：新建/列表/分页/改名/删除 | 零 |

## 前置

```bash
# 隔离压测实例（独立库与向量目录，默认 127.0.0.1:8001）
python scripts/loadtest/init_admin.py
python scripts/loadtest/register_users.py --n 100
python scripts/loadtest/seed_cache.py      # 给 C 池预植 no_hit 缓存
python scripts/loadtest/ingest_kb.py       # 可选：灌入大样本库
```

## 运行

```bash
python scripts/loadtest/runner.py --scene s2a --stage 100
```

结果写入 `out/run_<scene>_<ts>/`：`raw_*.jsonl` 是逐请求记录（TTFB、服务端耗时、错误桶），`summary.jsonl` 是该档位聚合。`out/` 已在 `.gitignore` 中，不入库。

## 结果（2026-08-25，单 worker + SQLite + 本机）

### s2a 优化后

| 并发 | 请求数 | 成功 | 成功率 | 吞吐 | p50 | p95 | p99 |
|-----:|-------:|-----:|-------:|-----:|----:|----:|----:|
| 10 | 7,343 | 7,343 | 100% | 122.1 rps | 28 ms | 297 ms | 987 ms |
| 30 | 7,061 | 7,061 | 100% | 117.0 rps | 64 ms | 1,258 ms | 2,266 ms |
| 50 | 6,951 | 6,951 | 100% | 115.0 rps | 114 ms | 1,978 ms | 3,778 ms |
| 100 | 10,120 | 10,104 | 99.84% | 110.8 rps | 185 ms | 3,902 ms | 8,142 ms |

### 同一档位，优化前

| 并发 | 请求数 | 成功 | 成功率 | 主要错误 |
|-----:|-------:|-----:|-------:|---------|
| 30 | 65 | 5 | 7.7% | HTTP 500 ×30、INTERNAL ×30 |
| 50 | 101 | 1 | 1.0% | HTTP 500 ×70、INTERNAL ×30 |
| 100 | 304 | 4 | 1.3% | HTTP 500 ×255、INTERNAL ×45 |

30 并发就崩了，请求几乎发不出去。定位到两条：每条 SSE 流各开一个独立 session，等于一个请求占两个连接，而默认连接池只有 5+10；用户消息先 commit 再生成，写锁和连接都被拉长。改动后 100 并发成功率 99.84%。

### s2c 检索链路（未优化）

| 并发 | 请求数 | 成功 | 成功率 | p50 | p95 |
|-----:|-------:|-----:|-------:|----:|----:|
| 10 | 68 | 64 | 94.1% | 7,427 ms | 19,481 ms |
| 30 | 148 | 72 | 48.6% | 8,107 ms | 17,213 ms |
| 50 | 219 | 71 | 32.4% | 11,353 ms | 22,943 ms |

单次请求就要 7 秒以上，明显不是纯检索的开销，怀疑是开启 Rerank 后走真实重排接口被上游限流。服务端日志里对应大量 `sqlalchemy.exc.ResourceClosedError: This transaction is closed`，说明长耗时请求下会话生命周期还有问题。**这一档没过，是已知瓶颈。**

## 已知限制

- `s3`（真实 LLM 并发）没跑，受免费额度限制，护栏见 `config.py` 的 `MAX_LLM_CALLS` / `MAX_EMBED_CALLS`
- `s2c` 的失败原因未完全定位，别把 100 并发当成全链路结论
- 单机单 worker + SQLite 的数字，不代表生产集群；换 Postgres 和多 worker 后结论会变
- 压测实例用 `fixed` 哈希向量，只验证链路不验证语义质量

## 成本护栏

`config.py` 里写死了 LLM 调用上限（50 次）和 embedding 上限（150 次），超了自动停。压测默认只打 `127.0.0.1:8001` 的隔离实例，不碰生产库。
