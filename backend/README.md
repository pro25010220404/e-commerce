# 研选社后端（FastAPI）

面向抖音中小商家的 AI 内容生产与运营系统后端：评论洞察、卖点卡、脚本生成、合规质检、发布任务、指标导入与周报。

- 技术栈：FastAPI + SQLAlchemy 2 + Pydantic v2 + Alembic
- 开发库：SQLite；生产库：PostgreSQL 16（compose 镜像已内置 pgvector）
- 接口前缀：旧接口保持 `/api/*`；新能力统一 `/api/v1/*`，响应字段向后兼容

## 目录结构

```
backend/
├── app/
│   ├── main.py            # 应用入口、路由注册、鉴权中间件
│   ├── core/              # 配置、鉴权、错误处理、审计、上下文
│   ├── routers/           # 接口层：参数校验与编排
│   ├── services/          # 业务层：AI 调用、事务、audit_log
│   ├── models.py          # SQLAlchemy 模型
│   ├── schemas.py         # Pydantic 请求/响应模型
│   ├── serializers.py     # 响应序列化
│   ├── seed.py            # 演示数据（幂等）
│   └── worker.py          # Celery 入口（TASK_BACKEND=celery 时启用）
├── migrations/            # Alembic 迁移脚本
├── scripts/export_openapi.py
├── tests/                 # pytest（含 test_e2e.py 全链路）
├── Dockerfile
├── docker-compose.yml
└── requirements.txt
```

## 本地快速开始

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements.txt

cp .env.example .env      # Windows: copy .env.example .env
python -m uvicorn app.main:app --reload --port 8000
```

- Swagger UI：<http://127.0.0.1:8000/docs>
- 健康检查：<http://127.0.0.1:8000/api/health>
- 演示账号（仅 seed 数据，生产必须替换）：`admin / yanxuan2026`、`editor / editor2026`
- 登录接口：`POST /api/auth/login`（新代码也可用 `/api/v1/auth/login`），请求头 `Authorization: Bearer <token>`

默认 `AUTO_CREATE_TABLES=true`，启动时会 `create_all` 并写入幂等 seed 数据，仅用于本地开发/演示。生产环境必须关闭，改用 Alembic。

## 环境变量

复制 `.env.example` 为 `.env`；`.env` 已被忽略，禁止提交密钥。

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `APP_ENV` | `dev` | 运行环境标识 |
| `DATABASE_URL` | `sqlite:///./data/yanxuan.db` | SQLAlchemy URL；PostgreSQL 用 `postgresql+psycopg://用户:密码@主机:5432/库名` |
| `AUTH_SECRET` | 本地演示值 | JWT 密钥，至少 32 字节；生产必须替换为随机值 |
| `TOKEN_TTL_MINUTES` | `1440` | 登录 Token 有效期（分钟） |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | 允许的前端来源，逗号分隔 |
| `UPLOAD_DIR` | `data/uploads` | 上传/成片占位资产目录，映射到 `/uploads` |
| `TASK_BACKEND` | `local` | `local` 线程池；`celery` 走 Redis + Celery |
| `TASK_RETRY_BASE_SECONDS` | `0.2` | 任务失败指数退避基数（秒） |
| `CELERY_BROKER_URL` | `redis://127.0.0.1:6379/0` | Celery broker |
| `CELERY_RESULT_BACKEND` | `redis://127.0.0.1:6379/1` | Celery 结果后端 |
| `ASR_PROVIDER` | `mock` | 语音转写提供方，当前演示为 mock |
| `LLM_PROVIDER` | `mock` | `mock` 或 LiteLLM 等真实提供方 |
| `LLM_MODEL` | 空 | 真实模型名，`mock` 时忽略 |
| `LLM_API_KEY` | 空 | 只放 `.env` 或环境变量，禁止入库/入日志 |
| `LLM_API_BASE` | 空 | LiteLLM 兼容网关地址（可选） |
| `EMBEDDING_PROVIDER` | `mock` | 向量提供方，生产可切真实模型 |
| `DAILY_AI_BUDGET_CENTS` | `3000` | 当日 AI 成本上限（分），超出自动降级 Mock 并记日志 |
| `AUTO_CREATE_TABLES` | `true` | 仅本地开发/演示；生产设为 `false` |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` | `yanxuan` | 仅 docker-compose 使用；生产务必改密码 |

## 数据库迁移（Alembic）

表结构以 `migrations/` 中的迁移脚本为准，生产禁止用 `create_all` 改表。

```bash
alembic current                 # 当前版本
alembic history                 # 迁移历史
alembic upgrade head            # 升级到最新
alembic downgrade -1            # 回退一个版本

