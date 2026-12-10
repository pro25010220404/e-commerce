import re
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..core.audit import record
from ..core.context import get_client_ip, get_request_id
from ..core.errors import AppError
from ..core.permissions import ensure_merchant_access, require_roles
from ..core.security import get_current_user
from ..db import get_db
from ..models import KnowledgeItem, Merchant, User
from ..schemas import KnowledgeCreate, KnowledgeUpdate
from ..serializers import knowledge_dict
from ..services.rag import index_knowledge, search_knowledge

router = APIRouter(tags=["knowledge"])

KNOWLEDGE_TYPES = {
    "product",
    "craft",
    "qualification",
    "faq",
    "compliance",
    "brand",
    "user_language",
    "template",
    "case",
}


def _check_merchant(db: Session, user: User, merchant_id: int) -> Merchant:
    ensure_merchant_access(user, merchant_id)
    merchant = db.get(Merchant, merchant_id)
    if merchant is None:
        raise AppError(30001, "商家不存在", 404)
    return merchant


def _check_type(value: str | None) -> str:
    item_type = (value or "").strip()
    if not item_type:
        raise AppError(10001, "type 必填", 400)
    if item_type not in KNOWLEDGE_TYPES:
        raise AppError(10001, f"不支持的 type：{item_type}", 400)
    return item_type


def _audit_snapshot(item: KnowledgeItem) -> dict[str, Any]:
    """审计只记录元信息，知识正文可能含手机号/地址，不落审计。"""
    return {
        "merchant_id": item.merchant_id,
        "type": item.type,
        "title": item.title,
        "version": item.version,
        "status": item.status,
        "content_length": len(item.content or ""),
    }


def _default_title(content: str) -> str:
    first_line = content.strip().splitlines()[0] if content.strip() else ""
    return first_line.lstrip("# ").strip()[:60]


def _add_knowledge(
    db: Session,
    *,
    merchant_id: int,
    item_type: str,
    title: str,
    content: str,
    source: str,
) -> KnowledgeItem:
    content = content.strip()
    if not content:
        raise AppError(10001, "content 不能为空", 400)
    item = KnowledgeItem(
        merchant_id=merchant_id,
        type=item_type,
        title=(title or "").strip() or _default_title(content),
        content=content,
        source=source or "import",
        version=1,
        status="active",
    )
    db.add(item)
    db.flush()
    index_knowledge(db, item)
    return item


def _split_text_blocks(text: str) -> list[str]:
    blocks = [block.strip() for block in re.split(r"\n\s*\n+", text) if block.strip()]
    if len(blocks) == 1 and re.search(r"\n#{1,6}\s", blocks[0]):
        blocks = [block.strip() for block in re.split(r"\n(?=#{1,6}\s)", blocks[0]) if block.strip()]
    return blocks


def _normalize_import_item(raw: Any, source: str) -> dict[str, Any] | None:
    if isinstance(raw, str):
        return {"title": "", "content": raw, "source": source}
    if isinstance(raw, dict):
        content = raw.get("content") or raw.get("text") or ""
        return {
            "title": str(raw.get("title") or ""),
            "content": str(content),
            "source": str(raw.get("source") or source),
        }
    return None


@router.post("/api/v1/merchants/{merchant_id}/knowledge", summary="新增知识")
def create_knowledge(
    merchant_id: int,
    payload: KnowledgeCreate,
    request: Request,
    user: User = Depends(require_roles("operator")),
    db: Session = Depends(get_db),
):
    """新增知识条目并生成向量。

    示例：{"type": "faq", "title": "会不会掉色", "content": "活性印染，首洗浮色属正常现象。"}
    """
    _check_merchant(db, user, merchant_id)
    item = _add_knowledge(
        db,
        merchant_id=merchant_id,
        item_type=_check_type(payload.type),
        title=payload.title,
        content=payload.content,
        source=payload.source,
    )
    record(
        db,
        user,
        "CREATE",
        "knowledge",
        item.id,
        after=_audit_snapshot(item),
        request_id=get_request_id(),
        ip=get_client_ip(request),
    )
    db.commit()
    db.refresh(item)
    return knowledge_dict(item)


