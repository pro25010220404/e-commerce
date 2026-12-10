from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from ..core.context import get_client_ip, get_request_id
from ..core.errors import AppError
from ..core.permissions import ensure_merchant_access, require_roles
from ..core.security import get_current_user
from ..db import get_db
from ..models import Merchant, User
from ..schemas import SellingPointGenerateRequest, SellingPointUpdate
from ..serializers import selling_point_dict
from ..services.selling_points import (
    delete_selling_point,
    generate_selling_points,
    list_selling_points,
    update_selling_point,
)

router = APIRouter(tags=["selling-points"])


@router.post("/api/v1/selling-points/generate", summary="生成卖点卡")
def generate(
    payload: SellingPointGenerateRequest,
    request: Request,
    user: User = Depends(require_roles("operator", "editor")),
    db: Session = Depends(get_db),
):
    """基于评论、洞察与知识生成有证据的卖点卡。

    示例：{"merchant_id": 1, "product_id": 2}
    证据不足时返回 ``message=资料不足``，不会编造卖点。
    """
    ensure_merchant_access(user, payload.merchant_id)
    return generate_selling_points(
        db,
        merchant_id=payload.merchant_id,
        product_id=payload.product_id,
        user=user,
        request_id=get_request_id(),
        ip=get_client_ip(request),
    )


@router.get("/api/v1/merchants/{merchant_id}/selling-points", summary="卖点卡列表")
def list_items(
    merchant_id: int,
    product_id: int | None = Query(None, ge=1),
    include_deleted: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """按商家/商品查询卖点卡，默认只返回 active。"""
    ensure_merchant_access(user, merchant_id)
    if db.get(Merchant, merchant_id) is None:
        raise AppError(30001, "商家不存在", 404)
    rows = list_selling_points(
        db,
        merchant_id=merchant_id,
        product_id=product_id,
        include_deleted=include_deleted,
    )
    return [selling_point_dict(row) for row in rows]


@router.patch("/api/v1/selling-points/{selling_point_id}", summary="更新卖点卡")
def update(
    selling_point_id: int,
    payload: SellingPointUpdate,
    request: Request,
    user: User = Depends(require_roles("operator", "editor")),
    db: Session = Depends(get_db),
):
    """人工修正卖点卡字段。

    示例：{"point": "A 类母婴级面料", "persona": "新手妈妈"}
    """
    row = update_selling_point(
        db,
        selling_point_id=selling_point_id,
        data=payload.model_dump(exclude_unset=True),
        user=user,
        request_id=get_request_id(),
        ip=get_client_ip(request),
    )
    return selling_point_dict(row)


@router.delete("/api/v1/selling-points/{selling_point_id}", summary="删除卖点卡")
def delete(
    selling_point_id: int,
    request: Request,
    user: User = Depends(require_roles("operator", "editor")),
    db: Session = Depends(get_db),
):
    """软删除卖点卡（status=deleted），保留历史用于追溯。"""
    row = delete_selling_point(
        db,
        selling_point_id=selling_point_id,
        user=user,
        request_id=get_request_id(),
        ip=get_client_ip(request),
    )
    return selling_point_dict(row)
