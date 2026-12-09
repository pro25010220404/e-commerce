from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import models  # noqa: F401  (register tables)
from .auth import validate_token
from .db import Base, SessionLocal, engine
from .routers import auth, contents, dashboard, insights, live, merchants, reports, system
from .seed import seed


@asynccontextmanager
async def lifespan(app: FastAPI):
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

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for router in [
    auth.router,
    dashboard.router,
    merchants.router,
    insights.router,
    contents.router,
    live.router,
    reports.router,
    system.router,
]:
    app.include_router(router)


@app.middleware("http")
async def require_auth(request: Request, call_next):
    path = request.url.path.rstrip("/") or "/"
    public = {"/api/auth/login", "/api/health"}
    if request.method == "OPTIONS" or not path.startswith("/api/") or path in public:
        return await call_next(request)
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer ") or not validate_token(header[7:].strip()):
        return JSONResponse(status_code=401, content={"detail": "未登录或登录已过期"})
    return await call_next(request)


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "yanxuan-api", "version": "0.1.0-mvp"}


@app.get("/")
def root():
    return {"service": "研选社 API", "docs": "/docs", "health": "/api/health"}
