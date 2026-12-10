"""可切换的异步任务框架。

- ``TASK_BACKEND=local``：进程内 ``ThreadPoolExecutor(max_workers=2)``，每个任务
  在独立线程中打开独立 DB Session；
- ``TASK_BACKEND=celery``：由 ``app/worker.py`` 的 Celery worker 调用同一 runner；
- 状态机：``queued -> running -> succeeded/failed``；
- 可重试异常按指数退避重试，最多 ``max_attempts``（默认 3）次；
- 不可重试异常（参数错误、目标不存在等）直接 ``failed``。
"""
from __future__ import annotations

import atexit
import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any, Callable

from sqlalchemy.orm import Session

from ..core.audit import record
from ..core.config import get_settings
from ..core.errors import AppError
from ..core.permissions import ensure_merchant_access
from ..db import SessionLocal
from ..models import Content, LiveSession, Task, User

logger = logging.getLogger(__name__)
settings = get_settings()

RETRY_BASE_SECONDS = max(0.0, float(settings.task_retry_base_seconds))
_ACTIVE_STATUSES = {"queued", "running"}
_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="yx-task")
atexit.register(lambda: _executor.shutdown(wait=False))


class NonRetryableTaskError(Exception):
    """业务上明确不可重试的错误：参数错误、目标不存在、状态不允许等。"""


TaskHandler = Callable[[Session, Task, dict[str, Any]], Any]


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _load(value: str | None, default: Any) -> Any:
    try:
        return json.loads(value) if value else default
    except (TypeError, ValueError):
        return default


def _is_retryable(exc: Exception) -> bool:
    if isinstance(exc, NonRetryableTaskError):
        return False
    if isinstance(exc, AppError):
        return exc.status_code >= 500
    return True


def _run_media_produce(db: Session, task: Task, payload: dict[str, Any]) -> dict[str, Any]:
    """内容成片：错误由 runner 决定是否重试。"""
    from .media import produce_content

    try:
        content_id = int(payload.get("content_id"))
    except (TypeError, ValueError) as exc:
        raise NonRetryableTaskError("payload 缺少有效的 content_id") from exc
    content = db.get(Content, content_id)
    if content is None:
        raise NonRetryableTaskError(f"内容不存在：{content_id}")
    if task.merchant_id is not None and content.merchant_id != task.merchant_id:
        raise NonRetryableTaskError("内容不属于该商家")
    user = db.get(User, task.created_by) if task.created_by else None
    return produce_content(db, content=content, user=user)


def _run_live_process(db: Session, task: Task, payload: dict[str, Any]) -> dict[str, Any]:
    """直播切片：转写 + 规则打分，失败由 runner 决定是否重试。"""
    from .clips import process_session_clips

    try:
        session_id = int(payload.get("session_id"))
    except (TypeError, ValueError) as exc:
        raise NonRetryableTaskError("payload 缺少有效的 session_id") from exc
    session = db.get(LiveSession, session_id)
    if session is None:
        raise NonRetryableTaskError(f"直播场次不存在：{session_id}")
    if task.merchant_id is not None and session.merchant_id != task.merchant_id:
        raise NonRetryableTaskError("直播场次不属于该商家")
    user = db.get(User, task.created_by) if task.created_by else None
    return process_session_clips(db, session=session, user=user)


_handlers: dict[str, TaskHandler] = {
    "media_produce": _run_media_produce,
    "live_process": _run_live_process,
}


def register_handler(task_type: str, handler: TaskHandler) -> None:
    """注册任务处理器；处理器签名为 ``handler(db, task, payload)``。"""
    _handlers[task_type] = handler


def _submit(task_id: int) -> None:
    try:
        _executor.submit(run_task_by_id, task_id)
    except RuntimeError:  # 进程退出时 executor 已关闭
        logger.warning("任务执行器已关闭，跳过派发, task_id=%s", task_id)


def _dispatch(task_id: int, delay: float = 0.0) -> None:
    """按当前后端派发任务；延迟派发用于指数退避重试。"""
    if settings.task_backend == "celery":
        from ..worker import celery_app

        if celery_app is None:
            raise RuntimeError(
                "TASK_BACKEND=celery 但 Celery 未就绪，请安装 celery 并配置 broker"
            )
        celery_app.send_task("app.worker.run_task", args=[task_id], countdown=delay)
        return

    if delay > 0:
        timer = threading.Timer(delay, _submit, args=(task_id,))
        timer.daemon = True
        timer.start()
        return
    _submit(task_id)


