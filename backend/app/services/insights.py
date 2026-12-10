"""评论洞察流水线。

流程严格对应项目计划书 4.4.2：
清洗去重 -> 方面抽取 -> 向量化 -> 相似度聚类 -> LLM 归纳 -> 校验原话 -> 入库。

所有结论必须至少带一条可在清洗后评论原文中精确匹配的原话，否则丢弃。
"""
from __future__ import annotations

import json
import logging
import math
import re
from typing import Any

from sqlalchemy.orm import Session

from ..core.audit import record
from ..core.errors import AppError
from ..models import AISample, Insight, Merchant, Product, Review, User
from ..serializers import insight_dict
from .embedding import get_embedding_provider
from .llm import INSIGHT_PROMPT_VERSION, get_llm, local_aspect
from .text import clean_review, desensitize

logger = logging.getLogger(__name__)

CLUSTER_THRESHOLD = 0.82
MAX_QUOTES = 5
MIN_VALID_REVIEWS = 5
INSIGHT_KINDS = {"persona", "pain", "selling_point", "angle"}
CONFIDENCE_LEVELS = {"高", "中", "低"}

_AD_PATTERNS = re.compile(
    r"(加微|加v|加薇|微信号|vx|qq群|刷单|代购|返现|兼职|私聊|扫码|点击链接|优惠券群)",
    re.IGNORECASE,
)
_QUOTE_WRAPPER = "“”\"'「」『』 "

_ASPECT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "aspects": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["review_id", "aspects"],
                "properties": {
                    "review_id": {"type": "integer"},
                    "aspects": {
                        "type": "object",
                        "properties": {
                            "persona": {"type": ["string", "null"]},
                            "persona_traits": {"type": "array", "items": {"type": "string"}},
                            "scene": {"type": ["string", "null"]},
                            "pain": {"type": ["string", "null"]},
                            "selling_point": {"type": ["string", "null"]},
                            "sentiment": {"type": "string"},
                        },
                    },
                },
            },
        }
    },
}

_SUMMARY_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "conclusions": {
            "type": "array",
            "maxItems": 3,
            "items": {
                "type": "object",
                "required": ["kind", "quotes"],
                "properties": {
                    "kind": {"enum": ["persona", "pain", "selling_point"]},
                    "quotes": {"type": "array", "items": {"type": "string"}},
                },
            },
        }
    },
}

_ANGLE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "angles": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["title", "detail", "quotes"],
                "properties": {
                    "title": {"type": "string"},
                    "detail": {"type": "string"},
                    "persona": {"type": "string"},
                    "point": {"type": "string"},
                    "quotes": {"type": "array", "items": {"type": "string"}},
                },
            },
        }
    },
}


def _parse_json(text: str) -> dict[str, Any]:
    value = (text or "").strip()
    if value.startswith("```"):
        value = re.sub(r"^```(?:json)?\s*", "", value)
        value = re.sub(r"\s*```$", "", value)
    try:
        data = json.loads(value)
        return data if isinstance(data, dict) else {}
    except (TypeError, ValueError):
        start, end = value.find("{"), value.rfind("}")
        if start < 0 or end <= start:
            return {}
        try:
            data = json.loads(value[start : end + 1])
            return data if isinstance(data, dict) else {}
        except (TypeError, ValueError):
            return {}


def _loads(value: str | None) -> dict[str, Any]:
    try:
        data = json.loads(value) if value else {}
        return data if isinstance(data, dict) else {}
    except (TypeError, ValueError):
        return {}


def _check_merchant_product(
    db: Session,
    *,
    merchant_id: int,
    product_id: int | None,
) -> Merchant:
    merchant = db.get(Merchant, merchant_id)
    if merchant is None:
        raise AppError(30001, "商家不存在", 404)
    if product_id is not None:
        product = db.get(Product, product_id)
        if product is None or product.merchant_id != merchant_id:
            raise AppError(10001, "商品不属于该商家", 400)
    return merchant


