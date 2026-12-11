from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..core.context import get_client_ip, get_request_id
from ..core.permissions import ensure_merchant_access, require_roles
from ..core.security import get_current_user
from ..db import get_db
from ..models import Content, LiveSession, Merchant, MetricSnapshot, User
from ..schemas import WeeklyReportGenerate
from ..serializers import content_dict
from ..services.ai import weekly_summary
from ..services.reports import generate_weekly_report, get_weekly_report

router = APIRouter(prefix="/api/reports", tags=["旧版接口·周报"], include_in_schema=False)
v1_router = APIRouter(tags=["周报"])


@router.get("/weekly", summary="周报（旧版）")
def weekly(
    merchant_id: int | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if merchant_id is not None:
        ensure_merchant_access(user, merchant_id)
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


# ============================================================
# /api/v1/reports/*：新接口；旧 /api/reports/weekly 保持不变
# ============================================================


@v1_router.get("/api/v1/reports/weekly", summary="读取周报")
def weekly_v1(
    merchant_id: int = Query(..., ge=1, description="商家 ID，必填"),
    week_start: date | None = Query(None, description="任意一天，服务端归一到周一"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """优先返回已保存周报；没有保存记录时返回实时计算的预览，不写库。

    请求示例：GET /api/v1/reports/weekly?merchant_id=1&week_start=2026-12-07
    """
    return get_weekly_report(
        db,
        merchant_id=merchant_id,
        week_start=week_start,
        user=user,
    )


@v1_router.post("/api/v1/reports/weekly/generate", summary="生成并保存周报")
def generate_weekly_v1(
    payload: WeeklyReportGenerate,
    request: Request,
    user: User = Depends(require_roles("operator", "editor")),
    db: Session = Depends(get_db),
):
    """先算好全部数字，再让 LLM 只基于这些数字写总结，最后写 Report(type=weekly)。

    请求示例：{"merchant_id": 1, "week_start": "2026-12-07"}
    """
    return generate_weekly_report(
        db,
        merchant_id=payload.merchant_id,
        week_start=payload.week_start,
        user=user,
        request_id=get_request_id(),
        ip=get_client_ip(request),
    )
