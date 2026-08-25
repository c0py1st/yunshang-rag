# 云商知识库问答系统（LangChain RAG）

基于 **LangChain** 的企业级 RAG 知识库问答系统，面向电商商品信息问答。
管理端上传知识库文档（Excel/PDF/Word/TXT），用户端浏览器问答（SSE 流式 + 引用片段）。

## 常用命令

```bash
# 启动（一键）：start.bat（init_db -> build -> run.py -> 开浏览器）
# 后端测试
cd backend && .venv/Scripts/python.exe -m pytest tests/ -q
# 带覆盖率
cd backend && .venv/Scripts/python.exe -m pytest tests/ --cov=app --cov-report=term-missing
# 前端类型检查 + 构建
cd frontend && ./node_modules/.bin/tsc -b && ./node_modules/.bin/vite build
# 生成测试数据 / 初始化 / 重置 admin
cd backend && .venv/Scripts/python.exe ..\scripts\seed_sample_data.py
cd backend && .venv/Scripts/python.exe ..\scripts\init_db.py [--reset-admin]
```

## 技术栈与结构

- **后端**：FastAPI + LangChain（LCEL）/ SQLAlchemy 2.0 async + SQLite(WAL) / Chroma（向量）
- **模型**：阿里云百炼 qwen-plus + text-embedding-v3 + qwen3-rerank（Key 在 backend/.env，凭据不入库）
- **前端**：React 18 + TS + Vite + Ant Design 5 + zustand
- 目录：`backend/app/{core,api,services,rag,schemas}`、`frontend/src/{pages,components,api,stores}`、
  `scripts/`、`data/`（运行时数据，gitignore）

## 关键设计约定

- **uvicorn 必须单 worker**（SSE + 进程内 BM25 索引）
- **数据隔离**：测试/开发不得写入生产 `backend/data/`（app.db/uploads/vector_store）
- **RAG 核心逻辑在 `backend/app/rag/`**：chunkers（Excel 按商品行切块）、hybrid_retriever（向量+BM25+RRF）、
  citations（[n] 角标引用）、pipeline（SSE 事件流）
- **外部 API 一律 mock 测试**；Chroma 测试用临时目录
- 被测试过的模块修改后必须保持 `pytest tests/` 全绿（当前基线 78 用例）

## 质量门禁（git commit）

项目配置了 git hook 质量门禁（迁移自记账APP，已适配本技术栈）：

1. **/gitcommit** — 提交门禁 agent：并行跑 tester（pytest 全量）+ quality-engineer（security-audit + comments-check + 规范检查）
2. 双通过后生成 `.claude/gates/passed.json`（含代码指纹 sha256 与时间戳 TTL 1h）
3. 再调用 git-save 执行 `git add -A && git commit && git push`
4. **pre-commit hook** 校验标记（指纹/新鲜度/状态），不通过拒绝提交；post-commit 删标记防复用
5. 紧急绕过（不推荐）：`git commit --no-verify`

配置版本化：`.githooks/` 已版本化，需在 clone 后执行
`git config core.hooksPath .githooks`（本项目已配置）。

- Agent：`.claude/agents/{gitcommit,quality-engineer,tester}.md`
- Skill：`.claude/skills/{unit-test,comments-check,git-save,security-audit,rebuild-app,run-app}/`

## QA 基线

- 后端单测：`backend/tests/`（78 用例，pytest-asyncio auto 模式）
- E2E：`scripts/e2e_test.py`（Playwright，服务启动后运行）
- 并发压测：`scripts/concurrency_test.py`
