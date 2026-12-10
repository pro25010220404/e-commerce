# CLAUDE.md — 研选社后端

## 项目

研选社：面向抖音中小商家的 AI 内容生产与运营系统。

- 后端技术栈：FastAPI + SQLAlchemy 2 + Pydantic v2
- 开发环境：SQLite；生产环境：PostgreSQL 16
- 新接口统一使用前缀 `/api/v1`

## 运行命令

```bash
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8000
python -m pytest -q
python -m ruff check app tests
```

## 硬约束

1. **不修改 `frontend/`**；现有 `/api/*` 的路径和响应字段必须保持兼容。
2. **新功能只加在 `/api/v1`**；旧接口保留，不得删除或改签名。
3. **所有业务查询必须带 `merchant_id` 条件**，禁止跨商家混用数据。
4. **AI 输出必须记录** `model`、`prompt_version`、`evidence`、`confidence`、`cost_cents`、`latency_ms`；无依据时返回「资料不足」。
5. **写操作必须写 `audit_log`**；密码、手机号、地址不得进入日志。
6. **密钥只从环境变量读取**，禁止硬编码；`.env` 不入库。
7. **模型变更必须先写 Alembic 迁移**，禁止用 `create_all` 改生产表（本地 SQLite 启动建表仅用于开发与演示）。
8. **时间统一 UTC**，接口输出 ISO8601。

## 分层约定

```
routers    只做参数校验和编排，不写业务逻辑
services   业务逻辑（含 AI 调用、事务、audit_log 写入）
serializers 响应序列化
SQL 查询   集中在 service；router 内只允许简单查询
```

依赖方向：`routers → services → models`，禁止反向依赖。

## 完成定义

一个任务视为完成，必须同时满足：

- `ruff` 通过
- `pytest` 通过
- `/docs` 可正常打开
- 新增接口有 docstring 和请求示例

## 禁止

- 不引入 Django / Laravel 式大重构
- 不删除现有 seed 演示数据
- 不一次改多个模块
- 不擅自改前端
