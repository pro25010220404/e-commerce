"""卖点卡生成与维护。

卖点卡只能建立在可追溯证据上：评论（review）或知识条目（knowledge）。
模型返回的每张卡必须带 ``evidence_refs``，引用不存在的证据会被丢弃；
完全没有可用证据时不调用模型，直接返回「资料不足」。
"""
from __future__ import annotations

import json
import logging
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..core.audit import record
from ..core.errors import AppError
from ..core.permissions import ensure_merchant_access
from ..models import Insight, KnowledgeItem, Merchant, Product, Review, SellingPoint, User
from ..serializers import product_dict, selling_point_dict
from .llm import get_llm
from .rag import search_knowledge

logger = logging.getLogger(__name__)

_KNOWLEDGE_TYPES = ["product", "craft", "qualification", "brand"]
_PROMPT = """你是抖音床品商家的卖点策划。
只能依据用户消息中的 evidence 生成卖点卡，禁止编造参数、功效与资质。
每张卖点卡必须引用至少 1 条 evidence，evidence_refs 使用 {"type": "knowledge|review", "id": 数字}。
没有证据支撑的卖点不要生成；证据不足时返回 {"cards": []}。
输出 JSON：{"cards": [{"point": "...", "persona": "...", "scene": "...",
"proof": "...", "evidence_refs": [{"type": "review", "id": 1}]}]}"""


class _EvidenceRef(BaseModel):
    type: Literal["knowledge", "review"]
    id: int = Field(ge=1)


class _Card(BaseModel):
    point: str = Field(..., min_length=1, max_length=255)
    persona: str = Field("", max_length=120)
    scene: str = Field("", max_length=120)
    proof: str = ""
    evidence_refs: list[_EvidenceRef] = Field(default_factory=list)
    confidence: Literal["高", "中", "低"] = "中"


class _CardPayload(BaseModel):
    cards: list[_Card] = Field(default_factory=list)


def _clip(value: Any, limit: int) -> str:
    text = str(value or "").strip()
    return text if len(text) <= limit else text[:limit] + "…"


def _merchant_and_product(
    db: Session, merchant_id: int, product_id: int | None
) -> tuple[Merchant, Product | None]:
    merchant = db.get(Merchant, merchant_id)
    if merchant is None:
        raise AppError(30001, "商家不存在", 404)
    product = None
    if product_id is not None:
        product = db.get(Product, product_id)
        if product is None:
            raise AppError(30001, "商品不存在", 404)
        if product.merchant_id != merchant_id:
            raise AppError(10001, "商品不属于该商家", 400)
    return merchant, product


def _load_insights(
    db: Session, merchant_id: int, product_id: int | None
) -> list[Insight]:
    query = db.query(Insight).filter(Insight.merchant_id == merchant_id)
    if product_id is not None:
        query = query.filter(
            or_(Insight.product_id == product_id, Insight.product_id.is_(None))
        )
    return query.order_by(Insight.id.desc()).limit(60).all()


def _load_reviews(db: Session, merchant_id: int, product_id: int | None) -> list[Review]:
    query = db.query(Review).filter(
        Review.merchant_id == merchant_id,
        Review.is_clean.is_(True),
    )
    if product_id is not None:
        query = query.filter(
            or_(Review.product_id == product_id, Review.product_id.is_(None))
        )
    return query.order_by(Review.id.desc()).limit(40).all()


def _search_knowledge(
    db: Session, merchant_id: int, merchant: Merchant, product: Product | None, insights: list[Insight]
) -> list[dict[str, Any]]:
    parts = [merchant.category or ""]
    if product is not None:
        parts.extend([product.name, product.title or "", product.selling_points or ""])
    parts.extend(insight.title for insight in insights[:8])
    query = " ".join(part for part in parts if part).strip() or "产品卖点 材质 场景"
    return search_knowledge(
        db,
        merchant_id,
        query,
        top_k=8,
        types=_KNOWLEDGE_TYPES,
    )


def _build_context(
    db: Session, merchant: Merchant, product: Product | None
) -> dict[str, Any]:
    insights = _load_insights(db, merchant.id, product.id if product else None)
    reviews = _load_reviews(db, merchant.id, product.id if product else None)
    knowledge = _search_knowledge(db, merchant.id, merchant, product, insights)

    evidence: list[dict[str, Any]] = []
    for row in knowledge:
        item: KnowledgeItem = row["item"]
        evidence.append(
            {
                "ref_type": "knowledge",
                "ref_id": item.id,
                "title": item.title,
                "text": _clip(item.content or item.title, 600),
            }
        )
    for review in reviews:
        evidence.append(
            {
                "ref_type": "review",
                "ref_id": review.id,
                "title": f"评论 #{review.id}",
                "text": _clip(review.text, 300),
            }
        )

    hints: list[str] = []
    if product is not None:
        hints.extend(
            part.strip()
            for part in (product.selling_points or "").split("|")
            if part.strip()
        )
    hints.extend(
        insight.title.strip()
        for insight in insights
        if insight.kind == "selling_point" and insight.title.strip()
    )

    return {
        "insights": insights,
        "reviews": reviews,
        "knowledge": knowledge,
        "evidence": evidence,
        "hints": list(dict.fromkeys(hints)),
    }


