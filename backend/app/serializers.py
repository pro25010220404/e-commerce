import json
from typing import Any


def loads(value: str, default: Any):
    try:
        return json.loads(value) if value else default
    except Exception:
        return default


def merchant_dict(m) -> dict[str, Any]:
    overall = round(
        m.score_content * 0.25
        + m.score_product * 0.25
        + m.score_conversion * 0.2
        + m.score_fulfillment * 0.15
        + m.score_compliance * 0.15
    )
    return {
        "id": m.id,
        "name": m.name,
        "category": m.category,
        "city": m.city,
        "contact": m.contact,
        "store_url": m.store_url,
        "status": m.status,
        "score": overall,
        "scores": {
            "content": m.score_content,
            "product": m.score_product,
            "conversion": m.score_conversion,
            "fulfillment": m.score_fulfillment,
            "compliance": m.score_compliance,
        },
        "gmv_month": m.gmv_month,
        "followers": m.followers,
        "created_at": m.created_at.isoformat() if m.created_at else None,
    }


def product_dict(p) -> dict[str, Any]:
    points = [x.strip() for x in (p.selling_points or "").split("|") if x.strip()]
    return {
        "id": p.id,
        "merchant_id": p.merchant_id,
        "name": p.name,
        "sku": p.sku,
        "price": p.price,
        "cost": p.cost,
        "commission_rate": p.commission_rate,
        "stock": p.stock,
        "selling_points": points,
        "status": p.status,
    }


def insight_dict(i) -> dict[str, Any]:
    return {
        "id": i.id,
        "merchant_id": i.merchant_id,
        "product_id": i.product_id,
        "kind": i.kind,
        "title": i.title,
        "detail": i.detail,
        "evidence": i.evidence,
        "confidence": i.confidence,
        "source_count": i.source_count,
        "created_at": i.created_at.isoformat() if i.created_at else None,
    }


def content_dict(c) -> dict[str, Any]:
    return {
        "id": c.id,
        "merchant_id": c.merchant_id,
        "product_id": c.product_id,
        "title": c.title,
        "content_type": c.content_type,
        "hook": c.hook,
        "status": c.status,
        "script": loads(c.script_json, {}),
        "evidence": loads(c.evidence, []),
        "confidence": c.confidence,
        "ai_generated": c.ai_generated,
        "cost_cents": c.cost_cents,
        "created_at": c.created_at.isoformat() if c.created_at else None,
        "published_at": c.published_at.isoformat() if c.published_at else None,
    }


def clip_dict(clip) -> dict[str, Any]:
    return {
        "id": clip.id,
        "session_id": clip.session_id,
        "start_ms": clip.start_ms,
        "end_ms": clip.end_ms,
        "score": clip.score,
        "reason": clip.reason,
        "status": clip.status,
        "duration_s": round((clip.end_ms - clip.start_ms) / 1000),
    }


def session_dict(s) -> dict[str, Any]:
    return {
        "id": s.id,
        "merchant_id": s.merchant_id,
        "title": s.title,
        "started_at": s.started_at.isoformat() if s.started_at else None,
        "duration_min": s.duration_min,
        "status": s.status,
        "clip_count": s.clip_count,
    }
