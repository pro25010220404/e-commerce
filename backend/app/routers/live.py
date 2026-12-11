from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..core.audit import record
from ..core.context import get_client_ip, get_request_id
from ..core.permissions import ensure_merchant_access, require_roles
from ..core.security import get_current_user
from ..db import get_db
from ..models import Clip, LiveSession, Merchant, Product, User
from ..schemas import ClipReviewRequest, ClipStatusUpdate, LiveSessionCreate
from ..serializers import clip_dict, content_dict, product_dict, session_dict
from ..services.ai import process_live_session
from ..services.clips import (
    clip_to_content,
    create_live_session,
    get_live_session,
    list_live_sessions,
    list_session_clips,
    review_clip,
)
from ..services.tasks import enqueue

router = APIRouter(prefix="/api/live", tags=["旧版接口·直播"], include_in_schema=False)
v1_router = APIRouter(tags=["直播切片"])

LIVE_ROLES = ("clipper", "operator", "editor")


@router.get("/sessions", summary="直播场次列表（旧版）")
def list_sessions(
    merchant_id: int | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if merchant_id is not None:
        ensure_merchant_access(user, merchant_id)
    q = db.query(LiveSession)
    if merchant_id:
        q = q.filter(LiveSession.merchant_id == merchant_id)
    sessions = q.order_by(LiveSession.started_at.desc()).all()
    merchants = {m.id: m.name for m in db.query(Merchant).all()}
    return [{**session_dict(s), "merchant_name": merchants.get(s.merchant_id, "")} for s in sessions]


@router.get("/sessions/{session_id}/clips", summary="直播切片列表（旧版）")
def list_clips(
    session_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = db.get(LiveSession, session_id)
    if not session:
        raise HTTPException(404, "session not found")
    ensure_merchant_access(user, session.merchant_id)
    clips = db.query(Clip).filter(Clip.session_id == session_id).order_by(Clip.score.desc()).all()
    return [clip_dict(c) for c in clips]


@router.post("/sessions/{session_id}/process", summary="直播场次异步处理（旧版）")
def process_session(
    session_id: int,
    request: Request,
    user: User = Depends(require_roles("clipper")),
    db: Session = Depends(get_db),
):
    session = db.get(LiveSession, session_id)
    if not session:
        raise HTTPException(404, "session not found")
    ensure_merchant_access(user, session.merchant_id)
    before_count = db.query(Clip).filter(Clip.session_id == session_id).count()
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
    record(
        db,
        user,
        "PROCESS",
        "live_session",
        session.id,
        before={"clip_count": before_count},
        after={"clip_count": len(rows)},
        request_id=get_request_id(),
        ip=get_client_ip(request),
    )
    db.commit()
    for row in rows:
        db.refresh(row)
    return {"session": session_dict(session), "clips": [clip_dict(r) for r in rows]}


@router.get("/sessions/{session_id}/console", summary="直播控制台（旧版）")
def console(
    session_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = db.get(LiveSession, session_id)
    if not session:
        raise HTTPException(404, "session not found")
    ensure_merchant_access(user, session.merchant_id)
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
        "timeline": [
            {
                "start_s": 0,
                "end_s": 600,
                "label": "开场留人",
                "goal": "把平均停留拉到 90 秒以上",
                "script": "先别急着报价。把床品最常见的三个问题摆出来：起球、掉色、尺寸不对。告诉观众今天逐个现场验证。",
            },
            {
                "start_s": 600,
                "end_s": 2700,
                "label": "主推款讲解",
                "goal": "讲清 60 支长绒棉值在哪",
                "script": "镜头拉到面料近景，先讲手感和密度，再做洗后对比。最后才报 299，并说明同规格门店价。",
            },
            {
                "start_s": 2700,
                "end_s": 3900,
                "label": "异议处理",
                "goal": "打消掉色和尺寸顾虑",
                "script": "现场拿 1.5m 和 1.8m 两套直接铺床。掉色问题用洗过三次的实物对比，不背参数。",
            },
            {
                "start_s": 3900,
                "end_s": 4800,
                "label": "逼单收口",
                "goal": "用库存和赠品推动下单",
                "script": "库存只剩 30%，现在拍下加送一对枕套。强调 7 天无理由和运费险，把犹豫成本降到最低。",
            },
            {
                "start_s": 4800,
                "end_s": 6300,
                "label": "换品承接",
                "goal": "把 299 的信任接到 199 引流款",
                "script": "先用上一款的好评做过渡，再把 199 款推到镜头前。只讲一个差异点：预算有限也能睡好。",
            },
            {
                "start_s": 6300,
                "end_s": 7200,
                "label": "收尾预告",
                "goal": "留住下一场的人",
                "script": "预告下一场的新品和福利，提醒点关注和加入粉丝群。最后再重复一次今天的售后承诺。",
            },
        ],
        "clips": [clip_dict(c) for c in clips],
    }


@router.patch("/clips/{clip_id}", summary="更新切片（旧版）")
def update_clip(
    clip_id: int,
    payload: ClipStatusUpdate,
    request: Request,
    user: User = Depends(require_roles("clipper")),
    db: Session = Depends(get_db),
):
    clip = db.get(Clip, clip_id)
    if not clip:
        raise HTTPException(404, "clip not found")
    session = db.get(LiveSession, clip.session_id)
    if not session:
        raise HTTPException(404, "session not found")
    ensure_merchant_access(user, session.merchant_id)
    if payload.status not in {"candidate", "approved", "rejected"}:
        raise HTTPException(400, "invalid status")
    before = {"status": clip.status}
    clip.status = payload.status
    record(
        db,
        user,
        "UPDATE",
        "clip",
        clip.id,
        before=before,
        after={"status": clip.status},
        request_id=get_request_id(),
        ip=get_client_ip(request),
    )
    db.commit()
    db.refresh(clip)
    return clip_dict(clip)


# ============================================================
# /api/v1/live/*：新接口，旧 /api/live/* 保持不变
# ============================================================


@v1_router.post("/api/v1/live/sessions", summary="新建直播场次")
def create_session_v1(
    payload: LiveSessionCreate,
    request: Request,
    user: User = Depends(require_roles(*LIVE_ROLES)),
    db: Session = Depends(get_db),
):
    """登记一场直播，等待异步切片。

    请求示例：{"merchant_id": 1, "title": "换季床品专场", "duration_min": 120,
               "recording_url": "https://cdn.example.com/live/1.mp4", "store_id": 1}
    """
    session = create_live_session(
        db,
        merchant_id=payload.merchant_id,
        title=payload.title,
        started_at=payload.started_at,
        duration_min=payload.duration_min,
        recording_url=payload.recording_url,
        store_id=payload.store_id,
        user=user,
        request_id=get_request_id(),
        ip=get_client_ip(request),
    )
    merchant = db.get(Merchant, session.merchant_id)
    return {**session_dict(session), "merchant_name": merchant.name if merchant else ""}


@v1_router.get("/api/v1/live/sessions", summary="直播场次列表")
def list_sessions_v1(
    merchant_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """按商家查询直播场次（倒序）；merchant_id 必填，禁止跨商家混用。

    请求示例：GET /api/v1/live/sessions?merchant_id=1
    """
    ensure_merchant_access(user, merchant_id)
    sessions = list_live_sessions(db, merchant_id=merchant_id)
    merchant = db.get(Merchant, merchant_id)
    merchant_name = merchant.name if merchant else ""
    return [{**session_dict(row), "merchant_name": merchant_name} for row in sessions]


@v1_router.post(
    "/api/v1/live/sessions/{session_id}/process",
    status_code=202,
    summary="异步切片",
)
def process_session_v1(
    session_id: int,
    request: Request,
    user: User = Depends(require_roles(*LIVE_ROLES)),
    db: Session = Depends(get_db),
):
    """投递切片任务，立即返回 202 + task_id。

    请求示例：POST /api/v1/live/sessions/1/process
    """
    session = get_live_session(db, session_id=session_id, user=user)
    task = enqueue(
        db,
        "live_process",
        {"session_id": session.id},
        session.merchant_id,
        user,
        request_id=get_request_id(),
        ip=get_client_ip(request),
    )
    return {
        "task_id": task.id,
        "task_status": task.status,
        "session_id": session.id,
    }


@v1_router.get("/api/v1/live/sessions/{session_id}/clips", summary="直播切片列表")
def list_clips_v1(
    session_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """按分数降序返回切片；分数相同按 ID 升序。

    请求示例：GET /api/v1/live/sessions/1/clips
    """
    clips = list_session_clips(db, session_id=session_id, user=user)
    return [clip_dict(clip) for clip in clips]


@v1_router.patch("/api/v1/live/clips/{clip_id}", summary="人工复看切片")
def review_clip_v1(
    clip_id: int,
    payload: ClipReviewRequest,
    request: Request,
    user: User = Depends(require_roles(*LIVE_ROLES, "host")),
    db: Session = Depends(get_db),
):
    """采纳或拒绝切片；拒绝必须填写原因，原因落库到 reason 字段。

    请求示例：{"status": "approved", "reason": "价格与卖点完整，可直接二创"}
    请求示例：{"status": "rejected", "reason": "含口误，价格口播不完整"}
    """
    clip = review_clip(
        db,
        clip_id=clip_id,
        status=payload.status,
        reason=payload.reason,
        user=user,
        request_id=get_request_id(),
        ip=get_client_ip(request),
    )
    return clip_dict(clip)


@v1_router.post("/api/v1/live/clips/{clip_id}/to-content", summary="切片转草稿内容")
def clip_to_content_v1(
    clip_id: int,
    request: Request,
    user: User = Depends(require_roles(*LIVE_ROLES)),
    db: Session = Depends(get_db),
):
    """把已采纳切片转为 Content(draft)；重复调用返回同一内容。

    请求示例：POST /api/v1/live/clips/12/to-content
    """
    content, created = clip_to_content(
        db,
        clip_id=clip_id,
        user=user,
        request_id=get_request_id(),
        ip=get_client_ip(request),
    )
    return {
        **content_dict(content),
        "clip_id": clip_id,
        "created": created,
    }