def _payload(
    merchant: Merchant, product: Product | None, context: dict[str, Any]
) -> dict[str, Any]:
    return {
        "merchant": {
            "id": merchant.id,
            "name": merchant.name,
            "category": merchant.category,
        },
        "product": product_dict(product) if product is not None else None,
        "selling_points_hint": context["hints"],
        "insights": [
            {
                "id": insight.id,
                "kind": insight.kind,
                "title": insight.title,
                "detail": _clip(insight.detail, 400),
                "confidence": insight.confidence,
            }
            for insight in context["insights"]
        ],
        "knowledge": [
            {
                "id": row["item"].id,
                "type": row["item"].type,
                "title": row["item"].title,
                "content": _clip(row["item"].content, 600),
                "score": row["score"],
            }
            for row in context["knowledge"]
        ],
        "reviews": [
            {
                "id": review.id,
                "text": _clip(review.text, 300),
                "rating": review.rating,
            }
            for review in context["reviews"]
        ],
        "evidence": context["evidence"],
    }


def _parse_cards(text: str) -> _CardPayload:
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("卖点卡结果应为 JSON 对象")
    return _CardPayload.model_validate(data)


def _evidence_catalog(context: dict[str, Any]) -> dict[tuple[str, int], dict[str, Any]]:
    return {
        (item["ref_type"], int(item["ref_id"])): item for item in context["evidence"]
    }


def _source_insight_id(point: str, insights: list[Insight]) -> int | None:
    for insight in insights:
        if insight.kind != "selling_point":
            continue
        title = (insight.title or "").strip()
        if title and (title == point or title in point or point in title):
            return insight.id
    return None


def _upsert_card(
    db: Session,
    *,
    merchant_id: int,
    product_id: int | None,
    card: _Card,
    proof: str,
    source_insight_id: int | None,
) -> SellingPoint:
    query = db.query(SellingPoint).filter(
        SellingPoint.merchant_id == merchant_id,
        SellingPoint.point == card.point,
    )
    if product_id is None:
        query = query.filter(SellingPoint.product_id.is_(None))
    else:
        query = query.filter(SellingPoint.product_id == product_id)
    row = query.order_by(SellingPoint.id.desc()).first()
    refs = [ref.model_dump() for ref in card.evidence_refs]
    if row is None:
        row = SellingPoint(
            merchant_id=merchant_id,
            product_id=product_id,
            point=card.point,
            persona=card.persona or None,
            scene=card.scene or None,
            proof=proof,
            evidence_refs=json.dumps(refs, ensure_ascii=False),
            source_insight_id=source_insight_id,
            status="active",
        )
        db.add(row)
    else:
        row.persona = card.persona or None
        row.scene = card.scene or None
        row.proof = proof
        row.evidence_refs = json.dumps(refs, ensure_ascii=False)
        row.source_insight_id = source_insight_id or row.source_insight_id
        row.status = "active"
    db.flush()
    return row


