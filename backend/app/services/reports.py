"""周报统计与生成。

原则：**所有数字先由服务端算好，再交给 LLM 写总结**。LLM 只能基于
``weekly_snapshot`` 中已有的数字组织语言，提示词明确要求“不得编造数字”；
LLM 调用失败时回退到确定性文案，报告仍可正常保存。

统计口径（避免同一个内容在 1h/24h/7d 多个窗口重复累加）：

1. 本周存在内容级快照时，每个内容只取一个快照，窗口优先级
   ``7d > 24h > session > 1h``，同优先级取最晚采集；
2. 本周只有商家级快照（``content_id is null``）时，按商家级快照汇总；
3. 发布数按 ``Content.published_at`` 落在本周统计，与指标快照互不混用。
"""
from __future__ import annotations

import json
import logging
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy.orm import Session

from ..core.audit import record
from ..core.errors import AppError
from ..core.permissions import ensure_merchant_access
from ..models import Content, LiveSession, Merchant, MetricSnapshot, Report, User
from .llm import get_llm

logger = logging.getLogger(__name__)

REPORT_TYPE_WEEKLY = "weekly"
WINDOW_PRIORITY = {"7d": 4, "24h": 3, "session": 2, "1h": 1}


def week_bounds(week_start: date | None = None) -> tuple[date, datetime, datetime]:
    """返回 (周一日期, 周一 00:00, 下周一 00:00)，统一按 UTC。"""
    if week_start is None:
        today = datetime.utcnow().date()
        monday = today - timedelta(days=today.weekday())
    else:
        monday = week_start - timedelta(days=week_start.weekday())
    start = datetime.combine(monday, time.min)
    return monday, start, start + timedelta(days=7)


def _empty_totals() -> dict[str, Any]:
    return {
        "snapshots": 0,
        "plays": 0,
        "likes": 0,
        "comments": 0,
        "shares": 0,
        "followers": 0,
        "orders": 0,
        "payers": 0,
        "gmv": 0.0,
    }


def _add(snapshot: MetricSnapshot, totals: dict[str, Any]) -> None:
    totals["snapshots"] += 1
    totals["plays"] += int(snapshot.plays or 0)
    totals["likes"] += int(snapshot.likes or 0)
    totals["comments"] += int(snapshot.comments or 0)
    totals["shares"] += int(snapshot.shares or 0)
    totals["followers"] += int(snapshot.followers_delta or 0)
    totals["orders"] += int(snapshot.orders or 0)
    totals["payers"] += int(snapshot.payers or 0)
    totals["gmv"] += float(snapshot.gmv or 0)


def _round(totals: dict[str, Any]) -> dict[str, Any]:
    totals["gmv"] = round(totals["gmv"], 2)
    return totals


def _snapshot_rank(snapshot: MetricSnapshot) -> tuple[int, datetime, int]:
    return (
        WINDOW_PRIORITY.get(snapshot.window or "", 0),
        snapshot.captured_at or datetime.min,
        snapshot.id or 0,
    )


def _select_snapshots(rows: list[MetricSnapshot]) -> list[MetricSnapshot]:
    """内容级优先；每个内容只保留一个最高优先级的窗口，防止重复累加。"""
    content_rows = [row for row in rows if row.content_id is not None]
    if not content_rows:
        return rows

    best: dict[int, MetricSnapshot] = {}
    for row in content_rows:
        current = best.get(row.content_id)
        if current is None or _snapshot_rank(row) > _snapshot_rank(current):
            best[row.content_id] = row
    return list(best.values())


def _rows_between(
    db: Session,
    *,
    merchant_id: int,
    start: datetime,
    end: datetime,
) -> list[MetricSnapshot]:
    return (
        db.query(MetricSnapshot)
        .filter(
            MetricSnapshot.merchant_id == merchant_id,
            MetricSnapshot.captured_at >= start,
            MetricSnapshot.captured_at < end,
        )
        .order_by(MetricSnapshot.captured_at.asc(), MetricSnapshot.id.asc())
        .all()
    )


