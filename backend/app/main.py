from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from . import models  # noqa: F401  (register tables)
from .core.config import get_settings
from .core.context import RequestIdMiddleware
from .core.errors import error_response, register_exception_handlers
from .core.security import decode_token, resolve_user
from .db import Base, SessionLocal, engine
from .routers import (
    contents,
    dashboard,
    insights,
    knowledge,
    live,
    merchants,
    metrics,
    prompts,
    publish,
    qc,
    reports,
    reviews,
    selling_points,
    system,
    tasks,
    users,
)
from .seed import seed

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # create_all 仅作为本地开发/演示的兜底；正式库结构以 Alembic 迁移为准
    if settings.auto_create_tables:
        Base.metadata.create_all(bind=engine)
        db = SessionLocal()
        try:
            seed(db)
        finally:
            db.close()
    yield


app = FastAPI(
    title="研选社 AI 内容生产与运营系统",
    version="0.1.0-mvp",
    lifespan=lifespan,
)
register_exception_handlers(app)

# 成片占位资产（封面/配音/视频）可直接通过 /uploads 访问，演示环境使用
Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=settings.upload_dir), name="uploads")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for router in [
    users.legacy_router,
    users.v1_router,
    dashboard.router,
    merchants.router,
    insights.router,
    qc.router,
    selling_points.router,
    contents.router,
    contents.v1_router,
    tasks.router,
    publish.router,
    live.router,
    live.v1_router,
    metrics.router,
    reports.router,
    reports.v1_router,
    system.router,
    system.v1_router,
    prompts.v1_router,
    reviews.router,
    knowledge.router,
]:
    app.include_router(router)


@app.middleware("http")
async def require_auth(request: Request, call_next):
    path = request.url.path.rstrip("/") or "/"
    public = {"/api/auth/login", "/api/v1/auth/login", "/api/health"}
    if request.method == "OPTIONS" or not path.startswith("/api/") or path in public:
        return await call_next(request)

    header = request.headers.get("Authorization", "")
    user = None
    if header.startswith("Bearer "):
        token = header[7:].strip()
        db = SessionLocal()
        try:
            user = resolve_user(decode_token(token), db)
        finally:
            db.close()
    if user is None:
        return error_response(20001, "未登录或登录已过期", 401)
    return await call_next(request)


# 最后添加，确保最外层：401 响应也带 X-Request-ID
app.add_middleware(RequestIdMiddleware)


@app.get("/api/health", tags=["系统"], summary="健康检查")
def health():
    return {"status": "ok", "service": "yanxuan-api", "version": "0.1.0-mvp"}


@app.get("/", tags=["系统"], summary="服务入口")
def root():
    return {"service": "研选社 API", "docs": "/docs", "health": "/api/health"}