def _valid_reviews(
    db: Session,
    *,
    merchant_id: int,
    product_id: int | None,
) -> list[dict[str, Any]]:
    query = db.query(Review).filter(Review.merchant_id == merchant_id)
    if product_id is not None:
        query = query.filter(Review.product_id == product_id)
    rows = query.order_by(Review.id).all()

    seen: set[str] = set()
    valid: list[dict[str, Any]] = []
    for row in rows:
        text = desensitize(clean_review(row.text or "")).strip()
        if not text or _AD_PATTERNS.search(text):
            continue
        if text in seen:
            continue
        seen.add(text)
        valid.append({"review": row, "text": text, "rating": row.rating})
    return valid


def _aspects_by_review(
    *,
    db: Session,
    llm,
    reviews: list[dict[str, Any]],
    merchant_id: int,
):
    payload = {
        "reviews": [
            {"id": item["review"].id, "text": item["text"], "rating": item["rating"]}
            for item in reviews
        ]
    }
    messages = [
        {
            "role": "system",
            "content": (
                "你是评论方面抽取器。只输出 JSON：aspects 数组，每项包含 review_id、"
                "persona、persona_traits、scene、pain、selling_point、sentiment。"
                "不得编造评论中没有的信息。"
            ),
        },
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]
    result = llm.complete(
        db=db,
        task="review_aspects",
        messages=messages,
        schema=_ASPECT_SCHEMA,
        merchant_id=merchant_id,
        ref_type="merchant",
        ref_id=merchant_id,
    )
    data = _parse_json(result["text"])
    mapped: dict[int, dict[str, Any]] = {}
    for item in data.get("aspects") or []:
        if not isinstance(item, dict):
            continue
        try:
            review_id = int(item.get("review_id"))
        except (TypeError, ValueError):
            continue
        aspects = item.get("aspects")
        if isinstance(aspects, dict):
            mapped[review_id] = aspects
    return mapped, result


def _normalize_aspect(aspect: dict[str, Any], *, text: str, rating: int | None) -> dict[str, Any]:
    fallback = local_aspect(text, rating)
    normalized = dict(fallback)
    for key in ("persona", "scene", "pain", "selling_point", "sentiment"):
        value = aspect.get(key)
        if isinstance(value, str) and value.strip():
            normalized[key] = value.strip()
    traits = aspect.get("persona_traits")
    if isinstance(traits, list):
        cleaned = [str(item).strip() for item in traits if str(item).strip()]
        if cleaned:
            normalized["persona_traits"] = cleaned[:5]
    return normalized


def _cosine(left: list[float], right: list[float]) -> float:
    return sum(a * b for a, b in zip(left, right))


def _cluster(vectors: list[list[float]], threshold: float = CLUSTER_THRESHOLD) -> list[list[int]]:
    """贪心相似度聚类；HDBSCAN 可在后续替换，接口保持返回下标簇。"""
    clusters: list[dict[str, Any]] = []
    for index, vector in enumerate(vectors):
        best_index = -1
        best_score = threshold
        for cluster_index, cluster in enumerate(clusters):
            score = _cosine(cluster["centroid"], vector)
            if score >= best_score:
                best_index = cluster_index
                best_score = score
        if best_index < 0:
            clusters.append({"members": [index], "centroid": list(vector)})
            continue
        cluster = clusters[best_index]
        count = len(cluster["members"])
        centroid = [(old * count + value) / (count + 1) for old, value in zip(cluster["centroid"], vector)]
        norm = math.sqrt(sum(item * item for item in centroid)) or 1.0
        cluster["centroid"] = [item / norm for item in centroid]
        cluster["members"].append(index)
    return [cluster["members"] for cluster in clusters]


def _clean_quote(raw: Any) -> str:
    value = str(raw or "").strip().strip(_QUOTE_WRAPPER)
    for suffix in ("……", "…", "..."):
        if value.endswith(suffix):
            value = value[: -len(suffix)].rstrip()
    return value


def _valid_quotes(values: Any, texts: list[str]) -> list[str]:
    """只保留能在本簇评论原文中精确匹配的原话。"""
    if isinstance(values, str):
        values = [values]
    if not isinstance(values, list):
        return []
    quotes: list[str] = []
    for raw in values:
        quote = _clean_quote(raw)
        if len(quote) < 2 or quote in quotes:
            continue
        if any(quote in text for text in texts):
            quotes.append(quote)
        if len(quotes) >= MAX_QUOTES:
            break
    return quotes


