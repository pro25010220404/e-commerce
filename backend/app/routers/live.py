from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Clip, LiveSession, Merchant, Product
from ..schemas import ClipStatusUpdate
from ..serializers import clip_dict, product_dict, session_dict
from ..services.ai import process_live_session

router = APIRouter(prefix="/api/live", tags=["live"])


@router.get("/sessions")
def list_sessions(merchant_id: int | None = None, db: Session = Depends(get_db)):
    q = db.query(LiveSession)
    if merchant_id:
        q = q.filter(LiveSession.merchant_id == merchant_id)
    sessions = q.order_by(LiveSession.started_at.desc()).all()
    merchants = {m.id: m.name for m in db.query(Merchant).all()}
    return [{**session_dict(s), "merchant_name": merchants.get(s.merchant_id, "")} for s in sessions]


@router.get("/sessions/{session_id}/clips")
def list_clips(session_id: int, db: Session = Depends(get_db)):
    session = db.get(LiveSession, session_id)
    if not session:
        raise HTTPException(404, "session not found")
    clips = db.query(Clip).filter(Clip.session_id == session_id).order_by(Clip.score.desc()).all()
    return [clip_dict(c) for c in clips]


@router.post("/sessions/{session_id}/process")
def process_session(session_id: int, db: Session = Depends(get_db)):
    session = db.get(LiveSession, session_id)
    if not session:
        raise HTTPException(404, "session not found")
    db.query(Clip).filter(Clip.session_id == session_id).delete()
    clips = process_live_session(session)
    rows = []
    for item in clips:
        row = Clip(
            session_id=session.id,
            start_ms=item["start_ms"],
            end_ms=item["end_ms"],
            score=item["score"],
            reason=item["reason"],
            status="candidate",
        )
        db.add(row)
        rows.append(row)
    session.status = "done"
    session.clip_count = len(rows)
    db.commit()
    for row in rows:
        db.refresh(row)
    return {"session": session_dict(session), "clips": [clip_dict(r) for r in rows]}


@router.get("/sessions/{session_id}/console")
def console(session_id: int, db: Session = Depends(get_db)):
    session = db.get(LiveSession, session_id)
    if not session:
        raise HTTPException(404, "session not found")
    merchant = db.get(Merchant, session.merchant_id)
    products = (
        db.query(Product)
        .filter(Product.merchant_id == session.merchant_id)
        .order_by(Product.id.asc())
        .all()
    )
    product_rows = []
    for idx, product in enumerate(products):
        row = product_dict(product)
        row["state"] = "讲解中" if idx == 0 else ("下一件" if idx <= 2 else "已过")
        row["sold"] = [18, 9, 6, 3, 2][idx] if idx < 5 else 1
        product_rows.append(row)

    current = product_rows[0] if product_rows else None
    next_products = [p for p in product_rows[1:3]]

    start = session.started_at
    trend = []
    for i in range(12):
        point = start + timedelta(minutes=i * 10)
        trend.append(
            {
                "t": point.strftime("%H:%M"),
                "online": 640 + i * 58 + (i % 3) * 40,
                "clicks": 80 + i * 26,
            }
        )

    clips = (
        db.query(Clip)
        .filter(Clip.session_id == session.id)
        .order_by(Clip.score.desc())
        .limit(3)
        .all()
    )

    return {
        "session": {**session_dict(session), "merchant_name": merchant.name if merchant else ""},
        "metrics": {
            "online": 1284,
            "avg_stay_s": 138,
            "clicks": 386,
            "orders": 42,
            "gmv": 12558,
            "violations": 1,
            "elapsed_s": 4520,
        },
        "current_product": current,
        "next_products": next_products,
        "products": product_rows,
        "trend": trend,
        "chat": [
            {"user": "小鹿", "text": "1.5m 的床能铺吗？", "type": "question"},
            {"user": "阿哲", "text": "这个会掉色吗", "type": "question"},
            {"user": "momo", "text": "刚拍了 299 的，坐等发货", "type": "normal"},
            {"user": "北北", "text": "有 2m 的吗？", "type": "question"},
            {"user": "小满", "text": "直播间比店里便宜吗", "type": "question"},
        ],
        "alerts": [
            {"level": "high", "text": "检测到极限词「最好」，建议改为「更柔软」", "time": "00:42:18"},
            {"level": "medium", "text": "当前商品库存低于 30%，注意逼单节奏", "time": "00:51:06"},
        ],
        "tips": [
            {"label": "当前应讲", "text": "60 支长绒棉的洗后对比，先讲手感再讲价格"},
            {"label": "异议应答", "text": "1.5m 床选 1.5m 规格，被套 200×230，床单 245×250"},
            {"label": "节奏提示", "text": "在线人数上涨，适合上 299 引流款，停留超过 90 秒"},
        ],
        "clips": [clip_dict(c) for c in clips],
    }


@router.patch("/clips/{clip_id}")
def update_clip(clip_id: int, payload: ClipStatusUpdate, db: Session = Depends(get_db)):
    clip = db.get(Clip, clip_id)
    if not clip:
        raise HTTPException(404, "clip not found")
    if payload.status not in {"candidate", "approved", "rejected"}:
        raise HTTPException(400, "invalid status")
    clip.status = payload.status
    db.commit()
    db.refresh(clip)
    return clip_dict(clip)
