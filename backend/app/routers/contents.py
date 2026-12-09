import json
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Content, Merchant, Product
from ..schemas import ContentCreate, ContentStatusUpdate, ScriptGenerateRequest
from ..serializers import content_dict, product_dict
from ..services.ai import generate_scripts

router = APIRouter(prefix="/api/contents", tags=["contents"])


@router.get("")
def list_contents(merchant_id: int | None = None, status: str | None = None, db: Session = Depends(get_db)):
    q = db.query(Content)
    if merchant_id:
        q = q.filter(Content.merchant_id == merchant_id)
    if status:
        q = q.filter(Content.status == status)
    rows = q.order_by(Content.created_at.desc()).all()
    merchants = {m.id: m.name for m in db.query(Merchant).all()}
    return [{**content_dict(c), "merchant_name": merchants.get(c.merchant_id, "")} for c in rows]


@router.post("/generate")
def generate(payload: ScriptGenerateRequest, db: Session = Depends(get_db)):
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


@router.post("")
def create_content(payload: ContentCreate, db: Session = Depends(get_db)):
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
    db.commit()
    db.refresh(content)
    return content_dict(content)


@router.get("/{content_id}")
def get_content(content_id: int, db: Session = Depends(get_db)):
    content = db.get(Content, content_id)
    if not content:
        raise HTTPException(404, "content not found")
    return content_dict(content)


@router.patch("/{content_id}/status")
def update_status(content_id: int, payload: ContentStatusUpdate, db: Session = Depends(get_db)):
    content = db.get(Content, content_id)
    if not content:
        raise HTTPException(404, "content not found")
    allowed = {"draft", "review", "ready", "published"}
    if payload.status not in allowed:
        raise HTTPException(400, "invalid status")
    content.status = payload.status
    if payload.status == "published":
        content.published_at = datetime.utcnow()
    db.commit()
    db.refresh(content)
    return content_dict(content)
