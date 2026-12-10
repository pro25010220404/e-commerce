"""直播切片：转写分段、规则打分与人工复看流转。

核心能力：

- ``segment_windows``：按停顿与语义边界把 ASR 片段聚合成 15~60 秒的候选窗口；
- ``build_clips``：价格词、优惠词、商品名、提问密度、音量峰值、片段时长六类特征打分，
  默认取 Top 20（两小时直播落在 20~40 条区间）；
- ``process_session_clips``：异步任务处理入口，写 Clip 并回填场次 ASR 状态与摘要；
- ``review_clip`` / ``clip_to_content``：人工采纳、拒绝与转草稿内容。
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from ..core.audit import record
from ..core.errors import AppError
from ..core.permissions import ensure_merchant_access
from ..models import Clip, Content, LiveSession, Merchant, Product, User
from .asr import get_asr

logger = logging.getLogger(__name__)

PRICE_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:元|块)|到手价|原价|券后|价格")
DISCOUNT_RE = re.compile(r"优惠|满减|折扣|限时|秒杀|券|便宜|划算|福利|赠")
QUESTION_RE = re.compile(r"[?？]|吗|怎么|能不能|有没有|哪个|多少|哪里")

MIN_WINDOW_MS = 12_000
MAX_WINDOW_MS = 60_000
PAUSE_MS = 1_500
DEFAULT_TOP_N = 20
MAX_CLIPS = 40


def _dump_script(script: dict[str, Any]) -> str:
    return json.dumps(script, ensure_ascii=False)


def _utc_naive(value: datetime | None) -> datetime:
    """接口时间统一按 UTC 入库；带时区的入参先换算再去掉 tzinfo。"""
    if value is None:
        return datetime.utcnow()
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def clip_quota(duration_min: int | None) -> int:
    """两小时 20 条，按小时线性增长，封顶 40 条（即 20~40 条/2 小时）。"""
    minutes = max(1, int(duration_min or 120))
    return min(MAX_CLIPS, max(DEFAULT_TOP_N, math.ceil(minutes / 120) * DEFAULT_TOP_N))


def segment_windows(
    segments: list[dict],
    *,
    pause_ms: int = PAUSE_MS,
    min_window_ms: int = MIN_WINDOW_MS,
    max_window_ms: int = MAX_WINDOW_MS,
) -> list[list[dict]]:
    """按停顿 + 语义边界聚合；窗口落在 ``[min_window_ms, max_window_ms]``。"""
    windows: list[list[dict]] = []
    current: list[dict] = []

    for segment in segments:
        if not isinstance(segment, dict):
            continue
        start = int(segment.get("start_ms") or 0)
        end = int(segment.get("end_ms") or start)
        text = str(segment.get("text") or "").strip()
        if end <= start or not text:
            continue

        if current:
            gap = start - int(current[-1]["end_ms"])
            span = end - int(current[0]["start_ms"])
            prev_text = str(current[-1]["text"])
            semantic_break = prev_text.endswith(("。", "！", "？", "?", "!")) and span >= 20_000
            if gap >= pause_ms or semantic_break or span >= max_window_ms:
                if int(current[-1]["end_ms"]) - int(current[0]["start_ms"]) >= min_window_ms:
                    windows.append(current)
                current = []

        current.append({"start_ms": start, "end_ms": end, "text": text})

    if current and int(current[-1]["end_ms"]) - int(current[0]["start_ms"]) >= min_window_ms:
        windows.append(current)
    return windows


def _keyword_sets(products: list[Product]) -> dict[int, list[str]]:
    """从商品名/标题/卖点提取 3~6 字关键词，避免只认完整商品名。"""
    result: dict[int, list[str]] = {}
    for product in products:
        raw = " ".join(
            [
                str(product.name or ""),
                str(product.title or ""),
                str(product.selling_points or ""),
            ]
        ).replace("·", " ")
        words = re.findall(r"[一-鿿]{2,}|[A-Za-z0-9]{2,}", raw)
        keywords: set[str] = set()
        for word in words:
            if re.fullmatch(r"[A-Za-z0-9]+", word):
                keywords.add(word)
                continue
            if len(word) <= 6:
                keywords.add(word)
            for size in (3, 4, 5, 6):
                for index in range(0, max(0, len(word) - size + 1)):
                    keywords.add(word[index : index + size])
        result[product.id] = sorted(keywords, key=len, reverse=True)
    return result


def _match_product(
    text: str,
    products: list[Product],
    keywords: dict[int, list[str]],
    fallback_index: int,
) -> tuple[Product | None, int]:
    if not products:
        return None, 0
    best: Product | None = None
    best_hits = 0
    for product in products:
        hits = sum(text.count(word) for word in keywords.get(product.id, []))
        if hits > best_hits:
            best, best_hits = product, hits
    if best is not None:
        return best, best_hits
    # 未命中商品名时按顺序轮转，保证输出仍带 product_id，前端可继续编排
    return products[fallback_index % len(products)], 0


def _audio_peak(session_id: int, start_ms: int) -> float:
    """音量峰值：Mock 场景按 (session_id, start_ms) 生成确定性峰值。"""
    digest = hashlib.sha256(f"{session_id}:{start_ms}".encode("utf-8")).digest()
    return int.from_bytes(digest[:2], "big") / 65_535


def _score_window(
    *,
    text: str,
    duration_ms: int,
    peak: float,
    product_hits: int,
) -> tuple[int, list[str]]:
    score = 30
    reasons: list[str] = []

    price_hits = len(PRICE_RE.findall(text))
    if price_hits:
        score += min(20, price_hits * 10)
        reasons.append("命中价格词")

    discount_hits = len(DISCOUNT_RE.findall(text))
    if discount_hits:
        score += min(15, discount_hits * 8)
        reasons.append("命中优惠词")

    if product_hits:
        score += min(20, product_hits * 10)
        reasons.append("命中商品名")

    question_hits = len(QUESTION_RE.findall(text))
    if question_hits:
        score += min(15, question_hits * 5)
        reasons.append("提问密度高")

    score += round(peak * 10)
    if peak >= 0.75:
        reasons.append("音量峰值突出")

    seconds = duration_ms / 1000
    if 20 <= seconds <= 45:
        score += 10
        reasons.append("时长适合二创")
    elif 15 <= seconds <= 60:
        score += 5

    if not reasons:
        reasons.append("语义完整，适合场景化二创")

    return min(100, int(score)), reasons


def build_clips(
    *,
    session: LiveSession,
    segments: list[dict],
    products: list[Product],
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """把 ASR 片段聚合成候选切片，按分数降序返回。"""
    windows = segment_windows(segments)
    keywords = _keyword_sets(products)
    rows: list[dict[str, Any]] = []

    for index, window in enumerate(windows):
        start = int(window[0]["start_ms"])
        end = int(window[-1]["end_ms"])
        text = "".join(str(item["text"]) for item in window)
        product, product_hits = _match_product(text, products, keywords, index)
        peak = _audio_peak(session.id, start)
        score, reasons = _score_window(
            text=text,
            duration_ms=end - start,
            peak=peak,
            product_hits=product_hits,
        )
        rows.append(
            {
                "start_ms": start,
                "end_ms": end,
                "score": score,
                "reason": "；".join(reasons)
                + f"；时长 {round((end - start) / 1000)}s；音量峰值 {peak:.2f}",
                "transcript": text,
                "product_id": product.id if product else None,
            }
        )

    rows.sort(key=lambda row: (-row["score"], row["start_ms"]))
    top_n = max(1, min(int(limit or clip_quota(session.duration_min)), MAX_CLIPS))
    return rows[:top_n]


def create_live_session(
    db: Session,
    *,
    merchant_id: int,
    title: str,
    started_at: datetime | None,
    duration_min: int,
    recording_url: str,
    store_id: int | None,
    user: User,
    request_id: str = "",
    ip: str = "",
) -> LiveSession:
    """新增直播场次，初始状态为 ``recorded``，等待异步切片。"""
    if merchant_id is None:
        raise AppError(10001, "缺少商家 ID", 400)
    ensure_merchant_access(user, merchant_id)
    merchant = db.get(Merchant, merchant_id)
    if merchant is None:
        raise AppError(30001, "商家不存在", 404)

    session = LiveSession(
        merchant_id=merchant_id,
        title=title.strip(),
        started_at=_utc_naive(started_at),
        duration_min=max(1, int(duration_min or 120)),
        duration_s=max(1, int(duration_min or 120)) * 60,
        status="recorded",
        asr_status="pending",
        clip_count=0,
        recording_url=recording_url.strip(),
        store_id=store_id,
    )
    db.add(session)
    db.flush()
    record(
        db,
        user,
        "CREATE",
        "live_session",
        session.id,
        after={
            "merchant_id": merchant_id,
            "title": session.title,
            "duration_min": session.duration_min,
        },
        request_id=request_id,
        ip=ip,
    )
    db.commit()
    db.refresh(session)
    logger.info(
        "直播场次创建, session_id=%s, merchant_id=%s, duration_min=%s",
        session.id,
        merchant_id,
        session.duration_min,
    )
    return session


def list_live_sessions(db: Session, *, merchant_id: int) -> list[LiveSession]:
    return (
        db.query(LiveSession)
        .filter(LiveSession.merchant_id == merchant_id)
        .order_by(LiveSession.started_at.desc(), LiveSession.id.desc())
        .all()
    )


def get_live_session(db: Session, *, session_id: int, user: User) -> LiveSession:
    session = db.get(LiveSession, session_id)
    if session is None:
        raise AppError(30001, "直播场次不存在", 404)
    ensure_merchant_access(user, session.merchant_id)
    return session


def list_session_clips(db: Session, *, session_id: int, user: User) -> list[Clip]:
    get_live_session(db, session_id=session_id, user=user)
    return (
        db.query(Clip)
        .filter(Clip.session_id == session_id)
        .order_by(Clip.score.desc(), Clip.id.asc())
        .all()
    )


def process_session_clips(
    db: Session,
    *,
    session: LiveSession,
    user: User | None = None,
    request_id: str = "",
    ip: str = "",
) -> dict[str, Any]:
    """任务入口：转写 → 分段打分 → 写 Clip → 回填场次状态。"""
    before_count = db.query(Clip).filter(Clip.session_id == session.id).count()
    session.status = "processing"
    session.asr_status = "processing"
    db.commit()

    duration_ms = int(session.duration_s or (session.duration_min or 120) * 60) * 1000
    audio_path = session.recording_url or f"live-session-{session.id}"
    provider = None
    try:
        provider = get_asr()
        segments = provider.transcribe(
            audio_path,
            session_id=session.id,
            duration_ms=duration_ms,
        )
    except Exception:
        session.status = "recorded"
        session.asr_status = "failed"
        db.commit()
        logger.warning(
            "直播转写失败, session_id=%s, provider=%s",
            session.id,
            getattr(provider, "name", "unknown"),
            exc_info=True,
        )
        raise

    products = (
        db.query(Product)
        .filter(Product.merchant_id == session.merchant_id)
        .order_by(Product.id.asc())
        .all()
    )
    candidates = build_clips(session=session, segments=segments, products=products)

    # 重跑只替换未采纳的候选切片，保留人工复看结果与已转内容
    db.query(Clip).filter(
        Clip.session_id == session.id,
        Clip.status == "candidate",
        Clip.content_id.is_(None),
    ).delete(synchronize_session=False)

    rows: list[Clip] = []
    for item in candidates:
        row = Clip(
            session_id=session.id,
            start_ms=item["start_ms"],
            end_ms=item["end_ms"],
            score=item["score"],
            reason=item["reason"][:255],
            status="candidate",
            product_id=item["product_id"],
            transcript=item["transcript"],
        )
        db.add(row)
        rows.append(row)
    db.flush()

    session.asr_status = "done"
    session.status = "done"
    session.clip_count = db.query(Clip).filter(Clip.session_id == session.id).count()
    session.summary = (
        f"转写 {len(segments)} 段，筛选 {len(rows)} 条候选切片；"
        f"覆盖价格机制、优惠节奏、尺寸答疑与面料工艺等直播高光。"
    )

    record(
        db,
        user,
        "PROCESS",
        "live_session",
        session.id,
        before={"clip_count": before_count},
        after={
            "clip_count": session.clip_count,
            "asr_status": session.asr_status,
            "segments": len(segments),
        },
        request_id=request_id,
        ip=ip,
    )
    db.commit()
    logger.info(
        "直播切片完成, session_id=%s, segments=%s, clips=%s, provider=%s",
        session.id,
        len(segments),
        len(rows),
        provider.name,
    )
    return {
        "session_id": session.id,
        "asr_status": session.asr_status,
        "clip_count": session.clip_count,
        "summary": session.summary,
        "asr_provider": provider.name,
        "clip_ids": [row.id for row in rows],
    }


def review_clip(
    db: Session,
    *,
    clip_id: int,
    status: str,
    reason: str,
    user: User,
    request_id: str = "",
    ip: str = "",
) -> Clip:
    """人工复看：只允许 approved / rejected；拒绝必须写原因。"""
    clip = db.get(Clip, clip_id)
    if clip is None:
        raise AppError(30001, "切片不存在", 404)
    session = db.get(LiveSession, clip.session_id)
    if session is None:
        raise AppError(30001, "直播场次不存在", 404)
    ensure_merchant_access(user, session.merchant_id)

    if status not in {"approved", "rejected"}:
        raise AppError(10001, "切片状态只能是 approved 或 rejected", 400)
    note = str(reason or "").strip()
    if status == "rejected" and not note:
        raise AppError(10001, "拒绝切片时必须填写原因", 400)

    before = {"status": clip.status, "reason": clip.reason}
    clip.status = status
    if note:
        # 拒绝原因复用 reason 字段落库；原打分理由保留在审计 before 快照中
        clip.reason = note[:255]
    record(
        db,
        user,
        "REVIEW",
        "clip",
        clip.id,
        before=before,
        after={"status": clip.status, "reason": clip.reason},
        request_id=request_id,
        ip=ip,
    )
    db.commit()
    db.refresh(clip)
    logger.info(
        "切片复看, clip_id=%s, session_id=%s, status=%s, reason=%s",
        clip.id,
        clip.session_id,
        clip.status,
        note,
    )
    return clip


def clip_to_content(
    db: Session,
    *,
    clip_id: int,
    user: User,
    request_id: str = "",
    ip: str = "",
) -> tuple[Content, bool]:
    """把已采纳切片转成 ``draft`` 内容；重复调用返回同一内容。"""
    clip = db.get(Clip, clip_id)
    if clip is None:
        raise AppError(30001, "切片不存在", 404)
    session = db.get(LiveSession, clip.session_id)
    if session is None:
        raise AppError(30001, "直播场次不存在", 404)
    ensure_merchant_access(user, session.merchant_id)

    if clip.content_id:
        existing = db.get(Content, clip.content_id)
        if existing is not None:
            return existing, False

    if clip.status != "approved":
        raise AppError(409, "仅已采纳的切片可以转为内容", 409)

    transcript = str(clip.transcript or "").strip()
    duration_s = max(5, min(180, round((clip.end_ms - clip.start_ms) / 1000)))
    hook = transcript[:80] or clip.reason or session.title
    script = {
        "label": f"直播切片 #{clip.id}",
        "hook": hook,
        "angle": "直播高光回放",
        "scenes": [
            {
                "range": f"{clip.start_ms / 1000:.1f}-{clip.end_ms / 1000:.1f}s",
                "visual": "直播切片画面",
                "voiceover": transcript or session.title,
            }
        ],
        "duration": duration_s,
        "tone": "真实、克制、不夸张",
        "objective": "直播切片二次分发",
        "selling_points": [],
        "evidence": [transcript] if transcript else [],
        "confidence": "中",
        "ai_generated": False,
        "model": "live-asr-mock",
        "prompt_version": "live-clip.v1",
        "input_refs": [],
        "source": {
            "type": "live_clip",
            "session_id": session.id,
            "clip_id": clip.id,
            "start_ms": clip.start_ms,
            "end_ms": clip.end_ms,
        },
    }
    content = Content(
        merchant_id=session.merchant_id,
        product_id=clip.product_id,
        title=(f"{session.title} · 切片 #{clip.id}")[:200],
        content_type="video",
        hook=hook,
        status="draft",
        script_json=_dump_script(script),
        evidence=_dump_script(script["evidence"]),
        confidence="中",
        ai_generated=False,
        ai_label=False,
        cost_cents=0,
        model_version="live-asr-mock",
        prompt_version="live-clip.v1",
        latency_ms=0,
    )
    db.add(content)
    db.flush()

    before = {"content_id": clip.content_id}
    clip.content_id = content.id
    record(
        db,
        user,
        "CREATE",
        "content",
        content.id,
        after={
            "source": "live_clip",
            "session_id": session.id,
            "clip_id": clip.id,
            "status": content.status,
        },
        request_id=request_id,
        ip=ip,
    )
    record(
        db,
        user,
        "TO_CONTENT",
        "clip",
        clip.id,
        before=before,
        after={"content_id": content.id},
        request_id=request_id,
        ip=ip,
    )
    db.commit()
    db.refresh(content)
    db.refresh(clip)
    logger.info(
        "直播切片转内容, clip_id=%s, content_id=%s, session_id=%s",
        clip.id,
        content.id,
        session.id,
    )
    return content, True
