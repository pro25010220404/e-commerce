import csv
import io
import logging
from typing import Any

from fastapi import APIRouter, Depends, Request
from openpyxl import load_workbook
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..core.audit import record
from ..core.context import get_client_ip, get_request_id
from ..core.errors import AppError
from ..core.permissions import ensure_merchant_access, require_roles
from ..core.security import get_current_user
from ..db import get_db
from ..models import Merchant, Product, Review, User
from ..schemas import ReviewImportRequest
from ..serializers import review_dict
from ..services.text import clean_review, dedupe_key, desensitize

logger = logging.getLogger(__name__)
router = APIRouter(tags=["reviews"])

HEADER_ALIASES = {
    "text": {"text", "content", "review", "评论", "评论内容", "内容"},
    "rating": {"rating", "score", "评分", "星级"},
    "source_id": {"source_id", "id", "review_id", "评论id"},
}
_INVALID = object()


def _canonical_header(header: Any) -> str:
    value = str(header or "").strip().lower()
    for key, aliases in HEADER_ALIASES.items():
        if value in aliases:
            return key
    return value


def _decode_bytes(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise AppError(10001, "文件编码无法识别，请使用 UTF-8 或 GBK", 400)


def _rows_from_csv(data: bytes) -> list[dict[str, Any]]:
    reader = csv.DictReader(io.StringIO(_decode_bytes(data)))
    return [{_canonical_header(key): value for key, value in row.items()} for row in reader]


def _rows_from_xlsx(data: bytes) -> list[dict[str, Any]]:
    workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        sheet = workbook.active
        rows = sheet.iter_rows(values_only=True)
        headers = next(rows, None)
        if not headers:
            return []
        keys = [_canonical_header(header) for header in headers]
        return [
            {key: value for key, value in zip(keys, values, strict=False) if key}
            for values in rows
            if any(value not in (None, "") for value in values)
        ]
    finally:
        workbook.close()


async def _rows_from_upload(upload: Any) -> list[dict[str, Any]]:
    filename = str(getattr(upload, "filename", "") or "").lower()
    data = await upload.read()
    if filename.endswith(".csv"):
        return _rows_from_csv(data)
    if filename.endswith((".xlsx", ".xlsm")):
        return _rows_from_xlsx(data)
    raise AppError(10001, "仅支持 csv/xlsx 文件", 400)


def _parse_rating(value: Any):
    if value is None or str(value).strip() == "":
        return None
    try:
        rating = int(float(value))
    except (TypeError, ValueError):
        return _INVALID
    if rating < 1 or rating > 5:
        return _INVALID
    return rating


async def _read_import_request(request: Request) -> tuple[int, str, int | None, list[dict[str, Any]]]:
    content_type = request.headers.get("content-type", "")
    if "application/json" in content_type:
        payload = ReviewImportRequest.model_validate(await request.json())
        return payload.merchant_id, payload.source, payload.product_id, payload.items
    if "multipart/form-data" in content_type or "application/x-www-form-urlencoded" in content_type:
        form = await request.form()
        try:
            merchant_id = int(form.get("merchant_id") or 0)
        except (TypeError, ValueError):
            raise AppError(10001, "merchant_id 必须为整数", 400) from None
        source = str(form.get("source") or "import").strip() or "import"
        product_raw = form.get("product_id")
        try:
            product_id = int(product_raw) if product_raw not in (None, "") else None
        except (TypeError, ValueError):
            raise AppError(10001, "product_id 必须为整数", 400) from None
        upload = form.get("file")
        if upload is None or not getattr(upload, "filename", None):
            raise AppError(10001, "缺少上传文件", 400)
        return merchant_id, source, product_id, await _rows_from_upload(upload)
    raise AppError(10001, "请使用 JSON 或文件上传方式导入", 400)


@router.post("/api/v1/reviews/import", summary="导入评论（JSON 或 csv/xlsx）")
async def import_reviews(
    request: Request,
    user: User = Depends(require_roles("operator")),
    db: Session = Depends(get_db),
):
    """导入评论并完成清洗、脱敏、去重。

    JSON 示例：{"merchant_id": 1, "source": "douyin",
    "items": [{"text": "面料很舒服", "rating": 5, "source_id": "r-1"}]}
    文件上传：multipart 字段 merchant_id、source、product_id、file（csv/xlsx）。
    """
    merchant_id, source, product_id, items = await _read_import_request(request)
    ensure_merchant_access(user, merchant_id)
    if db.get(Merchant, merchant_id) is None:
        raise AppError(30001, "商家不存在", 404)
    if product_id is not None:
        product = db.get(Product, product_id)
        if product is None or product.merchant_id != merchant_id:
            raise AppError(10001, "商品不属于该商家", 400)

    imported = 0
    skipped = 0
    errors: list[dict[str, Any]] = []
    seen: set[str] = set()

    for index, raw in enumerate(items):
        if not isinstance(raw, dict):
            errors.append({"index": index, "error": "评论格式应为对象"})
            continue
        raw_text = raw.get("text")
        if raw_text is None or not str(raw_text).strip():
            errors.append({"index": index, "error": "text 不能为空"})
            continue
        text = desensitize(clean_review(str(raw_text)))
        if not text:
            errors.append({"index": index, "error": "清洗后文本为空"})
            continue

        rating = _parse_rating(raw.get("rating"))
        if rating is _INVALID:
            errors.append({"index": index, "error": "rating 必须为 1-5"})
            continue

        source_id = raw.get("source_id")
        source_id = str(source_id).strip() if source_id not in (None, "") else None
        key = dedupe_key(merchant_id, source, text)
        if key in seen:
            skipped += 1
            continue
        seen.add(key)

        exists = (
            db.query(Review.id)
            .filter(Review.merchant_id == merchant_id, Review.dedupe_key == key)
            .first()
        )
        if exists:
            skipped += 1
            continue
        if source_id is not None:
            same_source = (
                db.query(Review.id)
                .filter(
                    Review.merchant_id == merchant_id,
                    Review.source == source,
                    Review.source_id == source_id,
                )
                .first()
            )
            if same_source:
                skipped += 1
                continue

        db.add(
            Review(
                merchant_id=merchant_id,
                product_id=product_id,
                text=text,
                rating=rating,
                source=source,
                source_id=source_id,
                dedupe_key=key,
                is_clean=True,
            )
        )
        imported += 1

    record(
        db,
        user,
        "IMPORT",
        "review",
        None,
        after={"merchant_id": merchant_id, "source": source, "imported": imported, "skipped": skipped},
        request_id=get_request_id(),
        ip=get_client_ip(request),
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        logger.warning("评论导入冲突, merchant_id=%s, source=%s", merchant_id, source, exc_info=True)
        raise AppError(40001, "导入数据存在冲突，请重试", 400) from exc

    logger.info(
        "评论导入完成, merchant_id=%s, source=%s, imported=%s, skipped=%s, errors=%s",
        merchant_id,
        source,
        imported,
        skipped,
        len(errors),
    )
    return {
        "merchant_id": merchant_id,
        "source": source,
        "imported": imported,
        "skipped": skipped,
        "errors": errors,
    }


@router.get("/api/v1/merchants/{merchant_id}/reviews", summary="商家评论列表")
def list_reviews(
    merchant_id: int,
    product_id: int | None = None,
    limit: int = 20,
    offset: int = 0,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """商家评论分页列表，text 已清洗脱敏。"""
    ensure_merchant_access(user, merchant_id)
    if db.get(Merchant, merchant_id) is None:
        raise AppError(30001, "商家不存在", 404)
    limit = max(1, min(limit, 200))
    offset = max(0, offset)
    q = db.query(Review).filter(Review.merchant_id == merchant_id)
    if product_id is not None:
        q = q.filter(Review.product_id == product_id)
    total = q.count()
    rows = q.order_by(Review.created_at.desc(), Review.id.desc()).offset(offset).limit(limit).all()
    return {"total": total, "limit": limit, "offset": offset, "items": [review_dict(row) for row in rows]}


@router.delete("/api/v1/reviews/{review_id}", summary="删除评论")
def delete_review(
    review_id: int,
    request: Request,
    user: User = Depends(require_roles("operator")),
    db: Session = Depends(get_db),
):
    """删除单条评论并写入审计（不记录评论正文）。"""
    review = db.get(Review, review_id)
    if review is None:
        raise AppError(30001, "评论不存在", 404)
    ensure_merchant_access(user, review.merchant_id)
    record(
        db,
        user,
        "DELETE",
        "review",
        review.id,
        before={
            "merchant_id": review.merchant_id,
            "product_id": review.product_id,
            "rating": review.rating,
            "source": review.source,
            "source_id": review.source_id,
        },
        request_id=get_request_id(),
        ip=get_client_ip(request),
    )
    db.delete(review)
    db.commit()
    return {"deleted": review_id}