def _confidence(source_count: int, quotes: list[str]) -> str:
    if source_count >= 12 and len(quotes) >= 2:
        return "高"
    if source_count >= 5:
        return "中"
    return "低"


def _conclusion(
    *,
    kind: str,
    item: dict[str, Any],
    cluster_texts: list[str],
    cluster_ids: list[int],
) -> dict[str, Any] | None:
    if kind not in INSIGHT_KINDS:
        return None
    quotes = _valid_quotes(item.get("quotes") or item.get("evidence"), cluster_texts)
    if not quotes:
        return None
    source_count = len(cluster_ids)
    base = {
        "kind": kind,
        "quotes": quotes,
        "source_count": source_count,
        "input_refs": list(cluster_ids),
        "confidence": _confidence(source_count, quotes),
    }
    if kind == "persona":
        name = str(item.get("name") or "").strip()
        if not name:
            return None
        traits = [
            str(trait).strip()
            for trait in item.get("traits") or []
            if str(trait).strip()
        ][:5]
        base.update({"title": name[:160], "traits": traits})
        base["detail"] = "；".join(traits) or "评论中反复出现的人群特征"
        base["payload"] = {"name": base["title"], "traits": traits, "quotes": quotes}
        return base
    if kind == "pain":
        text = str(item.get("text") or "").strip()
        if not text:
            return None
        base.update({"title": text[:160], "text": text})
        base["detail"] = f"{source_count} 条有效评论提及该问题"
        base["payload"] = {"text": base["title"], "quotes": quotes}
        return base
    if kind == "selling_point":
        point = str(item.get("point") or "").strip()
        if not point:
            return None
        persona = str(item.get("persona") or "").strip()
        angle = str(item.get("angle") or "").strip()
        base.update(
            {
                "title": point[:160],
                "point": point,
                "evidence": quotes[0],
                "persona": persona,
                "angle": angle,
                "selling_point": point,
            }
        )
        base["detail"] = "；".join(part for part in (f"人群：{persona}" if persona else "", angle) if part)
        base["payload"] = {
            "point": point,
            "evidence": quotes[0],
            "persona": persona,
            "angle": angle,
            "quotes": quotes,
        }
        return base
    return None