def generate_selling_points(
    db: Session,
    *,
    merchant_id: int,
    product_id: int | None = None,
    user: User | None = None,
    request_id: str = "",
    ip: str = "",
) -> dict[str, Any]:
    """生成并保存卖点卡；证据不足时返回 message=资料不足，不调用模型。"""
    merchant, product = _merchant_and_product(db, merchant_id, product_id)
    context = _build_context(db, merchant, product)
    if not context["evidence"]:
        logger.info(
            "卖点卡生成跳过, reason=资料不足, merchant_id=%s, product_id=%s",
            merchant_id,
            product_id,
        )
        return {
            "merchant_id": merchant_id,
            "product_id": product_id,
            "generated": 0,
            "cards": [],
            "message": "资料不足",
        }

    messages = [
        {"role": "system", "content": _PROMPT},
        {
            "role": "user",
            "content": json.dumps(
                _payload(merchant, product, context), ensure_ascii=False
            ),
        },
    ]
    result = get_llm().complete(
        db=db,
        task="selling_point_cards",
        messages=messages,
        schema={"type": "object", "required": ["cards"]},
        merchant_id=merchant_id,
        ref_type="selling_point",
        ref_id=product_id,
    )

    try:
        parsed = _parse_cards(result["text"])
    except Exception as exc:  # noqa: BLE001 - 模型输出不可控，统一转为业务异常
        logger.warning(
            "卖点卡解析失败, merchant_id=%s, product_id=%s, error=%s",
            merchant_id,
            product_id,
            exc,
        )
        db.commit()  # 保留本次模型调用日志，便于排查
        raise AppError(50001, "卖点卡生成结果解析失败", 502) from exc

    catalog = _evidence_catalog(context)
    saved: list[SellingPoint] = []
    confidence_by_point: dict[str, str] = {}
    seen: set[str] = set()
    for card in parsed.cards:
        point = card.point.strip()
        if not point or point in seen:
            continue
        valid_refs = [
            ref for ref in card.evidence_refs if (ref.type, ref.id) in catalog
        ]
        if not valid_refs:
            # 没有可追溯证据的卖点不生成
            continue
        proof = card.proof.strip()
        if not proof:
            proof = str(catalog[(valid_refs[0].type, valid_refs[0].id)]["text"])
        card = card.model_copy(
            update={
                "point": point,
                "evidence_refs": valid_refs,
            }
        )
        saved.append(
            _upsert_card(
                db,
                merchant_id=merchant_id,
                product_id=product_id,
                card=card,
                proof=_clip(proof, 400),
                source_insight_id=_source_insight_id(point, context["insights"]),
            )
        )
        confidence_by_point[point] = card.confidence
        seen.add(point)

    record(
        db,
        user,
        "GENERATE",
        "selling_point",
        product_id,
        after={
            "merchant_id": merchant_id,
            "product_id": product_id,
            "generated": len(saved),
            "ids": [row.id for row in saved],
            "model": result["model"],
            "prompt_version": result["prompt_version"],
        },
        request_id=request_id,
        ip=ip,
    )
    db.commit()
    logger.info(
        "卖点卡生成完成, merchant_id=%s, product_id=%s, generated=%s, model=%s",
        merchant_id,
        product_id,
        len(saved),
        result["model"],
    )
    return {
        "merchant": {"id": merchant.id, "name": merchant.name},
        "product": product_dict(product) if product is not None else None,
        "merchant_id": merchant_id,
        "product_id": product_id,
        "generated": len(saved),
        "cards": [
            {
                **selling_point_dict(row),
                "confidence": confidence_by_point.get(row.point, "中"),
            }
            for row in saved
        ],
        "model": result["model"],
        "prompt_version": result["prompt_version"],
        "latency_ms": result["latency_ms"],
        "cost_cents": result["cost_cents"],
        "message": "" if saved else "资料不足：模型未找到有证据支撑的卖点",
    }


def list_selling_points(
    db: Session,
    *,
    merchant_id: int,
    product_id: int | None = None,
    include_deleted: bool = False,
) -> list[SellingPoint]:
    query = db.query(SellingPoint).filter(SellingPoint.merchant_id == merchant_id)
    if product_id is not None:
        query = query.filter(SellingPoint.product_id == product_id)
    if not include_deleted:
        query = query.filter(SellingPoint.status == "active")
    return query.order_by(SellingPoint.id.desc()).limit(500).all()


def active_cards(
    db: Session, *, merchant_id: int, product_id: int | None = None
) -> list[SellingPoint]:
    return list_selling_points(db, merchant_id=merchant_id, product_id=product_id)


def update_selling_point(
    db: Session,
    *,
    selling_point_id: int,
    data: dict[str, Any],
    user: User,
    request_id: str = "",
    ip: str = "",
) -> SellingPoint:
    row = db.get(SellingPoint, selling_point_id)
    if row is None or row.status == "deleted":
        raise AppError(30001, "卖点卡不存在", 404)
    ensure_merchant_access(user, row.merchant_id)

    before = selling_point_dict(row)
    for field in ("point", "persona", "scene", "proof", "status"):
        if field in data:
            value = data[field]
            if field == "point" and not str(value or "").strip():
                raise AppError(10001, "point 不能为空", 400)
            setattr(row, field, value)
    record(
        db,
        user,
        "UPDATE",
        "selling_point",
        row.id,
        before=before,
        after=selling_point_dict(row),
        request_id=request_id,
        ip=ip,
    )
    db.commit()
    db.refresh(row)
    return row


def delete_selling_point(
    db: Session,
    *,
    selling_point_id: int,
    user: User,
    request_id: str = "",
    ip: str = "",
) -> SellingPoint:
    row = db.get(SellingPoint, selling_point_id)
    if row is None or row.status == "deleted":
        raise AppError(30001, "卖点卡不存在", 404)
    ensure_merchant_access(user, row.merchant_id)
    before = selling_point_dict(row)
    row.status = "deleted"
    record(
        db,
        user,
        "DELETE",
        "selling_point",
        row.id,
        before=before,
        after={"status": "deleted"},
        request_id=request_id,
        ip=ip,
    )
    db.commit()
    db.refresh(row)
    return row
