from fastapi import APIRouter, Depends, Header, Query, Request
from sqlalchemy.orm import Session

from ..core.context import get_client_ip, get_request_id
from ..core.permissions import require_roles
from ..core.security import get_current_user
from ..db import get_db
from ..models import User
from ..schemas import PublishTaskCreate, PublishTaskUpdate
from ..serializers import publish_task_dict
from ..services import publish as publish_service

router = APIRouter(prefix="/api/v1/publish/tasks", tags=["publish"])


@router.post("", summary="创建发布任务（幂等）")
def create_publish_task(
    payload: PublishTaskCreate,
    request: Request,
    idempotency_key: str | None = Header(
        None, alias="Idempotency-Key", description="相同 key 重复请求返回同一任务"
    ),
    user: User = Depends(require_roles("editor", "operator")),
    db: Session = Depends(get_db),
):
    """发布前校验内容 ready、QC 通过且 AI 标识文案存在。

    示例：`{"content_id": 12, "account": "棉序家居官方号", "mode": "L1",
    "scheduled_at": "2026-12-11T10:00:00Z", "ai_label_text": "本内容由 AI 辅助生成"}`
    """
    task, _created = publish_service.create_publish_task(
        db,
        content_id=payload.content_id,
        account=payload.account,
        mode=payload.mode,
        scheduled_at=payload.scheduled_at,
        ai_label_text=payload.ai_label_text,
        idempotency_key=idempotency_key,
        user=user,
        request_id=get_request_id(),
        ip=get_client_ip(request),
    )
    return publish_task_dict(task)


@router.get("", summary="发布任务列表")
def list_publish_tasks(
    merchant_id: int = Query(..., ge=1, description="商家 ID"),
    status: str | None = Query(None, description="pending/running/succeeded/failed"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """按商家与状态查询发布任务。"""
    rows = publish_service.list_publish_tasks(
        db,
        merchant_id=merchant_id,
        status=status,
        user=user,
    )
    return [publish_task_dict(row) for row in rows]


@router.patch("/{publish_task_id}", summary="回填发布结果")
def update_publish_task(
    publish_task_id: int,
    payload: PublishTaskUpdate,
    request: Request,
    user: User = Depends(require_roles("editor", "operator")),
    db: Session = Depends(get_db),
):
    """回填 platform_video_id、filing_id、published_at 与 status。

    status=succeeded 时内容同步转为 published。
    """
    task = publish_service.update_publish_task(
        db,
        publish_task_id=publish_task_id,
        data=payload.model_dump(exclude_unset=True),
        user=user,
        request_id=get_request_id(),
        ip=get_client_ip(request),
    )
    return publish_task_dict(task)