@router.post("/api/v1/merchants/{merchant_id}/knowledge/import", summary="批量导入知识")
async def import_knowledge(
    merchant_id: int,
    request: Request,
    type_: str | None = Query(None, alias="type"),
    user: User = Depends(require_roles("operator")),
    db: Session = Depends(get_db),
):
    """JSON 数组或 txt/md 批量导入，type 必填。

    JSON 示例：{"type": "faq", "items": [{"title": "掉色吗", "content": "..."}, "纯文本条目"]}
    文件上传：multipart 字段 type、file（txt/md）。
    """
    _check_merchant(db, user, merchant_id)
    content_type = request.headers.get("content-type", "")
    errors: list[dict[str, Any]] = []
    normalized: list[dict[str, Any]] = []
    item_type = type_

    if "application/json" in content_type:
        body = await request.json()
        if isinstance(body, dict):
            item_type = body.get("type") or item_type
            raw_items = body.get("items") or []
        elif isinstance(body, list):
            raw_items = body
        else:
            raise AppError(10001, "JSON 应为对象或数组", 400)
        for index, raw in enumerate(raw_items):
            item = _normalize_import_item(raw, "import")
            if item is None:
                errors.append({"index": index, "error": "条目应为字符串或对象"})
            else:
                normalized.append(item)
    elif "multipart/form-data" in content_type or "application/x-www-form-urlencoded" in content_type:
        form = await request.form()
        item_type = form.get("type") or item_type
        upload = form.get("file")
        if upload is None or not getattr(upload, "filename", None):
            raise AppError(10001, "缺少上传文件", 400)
        filename = str(upload.filename).lower()
        if not filename.endswith((".txt", ".md", ".markdown")):
            raise AppError(10001, "仅支持 txt/md 文件", 400)
        raw_bytes = await upload.read()
        try:
            text = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw_bytes.decode("gb18030", errors="ignore")
        normalized = [
            {"title": _default_title(block), "content": block, "source": "upload"}
            for block in _split_text_blocks(text)
        ]
    elif "text/plain" in content_type or "text/markdown" in content_type:
        text = (await request.body()).decode("utf-8-sig", errors="ignore")
        normalized = [
            {"title": _default_title(block), "content": block, "source": "upload"}
            for block in _split_text_blocks(text)
        ]
    else:
        raise AppError(10001, "请使用 JSON 或 txt/md 文件导入", 400)

    item_type = _check_type(item_type)
    if len(normalized) > 500:
        raise AppError(10001, "单次最多导入 500 条知识", 400)

    imported = 0
    for index, item in enumerate(normalized):
        if not item["content"].strip():
            errors.append({"index": index, "error": "content 不能为空"})
            continue
        _add_knowledge(
            db,
            merchant_id=merchant_id,
            item_type=item_type,
            title=item["title"],
            content=item["content"],
            source=item["source"],
        )
        imported += 1

    record(
        db,
        user,
        "IMPORT",
        "knowledge",
        None,
        after={"merchant_id": merchant_id, "type": item_type, "imported": imported},
        request_id=get_request_id(),
        ip=get_client_ip(request),
    )
    db.commit()
    return {"merchant_id": merchant_id, "type": item_type, "imported": imported, "errors": errors}


@router.get("/api/v1/merchants/{merchant_id}/knowledge", summary="知识列表")
def list_knowledge(
    merchant_id: int,
    type_: str | None = Query(None, alias="type"),
    q: str | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """按 type 与关键词筛选商家知识。"""
    _check_merchant(db, user, merchant_id)
    query = db.query(KnowledgeItem).filter(
        KnowledgeItem.merchant_id == merchant_id,
        KnowledgeItem.status == "active",
    )
    if type_:
        query = query.filter(KnowledgeItem.type == type_)
    if q and q.strip():
        keyword = q.strip()
        query = query.filter(
            or_(KnowledgeItem.title.contains(keyword), KnowledgeItem.content.contains(keyword))
        )
    rows = query.order_by(KnowledgeItem.id.desc()).limit(200).all()
    return [knowledge_dict(row) for row in rows]


@router.get("/api/v1/merchants/{merchant_id}/knowledge/search", summary="知识混合检索")
def search(
    merchant_id: int,
    q: str = Query(..., min_length=1, description="检索问题"),
    top_k: int = Query(5, ge=1, le=50),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """关键词 0.4 + 余弦相似度 0.6 混合检索，结果强制限定当前商家。"""
    _check_merchant(db, user, merchant_id)
    results = search_knowledge(db, merchant_id, q, top_k=top_k)
    return [
        {"item": knowledge_dict(row["item"]), "score": row["score"], "snippet": row["snippet"]}
        for row in results
    ]


@router.patch("/api/v1/knowledge/{knowledge_id}", summary="更新知识")
def update_knowledge(
    knowledge_id: int,
    payload: KnowledgeUpdate,
    request: Request,
    user: User = Depends(require_roles("operator")),
    db: Session = Depends(get_db),
):
    """更新知识；content 变更时 version+1 并重建 embedding。"""
    item = db.get(KnowledgeItem, knowledge_id)
    if item is None:
        raise AppError(30001, "知识不存在", 404)
    ensure_merchant_access(user, item.merchant_id)

    data = payload.model_dump(exclude_unset=True)
    before = _audit_snapshot(item)
    content_changed = "content" in data and (data["content"] or "").strip() != item.content
    type_changed = "type" in data and data["type"] != item.type

    if "type" in data:
        item.type = _check_type(data["type"])
    if "title" in data:
        item.title = (data["title"] or "").strip()
    if "content" in data:
        content = (data["content"] or "").strip()
        if not content:
            raise AppError(10001, "content 不能为空", 400)
        item.content = content
    if "source" in data:
        item.source = data["source"] or ""
    if "status" in data:
        item.status = data["status"] or "active"
    if content_changed:
        item.version += 1
    if content_changed or type_changed:
        index_knowledge(db, item)

    record(
        db,
        user,
        "UPDATE",
        "knowledge",
        item.id,
        before=before,
        after=_audit_snapshot(item),
        request_id=get_request_id(),
        ip=get_client_ip(request),
    )
    db.commit()
    db.refresh(item)
    return knowledge_dict(item)


@router.delete("/api/v1/knowledge/{knowledge_id}", summary="删除知识")
def delete_knowledge(
    knowledge_id: int,
    request: Request,
    user: User = Depends(require_roles("operator")),
    db: Session = Depends(get_db),
):
    """删除知识并写入审计。"""
    item = db.get(KnowledgeItem, knowledge_id)
    if item is None:
        raise AppError(30001, "知识不存在", 404)
    ensure_merchant_access(user, item.merchant_id)
    record(
        db,
        user,
        "DELETE",
        "knowledge",
        item.id,
        before={"merchant_id": item.merchant_id, "type": item.type, "title": item.title},
        request_id=get_request_id(),
        ip=get_client_ip(request),
    )
    db.delete(item)
    db.commit()
    return {"deleted": knowledge_id}
