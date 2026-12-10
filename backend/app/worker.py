"""Celery worker 骨架（仅在 ``TASK_BACKEND=celery`` 时启用）。

生产使用前安装并启动::

    pip install "celery[redis]"
    TASK_BACKEND=celery celery -A app.worker.celery_app worker -l info

任务函数只做转调，真正的状态机、重试与审计都在 ``app/services/tasks.py``，
保证 local 与 celery 两种后端行为一致。
"""
from __future__ import annotations

import logging

from .core.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

try:  # Celery 是可选依赖，local 后端无需安装
    from celery import Celery
except ImportError:  # pragma: no cover - 依赖缺失只在 celery 后端报错
    Celery = None  # type: ignore[assignment]


def _build_app():
    if Celery is None:
        raise RuntimeError(
            "TASK_BACKEND=celery 但未安装 celery，请先执行 pip install 'celery[redis]'"
        )

    app = Celery(
        "yanxuan",
        broker=settings.celery_broker_url,
        backend=settings.celery_result_backend,
    )
    app.conf.update(
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        timezone="UTC",
        enable_utc=True,
        task_default_queue="yanxuan",
        task_acks_late=True,
        worker_prefetch_multiplier=1,
    )

    @app.task(name="app.worker.run_task", bind=True, max_retries=0)
    def run_task(self, task_id: int) -> None:
        """执行一次任务尝试；重试由任务处理器内部重新投递。"""
        from .services.tasks import run_task_by_id

        run_task_by_id(int(task_id))

    return app


celery_app = _build_app() if settings.task_backend == "celery" else None