def _content_stats(
    db: Session,
    *,
    merchant_id: int,
    snapshots: list[MetricSnapshot],
) -> list[dict[str, Any]]:
    content_ids = [row.content_id for row in snapshots if row.content_id is not None]
    if not content_ids:
        return []
    contents = {
        content.id: content
        for content in db.query(Content)
        .filter(Content.merchant_id == merchant_id, Content.id.in_(content_ids))
        .all()
    }
    stats: list[dict[str, Any]] = []
    for snapshot in snapshots:
        content = contents.get(snapshot.content_id or 0)
        if content is None:
            continue
        stats.append(
            {
                "id": content.id,
                "content_id": content.id,
                "title": content.title,
                "status": content.status,
                "published_at": content.published_at.isoformat() if content.published_at else None,
                "plays": int(snapshot.plays or 0),
                "likes": int(snapshot.likes or 0),
                "comments": int(snapshot.comments or 0),
                "shares": int(snapshot.shares or 0),
                "followers": int(snapshot.followers_delta or 0),
                "orders": int(snapshot.orders or 0),
                "payers": int(snapshot.payers or 0),
                "gmv": round(float(snapshot.gmv or 0), 2),
                "window": snapshot.window,
                "attribution": snapshot.attribution,
            }
        )
    stats.sort(key=lambda row: (-row["plays"], -row["gmv"], row["content_id"]))
    return stats


def weekly_snapshot(
    db: Session,
    *,
    merchant_id: int,
    week_start: date | None = None,
) -> dict[str, Any]:
    """计算单商家单周快照；无数据时返回全 0 的空结构而不是报错。"""
    merchant = db.get(Merchant, merchant_id)
    if merchant is None:
        raise AppError(30001, "商家不存在", 404)
    monday, start, end = week_bounds(week_start)

    rows = _rows_between(db, merchant_id=merchant_id, start=start, end=end)
    selected = _select_snapshots(rows)
    totals = _empty_totals()
    for snapshot in selected:
        _add(snapshot, totals)
    totals = _round(totals)

    contents = _content_stats(db, merchant_id=merchant_id, snapshots=selected)
    top_contents = contents[:3]
    bottom_contents = sorted(contents, key=lambda row: (row["plays"], row["gmv"], row["content_id"]))[:3]

    published = (
        db.query(Content)
        .filter(
            Content.merchant_id == merchant_id,
            Content.status == "published",
            Content.published_at.isnot(None),
            Content.published_at >= start,
            Content.published_at < end,
        )
        .count()
    )
    sessions = (
        db.query(LiveSession)
        .filter(
            LiveSession.merchant_id == merchant_id,
            LiveSession.started_at >= start,
            LiveSession.started_at < end,
        )
        .count()
    )

    # 上一周同口径数据，用于商家周环比
    prev_rows = _rows_between(db, merchant_id=merchant_id, start=start - timedelta(days=7), end=start)
    prev_totals = _empty_totals()
    for snapshot in _select_snapshots(prev_rows):
        _add(snapshot, prev_totals)
    prev_totals = _round(prev_totals)

    metrics = {
        **totals,
        "published": published,
        "contents": len(contents),
        "sessions": sessions,
        # 当前数据模型没有退货字段，显式标记不可用，避免把 0 误读成“无退货”
        "refunds": 0,
        "refund_amount": 0.0,
        "refund_data_available": False,
    }

    by_merchant = [
        {
            "id": merchant.id,
            "merchant_id": merchant.id,
            "name": merchant.name,
            "published": published,
            "plays": metrics["plays"],
            "likes": metrics["likes"],
            "orders": metrics["orders"],
            "gmv": metrics["gmv"],
            "previous_plays": prev_totals["plays"],
            "previous_gmv": prev_totals["gmv"],
            "previous_orders": prev_totals["orders"],
            "plays_delta": metrics["plays"] - prev_totals["plays"],
            "gmv_delta": round(metrics["gmv"] - prev_totals["gmv"], 2),
        }
    ]

    return {
        "merchant_id": merchant.id,
        "merchant_name": merchant.name,
        "week_start": monday.isoformat(),
        "week_end": (monday + timedelta(days=6)).isoformat(),
        "period": {
            "start": monday.isoformat(),
            "end": (monday + timedelta(days=6)).isoformat(),
        },
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
        "metrics": metrics,
        "top_contents": top_contents,
        "bottom_contents": bottom_contents,
        "by_merchant": by_merchant,
        "evidence": [row["content_id"] for row in top_contents],
    }


