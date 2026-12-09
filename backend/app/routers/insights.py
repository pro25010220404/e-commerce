from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Insight, Merchant, Product
from ..schemas import InsightAnalyzeRequest
from ..serializers import insight_dict
from ..services.ai import analyze_reviews

router = APIRouter(prefix="/api", tags=["insights"])


@router.get("/merchants/{merchant_id}/insights")
def list_insights(merchant_id: int, db: Session = Depends(get_db)):
    rows = (
        db.query(Insight)
        .filter(Insight.merchant_id == merchant_id)
        .order_by(Insight.kind, Insight.source_count.desc())
        .all()
    )
    return [insight_dict(i) for i in rows]


@router.post("/insights/analyze")
def analyze(payload: InsightAnalyzeRequest, db: Session = Depends(get_db)):
    merchant = db.get(Merchant, payload.merchant_id)
    if not merchant:
        raise HTTPException(404, "merchant not found")
    product = db.get(Product, payload.product_id) if payload.product_id else None
    generated = analyze_reviews(merchant, product)

    # Demo behavior: replace the merchant's insight set with the new run.
    db.query(Insight).filter(Insight.merchant_id == merchant.id).delete()
    rows = []
    for item in generated:
        row = Insight(
            merchant_id=merchant.id,
            product_id=product.id if product else None,
            kind=item["kind"],
            title=item["title"],
            detail=item["detail"],
            evidence=item["evidence"],
            confidence=item["confidence"],
            source_count=item["source_count"],
        )
        db.add(row)
        rows.append(row)
    db.commit()
    for row in rows:
        db.refresh(row)
    return {"count": len(rows), "items": [insight_dict(r) for r in rows]}
