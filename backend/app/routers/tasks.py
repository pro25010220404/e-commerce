from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..core.permissions import ensure_merchant_access
from ..core.security import get_current_user
from ..db import get_db
from ..models import User
from ..serializers import task_dict
from ..services.tasks import get_task, list_tasks

router = APIRouter(prefix="/api/v1/tasks", tags=["tasks"])


@router.get("", summary="任务列表")
def list_tasks_api(
    merchant_id: int = Query(..., ge=1, description="商家 ID"),
    status: str | None = Query(None, description="queued/running/succeeded/failed"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """按商家与状态查询异步任务。

    示例：`GET /api/v1/tasks?merchant_id=1&status=succeeded`
    """
    ensure_merchant_access(user, merchant_id)
    rows = list_tasks(db, merchant_id=merchant_id, status=status)
    return [task_dict(row) for row in rows]


@router.get("/{task_id}", summary="任务详情")
def get_task_api(
    task_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """轮询任务状态；成功后 ``result`` 带产出，失败后 ``error`` 带原因。"""
    return task_dict(get_task(db, task_id=task_id, user=user))
