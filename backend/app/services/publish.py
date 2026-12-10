"""发布任务：前置校验、幂等创建与平台结果回填。"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..core.audit import record
from ..core.errors import AppError
from ..core.permissions import ensure_merchant_access
from ..models import Content, PublishTask, User
from ..serializers import publish_task_dict
from .compliance import check_content

logger = logging.getLogger(__name__)


def _naive_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def list_publish_tasks(
    db: Session,
    *,
    merchant_id: int,
    status: str | None = None,
    user: User,
    limit: int = 200,
) -> list[PublishTask]:
    ensure_merchant_access(user, merchant_id)
    query = db.query(PublishTask).filter(PublishTask.merchant_id == merchant_id)
    if status:
        query = query.filter(PublishTask.status == status)
    return query.order_by(PublishTask.id.desc()).limit(max(1, min(limit, 500))).all()


def create_publish_task(
    db: Session,
    *,
    content_id: int,
    account: str,
    mode: str,
    scheduled_at: datetime | None,
    ai_label_text: str,
    idempotency_key: str | None,
    user: User,
    request_id: str = "",
    ip: str = "",
) -> tuple[PublishTask, bool]:
    """创建发布任务；同一 ``Idempotency-Key`` 重复请求返回原任务。

    发布前必须同时满足：内容 ready、QC 无 P0、AI 标识文案非空。
    """
    key = (idempotency_key or "").strip() or None
    if key:
        existing = (
            db.query(PublishTask)
            .filter(PublishTask.idempotency_key == key)
            .first()
        )
        if existing is not None:
            ensure_merchant_access(user, existing.merchant_id)
            logger.info(
                "发布任务幂等命中, publish_task_id=%s, idempotency_key=%s",
                existing.id,
                key,
            )
            return existing, False

    content = db.get(Content, content_id)
    if content is None:
        raise AppError(30001, "内容不存在", 404)
    ensure_merchant_access(user, content.merchant_id)

    label = (ai_label_text or "").strip()
    if not label:
        raise AppError(10001, "缺少 AI 标识文案，禁止发布", 400)
    if content.status != "ready":
        raise AppError(40001, "内容未进入 ready，禁止发布", 409)

    qc = check_content(
        db,
        content=content,
        user=user,
        request_id=request_id,
        ip=ip,
    )
    p0_risks = [risk for risk in qc["risks"] if risk["level"] == "P0"]
    if not qc["passed"]:
        raise AppError(
            40001,
            "合规质检未通过，禁止发布",
            409,
            detail=p0_risks,
        )

    task = PublishTask(
        content_id=content.id,
        merchant_id=content.merchant_id,
        account=account.strip(),
        mode=mode,
        scheduled_at=_naive_utc(scheduled_at),
        ai_label_text=label,
        status="pending",
        idempotency_key=key,
    )
    db.add(task)
    try:
        db.flush()
        record(
            db,
            user,
            "CREATE",
            "publish_task",
            task.id,
            after=publish_task_dict(task),
            request_id=request_id,
            ip=ip,
        )
        db.commit()
    except IntegrityError:
        # 并发同 key：唯一约束兜底，回滚后返回先落库的那条
        db.rollback()
        if key:
            existing = (
                db.query(PublishTask)
                .filter(PublishTask.idempotency_key == key)
                .first()
            )
            if existing is not None:
                ensure_merchant_access(user, existing.merchant_id)
                return existing, False
        raise
    db.refresh(task)
    logger.info(
        "发布任务创建, publish_task_id=%s, content_id=%s, merchant_id=%s, account=%s, mode=%s",
        task.id,
        task.content_id,
        task.merchant_id,
        task.account,
        task.mode,
    )
    return task, True


def update_publish_task(
    db: Session,
    *,
    publish_task_id: int,
    data: dict[str, Any],
    user: User,
    request_id: str = "",
    ip: str = "",
) -> PublishTask:
    """回填平台视频 ID、备案 ID、发布时间与状态。"""
    task = db.get(PublishTask, publish_task_id)
    if task is None:
        raise AppError(30001, "发布任务不存在", 404)
    ensure_merchant_access(user, task.merchant_id)

    before = publish_task_dict(task)
    for field in ("platform_video_id", "filing_id"):
        value = data.get(field)
        if value is not None:
            setattr(task, field, str(value).strip())

    status = data.get("status")
    if status is not None:
        task.status = status

    published_at = data.get("published_at")
    if published_at is not None:
        task.published_at = _naive_utc(published_at)
    elif task.status == "succeeded" and task.published_at is None:
        task.published_at = datetime.utcnow()

    if task.status == "failed":
        task.error = "平台回填失败"

    record(
        db,
        user,
        "UPDATE",
        "publish_task",
        task.id,
        before=before,
        after=publish_task_dict(task),
        request_id=request_id,
        ip=ip,
    )
    db.commit()
    db.refresh(task)

    if task.status == "succeeded":
        content = db.get(Content, task.content_id)
        if content is not None and content.status != "published":
            content.status = "published"
            content.published_at = task.published_at or datetime.utcnow()
            record(
                db,
                user,
                "UPDATE",
                "content",
                content.id,
                before={"status": "ready"},
                after={"status": "published", "publish_task_id": task.id},
                request_id=request_id,
                ip=ip,
            )
            db.commit()
            db.refresh(content)
            logger.info(
                "发布成功，内容转为 published, content_id=%s, publish_task_id=%s",
                content.id,
                task.id,
            )

    logger.info(
        "发布任务回填, publish_task_id=%s, status=%s, platform_video_id=%s",
        task.id,
        task.status,
        task.platform_video_id,
    )
    return task