def _deterministic_summary(snapshot: dict[str, Any]) -> dict[str, Any]:
    metrics = snapshot["metrics"]
    top = snapshot["top_contents"]
    if metrics["snapshots"] == 0:
        return {
            "summary": "本周暂无指标数据，无法生成有依据的周报结论。建议先完成抖音后台指标导入。",
            "next_actions": [
                "导入本周 24h/7d 指标快照，并补齐内容归因",
                "核对本周发布记录，确保内容与平台视频 ID 对应",
                "下周保持同一口径导入，形成可比数据",
            ],
        }

    parts = [
        f"本周发布 {metrics['published']} 条内容，播放 {metrics['plays']:,}，"
        f"点赞 {metrics['likes']:,}，涨粉 {metrics['followers']:+,}，"
        f"成交 {metrics['orders']:,} 单，GMV {metrics['gmv']:,.2f} 元。"
    ]
    if top:
        leader = top[0]
        parts.append(
            f"播放最高的是《{leader['title']}》，本周 {leader['plays']:,} 次播放、"
            f"GMV {leader['gmv']:,.2f} 元。"
        )
    bottom = snapshot["bottom_contents"]
    if bottom:
        parts.append(f"垫底内容《{bottom[0]['title']}》仅 {bottom[0]['plays']:,} 次播放，需要复盘开头钩子。")

    return {
        "summary": "".join(parts),
        "next_actions": [
            f"围绕《{top[0]['title']}》拆出 3 个新开头继续测试" if top else "优先补齐内容指标",
            "对垫底内容复盘前 3 秒与选题，减少低效发布",
            "直播高光切片优先进入下周发布队列",
        ],
    }


def _llm_messages(snapshot: dict[str, Any]) -> list[dict[str, str]]:
    payload = {
        "period": snapshot["period"],
        "metrics": snapshot["metrics"],
        "top_contents": snapshot["top_contents"],
        "bottom_contents": snapshot["bottom_contents"],
        "by_merchant": snapshot["by_merchant"],
    }
    return [
        {
            "role": "system",
            "content": (
                "你是抖音商家运营周报助手。只能使用用户提供的 JSON 中的数字与内容标题写总结，"
                "不得编造数字、不得补充未提供的平台数据。若数字为空或为 0，直接说明资料不足。"
                "只输出 JSON：{\"summary\": \"...\", \"next_actions\": [\"...\"]}。"
            ),
        },
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]


def _parse_llm_text(text: str) -> dict[str, Any] | None:
    value = (text or "").strip()
    if value.startswith("```"):
        value = value.strip("`")
        if value.startswith("json"):
            value = value[4:].strip()
    candidates = [value]
    left, right = value.find("{"), value.rfind("}")
    if left >= 0 and right > left:
        candidates.append(value[left : right + 1])
    for candidate in candidates:
        try:
            data = json.loads(candidate)
        except (TypeError, ValueError):
            continue
        if isinstance(data, dict):
            return data
    return None


def _summarize_with_llm(
    db: Session,
    *,
    snapshot: dict[str, Any],
    user: User,
) -> dict[str, Any]:
    fallback = _deterministic_summary(snapshot)
    ai = {
        "generated": False,
        "model": "deterministic-weekly",
        "prompt_version": "weekly.v1",
        "evidence": snapshot["evidence"],
        "confidence": "中",
        "cost_cents": 0,
        "latency_ms": 0,
    }
    if snapshot["metrics"]["snapshots"] == 0:
        return {**fallback, "ai": ai, "summary_source": "deterministic"}

    try:
        result = get_llm().complete(
            db=db,
            task="weekly_report",
            messages=_llm_messages(snapshot),
            merchant_id=snapshot["merchant_id"],
            ref_type="report",
        )
        data = _parse_llm_text(result["text"])
        summary = str((data or {}).get("summary") or "").strip()
        raw_actions = (data or {}).get("next_actions")
        actions = (
            [str(item).strip() for item in raw_actions if str(item).strip()][:5]
            if isinstance(raw_actions, list)
            else []
        )
        if not summary:
            raise ValueError("LLM 未返回 summary")
        ai = {
            "generated": True,
            "model": result["model"],
            "prompt_version": result.get("prompt_version") or "weekly.v1",
            "evidence": snapshot["evidence"],
            "confidence": "中",
            "cost_cents": int(result.get("cost_cents") or 0),
            "latency_ms": int(result.get("latency_ms") or 0),
        }
        return {
            "summary": summary,
            "next_actions": actions or fallback["next_actions"],
            "ai": ai,
            "summary_source": "llm",
        }
    except Exception:  # noqa: BLE001 - 周报生成失败不能阻断报告保存
        logger.warning(
            "周报 LLM 生成失败，回退确定性文案, merchant_id=%s, week_start=%s",
            snapshot["merchant_id"],
            snapshot["week_start"],
            exc_info=True,
        )
        return {**fallback, "ai": ai, "summary_source": "deterministic"}


