import json
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..core.audit import record
from ..core.context import get_client_ip, get_request_id
from ..core.permissions import ensure_merchant_access, require_roles
from ..core.security import get_current_user
from ..db import get_db
from ..models import Content, Merchant, Product, User
from ..schemas import (
    ContentCreate,
    ContentFeedbackRequest,
    ContentSaveRequest,
    ContentScriptUpdate,
    ContentStatusUpdate,
    ScriptGenerateRequest,
)
from ..serializers import content_dict, product_dict
from ..services.ai import generate_scripts
from ..services.compliance import assert_content_ready
from ..services.scripts import (
    generate_script_variants,
    save_content,
    submit_feedback,
    update_content_script,
    update_content_status,
)
from ..services.scripts import (
    get_content as get_content_service,
)
from ..services.scripts import (
    list_contents as list_contents_service,
)
from ..services.tasks import enqueue

router = APIRouter(prefix="/api/contents", tags=["旧版接口·内容"], include_in_schema=False)


@router.get("", summary="内容列表（旧版）")
def list_contents(
    merchant_id: int | None = None,
    status: str | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if merchant_id is not None:
        ensure_merchant_access(user, merchant_id)
    q = db.query(Content)
    if merchant_id:
        q = q.filter(Content.merchant_id == merchant_id)
    if status:
        q = q.filter(Content.status == status)
    rows = q.order_by(Content.created_at.desc()).all()
    merchants = {m.id: m.name for m in db.query(Merchant).all()}
    return [{**content_dict(c), "merchant_name": merchants.get(c.merchant_id, "")} for c in rows]


@router.post("/generate", summary="AI 生成脚本（旧版）")
def generate(
    payload: ScriptGenerateRequest,
    user: User = Depends(require_roles("editor")),
    db: Session = Depends(get_db),
):
    ensure_merchant_access(user, payload.merchant_id)
    merchant = db.get(Merchant, payload.merchant_id)
    if not merchant:
        raise HTTPException(404, "merchant not found")
    product = db.get(Product, payload.product_id) if payload.product_id else None
    if not product:
        product = db.query(Product).filter(Product.merchant_id == merchant.id).first()
    if not product:
        raise HTTPException(400, "merchant has no product")
    variants = generate_scripts(merchant, product, payload.objective, payload.tone, payload.duration)
    return {
        "merchant": {"id": merchant.id, "name": merchant.name},
        "product": product_dict(product),
        "variants": variants,
    }


@router.post("", summary="新建内容（旧版）")
def create_content(
    payload: ContentCreate,
    request: Request,
    user: User = Depends(require_roles("editor")),
    db: Session = Depends(get_db),
):
    ensure_merchant_access(user, payload.merchant_id)
    merchant = db.get(Merchant, payload.merchant_id)
    if not merchant:
        raise HTTPException(404, "merchant not found")
    content = Content(
        merchant_id=payload.merchant_id,
        product_id=payload.product_id,
        title=payload.title,
        content_type="video",
        hook=payload.hook,
        status="review",
        script_json=json.dumps(payload.script, ensure_ascii=False),
        evidence=json.dumps(payload.evidence, ensure_ascii=False),
        confidence=payload.confidence,
        ai_generated=payload.ai_generated,
        cost_cents=payload.cost_cents,
    )
    db.add(content)
    db.flush()
    record(
        db,
        user,
        "CREATE",
        "content",
        content.id,
        after=content_dict(content),
        request_id=get_request_id(),
        ip=get_client_ip(request),
    )
    db.commit()
    db.refresh(content)
    return content_dict(content)


@router.get("/{content_id}", summary="内容详情（旧版）")
def get_content(
    content_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    content = db.get(Content, content_id)
    if not content:
        raise HTTPException(404, "content not found")
    ensure_merchant_access(user, content.merchant_id)
    return content_dict(content)


@router.patch("/{content_id}/status", summary="内容状态流转（旧版）")
def update_status(
    content_id: int,
    payload: ContentStatusUpdate,
    request: Request,
    user: User = Depends(require_roles("editor")),
    db: Session = Depends(get_db),
):
    content = db.get(Content, content_id)
    if not content:
        raise HTTPException(404, "content not found")
    ensure_merchant_access(user, content.merchant_id)
    allowed = {"draft", "review", "ready", "published"}
    if payload.status not in allowed:
        raise HTTPException(400, "invalid status")
    before = {"status": content.status}
    if payload.status == "ready":
        # ready 是发布前闸门：重新质检当前内容，P0 未解决时返回 409 与风险列表
        assert_content_ready(
            db,
            content=content,
            user=user,
            request_id=get_request_id(),
            ip=get_client_ip(request),
        )
    content.status = payload.status
    if payload.status == "published":
        content.published_at = datetime.utcnow()
    record(
        db,
        user,
        "UPDATE",
        "content",
        content.id,
        before=before,
        after={"status": content.status},
        request_id=get_request_id(),
        ip=get_client_ip(request),
    )
    db.commit()
    db.refresh(content)
    return content_dict(content)


# ============================================================
# /api/v1：保留旧接口，新能力只增不改
# ============================================================

v1_router = APIRouter(tags=["内容管理"])


@v1_router.post("/api/v1/contents/generate", summary="生成 3 版脚本")
def generate_v1(
    payload: ScriptGenerateRequest,
    request: Request,
    user: User = Depends(require_roles("editor")),
    db: Session = Depends(get_db),
):
    """生成 3 版结构化脚本，返回结构与旧接口一致并附加追溯字段。

    示例：{"merchant_id": 1, "product_id": 2, "objective": "卖点种草",
           "tone": "真实、克制、不夸张", "duration": 30}
    """
    ensure_merchant_access(user, payload.merchant_id)
    return generate_script_variants(
        db,
        merchant_id=payload.merchant_id,
        product_id=payload.product_id,
        objective=payload.objective,
        tone=payload.tone,
        duration=payload.duration,
        user=user,
        request_id=get_request_id(),
        ip=get_client_ip(request),
    )


@v1_router.post("/api/v1/contents", summary="保存采纳的脚本")
def save_content_v1(
    payload: ContentSaveRequest,
    request: Request,
    user: User = Depends(require_roles("editor")),
    db: Session = Depends(get_db),
):
    """保存选中的脚本，status=review，并写审计。

    示例：{"merchant_id": 1, "product_id": 2, "variant": {...}}
    """
    ensure_merchant_access(user, payload.merchant_id)
    content = save_content(
        db,
        merchant_id=payload.merchant_id,
        product_id=payload.product_id,
        title=payload.title,
        content_type=payload.content_type,
        variant=payload.variant,
        user=user,
        request_id=get_request_id(),
        ip=get_client_ip(request),
    )
    return content_dict(content)


@v1_router.get("/api/v1/contents", summary="内容列表")
def list_contents_v1(
    merchant_id: int | None = None,
    status: str | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """按商家与状态筛选内容。"""
    if merchant_id is not None:
        ensure_merchant_access(user, merchant_id)
    rows = list_contents_service(db, merchant_id=merchant_id, status=status)
    merchant_ids = {content.merchant_id for content in rows}
    merchants = (
        {
            row.id: row.name
            for row in db.query(Merchant).filter(Merchant.id.in_(merchant_ids))
        }
        if merchant_ids
        else {}
    )
    return [
        {**content_dict(content), "merchant_name": merchants.get(content.merchant_id, "")}
        for content in rows
    ]


@v1_router.get("/api/v1/contents/{content_id}", summary="内容详情")
def get_content_v1(
    content_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """查看内容详情，包含 QC 与 AI 追溯字段。"""
    return content_dict(get_content_service(db, content_id=content_id, user=user))


@v1_router.patch("/api/v1/contents/{content_id}/script", summary="人工修改脚本")
def update_script_v1(
    content_id: int,
    payload: ContentScriptUpdate,
    request: Request,
    user: User = Depends(require_roles("editor")),
    db: Session = Depends(get_db),
):
    """保存人工修改并计算 human_edit_ratio；已 ready/发布内容退回 review。"""
    content = update_content_script(
        db,
        content_id=content_id,
        script=payload.script,
        title=payload.title,
        hook=payload.hook,
        user=user,
        request_id=get_request_id(),
        ip=get_client_ip(request),
    )
    return content_dict(content)


@v1_router.patch("/api/v1/contents/{content_id}/status", summary="内容状态流转")
def update_status_v1(
    content_id: int,
    payload: ContentStatusUpdate,
    request: Request,
    user: User = Depends(require_roles("editor")),
    db: Session = Depends(get_db),
):
    """draft/review/ready/published；ready 前重新质检，P0 返回 409。"""
    content = update_content_status(
        db,
        content_id=content_id,
        status=payload.status,
        user=user,
        request_id=get_request_id(),
        ip=get_client_ip(request),
    )
    return content_dict(content)


@v1_router.post(
    "/api/v1/contents/{content_id}/produce",
    status_code=202,
    summary="内容成片任务",
)
def produce_v1(
    content_id: int,
    request: Request,
    user: User = Depends(require_roles("editor")),
    db: Session = Depends(get_db),
):
    """异步生成封面、配音与成片占位资产，返回 202 与任务 ID。

    随后轮询 `GET /api/v1/tasks/{task_id}` 获取状态与 `asset_urls`。
    """
    content = get_content_service(db, content_id=content_id, user=user)
    task = enqueue(
        db,
        "media_produce",
        {"content_id": content.id},
        content.merchant_id,
        user,
        request_id=get_request_id(),
        ip=get_client_ip(request),
    )
    return {
        "task_id": task.id,
        "task_status": task.status,
        "content_id": content.id,
    }


@v1_router.post("/api/v1/contents/{content_id}/feedback", summary="脚本采纳/拒绝")
def feedback_v1(
    content_id: int,
    payload: ContentFeedbackRequest,
    request: Request,
    user: User = Depends(require_roles("editor")),
    db: Session = Depends(get_db),
):
    """记录采纳或拒绝样本；拒绝必须写原因，样本写入 ai_samples。

    示例：{"accepted": false, "reason": "钩子与目标人群不匹配"}
    """
    return submit_feedback(
        db,
        content_id=content_id,
        accepted=payload.accepted,
        reason=payload.reason,
        user=user,
        request_id=get_request_id(),
        ip=get_client_ip(request),
    )