def enqueue(
    db: Session,
    type: str,
    payload: dict[str, Any] | None,
    merchant_id: int,
    user: User | None,
    *,
    request_id: str = "",
    ip: str = "",
) -> Task:
    """创建 ``queued`` 任务并派发；调用方负责已完成的业务校验。"""
    task_type = str(type)
    if task_type not in _handlers:
        raise AppError(10001, f"未知任务类型：{task_type}", 400)
    if merchant_id is None:
        raise AppError(10001, "缺少商家 ID", 400)

    task = Task(
        type=task_type,
        status="queued",
        payload=_dump(payload or {}),
        merchant_id=merchant_id,
        created_by=user.id if user else None,
        attempts=0,
        max_attempts=3,
    )
    db.add(task)
    db.flush()
    record(
        db,
        user,
        "ENQUEUE",
        "task",
        task.id,
        after={
            "type": task_type,
            "merchant_id": merchant_id,
            "payload": payload or {},
        },
        request_id=request_id,
        ip=ip,
    )
    db.commit()
    db.refresh(task)
    logger.info(
        "任务入队, task_id=%s, type=%s, merchant_id=%s, backend=%s",
        task.id,
        task_type,
        merchant_id,
        settings.task_backend,
    )
    _dispatch(task.id)
    return task


def run_task_by_id(task_id: int) -> None:
    """执行一次任务尝试；local 线程与 Celery worker 共用此入口。"""
    db = SessionLocal()
    try:
        task = db.get(Task, task_id)
        if task is None:
            logger.warning("任务不存在, task_id=%s", task_id)
            return
        if task.status not in _ACTIVE_STATUSES:
            logger.info("任务已结束，跳过执行, task_id=%s, status=%s", task_id, task.status)
            return

        task.status = "running"
        task.attempts = (task.attempts or 0) + 1
        task.started_at = task.started_at or datetime.utcnow()
        task.error = None
        db.commit()

        handler = _handlers.get(task.type)
        if handler is None:
            raise NonRetryableTaskError(f"未注册任务类型：{task.type}")
        payload = _load(task.payload, {})
        result = handler(db, task, payload)

        task.status = "succeeded"
        task.result = _dump(result)
        task.error = None
        task.finished_at = datetime.utcnow()
        db.commit()
        logger.info(
            "任务成功, task_id=%s, type=%s, attempts=%s",
            task.id,
            task.type,
            task.attempts,
        )
    except Exception as exc:  # noqa: BLE001 - 统一进入失败/重试判定
        db.rollback()
        _handle_failure(task_id, exc)
    finally:
        db.close()


def _handle_failure(task_id: int, exc: Exception) -> None:
    db = SessionLocal()
    try:
        task = db.get(Task, task_id)
        if task is None:
            logger.error("任务失败但记录丢失, task_id=%s, error=%s", task_id, exc)
            return

        retryable = _is_retryable(exc)
        message = f"{type(exc).__name__}: {exc}"
        task.error = message[:2000]

        if retryable and (task.attempts or 0) < (task.max_attempts or 3):
            task.status = "queued"
            db.commit()
            delay = RETRY_BASE_SECONDS * (2 ** max(0, (task.attempts or 1) - 1))
            logger.warning(
                "任务失败，准备重试, task_id=%s, attempts=%s/%s, delay=%.2fs, error=%s",
                task.id,
                task.attempts,
                task.max_attempts,
                delay,
                message,
            )
            _dispatch(task.id, delay)
            return

        task.status = "failed"
        task.finished_at = datetime.utcnow()
        db.commit()
        logger.error(
            "任务最终失败, task_id=%s, type=%s, attempts=%s, retryable=%s, error=%s",
            task.id,
            task.type,
            task.attempts,
            retryable,
            message,
        )
    finally:
        db.close()


def get_task(db: Session, *, task_id: int, user: User) -> Task:
    task = db.get(Task, task_id)
    if task is None:
        raise AppError(30001, "任务不存在", 404)
    if task.merchant_id is not None:
        ensure_merchant_access(user, task.merchant_id)
    return task


def list_tasks(
    db: Session,
    *,
    merchant_id: int,
    status: str | None = None,
    limit: int = 200,
) -> list[Task]:
    query = db.query(Task).filter(Task.merchant_id == merchant_id)
    if status:
        query = query.filter(Task.status == status)
    return query.order_by(Task.id.desc()).limit(max(1, min(limit, 500))).all()
