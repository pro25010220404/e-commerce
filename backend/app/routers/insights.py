from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from ..core.context import get_client_ip, get_request_id
from ..core.errors import AppError
from ..core.permissions import ensure_merchant_access, require_roles
from ..core.security import get_current_user
from ..db import get_db
from ..models import Insight, User
from ..schemas import InsightAnalyzeRequest, InsightUpdateRequest
from ..serializers import insight_dict
from ..services.insights import INSIGHT_KINDS, analyze_merchant_insights, update_insight

router = APIRouter(prefix="/api", tags=["经营洞察"])


@router.get("/merchants/{merchant_id}/insights", summary="商家洞察列表（旧版）", include_in_schema=False)
def list_insights(
    merchant_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ensure_merchant_access(user, merchant_id)
    rows = (
        db.query(Insight)
        .filter(Insight.merchant_id == merchant_id)
        .order_by(Insight.kind, Insight.source_count.desc())
        .all()
    )
    return [insight_dict(i) for i in rows]


@router.get("/v1/merchants/{merchant_id}/insights", summary="商家洞察列表")
def list_insights_v1(
    merchant_id: int,
    kind: str | None = None,
    product_id: int | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """按类型与商品筛选商家洞察。"""
    ensure_merchant_access(user, merchant_id)
    if kind is not None and kind not in INSIGHT_KINDS:
        raise AppError(10001, f"不支持的洞察类型：{kind}", 400)
    query = db.query(Insight).filter(Insight.merchant_id == merchant_id)
    if kind is not None:
        query = query.filter(Insight.kind == kind)
    if product_id is not None:
        query = query.filter(Insight.product_id == product_id)
    rows = query.order_by(Insight.kind, Insight.source_count.desc(), Insight.id).all()
    items = [insight_dict(row) for row in rows]
    return {"total": len(items), "items": items}


@router.post("/v1/insights/analyze", summary="评论洞察分析")
def analyze_v1(
    payload: InsightAnalyzeRequest,
    request: Request,
    user: User = Depends(require_roles("operator", "editor")),
    db: Session = Depends(get_db),
):
    """同步分析评论：清洗 -> 方面抽取 -> 聚类 -> 归纳 -> 原话校验 -> 入库。

    有效评论少于 5 条时返回 422「资料不足：有效评论少于 5 条」。
    示例：{"merchant_id": 1, "product_id": null}
    """
    ensure_merchant_access(user, payload.merchant_id)
    return analyze_merchant_insights(
        db,
        user=user,
        merchant_id=payload.merchant_id,
        product_id=payload.product_id,
        request_id=get_request_id(),
        ip=get_client_ip(request),
    )


@router.post("/insights/analyze", summary="评论洞察分析（旧版）", include_in_schema=False)
def analyze_legacy(
    payload: InsightAnalyzeRequest,
    request: Request,
    user: User = Depends(require_roles("operator", "editor")),
    db: Session = Depends(get_db),
):
    """旧版洞察分析接口，保持 {count, items} 响应结构。"""
    ensure_merchant_access(user, payload.merchant_id)
    result = analyze_merchant_insights(
        db,
        user=user,
        merchant_id=payload.merchant_id,
        product_id=payload.product_id,
        request_id=get_request_id(),
        ip=get_client_ip(request),
    )
    return {"count": result["count"], "items": result["items"]}


@router.patch("/v1/insights/{insight_id}", summary="编辑/合并/拆分洞察")
def patch_insight(
    insight_id: int,
    payload: InsightUpdateRequest,
    request: Request,
    user: User = Depends(require_roles("operator", "editor")),
    db: Session = Depends(get_db),
):
    """人工修正洞察：edit 改字段，merge 合并同类型洞察，split 拆成多条。"""
    insight = db.get(Insight, insight_id)
    if insight is None:
        raise AppError(30001, "洞察不存在", 404)
    ensure_merchant_access(user, insight.merchant_id)
    updated = update_insight(
        db,
        insight=insight,
        user=user,
        data=payload.model_dump(exclude_unset=True),
        request_id=get_request_id(),
        ip=get_client_ip(request),
    )
    return insight_dict(updated)
