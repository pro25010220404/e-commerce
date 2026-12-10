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
    payload = loads(i.payload, {})
    return {
        "id": i.id,
        "merchant_id": i.merchant_id,
        "product_id": i.product_id,
        "kind": i.kind,
        "type": i.type or i.kind,
        "title": i.title,
        "detail": i.detail,
        "evidence": i.evidence,
        "confidence": i.confidence,
        "source_count": i.source_count,
        "payload": payload,
        "input_refs": payload.get("input_refs") or [],
        "model_version": i.model_version,
        "prompt_version": i.prompt_version,
        "cost_cents": payload.get("cost_cents"),
        "latency_ms": payload.get("latency_ms"),
        "created_at": i.created_at.isoformat() if i.created_at else None,
    }


def selling_point_dict(s) -> dict[str, Any]:
    return {
        "id": s.id,
        "merchant_id": s.merchant_id,
        "product_id": s.product_id,
        "point": s.point,
        "persona": s.persona,
        "scene": s.scene,
        "proof": s.proof,
        "evidence_refs": loads(s.evidence_refs, []),
        "source_insight_id": s.source_insight_id,
        "reuse_count": s.reuse_count,
        "status": s.status,
        "created_at": s.created_at.isoformat() if s.created_at else None,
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
        "ai_label": c.ai_label,
        "qc": loads(c.qc, None),
        "cost_cents": c.cost_cents,
        "model_version": c.model_version,
        "prompt_version": c.prompt_version,
        "input_refs": loads(c.input_refs, []),
        "latency_ms": c.latency_ms,
        "human_edit_ratio": c.human_edit_ratio,
        "reject_reason": c.reject_reason,
        "asset_urls": loads(c.asset_urls, {}),
        "created_at": c.created_at.isoformat() if c.created_at else None,
        "published_at": c.published_at.isoformat() if c.published_at else None,
    }


def task_dict(t) -> dict[str, Any]:
    return {
        "id": t.id,
        "type": t.type,
        "status": t.status,
        "payload": loads(t.payload, {}),
        "result": loads(t.result, None),
        "error": t.error,
        "attempts": t.attempts,
        "max_attempts": t.max_attempts,
        "merchant_id": t.merchant_id,
        "created_by": t.created_by,
        "started_at": t.started_at.isoformat() if t.started_at else None,
        "finished_at": t.finished_at.isoformat() if t.finished_at else None,
        "created_at": t.created_at.isoformat() if t.created_at else None,
    }


def publish_task_dict(p) -> dict[str, Any]:
    return {
        "id": p.id,
        "content_id": p.content_id,
        "merchant_id": p.merchant_id,
        "account": p.account,
        "mode": p.mode,
        "scheduled_at": p.scheduled_at.isoformat() if p.scheduled_at else None,
        "published_at": p.published_at.isoformat() if p.published_at else None,
        "platform_video_id": p.platform_video_id,
        "filing_id": p.filing_id,
        "ai_label_text": p.ai_label_text,
        "status": p.status,
        "error": p.error,
        "idempotency_key": p.idempotency_key,
        "created_at": p.created_at.isoformat() if p.created_at else None,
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
        "product_id": clip.product_id,
        "content_id": clip.content_id,
        "transcript": clip.transcript,
        "duration_s": round((clip.end_ms - clip.start_ms) / 1000),
    }


def review_dict(r) -> dict[str, Any]:
    return {
        "id": r.id,
        "merchant_id": r.merchant_id,
        "product_id": r.product_id,
        "text": r.text,
        "rating": r.rating,
        "source": r.source,
        "source_id": r.source_id,
        "sentiment": r.sentiment,
        "is_clean": r.is_clean,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    }


def knowledge_dict(k) -> dict[str, Any]:
    return {
        "id": k.id,
        "merchant_id": k.merchant_id,
        "type": k.type,
        "title": k.title,
        "content": k.content,
        "source": k.source,
        "version": k.version,
        "embedding_model": k.embedding_model,
        "status": k.status,
        "reuse_count": k.reuse_count,
        "created_at": k.created_at.isoformat() if k.created_at else None,
    }


def session_dict(s) -> dict[str, Any]:
    return {
        "id": s.id,
        "merchant_id": s.merchant_id,
        "title": s.title,
        "started_at": s.started_at.isoformat() if s.started_at else None,
        "duration_min": s.duration_min,
        "duration_s": s.duration_s,
        "status": s.status,
        "clip_count": s.clip_count,
        "store_id": s.store_id,
        "recording_url": s.recording_url,
        "asr_status": s.asr_status,
        "summary": s.summary,
    }
