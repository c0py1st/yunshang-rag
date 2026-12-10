# 云商知识库问答系统（LangChain RAG）

基于 **LangChain** 的企业级 RAG 知识库问答系统，面向电商平台商品信息（商品参数、价格、售后政策、FAQ）。
管理员在浏览器中上传/管理知识库文档，用户在浏览器中问答，回答**引用知识库片段**（角标 + 引用卡片）。

## 界面预览

| 知识库问答 | 管理端 |
| --- | --- |
| ![问答界面](docs/screenshots/chat.png) | ![管理端](docs/screenshots/admin.png) |

问答页：SSE 流式输出，回答中的 `[1]` 角标对应下方引用卡片，可追溯到具体文档、工作表与商品行。
管理端：文档上传、分块质检、解析状态与统计面板。

## 功能特性

- 🔐 **用户系统**：注册 / 登录 / 修改密码 / JWT 轮换刷新；预置管理员 `admin`（首次登录强制改密）
- 📚 **知识库管理**（仅管理员）：上传 PDF/Word/Excel/CSV/Markdown/TXT → 自动解析 → 分块 → 向量化；分块质检、失败重试、删除
- 💬 **知识库问答**：SSE 流式输出；回答引用知识库片段（[n] 角标 + 引用卡片）；知识库无信息时诚实兜底（防幻觉）
- 👥 **多用户多会话**：每个用户独立会话，历史对话持久化，跨登录可找回；会话重命名/删除；消息上滑分页加载
- ⚡ **企业级性能**：混合检索（向量 + BM25 + RRF）、可选 Rerank 精排、检索缓存（文档变更自动失效）、历史摘要压缩、异步文档解析、SQLite WAL、LLM 并发限流、虚拟滚动
- 📊 **统计面板**：文档/分块/问答/缓存命中率/平均检索耗时，运行时开关（Rerank 等）

## 技术栈

| 层 | 选型 |
|---|---|
| 后端 | Python 3.12+ / FastAPI / LangChain (LCEL) |
| 问答模型 | 阿里云百炼 qwen-plus（OpenAI 兼容端点） |
| 嵌入模型 | 阿里云百炼 text-embedding-v3（可选本地 bge-small） |
| 重排模型 | 阿里云百炼 qwen3-rerank（原生 DashScope 接口） |
| 向量库 | Chroma（嵌入式，本地文件） |
| 业务库 | SQLite（WAL 模式，零安装） |
| 前端 | React 18 + TypeScript + Vite + Ant Design 5 |

## 快速开始

### 1. 准备

- Python 3.12+（3.14 亦可）
- Node.js 18+
- 阿里云百炼 API Key（https://bailian.console.aliyun.com → API-KEY 管理）

### 2. 后端

```bash
cd backend
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt          # Windows
# 配置 API Key
copy .env.example .env                                 # 编辑 DASHSCOPE_API_KEY
# 初始化数据库（创建 admin/123456）
.venv\Scripts\python ..\scripts\init_db.py
# 启动（单 worker，端口 8000）
.venv\Scripts\python run.py
```

### 3. 前端

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173（/api 代理到 8000）
```

生产模式：`npm run build` 后由 FastAPI 直接托管 `frontend/dist`（同源访问 http://127.0.0.1:8000）。

### 4. 使用

1. 浏览器打开 http://localhost:5173
2. 用 `admin / 123456` 登录 → **强制修改密码** → 进入「知识库管理」
3. 上传商品信息文档（推荐先传 `scripts/seed_sample_data.py` 生成的样例 Excel 体验）
4. 注册普通用户 → 登录 → 开始知识库问答

### 5. 生成测试数据（可选）

```bash
.venv\Scripts\python ..\scripts\seed_sample_data.py     # 生成 data/sample_products.xlsx
```

## 配置项（backend/.env）

| 变量 | 默认 | 说明 |
|---|---|---|
| `DASHSCOPE_API_KEY` | - | **必填**，百炼 API Key |
| `LLM_MODEL` | qwen-plus | 问答模型 |
| `EMBEDDING_MODEL` | text-embedding-v3 | 嵌入模型 |
| `EMBEDDING_PROVIDER` | dashscope | 或 `local`（需另装 sentence-transformers） |
| `RERANK_ENABLED` | true | 重排开关 |
| `JWT_SECRET` | dev-secret | 生产必须修改（`python -c "import secrets;print(secrets.token_hex(32))"`） |
| `ALLOW_REGISTER` | true | 是否开放注册 |
| `FORCE_ADMIN_PASSWORD_CHANGE` | true | 管理员首次登录强制改密 |
| `MIN_SCORE_THRESHOLD` | 0.35 | 检索相似度兜底阈值 |
| `LLM_MAX_CONCURRENCY` | 3 | LLM 并发上限 |

## 目录结构

```
backend/app/
  core/     配置(.env) / JWT+bcrypt / 权限依赖 / SQLite(WAL) / ORM
  api/      auth / sessions / chat(SSE) / kb_admin / admin_stats
  services/ 文档异步任务队列 / 解析编排 / 历史摘要 / 运行时组件
  rag/      loaders / chunkers(Excel商品行切块) / embedding / vector_store
            / bm25 / hybrid_retriever / reranker / cache / prompts / citations / pipeline
frontend/src/
  pages/    Login / Chat(流式问答) / Admin(文档/分块/统计)
  components/ Chat/ 消息虚拟滚动 / 引用卡片 / 会话侧边栏
  api/      axios(401自动刷新) / sse(ReadableStream) / auth / chat / kb
data/       运行时数据：app.db / uploads/ / vector_store/（备份整个目录即可）
```

## 测试

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/ -q
```

78 个用例，覆盖鉴权、混合检索、分块、引用、检索缓存与安全等模块；外部模型调用全部 mock，跑测试不需要 API Key。

并发压测（100 并发 SSE）的方法与结果见 [`scripts/loadtest/README.md`](scripts/loadtest/README.md)。

## 数据备份

停服后复制 `backend/data/` 目录即可完整备份（SQLite + 上传原文件 + Chroma 向量）。

## 常见问题

- **Excel 商品表解析**：按「商品名/SKU/货号/型号」列识别商品键，同商品多规格聚合为一块；合并单元格自动填充；公式单元格需文件被 Excel 保存过才有缓存值
- **中文编码**：TXT/CSV 自动探测（UTF-8/GBK），乱码拒绝入库
- **扫描版 PDF**：无文本层会提示需 OCR（当前版本不支持）
- **更换嵌入模型**：向量库与嵌入模型必须一致，切换后需删除文档重新上传
- **uvicorn 单 worker**：SSE 与进程内 BM25 索引要求单进程，勿使用多 worker

## 安全说明

- 密码 bcrypt(12) 哈希存储；access 30min + refresh 7d 轮换；改密/登出立即使旧 token 失效
- 上传文件扩展名白名单 + 大小限制（50MB）+ uuid 重命名落盘
- admin 权限前后端双重校验（前端路由守卫 + 后端依赖注入）
- 生产环境务必修改 `JWT_SECRET` 并关闭注册（`ALLOW_REGISTER=false`）

## License

MIT
