"""指标导入与汇总接口（/api/v1）。

支持三种导入载体：JSON 数组、CSV、XLSX。CSV/XLSX 通过 multipart 的
``file`` 字段上传，``merchant_id`` 可放在表单或每一行中；内容级行会从
``content_id`` 反查商家，跨商家导入直接拒绝。
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from ..core.context import get_client_ip, get_request_id
from ..core.errors import AppError
from ..core.permissions import ensure_merchant_access, require_roles
from ..core.security import get_current_user
from ..db import get_db
from ..models import User
from ..services.metrics import (
    import_metrics,
    metric_summary,
    parse_datetime,
    parse_tabular,
)

router = APIRouter(tags=["metrics-v1"])


def _form_int(value: Any, *, field: str) -> int | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        return int(str(value).strip())
    except (TypeError, ValueError) as exc:
        raise AppError(10001, f"{field} 必须是整数", 400) from exc


def _optional_bound(value: str | None, *, end_of_day: bool = False):
    if value is None or not str(value).strip():
        return None
    text = str(value).strip()
    parsed = parse_datetime(text)
    if end_of_day and len(text) == 10:
        parsed = parsed + timedelta(days=1) - timedelta(microseconds=1)
    return parsed


async def _read_import_request(
    request: Request,
) -> tuple[list[dict[str, Any]], int | None, str, str]:
    """从 JSON 或 multipart 中解析出 rows / merchant_id / source / file_name。"""
    content_type = (request.headers.get("content-type") or "").lower()
    if "multipart/form-data" in content_type or "application/x-www-form-urlencoded" in content_type:
        form = await request.form()
        upload = form.get("file") or form.get("upload") or form.get("excel_file")
        if upload is None:
            for _, value in form.multi_items():
                if getattr(value, "filename", None):
                    upload = value
                    break
        if upload is None or not getattr(upload, "filename", None):
            raise AppError(10001, "请通过 file 字段上传 CSV/XLSX 文件", 400)
        content = await upload.read()
        rows = parse_tabular(upload.filename, content)
        merchant_id = _form_int(form.get("merchant_id"), field="merchant_id")
        source = str(form.get("source") or "")
        return rows, merchant_id, source, upload.filename

    try:
        body = await request.json()
    except Exception as exc:  # noqa: BLE001 - 统一转换为参数错误
        raise AppError(10001, "请求体不是合法 JSON", 400) from exc

    if isinstance(body, list):
        return [row for row in body if isinstance(row, dict)], None, "", ""

    if not isinstance(body, dict):
        raise AppError(10001, "JSON 导入需要数组或对象", 400)

    merchant_id = _form_int(body.get("merchant_id"), field="merchant_id")
    source = str(body.get("source") or "")
    rows = body.get("rows") or body.get("items") or body.get("metrics") or body.get("data")
    if rows is None and ("content_id" in body or "window" in body or "merchant_id" in body):
        rows = [body]
    if not isinstance(rows, list):
        raise AppError(10001, "JSON 导入需要 rows 数组", 400)
    return [row for row in rows if isinstance(row, dict)], merchant_id, source, ""


@router.post("/api/v1/metrics/import", summary="导入指标（JSON/CSV/XLSX）")
async def import_metrics_v1(
    request: Request,
    user: User = Depends(require_roles("operator", "editor")),
    db: Session = Depends(get_db),
):
    """按 ``(content_id, window, captured_at)`` 幂等导入，重复行执行更新。

    请求示例（JSON）：
    [{"content_id": 1, "window": "24h", "captured_at": "2026-12-08T10:00:00Z",
      "plays": 12000, "likes": 860, "orders": 42, "gmv": 12580, "link_code": "lc-001"}]
    请求示例（multipart）：file=metrics.xlsx, merchant_id=1, source=douyin
    """
    rows, merchant_id, source, file_name = await _read_import_request(request)
    result = import_metrics(
        db,
        merchant_id=merchant_id,
        rows=rows,
        source=source,
        file_name=file_name,
        user=user,
        request_id=get_request_id(),
        ip=get_client_ip(request),
    )
    return {"message": "导入完成", **result}


@router.get("/api/v1/metrics/summary", summary="指标汇总")
def metrics_summary_v1(
    merchant_id: int = Query(..., ge=1, description="商家 ID，必填"),
    from_: str | None = Query(None, alias="from", description="起始时间，ISO8601 或 YYYY-MM-DD"),
    to: str | None = Query(None, description="结束时间，ISO8601 或 YYYY-MM-DD"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """按内容、商家、窗口汇总；只统计指定商家，时间统一按 UTC。

    请求示例：GET /api/v1/metrics/summary?merchant_id=1&from=2026-12-07&to=2026-12-13
    """
    ensure_merchant_access(user, merchant_id)
    return metric_summary(
        db,
        merchant_id=merchant_id,
        start=_optional_bound(from_),
        end=_optional_bound(to, end_of_day=True),
    )
