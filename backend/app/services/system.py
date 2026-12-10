"""系统信息、AI 成本汇总与审计查询。

系统信息中的模型清单来自配置（LLM / Embedding / ASR）与 ``prompt_templates``
表，不再写死；数据源状态按实际接入能力标注。
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, time
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..core.errors import AppError
from ..models import AICallLog, AuditLog, PromptTemplate

logger = logging.getLogger(__name__)


def _day_start() -> datetime:
    return datetime.combine(datetime.utcnow().date(), time.min)


def daily_ai_used_cents(db: Session) -> int:
    """当天（UTC）已消耗的 AI 成本，用于预算保护与系统信息。"""
    used = (
        db.query(func.coalesce(func.sum(AICallLog.cost_cents), 0))
        .filter(AICallLog.created_at >= _day_start())
        .scalar()
    )
    return int(used or 0)


def _model_inventory(db: Session) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    settings = get_settings()
    llm_provider = (settings.llm_provider or "mock").strip().lower()
    llm_model = settings.llm_model if llm_provider == "litellm" and settings.llm_model else "mock-llm-v1"
    embedding_provider = (settings.embedding_provider or "mock").strip().lower()
    embedding_model = "bge-m3" if embedding_provider in {"bge", "bge-m3"} else "mock-hash-256"
    asr_provider = (settings.asr_provider or "mock").strip().lower()
    asr_model = "faster-whisper" if asr_provider == "faster_whisper" else "mock-asr"

    models = [
        {
            "task": "脚本 / 卖点 / 周报生成",
            "model": llm_model,
            "provider": llm_provider,
            "fallback": "LiteLLM / Claude / Qwen",
            "source": "config",
        },
        {
            "task": "向量检索",
            "model": embedding_model,
            "provider": embedding_provider,
            "fallback": "mock-hash-256",
            "source": "config",
        },
        {
            "task": "语音转写",
            "model": asr_model,
            "provider": asr_provider,
            "fallback": "mock-asr",
            "source": "config",
        },
    ]
    prompts = (
        db.query(PromptTemplate)
        .filter(PromptTemplate.status == "active")
        .order_by(PromptTemplate.name.asc())
        .all()
    )
    for prompt in prompts:
        models.append(
            {
                "task": prompt.name,
                "model": f"prompt:{prompt.name}@{prompt.version}",
                "provider": "prompt_template",
                "fallback": "",
                "source": "prompt_template",
                "eval_score": prompt.eval_score,
            }
        )
    return models, prompts


def system_info(db: Session) -> dict[str, Any]:
    """系统能力与限制；models 从配置和 PromptTemplate 实时读取。"""
    settings = get_settings()
    models, prompts = _model_inventory(db)
    used_cents = daily_ai_used_cents(db)
    budget = int(settings.daily_ai_budget_cents or 0)

    upload_ready = os.path.isdir(settings.upload_dir)
    data_sources = [
        {
            "name": "指标 / 评论导入",
            "mode": "manual-import",
            "status": "ready",
            "enabled": True,
            "detail": "支持 JSON / CSV / XLSX 指标与评论导入",
        },
        {
            "name": "抖音开放平台",
            "mode": "api",
            "status": "not_configured",
            "enabled": False,
            "detail": "未配置开放平台应用与密钥，当前走人工导入",
        },
        {
            "name": "直播录像 / 评论文件",
            "mode": "upload",
            "status": "ready" if upload_ready else "unavailable",
            "enabled": upload_ready,
            "detail": "上传目录可用" if upload_ready else "上传目录不可用",
        },
    ]

    return {
        "product": "研选社 AI 内容生产与运营系统",
        "version": "0.1.0-mvp",
        "env": settings.app_env,
        "models": models,
        "prompt_versions": [
            {
                "id": prompt.id,
                "name": prompt.name,
                "version": prompt.version,
                "category": prompt.category,
                "eval": prompt.eval_score,
            }
            for prompt in prompts
        ],
        "data_sources": data_sources,
        "limits": {
            "daily_ai_budget_cents": budget,
            "daily_ai_used_cents": used_cents,
            "daily_ai_remaining_cents": max(0, budget - used_cents),
            "daily_video_budget_cents": 3000,
            "max_scripts_per_request": 3,
        },
    }


def _cost_filters(query, *, start, end, merchant_id):
    if start is not None:
        query = query.filter(AICallLog.created_at >= start)
    if end is not None:
        query = query.filter(AICallLog.created_at <= end)
    if merchant_id is not None:
        query = query.filter(AICallLog.merchant_id == merchant_id)
    return query


def _group_costs(db: Session, *, column, start, end, merchant_id) -> list[dict[str, Any]]:
    query = _cost_filters(
        db.query(
            column.label("key"),
            func.count(AICallLog.id).label("calls"),
            func.coalesce(func.sum(AICallLog.tokens_in), 0).label("tokens_in"),
            func.coalesce(func.sum(AICallLog.tokens_out), 0).label("tokens_out"),
            func.coalesce(func.sum(AICallLog.cost_cents), 0).label("cost_cents"),
        ),
        start=start,
        end=end,
        merchant_id=merchant_id,
    )
    rows = query.group_by(column).order_by(func.sum(AICallLog.cost_cents).desc()).all()
    return [
        {
            "key": row.key,
            "calls": int(row.calls or 0),
            "tokens_in": int(row.tokens_in or 0),
            "tokens_out": int(row.tokens_out or 0),
            "tokens": int(row.tokens_in or 0) + int(row.tokens_out or 0),
            "cost_cents": int(row.cost_cents or 0),
        }
        for row in rows
    ]


def cost_summary(
    db: Session,
    *,
    start: datetime | None = None,
    end: datetime | None = None,
    merchant_id: int | None = None,
) -> dict[str, Any]:
    """从 AICallLog 汇总 calls / tokens / cost_cents，并按 task、model 分组。"""
    if start is not None and end is not None and start > end:
        raise AppError(10001, "from 不能晚于 to", 400)

    totals_row = _cost_filters(
        db.query(
            func.count(AICallLog.id).label("calls"),
            func.coalesce(func.sum(AICallLog.tokens_in), 0).label("tokens_in"),
            func.coalesce(func.sum(AICallLog.tokens_out), 0).label("tokens_out"),
            func.coalesce(func.sum(AICallLog.cost_cents), 0).label("cost_cents"),
        ),
        start=start,
        end=end,
        merchant_id=merchant_id,
    ).one()
    by_task = _group_costs(db, column=AICallLog.task, start=start, end=end, merchant_id=merchant_id)
    by_model = _group_costs(db, column=AICallLog.model, start=start, end=end, merchant_id=merchant_id)
    for row in by_task:
        row["task"] = row.pop("key")
    for row in by_model:
        row["model"] = row.pop("key")

    return {
        "from": start.isoformat() if start else None,
        "to": end.isoformat() if end else None,
        "merchant_id": merchant_id,
        "totals": {
            "calls": int(totals_row.calls or 0),
            "tokens_in": int(totals_row.tokens_in or 0),
            "tokens_out": int(totals_row.tokens_out or 0),
            "tokens": int(totals_row.tokens_in or 0) + int(totals_row.tokens_out or 0),
            "cost_cents": int(totals_row.cost_cents or 0),
        },
        "by_task": by_task,
        "by_model": by_model,
    }


def _load_json(value: str | None) -> Any:
    if not value:
        return None
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return value


def list_audit_logs(
    db: Session,
    *,
    object_type: str | None = None,
    object_id: int | None = None,
    user_id: int | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    """审计日志分页查询，按时间倒序。"""
    page = max(1, int(page or 1))
    page_size = min(100, max(1, int(page_size or 20)))
    query = db.query(AuditLog)
    if object_type:
        query = query.filter(AuditLog.object_type == object_type.strip())
    if object_id is not None:
        query = query.filter(AuditLog.object_id == object_id)
    if user_id is not None:
        query = query.filter(AuditLog.user_id == user_id)

    total = query.count()
    rows = (
        query.order_by(AuditLog.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    items = [
        {
            "id": row.id,
            "user_id": row.user_id,
            "username": row.username,
            "action": row.action,
            "object_type": row.object_type,
            "object_id": row.object_id,
            "before": _load_json(row.before),
            "after": _load_json(row.after),
            "ip": row.ip,
            "request_id": row.request_id,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in rows
    ]
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": items,
    }
