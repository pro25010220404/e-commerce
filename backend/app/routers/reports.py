from datetime import datetime, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Content, LiveSession, Merchant, MetricSnapshot
from ..serializers import content_dict
from ..services.ai import weekly_summary

router = APIRouter(prefix="/api/reports", tags=["reports"])


@router.get("/weekly")
def weekly(merchant_id: int | None = None, db: Session = Depends(get_db)):
    cutoff = datetime.utcnow() - timedelta(days=6)
    q = db.query(MetricSnapshot).filter(
        MetricSnapshot.content_id.is_(None),
        MetricSnapshot.captured_at >= cutoff,
    )
    if merchant_id:
        q = q.filter(MetricSnapshot.merchant_id == merchant_id)
    snaps = q.all()

    metrics = {
        "plays": sum(s.plays for s in snaps),
        "likes": sum(s.likes for s in snaps),
        "followers": sum(s.followers_delta for s in snaps),
        "orders": sum(s.orders for s in snaps),
        "gmv": round(sum(s.gmv for s in snaps), 2),
    }

    content_q = db.query(Content)
    if merchant_id:
        content_q = content_q.filter(Content.merchant_id == merchant_id)
    contents = content_q.all()
    metrics["contents"] = len(contents)

    session_q = db.query(LiveSession)
    if merchant_id:
        session_q = session_q.filter(LiveSession.merchant_id == merchant_id)
    metrics["sessions"] = session_q.count()

    merchants = db.query(Merchant).all()
    by_merchant = []
    for m in merchants:
        if merchant_id and m.id != merchant_id:
            continue
        rows = [s for s in snaps if s.merchant_id == m.id]
        by_merchant.append(
            {
                "id": m.id,
                "name": m.name,
                "gmv": round(sum(r.gmv for r in rows), 2),
                "plays": sum(r.plays for r in rows),
                "orders": sum(r.orders for r in rows),
            }
        )

    top_q = (
        db.query(Content, func.sum(MetricSnapshot.plays).label("plays"), func.sum(MetricSnapshot.gmv).label("gmv"))
        .join(MetricSnapshot, MetricSnapshot.content_id == Content.id)
        .filter(Content.status == "published")
    )
    if merchant_id:
        top_q = top_q.filter(Content.merchant_id == merchant_id)
    top_rows = (
        top_q.group_by(Content.id)
        .order_by(func.sum(MetricSnapshot.plays).desc())
        .limit(5)
        .all()
    )
    merchant_names = {m.id: m.name for m in merchants}
    top_contents = [
        {
            **content_dict(c),
            "merchant_name": merchant_names.get(c.merchant_id, ""),
            "plays": int(plays or 0),
            "gmv": round(gmv_value or 0, 2),
        }
        for c, plays, gmv_value in top_rows
        if not merchant_id or c.merchant_id == merchant_id
    ]

    name = "全部商家"
    if merchant_id:
        m = db.get(Merchant, merchant_id)
        name = m.name if m else "商家"
    summary = weekly_summary(name, metrics)

    return {
        "period": {
            "start": cutoff.strftime("%Y-%m-%d"),
            "end": datetime.utcnow().strftime("%Y-%m-%d"),
        },
        "metrics": metrics,
        "by_merchant": by_merchant,
        "top_contents": top_contents,
        "summary": summary["summary"],
        "next_actions": summary["next_actions"],
    }
