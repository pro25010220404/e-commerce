from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..core.audit import record
from ..core.context import get_client_ip, get_request_id
from ..core.permissions import ensure_merchant_access, require_roles
from ..core.security import get_current_user
from ..db import get_db
from ..models import Content, Insight, Merchant, MetricSnapshot, Product, User
from ..schemas import MerchantCreate
from ..serializers import content_dict, insight_dict, merchant_dict, product_dict
from ..services.ai import diagnose_merchant

router = APIRouter(prefix="/api/merchants", tags=["旧版接口·商家"], include_in_schema=False)


@router.get("", summary="商家列表（旧版）")
def list_merchants(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    merchants = db.query(Merchant).order_by(Merchant.id).all()
    result = []
    for m in merchants:
        data = merchant_dict(m)
        data["content_count"] = db.query(Content).filter(Content.merchant_id == m.id).count()
        data["product_count"] = db.query(Product).filter(Product.merchant_id == m.id).count()
        result.append(data)
    return result


@router.post("", summary="新建商家（旧版）")
def create_merchant(
    payload: MerchantCreate,
    request: Request,
    user: User = Depends(require_roles("operator")),
    db: Session = Depends(get_db),
):
    merchant = Merchant(
        name=payload.name,
        category=payload.category,
        city=payload.city,
        contact=payload.contact,
        store_url=payload.store_url,
        score_content=60,
        score_product=60,
        score_conversion=55,
        score_fulfillment=70,
        score_compliance=70,
        status="pilot",
    )
    db.add(merchant)
    db.flush()
    record(
        db,
        user,
        "CREATE",
        "merchant",
        merchant.id,
        after=merchant_dict(merchant),
        request_id=get_request_id(),
        ip=get_client_ip(request),
    )
    db.commit()
    db.refresh(merchant)
    return merchant_dict(merchant)


@router.get("/{merchant_id}", summary="商家详情（旧版）")
def get_merchant(
    merchant_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ensure_merchant_access(user, merchant_id)
    merchant = db.get(Merchant, merchant_id)
    if not merchant:
        raise HTTPException(404, "merchant not found")
    products = db.query(Product).filter(Product.merchant_id == merchant_id).all()
    insights = (
        db.query(Insight)
        .filter(Insight.merchant_id == merchant_id)
        .order_by(Insight.source_count.desc())
        .all()
    )
    contents = (
        db.query(Content)
        .filter(Content.merchant_id == merchant_id)
        .order_by(Content.created_at.desc())
        .all()
    )
    cutoff = datetime.utcnow() - timedelta(days=6)
    snaps = (
        db.query(MetricSnapshot)
        .filter(MetricSnapshot.merchant_id == merchant_id, MetricSnapshot.content_id.is_(None), MetricSnapshot.captured_at >= cutoff)
        .all()
    )
    by_date: dict[str, dict] = {}
    for i in range(7):
        key = (cutoff + timedelta(days=i)).strftime("%m-%d")
        by_date[key] = {"date": key, "gmv": 0, "plays": 0}
    for s in snaps:
        key = s.captured_at.strftime("%m-%d")
        if key in by_date:
            by_date[key]["gmv"] += s.gmv
            by_date[key]["plays"] += s.plays

    data = merchant_dict(merchant)
    data["products"] = [product_dict(p) for p in products]
    data["insights"] = [insight_dict(i) for i in insights]
    data["contents"] = [content_dict(c) for c in contents]
    data["weekly"] = list(by_date.values())
    return data


@router.post("/{merchant_id}/diagnose", summary="商家诊断（旧版）")
def diagnose(
    merchant_id: int,
    user: User = Depends(require_roles("operator")),
    db: Session = Depends(get_db),
):
    ensure_merchant_access(user, merchant_id)
    merchant = db.get(Merchant, merchant_id)
    if not merchant:
        raise HTTPException(404, "merchant not found")
    return diagnose_merchant(merchant)