# 新增迁移：先改 models.py，再生成并人工检查脚本
alembic revision --autogenerate -m "add xxx column"
```

生产发布顺序：备份数据库 → `alembic upgrade head` → 启动服务。`AUTO_CREATE_TABLES` 必须为 `false`。

## 测试与代码检查

```bash
python -m ruff check app tests
python -m pytest -q

# 只跑端到端全链路
python -m pytest -q tests/test_e2e.py
```

`tests/conftest.py` 会自动创建临时 SQLite 库，LLM / Embedding / ASR 全部使用 mock，无需启动 PostgreSQL、Redis 或外部模型。

`tests/test_e2e.py` 覆盖：创建商家 → 导入评论 → 导入知识 → 洞察分析 → 生成卖点 → 生成脚本 → 保存内容 → QC → 标 ready → 创建发布任务 → 导入指标 → 生成周报。

## Docker 启动

```bash
cd backend
# 可选：准备本地环境变量（不提交）
cp .env.example .env

docker compose up --build -d          # api + postgres + redis（TASK_BACKEND=local）
docker compose ps
curl http://127.0.0.1:8000/api/health
docker compose logs -f api            # 查看迁移、seed 与请求日志
```

- `api` 启动时先执行 `alembic upgrade head`，再幂等执行 seed，最后用 uvicorn 启动。
- postgres 使用 `pgvector/pgvector:pg16`，镜像已包含 `vector` 扩展；当前表结构尚未使用向量列，需要时执行 `CREATE EXTENSION IF NOT EXISTS vector;`。
- 数据卷：`pgdata`（数据库）、`redisdata`（Redis AOF）、`uploads`（上传资产）。
- 所有服务都有 healthcheck；`api` 等待 postgres/redis 健康后才启动。

启用异步任务（Celery worker）：

```bash
TASK_BACKEND=celery docker compose --profile async up --build -d
docker compose logs -f worker
```

`worker` 仅在 `async` profile 下启动，固定 `TASK_BACKEND=celery`；api 通过 `TASK_BACKEND=celery` 把任务投递到 Redis。默认的 `docker compose up` 不启动 worker。

停止：

```bash
docker compose --profile async down          # 保留数据卷
docker compose --profile async down -v       # 连数据一起删除
```

生产部署提示：替换 `AUTH_SECRET`、`POSTGRES_PASSWORD`；关闭 `AUTO_CREATE_TABLES`；接入真实 LLM/Embedding/ASR；按需移除宿主机 5432/6379 端口映射。

## OpenAPI 契约导出

```bash
python scripts/export_openapi.py
```

输出 `docs/openapi.json`（UTF-8、中文不转义），包含当前全部 `/api/*` 与 `/api/v1/*` 接口。脚本直接调用 `app.openapi()`，不启动服务、不连数据库，可在 CI 中用于契约对比。

前端联调新能力时，将请求前缀切到 `/api/v1` 即可；旧 `/api/*` 保持兼容，本次未改动 frontend 代码。

## 常见故障

| 现象 | 原因与处理 |
| --- | --- |
| `unable to open database file` | SQLite 目录不存在：在 `backend/` 下执行启动，或先 `mkdir data` |
| 启动报数据库连接超时 | 检查 `.env` 的 `DATABASE_URL`；PostgreSQL 未启动或容器健康检查未通过 |
| 所有业务接口 401 | 先调用 `POST /api/auth/login`，请求头带 `Authorization: Bearer <token>` |
| 登录返回 401/密码错误 | 本地库中没有 seed 用户：删除旧库或让 `AUTO_CREATE_TABLES=true` 重启一次 |
| `ModuleNotFoundError: celery` | 未安装异步依赖：`pip install "celery[redis]"` |
| `TASK_BACKEND=celery` 启动失败 | Redis 未启动或 `CELERY_BROKER_URL` 不对 |
| `psycopg` 相关错误 | 依赖未安装完整：`pip install -r requirements.txt` |
| compose 端口被占用 | 本机已有 8000/5432/6379 服务，修改 compose 端口映射或先停止占用进程 |
| postgres 容器反复重启 | 数据卷是用其他 `POSTGRES_PASSWORD` 初始化的；改回原密码或删除 `pgdata` 卷重建（会丢数据） |
| `/docs` 打不开 | 确认 uvicorn 已启动且访问 `/docs` 而非 `/api/docs` |
| 中文在 Windows 控制台乱码 | 导出的 JSON 本身是 UTF-8；可设置 `PYTHONIOENCODING=utf-8` 后再运行脚本 |
| 脚本/卖点返回「资料不足」 | 评论或知识不足：至少 5 条有效评论，并导入对应商品的知识条目 |
| 标 ready 返回 409 | 质检存在 P0 风险（极限词、虚假价格等），按返回的 `risks` 修改文案 |
