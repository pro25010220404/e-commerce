from datetime import timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..core.permissions import ensure_merchant_access, require_roles
from ..core.security import get_current_user
from ..db import get_db
from ..models import User
from ..services.metrics import parse_datetime
from ..services.system import cost_summary, list_audit_logs, system_info

router = APIRouter(prefix="/api/system", tags=["旧版接口·系统"], include_in_schema=False)
v1_router = APIRouter(tags=["系统"])


@router.get("/info", summary="系统信息（旧版）")
def info(user: User = Depends(get_current_user)):
    return {
        "product": "研选社 AI 内容生产与运营系统",
        "version": "0.1.0-mvp",
        "models": [
            {"task": "脚本/卖点生成", "model": "mock-script-v1", "provider": "mock", "fallback": "Claude / Qwen"},
            {"task": "评论洞察", "model": "mock-insight-v1", "provider": "mock", "fallback": "bge-m3 + LLM"},
            {"task": "直播切片打分", "model": "rule-v1", "provider": "rules", "fallback": "LightGBM"},
            {"task": "语音转写", "model": "faster-whisper", "provider": "local", "fallback": "cloud ASR"},
        ],
        "prompt_versions": [
            {"name": "insight.extract", "version": "v3", "eval": 0.82},
            {"name": "script.generate", "version": "v4", "eval": 0.78},
            {"name": "compliance.check", "version": "v2", "eval": 0.95},
        ],
        "data_sources": [
            {"name": "抖店后台", "mode": "manual-import", "status": "ready"},
            {"name": "抖音开放平台", "mode": "api", "status": "pending"},
            {"name": "直播录像", "mode": "upload", "status": "ready"},
            {"name": "评论/问答", "mode": "excel", "status": "ready"},
        ],
        "limits": {"daily_video_budget_cents": 3000, "max_scripts_per_request": 3},
    }


def _optional_bound(value: str | None, *, end_of_day: bool = False):
    if value is None or not str(value).strip():
        return None
    text = str(value).strip()
    parsed = parse_datetime(text)
    if end_of_day and len(text) == 10:
        parsed = parsed + timedelta(days=1) - timedelta(microseconds=1)
    return parsed


@v1_router.get("/api/v1/system/info", summary="系统信息（动态）")
def system_info_v1(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """models 从配置与提示词表读取，data_sources 标注真实状态，limits 含 AI 日预算。

    请求示例：GET /api/v1/system/info
    """
    return system_info(db)


@v1_router.get("/api/v1/system/costs", summary="AI 成本汇总")
def system_costs_v1(
    from_: str | None = Query(None, alias="from", description="起始时间，ISO8601 或 YYYY-MM-DD"),
    to: str | None = Query(None, description="结束时间，ISO8601 或 YYYY-MM-DD"),
    merchant_id: int | None = Query(None, ge=1, description="商家 ID，可选"),
    user: User = Depends(require_roles("operator")),
    db: Session = Depends(get_db),
):
    """从 AICallLog 汇总 calls / tokens / cost_cents，并按 task、model 分组。

    请求示例：GET /api/v1/system/costs?from=2026-12-01&to=2026-12-10&merchant_id=1
    """
    if merchant_id is not None:
        ensure_merchant_access(user, merchant_id)
    return cost_summary(
        db,
        start=_optional_bound(from_),
        end=_optional_bound(to, end_of_day=True),
        merchant_id=merchant_id,
    )


@v1_router.get("/api/v1/audit-logs", summary="审计日志查询（仅 admin）")
def audit_logs_v1(
    object_type: str | None = Query(None, description="对象类型，如 prompt / content"),
    object_id: int | None = Query(None, ge=1, description="对象 ID"),
    user_id: int | None = Query(None, ge=1, description="操作人 ID"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页条数"),
    user: User = Depends(require_roles()),
    db: Session = Depends(get_db),
):
    """按对象与操作人过滤，按时间倒序分页返回审计记录。

    请求示例：GET /api/v1/audit-logs?object_type=prompt&page=1&page_size=20
    """
    return list_audit_logs(
        db,
        object_type=object_type,
        object_id=object_id,
        user_id=user_id,
        page=page,
        page_size=page_size,
    )