def get_weekly_report(
    db: Session,
    *,
    merchant_id: int,
    week_start: date | None,
    user: User,
) -> dict[str, Any]:
    """读取已保存周报；不存在时返回实时计算的预览（不落库）。"""
    ensure_merchant_access(user, merchant_id)
    monday, start, _ = week_bounds(week_start)
    snapshot = weekly_snapshot(db, merchant_id=merchant_id, week_start=week_start)
    report = (
        db.query(Report)
        .filter(
            Report.merchant_id == merchant_id,
            Report.type == REPORT_TYPE_WEEKLY,
            Report.period_start == start,
        )
        .order_by(Report.id.desc())
        .first()
    )
    if report is not None and report.payload:
        try:
            payload = json.loads(report.payload)
        except (TypeError, ValueError):
            payload = {}
        if isinstance(payload, dict) and payload.get("metrics"):
            return {
                **payload,
                "report_id": report.id,
                "saved": True,
                "week_start": monday.isoformat(),
            }

    preview = _deterministic_summary(snapshot)
    return {
        **snapshot,
        **preview,
        "ai": {
            "generated": False,
            "model": "deterministic-weekly",
            "prompt_version": "weekly.v1",
            "evidence": snapshot["evidence"],
            "confidence": "中",
            "cost_cents": 0,
            "latency_ms": 0,
        },
        "summary_source": "deterministic",
        "report_id": None,
        "saved": False,
    }


def generate_weekly_report(
    db: Session,
    *,
    merchant_id: int,
    week_start: date | None,
    user: User,
    request_id: str = "",
    ip: str = "",
) -> dict[str, Any]:
    """生成并保存周报（Report.type=weekly，同一商家同一周更新而非重复插入）。"""
    ensure_merchant_access(user, merchant_id)
    _, start, end = week_bounds(week_start)
    snapshot = weekly_snapshot(db, merchant_id=merchant_id, week_start=week_start)

    report = (
        db.query(Report)
        .filter(
            Report.merchant_id == merchant_id,
            Report.type == REPORT_TYPE_WEEKLY,
            Report.period_start == start,
        )
        .order_by(Report.id.desc())
        .first()
    )
    created = report is None
    if report is None:
        report = Report(
            merchant_id=merchant_id,
            type=REPORT_TYPE_WEEKLY,
            period_start=start,
            period_end=end,
            payload=None,
            delivered_at=None,
        )
        db.add(report)
    else:
        report.period_end = end
    db.flush()

    summary = _summarize_with_llm(db, snapshot=snapshot, user=user)
    payload = {
        **snapshot,
        **summary,
        "report_id": report.id,
        "saved": True,
    }
    report.payload = json.dumps(payload, ensure_ascii=False)
    report.delivered_at = datetime.utcnow()

    record(
        db,
        user,
        "CREATE" if created else "UPDATE",
        "report",
        report.id,
        after={
            "merchant_id": merchant_id,
            "type": REPORT_TYPE_WEEKLY,
            "period_start": start.isoformat(),
            "summary_source": summary["summary_source"],
        },
        request_id=request_id,
        ip=ip,
    )
    db.commit()
    logger.info(
        "周报生成完成, report_id=%s, merchant_id=%s, week_start=%s, source=%s",
        report.id,
        merchant_id,
        snapshot["week_start"],
        summary["summary_source"],
    )
    return payload
