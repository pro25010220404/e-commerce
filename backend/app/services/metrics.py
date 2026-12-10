"""指标导入与汇总。

- ``import_metrics``：JSON/CSV/XLSX 共用同一套归一化逻辑，按
  ``(content_id, window, captured_at)`` 幂等 upsert；
- 归因顺序：link_code → platform_video_id → 时间窗口 → 商家确认；
- ``metric_summary``：按内容、商家、窗口三个维度汇总，供运营看板与周报复用。
"""
from __future__ import annotations

import csv
import io
import json
import logging
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from ..core.audit import record
from ..core.errors import AppError
from ..core.permissions import ensure_merchant_access
from ..models import Content, Merchant, MetricSnapshot, PublishTask, User

logger = logging.getLogger(__name__)

WINDOWS = {"1h", "24h", "7d", "session"}
WINDOW_SPAN = {
    "1h": timedelta(hours=1),
    "24h": timedelta(hours=24),
    "7d": timedelta(days=7),
    "session": timedelta(hours=4),
}


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _as_int(value: Any, *, field: str, default: int = 0) -> int:
    if value is None or _text(value) == "":
        return default
    try:
        return int(float(value))
    except (TypeError, ValueError) as exc:
        raise AppError(10001, f"{field} 必须是整数", 400) from exc


def _as_float(value: Any, *, field: str, default: float = 0.0) -> float:
    if value is None or _text(value) == "":
        return default
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise AppError(10001, f"{field} 必须是数字", 400) from exc