def _summarize_cluster(
    *,
    db: Session,
    llm,
    cluster_index: int,
    views: list[dict[str, Any]],
    merchant_id: int,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    cluster_texts = [item["text"] for item in views]
    cluster_ids = [item["review"].id for item in views]
    payload = {
        "cluster_id": cluster_index,
        "max_conclusions": 3,
        "reviews": [
            {
                "id": item["review"].id,
                "text": item["text"],
                "rating": item["rating"],
                "aspects": item["aspects"],
            }
            for item in views
        ],
    }
    messages = [
        {
            "role": "system",
            "content": (
                "你是评论洞察归纳器。针对给定评论簇输出 1-3 条结论，结论类型只能是 "
                "persona、pain、selling_point。每条结论的 quotes 必须是评论原文中的连续片段，"
                "不得改写。没有可靠原话时不要输出该结论。只输出 JSON：{conclusions: [...]}。"
            ),
        },
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]
    result = llm.complete(
        db=db,
        task="insight_summary",
        messages=messages,
        schema=_SUMMARY_SCHEMA,
        merchant_id=merchant_id,
        ref_type="merchant",
        ref_id=merchant_id,
    )
    data = _parse_json(result["text"])
    conclusions = []
    for item in (data.get("conclusions") or [])[:3]:
        if not isinstance(item, dict):
            continue
        conclusion = _conclusion(
            kind=str(item.get("kind") or ""),
            item=item,
            cluster_texts=cluster_texts,
            cluster_ids=cluster_ids,
        )
        if conclusion is not None:
            conclusions.append(conclusion)
    return conclusions, result


def _merge_conclusions(conclusions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged: dict[tuple[str, str], dict[str, Any]] = {}
    for item in conclusions:
        key = (item["kind"], item["title"].strip())
        if key not in merged:
            cloned = {**item, "quotes": list(item["quotes"])}
            merged[key] = cloned
            continue
        target = merged[key]
        for quote in item["quotes"]:
            if quote not in target["quotes"] and len(target["quotes"]) < MAX_QUOTES:
                target["quotes"].append(quote)
        target["source_count"] += item["source_count"]
        target["input_refs"] = sorted(set(target["input_refs"]) | set(item["input_refs"]))
        target["confidence"] = _confidence(target["source_count"], target["quotes"])
        if item["kind"] == "persona":
            target["traits"] = list(dict.fromkeys(target.get("traits", []) + item.get("traits", [])))[:5]
            target["detail"] = "；".join(target["traits"])
            target["payload"] = {
                "name": target["title"],
                "traits": target["traits"],
                "quotes": target["quotes"],
            }
        elif item["kind"] == "pain":
            target["detail"] = f"{target['source_count']} 条有效评论提及该问题"
            target["payload"] = {"text": target["title"], "quotes": target["quotes"]}
        else:
            target["evidence"] = target["quotes"][0]
            target["detail"] = item.get("detail", "")
            target["payload"] = {
                "point": target["title"],
                "evidence": target["evidence"],
                "persona": item.get("persona", ""),
                "angle": item.get("angle", ""),
                "quotes": target["quotes"],
            }
    return sorted(merged.values(), key=lambda item: (-item["source_count"], item["kind"], item["title"]))


def _build_angles(
    *,
    db: Session,
    llm,
    points: list[dict[str, Any]],
    all_texts: list[str],
    merchant_id: int,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    if not points:
        return [], None
    top = sorted(points, key=lambda item: -item["source_count"])[:4]
    payload = {
        "points": [
            {
                "point": item["title"],
                "persona": item["payload"].get("persona", ""),
                "quotes": item["quotes"][:3],
            }
            for item in top
        ]
    }
    messages = [
        {
            "role": "system",
            "content": (
                "你是短视频编导。基于给定卖点与原话，生成最多 4 个可执行拍摄角度，"
                "只输出 JSON：{angles: [{title, detail, persona, point, quotes}]}。"
                "quotes 必须从输入原话中原样复制，point 必须是输入卖点之一。"
            ),
        },
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]
    result = llm.complete(
        db=db,
        task="insight_angles",
        messages=messages,
        schema=_ANGLE_SCHEMA,
        merchant_id=merchant_id,
        ref_type="merchant",
        ref_id=merchant_id,
    )
    data = _parse_json(result["text"])
    point_by_name = {item["title"]: item for item in top}
    angles: list[dict[str, Any]] = []
    for raw in data.get("angles") or []:
        if not isinstance(raw, dict):
            continue
        title = str(raw.get("title") or "").strip()
        detail = str(raw.get("detail") or "").strip()
        if not title or not detail:
            continue
        point_name = str(raw.get("point") or "").strip()
        point = point_by_name.get(point_name)
        fallback_quotes = point["quotes"] if point else []
        quotes = _valid_quotes(raw.get("quotes"), all_texts) or _valid_quotes(fallback_quotes, all_texts)
        if not quotes:
            continue
        source_count = point["source_count"] if point else 1
        input_refs = point["input_refs"] if point else []
        angles.append(
            {
                "kind": "angle",
                "title": title[:160],
                "detail": detail,
                "quotes": quotes,
                "source_count": source_count,
                "input_refs": input_refs,
                "confidence": _confidence(source_count, quotes),
                "payload": {
                    "title": title[:160],
                    "detail": detail,
                    "persona": str(raw.get("persona") or ""),
                    "point": point_name,
                    "quotes": quotes,
                },
            }
        )
        if len(angles) >= 4:
            break
    return angles, result


def _insight_row(
    merchant_id: int,
    product_id: int | None,
    item: dict[str, Any],
    *,
    cost_cents: int,
    latency_ms: int,
) -> Insight:
    payload = {
        **item["payload"],
        "quotes": item["quotes"],
        "source_count": item["source_count"],
        "confidence": item["confidence"],
        "input_refs": item["input_refs"],
        "cost_cents": cost_cents,
        "latency_ms": latency_ms,
    }
    return Insight(
        merchant_id=merchant_id,
        product_id=product_id,
        kind=item["kind"],
        type=item["kind"],
        title=item["title"][:160],
        detail=item.get("detail", ""),
        evidence="\n".join(item["quotes"]),
        confidence=item["confidence"],
        source_count=item["source_count"],
        payload=json.dumps(payload, ensure_ascii=False),
        model_version=item.get("model_version"),
        prompt_version=item.get("prompt_version"),
    )


def analyze_merchant_insights(
    db: Session,
    *,
    user: User,
    merchant_id: int,
    product_id: int | None = None,
    request_id: str = "",
    ip: str = "",
) -> dict[str, Any]:
    """同步执行评论洞察，并事务性替换该商家/商品范围内的洞察。"""
    try:
        _check_merchant_product(db, merchant_id=merchant_id, product_id=product_id)
        reviews = _valid_reviews(db, merchant_id=merchant_id, product_id=product_id)
        if len(reviews) < MIN_VALID_REVIEWS:
            raise AppError(40001, "资料不足：有效评论少于 5 条", 422)

        llm = get_llm()
        calls: list[dict[str, Any]] = []

        aspects_map, aspect_call = _aspects_by_review(
            db=db, llm=llm, reviews=reviews, merchant_id=merchant_id
        )
        calls.append(aspect_call)
        for item in reviews:
            review = item["review"]
            aspect = _normalize_aspect(
                aspects_map.get(review.id, {}), text=item["text"], rating=review.rating
            )
            item["aspects"] = aspect
            review.sentiment = aspect.get("sentiment")
            review.aspects = json.dumps(aspect, ensure_ascii=False)

        vectors = get_embedding_provider().embed([item["text"] for item in reviews])
        clusters = _cluster(vectors)

        raw_conclusions: list[dict[str, Any]] = []
        for cluster_index, members in enumerate(clusters):
            cluster_views = [reviews[index] for index in members]
            conclusions, summary_call = _summarize_cluster(
                db=db,
                llm=llm,
                cluster_index=cluster_index,
                views=cluster_views,
                merchant_id=merchant_id,
            )
            calls.append(summary_call)
            raw_conclusions.extend(conclusions)

        merged = _merge_conclusions(raw_conclusions)
        by_kind = {kind: [item for item in merged if item["kind"] == kind] for kind in INSIGHT_KINDS}
        angles, angle_call = _build_angles(
            db=db,
            llm=llm,
            points=by_kind["selling_point"],
            all_texts=[item["text"] for item in reviews],
            merchant_id=merchant_id,
        )
        if angle_call is not None:
            calls.append(angle_call)

        model_version = calls[-1]["model"] if calls else "mock-llm-v1"
        cost_cents = sum(int(call.get("cost_cents") or 0) for call in calls)
        latency_ms = sum(int(call.get("latency_ms") or 0) for call in calls)
        for item in merged + angles:
            item["model_version"] = model_version
            item["prompt_version"] = INSIGHT_PROMPT_VERSION

        before_query = db.query(Insight).filter(Insight.merchant_id == merchant_id)
        if product_id is not None:
            before_query = before_query.filter(Insight.product_id == product_id)
        before_count = before_query.count()
        before_query.delete(synchronize_session=False)

        rows = [
            _insight_row(
                merchant_id,
                product_id,
                item,
                cost_cents=cost_cents,
                latency_ms=latency_ms,
            )
            for item in merged + angles
        ]
        db.add_all(rows)

        personas = [
            {"name": item["title"], "traits": item.get("traits", []), "quotes": item["quotes"]}
            for item in merged
            if item["kind"] == "persona"
        ]
        pains = [
            {"text": item["title"], "quotes": item["quotes"]}
            for item in merged
            if item["kind"] == "pain"
        ]
        selling_points = [
            {
                "point": item["title"],
                "evidence": item.get("evidence", item["quotes"][0]),
                "persona": item["payload"].get("persona", ""),
                "angle": item["payload"].get("angle", ""),
                "quotes": item["quotes"],
            }
            for item in merged
            if item["kind"] == "selling_point"
        ]
        angle_output = [
            {
                "title": item["title"],
                "detail": item["detail"],
                "persona": item["payload"].get("persona", ""),
                "quotes": item["quotes"],
            }
            for item in angles
        ]
        coverage = {"reviews": len(reviews), "clusters": len(clusters)}
        input_refs = [item["review"].id for item in reviews]

        output = {
            "merchant_id": merchant_id,
            "product_id": product_id,
            "personas": personas,
            "pains": pains,
            "selling_points": selling_points,
            "angles": angle_output,
            "coverage": coverage,
            "model_version": model_version,
            "prompt_version": INSIGHT_PROMPT_VERSION,
            "input_refs": input_refs,
            "cost_cents": cost_cents,
            "latency_ms": latency_ms,
        }
        db.add(
            AISample(
                merchant_id=merchant_id,
                task_type="insight",
                input=json.dumps(
                    {
                        "merchant_id": merchant_id,
                        "product_id": product_id,
                        "review_ids": input_refs,
                        "prompt_version": INSIGHT_PROMPT_VERSION,
                    },
                    ensure_ascii=False,
                ),
                ai_output=json.dumps(output, ensure_ascii=False),
                model_version=model_version,
            )
        )
        record(
            db,
            user,
            "ANALYZE",
            "merchant",
            merchant_id,
            before={"insight_count": before_count},
            after={
                "insight_count": len(rows),
                "review_count": len(reviews),
                "cluster_count": len(clusters),
                "cost_cents": cost_cents,
            },
            request_id=request_id,
            ip=ip,
        )
        db.commit()
        for row in rows:
            db.refresh(row)
        output["count"] = len(rows)
        output["items"] = [insight_dict(row) for row in rows]
        logger.info(
            "评论洞察完成, merchant_id=%s, product_id=%s, reviews=%s, clusters=%s, insights=%s",
            merchant_id,
            product_id,
            len(reviews),
            len(clusters),
            len(rows),
        )
        return output
    except Exception:
        db.rollback()
        raise


def _snapshot(insight: Insight) -> dict[str, Any]:
    return {
        "merchant_id": insight.merchant_id,
        "product_id": insight.product_id,
        "kind": insight.kind,
        "title": insight.title,
        "confidence": insight.confidence,
        "source_count": insight.source_count,
        "evidence_count": len([line for line in (insight.evidence or "").splitlines() if line.strip()]),
    }


def _sync_payload_title(payload: dict[str, Any], kind: str, title: str) -> None:
    """人工改名后同步 payload 中的类型专属标题字段。"""
    if kind == "persona":
        payload["name"] = title
    elif kind == "pain":
        payload["text"] = title
    elif kind == "selling_point":
        payload["point"] = title
    else:
        payload["title"] = title


def _normalize_evidence(value: Any) -> list[str]:
    if value is None:
        return []
    values = [value] if isinstance(value, str) else value
    if not isinstance(values, list):
        return []
    result: list[str] = []
    for item in values:
        for line in str(item).splitlines():
            text = line.strip()
            if text and text not in result:
                result.append(text)
    return result


def update_insight(
    db: Session,
    *,
    insight: Insight,
    user: User,
    data: dict[str, Any],
    request_id: str = "",
    ip: str = "",
) -> Insight:
    """人工编辑 / 合并 / 拆分洞察，并写审计。"""
    action = str(data.get("action") or "edit").strip().lower()
    before = _snapshot(insight)
    try:
        if action == "merge":
            merge_ids = [int(item) for item in data.get("merge_ids") or [] if int(item) != insight.id]
            if not merge_ids:
                raise AppError(10001, "merge_ids 不能为空", 400)
            others = (
                db.query(Insight)
                .filter(
                    Insight.id.in_(merge_ids),
                    Insight.merchant_id == insight.merchant_id,
                )
                .all()
            )
            if len(others) != len(set(merge_ids)):
                raise AppError(30001, "待合并的洞察不存在", 404)
            for other in others:
                if other.kind != insight.kind or other.product_id != insight.product_id:
                    raise AppError(40001, "只能合并同类型、同商品的洞察", 400)
            quotes = _normalize_evidence(insight.evidence)
            for other in others:
                for quote in _normalize_evidence(other.evidence):
                    if quote not in quotes:
                        quotes.append(quote)
                insight.source_count += other.source_count
                db.delete(other)
            insight.evidence = "\n".join(quotes)
            insight.confidence = _confidence(insight.source_count, quotes)
            payload = _loads(insight.payload)
            payload["quotes"] = quotes
            payload["source_count"] = insight.source_count
            payload["confidence"] = insight.confidence
            payload["input_refs"] = sorted(
                set(payload.get("input_refs") or [])
                | {ref for other in others for ref in (_loads(other.payload).get("input_refs") or [])}
            )
            insight.payload = json.dumps(payload, ensure_ascii=False)
            audit_action = "MERGE"
        elif action == "split":
            split_items = data.get("split_items") or []
            if not isinstance(split_items, list) or not split_items:
                raise AppError(10001, "split_items 不能为空", 400)
            base_quotes = _normalize_evidence(insight.evidence)
            share = max(1, insight.source_count // len(split_items))
            first = split_items[0] if isinstance(split_items[0], dict) else {}
            insight.title = str(first.get("title") or insight.title).strip()[:160] or insight.title
            insight.detail = str(first.get("detail") or insight.detail)
            first_quotes = _normalize_evidence(first.get("evidence")) or base_quotes
            insight.evidence = "\n".join(first_quotes)
            insight.source_count = share
            payload = _loads(insight.payload)
            payload["quotes"] = first_quotes
            payload["source_count"] = share
            _sync_payload_title(payload, insight.kind, insight.title)
            insight.payload = json.dumps(payload, ensure_ascii=False)
            for raw in split_items[1:]:
                if not isinstance(raw, dict):
                    continue
                title = str(raw.get("title") or "").strip()
                if not title:
                    continue
                quotes = _normalize_evidence(raw.get("evidence")) or base_quotes
                child_payload = {
                    "quotes": quotes,
                    "source_count": share,
                    "confidence": insight.confidence,
                    "input_refs": [],
                }
                _sync_payload_title(child_payload, insight.kind, title[:160])
                if insight.kind == "selling_point" and quotes:
                    child_payload["evidence"] = quotes[0]
                db.add(
                    Insight(
                        merchant_id=insight.merchant_id,
                        product_id=insight.product_id,
                        kind=insight.kind,
                        type=insight.kind,
                        title=title[:160],
                        detail=str(raw.get("detail") or insight.detail),
                        evidence="\n".join(quotes),
                        confidence=insight.confidence,
                        source_count=share,
                        payload=json.dumps(child_payload, ensure_ascii=False),
                        model_version=insight.model_version,
                        prompt_version=insight.prompt_version,
                    )
                )
            audit_action = "SPLIT"
        else:
            kind = data.get("kind")
            if kind is not None:
                if kind not in INSIGHT_KINDS:
                    raise AppError(10001, "不支持的洞察类型", 400)
                insight.kind = kind
                insight.type = kind
            if "title" in data:
                title = str(data.get("title") or "").strip()
                if not title:
                    raise AppError(10001, "title 不能为空", 400)
                insight.title = title[:160]
            if "detail" in data:
                insight.detail = str(data.get("detail") or "")
            if "confidence" in data:
                confidence = str(data.get("confidence") or "").strip()
                if confidence not in CONFIDENCE_LEVELS:
                    raise AppError(10001, "confidence 必须是 高/中/低", 400)
                insight.confidence = confidence
            if "evidence" in data:
                quotes = _normalize_evidence(data.get("evidence"))
                insight.evidence = "\n".join(quotes)
            else:
                quotes = _normalize_evidence(insight.evidence)
            payload = _loads(insight.payload)
            _sync_payload_title(payload, insight.kind, insight.title)
            payload["quotes"] = quotes
            payload["confidence"] = insight.confidence
            payload["source_count"] = insight.source_count
            insight.payload = json.dumps(payload, ensure_ascii=False)
            audit_action = "UPDATE"

        record(
            db,
            user,
            audit_action,
            "insight",
            insight.id,
            before=before,
            after=_snapshot(insight),
            request_id=request_id,
            ip=ip,
        )
        db.commit()
        db.refresh(insight)
        return insight
    except Exception:
        db.rollback()
        raise
