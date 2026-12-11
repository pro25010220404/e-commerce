from datetime import datetime, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..core.security import get_current_user
from ..db import get_db
from ..models import Clip, Content, Insight, Merchant, MetricSnapshot, User
from ..serializers import content_dict, merchant_dict

router = APIRouter(prefix="/api", tags=["旧版接口·工作台"], include_in_schema=False)


@router.get("/dashboard", summary="工作台概览（旧版）")
def dashboard(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    merchants = db.query(Merchant).all()
    contents = db.query(Content).all()
    clips = db.query(Clip).all()

    gmv = sum(m.gmv_month for m in merchants)
    avg_score = round(sum(merchant_dict(m)["score"] for m in merchants) / len(merchants)) if merchants else 0
    published = [c for c in contents if c.status == "published"]
    ai_cost = round(sum(c.cost_cents for c in contents) / 100, 2)

    kpis = [
        {"label": "在营商家", "value": len([m for m in merchants if m.status != "paused"]), "unit": "家", "note": "首期 3 家试点"},
        {"label": "本月 GMV", "value": round(gmv / 10000, 1), "unit": "万", "note": "近 30 天累计"},
        {"label": "内容资产", "value": len(contents), "unit": "条", "note": f"已发布 {len(published)} 条"},
        {"label": "直播切片", "value": len(clips), "unit": "条", "note": "待复看与发布"},
        {"label": "平均诊断分", "value": avg_score, "unit": "分", "note": "五维加权"},
        {"label": "AI 成本", "value": ai_cost, "unit": "元", "note": "内容生成累计"},
    ]

    cutoff = datetime.utcnow() - timedelta(days=6)
    snaps = (
        db.query(MetricSnapshot)
        .filter(MetricSnapshot.content_id.is_(None), MetricSnapshot.captured_at >= cutoff)
        .all()
    )
    by_date: dict[str, dict[str, float]] = {}
    for i in range(7):
        key = (cutoff + timedelta(days=i)).strftime("%m-%d")
        by_date[key] = {"date": key, "gmv": 0, "plays": 0}
    for s in snaps:
        key = s.captured_at.strftime("%m-%d")
        if key in by_date:
            by_date[key]["gmv"] += s.gmv
            by_date[key]["plays"] += s.plays
    weekly = list(by_date.values())

    top_rows = (
        db.query(Content, func.sum(MetricSnapshot.plays).label("plays"), func.sum(MetricSnapshot.gmv).label("gmv"))
        .join(MetricSnapshot, MetricSnapshot.content_id == Content.id)
        .filter(Content.status == "published")
        .group_by(Content.id)
        .order_by(func.sum(MetricSnapshot.plays).desc())
        .limit(5)
        .all()
    )
    merchants_by_id = {m.id: m for m in merchants}
    top_contents = [
        {
            **content_dict(c),
            "merchant_name": merchants_by_id.get(c.merchant_id).name if merchants_by_id.get(c.merchant_id) else "",
            "plays": int(plays or 0),
            "gmv": round(gmv_value or 0, 2),
        }
        for c, plays, gmv_value in top_rows
    ]

    status_labels = {
        "draft": "草稿",
        "review": "待审",
        "ready": "待发布",
        "published": "已发布",
    }
    pipeline = []
    for status, label in status_labels.items():
        pipeline.append({"status": status, "label": label, "count": len([c for c in contents if c.status == status])})

    recent = sorted(contents, key=lambda c: c.created_at, reverse=True)[:6]
    activity = [
        {
            "id": c.id,
            "title": c.title,
            "merchant": merchants_by_id.get(c.merchant_id).name if merchants_by_id.get(c.merchant_id) else "",
            "status": c.status,
            "confidence": c.confidence,
            "created_at": c.created_at.isoformat() if c.created_at else None,
        }
        for c in recent
    ]

    insight_count = db.query(Insight).count()
    return {
        "kpis": kpis,
        "weekly": weekly,
        "top_contents": top_contents,
        "pipeline": pipeline,
        "activity": activity,
        "meta": {
            "insight_count": insight_count,
            "content_count": len(contents),
            "merchant_count": len(merchants),
            "model": "mock-script-v1",
        },
    }