def parse_datetime(value: Any, *, field: str = "captured_at") -> datetime:
    if value is None or _text(value) == "":
        return datetime.utcnow()
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, date):
        parsed = datetime.combine(value, datetime.min.time())
    else:
        text = _text(value)
        if text.endswith(("Z", "z")):
            text = text[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError as exc:
            raise AppError(10001, f"{field} 不是合法的 ISO8601 时间", 400) from exc
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def parse_tabular(filename: str, content: bytes) -> list[dict[str, Any]]:
    """解析 CSV/XLSX 为 dict 列表；表头原样保留，值由导入逻辑归一化。"""
    name = (filename or "").lower()
    if name.endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook

        try:
            workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        except Exception as exc:  # noqa: BLE001 - 统一转换为参数错误
            raise AppError(10001, "XLSX 文件无法解析", 400) from exc
        try:
            sheet = workbook.active
            iterator = sheet.iter_rows(values_only=True)
            header = next(iterator, None)
            if not header:
                return []
            keys = [_text(item) for item in header]
            rows = []
            for values in iterator:
                if not values or all(value is None or _text(value) == "" for value in values):
                    continue
                rows.append(
                    {
                        keys[index]: values[index]
                        for index in range(min(len(keys), len(values)))
                        if keys[index]
                    }
                )
            return rows
        finally:
            workbook.close()
    if name.endswith(".csv"):
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise AppError(10001, "CSV 文件需使用 UTF-8 编码", 400) from exc
        reader = csv.DictReader(io.StringIO(text))
        return [
            {_text(key): value for key, value in row.items() if key and _text(key)}
            for row in reader
            if any(_text(value) for value in row.values())
        ]
    raise AppError(10001, "仅支持 JSON 数组、CSV 或 XLSX 文件", 400)


def _find_content(db: Session, content_id: int | None) -> Content | None:
    if content_id is None:
        return None
    content = db.get(Content, content_id)
    if content is None:
        raise AppError(30001, f"内容不存在：{content_id}", 404)
    return content


def _resolve_attribution(
    db: Session,
    *,
    merchant_id: int,
    content_id: int | None,
    link_code: str,
    platform_video_id: str,
    captured_at: datetime,
    window: str,
    manual_attribution: str,
) -> tuple[int | None, str]:
    """按 link_code → 平台视频 ID → 时间窗口 → 商家确认的顺序归因。"""
    if link_code:
        if content_id is None:
            snapshot = (
                db.query(MetricSnapshot)
                .filter(
                    MetricSnapshot.merchant_id == merchant_id,
                    MetricSnapshot.link_code == link_code,
                    MetricSnapshot.content_id.isnot(None),
                )
                .order_by(MetricSnapshot.captured_at.desc(), MetricSnapshot.id.desc())
                .first()
            )
            if snapshot is not None:
                content_id = snapshot.content_id
        if content_id is not None:
            return content_id, "link_code"

    if platform_video_id:
        publish_task = (
            db.query(PublishTask)
            .filter(
                PublishTask.merchant_id == merchant_id,
                PublishTask.platform_video_id == platform_video_id,
            )
            .order_by(PublishTask.id.desc())
            .first()
        )
        if publish_task is not None:
            return publish_task.content_id, "platform_video_id"
        if content_id is not None:
            return content_id, "merchant_confirmed"

    if content_id is not None:
        return content_id, "merchant_confirmed"

    span = WINDOW_SPAN.get(window, timedelta(hours=24))
    content = (
        db.query(Content)
        .filter(
            Content.merchant_id == merchant_id,
            Content.status == "published",
            Content.published_at.isnot(None),
            Content.published_at <= captured_at,
            Content.published_at >= captured_at - span,
        )
        .order_by(Content.published_at.desc(), Content.id.desc())
        .first()
    )
    if content is not None:
        return content.id, "time_window"

    manual = manual_attribution[:30]
    return None, manual or "unattributed"


def _find_existing(
    db: Session,
    *,
    merchant_id: int,
    content_id: int | None,
    window: str,
    captured_at: datetime,
) -> MetricSnapshot | None:
    query = db.query(MetricSnapshot).filter(
        MetricSnapshot.merchant_id == merchant_id,
        MetricSnapshot.window == window,
        MetricSnapshot.captured_at == captured_at,
    )
    if content_id is None:
        query = query.filter(MetricSnapshot.content_id.is_(None))
    else:
        query = query.filter(MetricSnapshot.content_id == content_id)
    return query.first()


def import_metrics(
    db: Session,
    *,
    merchant_id: int | None,
    rows: list[dict[str, Any]],
    source: str = "",
    file_name: str = "",
    user: User,
    request_id: str = "",
    ip: str = "",
) -> dict[str, Any]:
    """导入指标；同一 ``(content_id, window, captured_at)`` 重复导入执行更新。"""
    if not rows:
        raise AppError(10001, "没有可导入的指标数据", 400)
    if merchant_id is not None:
        ensure_merchant_access(user, merchant_id)

    inserted = 0
    updated = 0
    methods: Counter[str] = Counter()
    seen: dict[tuple, MetricSnapshot] = {}
    touched_ids: list[int] = []

    for index, raw in enumerate(rows, start=1):
        if not isinstance(raw, dict):
            raise AppError(10001, f"第 {index} 行格式错误，应为对象", 400)
        item = {_text(key).lower(): value for key, value in raw.items() if _text(key)}
        row_no = index + 1 if file_name else index

        content_id = _as_int(item.get("content_id"), field="content_id", default=0) or None
        content = _find_content(db, content_id)
        row_merchant_id = _as_int(item.get("merchant_id"), field="merchant_id", default=0)
        if content is not None:
            if row_merchant_id and row_merchant_id != content.merchant_id:
                raise AppError(10001, f"第 {row_no} 行内容不属于商家 {row_merchant_id}", 400)
            row_merchant_id = content.merchant_id
        elif not row_merchant_id:
            row_merchant_id = merchant_id or 0
        if not row_merchant_id:
            raise AppError(10001, f"第 {row_no} 行缺少 merchant_id 或 content_id", 400)
        if merchant_id is not None and row_merchant_id != merchant_id:
            raise AppError(10001, f"第 {row_no} 行跨商家导入", 400)
        ensure_merchant_access(user, row_merchant_id)

        window = (_text(item.get("window")) or "24h").lower()
        if window not in WINDOWS:
            raise AppError(10001, f"第 {row_no} 行 window 仅支持 {sorted(WINDOWS)}", 400)
        captured_at = parse_datetime(item.get("captured_at"))

        link_code = _text(item.get("link_code"))[:80]
        platform_video_id = _text(item.get("platform_video_id"))[:100]
        manual_attribution = _text(item.get("attribution"))
        resolved_content_id, method = _resolve_attribution(
            db,
            merchant_id=row_merchant_id,
            content_id=content_id,
            link_code=link_code,
            platform_video_id=platform_video_id,
            captured_at=captured_at,
            window=window,
            manual_attribution=manual_attribution,
        )

        key = (row_merchant_id, resolved_content_id, window, captured_at)
        snapshot = seen.get(key) or _find_existing(
            db,
            merchant_id=row_merchant_id,
            content_id=resolved_content_id,
            window=window,
            captured_at=captured_at,
        )

        values = {
            "plays": max(0, _as_int(item.get("plays"), field="plays")),
            "likes": max(0, _as_int(item.get("likes"), field="likes")),
            "comments": max(0, _as_int(item.get("comments"), field="comments")),
            "shares": max(0, _as_int(item.get("shares"), field="shares")),
            "followers_delta": _as_int(item.get("followers_delta"), field="followers_delta"),
            "orders": max(0, _as_int(item.get("orders"), field="orders")),
            "payers": max(0, _as_int(item.get("payers"), field="payers")),
            "gmv": max(0.0, _as_float(item.get("gmv"), field="gmv")),
            "source": (_text(item.get("source")) or _text(source) or "import")[:40],
            "link_code": link_code or None,
            "attribution": method[:30],
            "raw": json.dumps(
                {
                    **{key: value for key, value in item.items() if key != "raw"},
                    "platform_video_id": platform_video_id,
                    "attribution_method": method,
                },
                ensure_ascii=False,
                default=str,
            ),
        }

        if snapshot is None:
            snapshot = MetricSnapshot(
                merchant_id=row_merchant_id,
                content_id=resolved_content_id,
                window=window,
                captured_at=captured_at,
                **values,
            )
            db.add(snapshot)
            inserted += 1
        else:
            for field, value in values.items():
                setattr(snapshot, field, value)
            updated += 1
        seen[key] = snapshot
        methods[method] += 1

    db.flush()
    touched_ids = [snapshot.id for snapshot in seen.values() if snapshot.id]
    record(
        db,
        user,
        "IMPORT",
        "metric",
        None,
        after={
            "merchant_id": merchant_id,
            "rows": len(rows),
            "inserted": inserted,
            "updated": updated,
            "file_name": file_name,
            "attribution": dict(methods),
        },
        request_id=request_id,
        ip=ip,
    )
    db.commit()
    logger.info(
        "指标导入完成, merchant_id=%s, rows=%s, inserted=%s, updated=%s, source=%s, file=%s",
        merchant_id,
        len(rows),
        inserted,
        updated,
        source,
        file_name,
    )
    return {
        "merchant_id": merchant_id,
        "rows": len(rows),
        "inserted": inserted,
        "updated": updated,
        "attribution": dict(methods),
        "snapshot_ids": touched_ids,
    }


def _empty_totals() -> dict[str, Any]:
    return {
        "snapshots": 0,
        "plays": 0,
        "likes": 0,
        "comments": 0,
        "shares": 0,
        "followers": 0,
        "followers_delta": 0,
        "orders": 0,
        "payers": 0,
        "gmv": 0.0,
    }


def _add_row(totals: dict[str, Any], snapshot: MetricSnapshot) -> None:
    totals["snapshots"] += 1
    totals["plays"] += int(snapshot.plays or 0)
    totals["likes"] += int(snapshot.likes or 0)
    totals["comments"] += int(snapshot.comments or 0)
    totals["shares"] += int(snapshot.shares or 0)
    totals["followers"] += int(snapshot.followers_delta or 0)
    totals["followers_delta"] += int(snapshot.followers_delta or 0)
    totals["orders"] += int(snapshot.orders or 0)
    totals["payers"] += int(snapshot.payers or 0)
    totals["gmv"] += float(snapshot.gmv or 0)


def _finish_totals(totals: dict[str, Any]) -> dict[str, Any]:
    totals["gmv"] = round(totals["gmv"], 2)
    return totals


def metric_summary(
    db: Session,
    *,
    merchant_id: int,
    start: datetime | None = None,
    end: datetime | None = None,
) -> dict[str, Any]:
    """按内容、商家、窗口汇总；区间为闭区间，时间统一 UTC。"""
    if start is not None and start.tzinfo is not None:
        start = start.astimezone(timezone.utc).replace(tzinfo=None)
    if end is not None and end.tzinfo is not None:
        end = end.astimezone(timezone.utc).replace(tzinfo=None)
    if start and end and start > end:
        raise AppError(10001, "from 不能晚于 to", 400)

    query = db.query(MetricSnapshot).filter(MetricSnapshot.merchant_id == merchant_id)
    if start is not None:
        query = query.filter(MetricSnapshot.captured_at >= start)
    if end is not None:
        query = query.filter(MetricSnapshot.captured_at <= end)
    rows = query.order_by(MetricSnapshot.captured_at.asc(), MetricSnapshot.id.asc()).all()

    totals = _empty_totals()
    by_content: dict[int, dict[str, Any]] = {}
    by_window: dict[str, dict[str, Any]] = {}
    by_attribution: Counter[str] = Counter()
    for snapshot in rows:
        _add_row(totals, snapshot)
        by_attribution[snapshot.attribution or "unattributed"] += 1
        window = snapshot.window or "unknown"
        bucket = by_window.setdefault(window, {"window": window, **_empty_totals()})
        _add_row(bucket, snapshot)
        if snapshot.content_id is not None:
            content_bucket = by_content.setdefault(
                snapshot.content_id,
                {
                    "content_id": snapshot.content_id,
                    "merchant_id": snapshot.merchant_id,
                    **_empty_totals(),
                },
            )
            _add_row(content_bucket, snapshot)

    content_ids = list(by_content)
    titles = {}
    if content_ids:
        titles = {
            content.id: content.title
            for content in db.query(Content).filter(Content.id.in_(content_ids)).all()
        }
    content_rows = []
    for content_id, bucket in by_content.items():
        row = _finish_totals(bucket)
        row["title"] = titles.get(content_id, "")
        content_rows.append(row)
    content_rows.sort(key=lambda item: (-item["plays"], item["content_id"]))

    window_rows = [_finish_totals(bucket) for bucket in by_window.values()]
    window_rows.sort(key=lambda item: item["window"])

    merchant = db.get(Merchant, merchant_id)
    merchant_row = _finish_totals(
        {
            "merchant_id": merchant_id,
            "merchant_name": merchant.name if merchant else "",
            **_empty_totals(),
        }
    )
    # 商家维度复用总量，避免重复查询
    for key in ("snapshots", "plays", "likes", "comments", "shares", "followers",
                "followers_delta", "orders", "payers", "gmv"):
        merchant_row[key] = totals[key]

    return {
        "merchant_id": merchant_id,
        "merchant_name": merchant.name if merchant else "",
        "from": start.isoformat() if start else None,
        "to": end.isoformat() if end else None,
        "count": len(rows),
        "totals": _finish_totals(totals),
        "by_content": content_rows,
        "by_merchant": [merchant_row],
        "by_window": window_rows,
        "by_attribution": dict(by_attribution),
    }
