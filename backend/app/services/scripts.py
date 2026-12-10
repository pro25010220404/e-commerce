"""脚本生成与内容流转。

一次生成 3 版脚本，分别使用不同钩子、人群与证明方式：
1. Pydantic 严格校验结构化 JSON，失败自动重试 1 次；
2. 仍失败返回 502，并把最近一次原始输出写入 ``ai_samples``；
3. 生成后逐版调用合规质检，P0 风险随结果返回（不在此处阻断，
   进入 ready 时统一由 ``assert_content_ready`` 拦截）。
"""
from __future__ import annotations

import difflib
import json
import logging
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from ..core.audit import record
from ..core.errors import AppError
from ..core.permissions import ensure_merchant_access
from ..models import AISample, Content, Merchant, Product, SellingPoint, User
from ..schemas import ScriptVariant
from ..serializers import loads, product_dict
from .compliance import assert_content_ready, check_text
from .llm import get_llm
from .selling_points import active_cards, generate_selling_points

logger = logging.getLogger(__name__)

_ALLOWED_STATUS = {"draft", "review", "ready", "published"}
_SCRIPT_PROMPT = """你是抖音床品商家的短视频脚本编导。
基于给定卖点卡与证据生成恰好 3 版脚本，三版必须在钩子、目标人群、证明方式上明显不同。
禁止编造参数、功效、资质；禁止极限词与虚假价格。
输出 JSON：{"variants": [{"label": "...", "hook": "...", "angle": "...",
"scenes": [{"range": "0-3s", "visual": "...", "voiceover": "..."}],
"duration": 30, "tone": "...", "objective": "...", "selling_points": ["..."],
"evidence": ["..."], "confidence": "高|中|低", "cost_cents": 0,
"ai_generated": true, "model": "...", "prompt_version": "...",
"input_refs": [{"type": "review", "id": 1}]}]}"""


def _resolve_merchant_product(
    db: Session, merchant_id: int, product_id: int | None
) -> tuple[Merchant, Product]:
    merchant = db.get(Merchant, merchant_id)
    if merchant is None:
        raise AppError(30001, "商家不存在", 404)
    if product_id is not None:
        product = db.get(Product, product_id)
        if product is None:
            raise AppError(30001, "商品不存在", 404)
        if product.merchant_id != merchant_id:
            raise AppError(10001, "商品不属于该商家", 400)
        return merchant, product
    product = (
        db.query(Product)
        .filter(Product.merchant_id == merchant_id)
        .order_by(Product.id)
        .first()
    )
    if product is None:
        raise AppError(40001, "商家暂无商品，无法生成脚本", 400)
    return merchant, product


def _load_cards(
    db: Session, merchant: Merchant, product: Product, user: User | None, request_id: str, ip: str
) -> list[SellingPoint]:
    cards = active_cards(db, merchant_id=merchant.id, product_id=product.id)
    if cards:
        return cards
    result = generate_selling_points(
        db,
        merchant_id=merchant.id,
        product_id=product.id,
        user=user,
        request_id=request_id,
        ip=ip,
    )
    if not result.get("generated"):
        raise AppError(40001, "资料不足：请先补充评论或知识资料", 422)
    cards = active_cards(db, merchant_id=merchant.id, product_id=product.id)
    if not cards:
        raise AppError(40001, "资料不足：请先补充评论或知识资料", 422)
    return cards


def _card_refs(card: SellingPoint) -> list[dict[str, Any]]:
    refs = loads(card.evidence_refs, [])
    if not isinstance(refs, list):
        return []
    output = []
    for ref in refs:
        if not isinstance(ref, dict):
            continue
        ref_type = str(ref.get("type") or "")
        try:
            ref_id = int(ref.get("id"))
        except (TypeError, ValueError):
            continue
        if ref_type in {"knowledge", "review"} and ref_id >= 1:
            output.append({"type": ref_type, "id": ref_id})
    return output


def _unique_refs(cards: list[SellingPoint]) -> list[dict[str, Any]]:
    keys: set[tuple[str, int]] = set()
    for card in cards:
        for ref in _card_refs(card):
            keys.add((ref["type"], ref["id"]))
    return [{"type": ref_type, "id": ref_id} for ref_type, ref_id in sorted(keys)]


def _script_payload(
    merchant: Merchant,
    product: Product,
    cards: list[SellingPoint],
    objective: str,
    tone: str,
    duration: int,
    refs: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "merchant": {"id": merchant.id, "name": merchant.name, "category": merchant.category},
        "product": product_dict(product),
        "objective": objective,
        "tone": tone,
        "duration": duration,
        "selling_points": [
            {
                "id": card.id,
                "point": card.point,
                "persona": card.persona,
                "scene": card.scene,
                "proof": card.proof,
                "evidence_refs": _card_refs(card),
            }
            for card in cards
        ],
        "input_refs": refs,
    }


def _strip_fence(text: str) -> str:
    raw = (text or "").strip()
    if raw.startswith("```"):
        lines = raw.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        raw = "\n".join(lines).strip()
    start = raw.find("{")
    end = raw.rfind("}")
    if start >= 0 and end > start:
        raw = raw[start : end + 1]
    return raw


def _parse_variants(
    text: str,
    *,
    result: dict[str, Any],
    input_refs: list[dict[str, Any]],
) -> list[ScriptVariant]:
    data = json.loads(_strip_fence(text))
    rows = data.get("variants") if isinstance(data, dict) else None
    if not isinstance(rows, list) or len(rows) != 3:
        raise ValueError("variants 必须恰好 3 个")
    share = max(1, (int(result.get("cost_cents") or 0) + 2) // 3)
    variants: list[ScriptVariant] = []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("每个 variant 必须是对象")
        row = dict(row)
        row["model"] = result["model"]
        row["prompt_version"] = result["prompt_version"]
        row.setdefault("cost_cents", share)
        row["latency_ms"] = int(result.get("latency_ms") or 0)
        row.setdefault("input_refs", input_refs)
        variants.append(ScriptVariant.model_validate(row))
    return variants


def _variant_text(variant: ScriptVariant) -> str:
    parts = [variant.hook, variant.angle, variant.tone, variant.objective]
    for scene in variant.scenes:
        parts.extend([scene.visual, scene.voiceover])
    parts.extend(variant.selling_points)
    parts.extend(variant.evidence)
    return "\n".join(part for part in parts if part)


def _all_strings(value: Any, output: list[str]) -> None:
    if isinstance(value, str):
        text = value.strip()
        if text:
            output.append(text)
    elif isinstance(value, dict):
        for item in value.values():
            _all_strings(item, output)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _all_strings(item, output)


def _script_text(value: Any) -> str:
    if not isinstance(value, dict):
        return str(value or "")
    parts: list[str] = []
    for key in ("hook", "angle"):
        if value.get(key):
            parts.append(str(value[key]))
    for scene in value.get("scenes") or []:
        if isinstance(scene, dict):
            for key in ("range", "visual", "voiceover"):
                if scene.get(key):
                    parts.append(str(scene[key]))
    for point in value.get("selling_points") or []:
        if point:
            parts.append(str(point))
    if not parts:
        _all_strings(value, parts)
    return "\n".join(dict.fromkeys(parts))


def _edit_ratio(before: Any, after: Any) -> float:
    old_text = _script_text(before)
    new_text = _script_text(after)
    if not old_text:
        return 1.0 if new_text else 0.0
    ratio = difflib.SequenceMatcher(None, old_text, new_text).ratio()
    return round(max(0.0, min(1.0, 1.0 - ratio)), 4)


def _audit_snapshot(content: Content) -> dict[str, Any]:
    return {
        "merchant_id": content.merchant_id,
        "product_id": content.product_id,
        "title": content.title,
        "status": content.status,
        "model": content.model_version,
        "prompt_version": content.prompt_version,
        "human_edit_ratio": content.human_edit_ratio,
    }


def generate_script_variants(
    db: Session,
    *,
    merchant_id: int,
    product_id: int | None = None,
    objective: str = "卖点种草",
    tone: str = "真实、克制、不夸张",
    duration: int = 30,
    user: User | None = None,
    request_id: str = "",
    ip: str = "",
) -> dict[str, Any]:
    """生成 3 版脚本；解析失败重试 1 次，仍失败写 AISample 并返回 502。"""
    merchant, product = _resolve_merchant_product(db, merchant_id, product_id)
    cards = _load_cards(db, merchant, product, user, request_id, ip)
    refs = _unique_refs(cards)
    payload = _script_payload(
        merchant, product, cards, objective, tone, duration, refs
    )
    messages = [
        {"role": "system", "content": _SCRIPT_PROMPT},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]
    client = get_llm()

    last_error = ""
    last_text = ""
    last_result: dict[str, Any] | None = None
    variants: list[ScriptVariant] | None = None
    for attempt in (1, 2):
        result = client.complete(
            db=db,
            task="script_variants",
            messages=messages,
            schema={"type": "object", "required": ["variants"]},
            merchant_id=merchant_id,
            ref_type="content",
            ref_id=product.id,
        )
        last_result = result
        last_text = result["text"]
        try:
            variants = _parse_variants(result["text"], result=result, input_refs=refs)
            break
        except Exception as exc:  # noqa: BLE001 - 模型输出不可控，统一重试/转业务异常
            last_error = f"{type(exc).__name__}: {exc}"
            logger.warning(
                "脚本 Schema 校验失败, attempt=%s, merchant_id=%s, product_id=%s, error=%s",
                attempt,
                merchant_id,
                product.id,
                last_error,
            )

    if variants is None:
        db.add(
            AISample(
                merchant_id=merchant_id,
                task_type="script_variants",
                input=json.dumps(payload, ensure_ascii=False),
                ai_output=last_text,
                accepted=False,
                reason=f"Schema 校验失败（已重试 1 次）：{last_error}",
                model_version=(last_result or {}).get("model"),
            )
        )
        db.commit()
        raise AppError(90001, "脚本生成结果解析失败，请稍后重试", 502)

    assert last_result is not None
    for variant in variants:
        variant.qc = check_text(
            _variant_text(variant),
            product,
            ai_generated=variant.ai_generated,
        )

    db.commit()  # 落 AICallLog
    logger.info(
        "脚本生成完成, merchant_id=%s, product_id=%s, variants=%s, model=%s, prompt_version=%s",
        merchant_id,
        product.id,
        len(variants),
        last_result["model"],
        last_result["prompt_version"],
    )
    return {
        "merchant": {"id": merchant.id, "name": merchant.name},
        "product": product_dict(product),
        "variants": [variant.model_dump() for variant in variants],
        "model": last_result["model"],
        "prompt_version": last_result["prompt_version"],
        "latency_ms": last_result["latency_ms"],
        "cost_cents": last_result["cost_cents"],
        "input_refs": refs,
        "selling_point_ids": [card.id for card in cards],
    }


def list_contents(
    db: Session,
    *,
    merchant_id: int | None = None,
    status: str | None = None,
) -> list[Content]:
    query = db.query(Content)
    if merchant_id is not None:
        query = query.filter(Content.merchant_id == merchant_id)
    if status:
        query = query.filter(Content.status == status)
    return query.order_by(Content.created_at.desc(), Content.id.desc()).limit(500).all()


def get_content(db: Session, *, content_id: int, user: User) -> Content:
    content = db.get(Content, content_id)
    if content is None:
        raise AppError(30001, "内容不存在", 404)
    ensure_merchant_access(user, content.merchant_id)
    return content


def save_content(
    db: Session,
    *,
    merchant_id: int,
    product_id: int | None,
    title: str,
    content_type: str,
    variant: ScriptVariant,
    user: User,
    request_id: str = "",
    ip: str = "",
) -> Content:
    """保存人工采纳的脚本，进入 review，并写入审计。"""
    merchant = db.get(Merchant, merchant_id)
    if merchant is None:
        raise AppError(30001, "商家不存在", 404)
    product = db.get(Product, product_id) if product_id is not None else None
    if product_id is not None:
        if product is None:
            raise AppError(30001, "商品不存在", 404)
        if product.merchant_id != merchant_id:
            raise AppError(10001, "商品不属于该商家", 400)

    script = variant.model_dump()
    qc = check_text(
        _variant_text(variant),
        product,
        ai_generated=variant.ai_generated,
    )
    content = Content(
        merchant_id=merchant_id,
        product_id=product_id,
        title=(title or "").strip()[:200] or variant.hook[:200],
        content_type=content_type or "video",
        hook=variant.hook,
        status="review",
        script_json=json.dumps(script, ensure_ascii=False),
        evidence=json.dumps(variant.evidence, ensure_ascii=False),
        confidence=variant.confidence,
        ai_generated=variant.ai_generated,
        cost_cents=variant.cost_cents,
        qc=json.dumps(qc, ensure_ascii=False),
        ai_label=variant.ai_generated,
        model_version=variant.model,
        prompt_version=variant.prompt_version,
        input_refs=json.dumps(
            [ref.model_dump() for ref in variant.input_refs], ensure_ascii=False
        ),
        latency_ms=variant.latency_ms,
        human_edit_ratio=0.0,
    )
    db.add(content)
    db.flush()
    record(
        db,
        user,
        "CREATE",
        "content",
        content.id,
        after=_audit_snapshot(content),
        request_id=request_id,
        ip=ip,
    )
    db.commit()
    db.refresh(content)
    logger.info(
        "采纳脚本入库, content_id=%s, merchant_id=%s, model=%s, prompt_version=%s",
        content.id,
        merchant_id,
        content.model_version,
        content.prompt_version,
    )
    return content


def update_content_script(
    db: Session,
    *,
    content_id: int,
    script: ScriptVariant,
    title: str | None,
    hook: str | None,
    user: User,
    request_id: str = "",
    ip: str = "",
) -> Content:
    """人工修改脚本，按文本编辑距离计算 human_edit_ratio。"""
    content = get_content(db, content_id=content_id, user=user)
    before = _audit_snapshot(content)
    old_script = loads(content.script_json, {})
    new_script = script.model_dump()
    ratio = _edit_ratio(old_script, new_script)

    content.script_json = json.dumps(new_script, ensure_ascii=False)
    content.hook = (hook if hook is not None else script.hook)[:255]
    if title is not None:
        content.title = title.strip()[:200]
    content.evidence = json.dumps(script.evidence, ensure_ascii=False)
    content.confidence = script.confidence
    content.human_edit_ratio = ratio
    content.qc = None
    if content.status in {"ready", "published"}:
        content.status = "review"
    record(
        db,
        user,
        "UPDATE_SCRIPT",
        "content",
        content.id,
        before=before,
        after={**_audit_snapshot(content), "human_edit_ratio": ratio},
        request_id=request_id,
        ip=ip,
    )
    db.commit()
    db.refresh(content)
    logger.info(
        "脚本人工修改, content_id=%s, human_edit_ratio=%s, status=%s",
        content.id,
        ratio,
        content.status,
    )
    return content


def update_content_status(
    db: Session,
    *,
    content_id: int,
    status: str,
    user: User,
    request_id: str = "",
    ip: str = "",
) -> Content:
    """流转状态；ready 前重新质检，P0 未解决抛 409。"""
    if status not in _ALLOWED_STATUS:
        raise AppError(10001, f"不支持的状态：{status}", 400)
    content = get_content(db, content_id=content_id, user=user)
    before = {"status": content.status}
    if status == "ready":
        assert_content_ready(
            db,
            content=content,
            user=user,
            request_id=request_id,
            ip=ip,
        )
    content.status = status
    if status == "published":
        content.published_at = datetime.utcnow()
    record(
        db,
        user,
        "UPDATE",
        "content",
        content.id,
        before=before,
        after={"status": content.status},
        request_id=request_id,
        ip=ip,
    )
    db.commit()
    db.refresh(content)
    return content


def submit_feedback(
    db: Session,
    *,
    content_id: int,
    accepted: bool,
    reason: str,
    user: User,
    request_id: str = "",
    ip: str = "",
) -> dict[str, Any]:
    """记录采纳/拒绝样本；拒绝必须写原因。"""
    content = get_content(db, content_id=content_id, user=user)
    reason = (reason or "").strip()
    if not accepted and not reason:
        raise AppError(10001, "拒绝脚本时必须填写拒绝原因", 400)

    content.reject_reason = None if accepted else reason
    sample = AISample(
        merchant_id=content.merchant_id,
        task_type="script_variants",
        input=json.dumps(
            {
                "content_id": content.id,
                "title": content.title,
                "input_refs": loads(content.input_refs, []),
            },
            ensure_ascii=False,
        ),
        ai_output=content.script_json,
        human_output=reason or "采纳",
        accepted=accepted,
        reason=reason or None,
        model_version=content.model_version,
    )
    db.add(sample)
    db.flush()
    record(
        db,
        user,
        "FEEDBACK",
        "content",
        content.id,
        after={
            "accepted": accepted,
            "reason": reason,
            "sample_id": sample.id,
        },
        request_id=request_id,
        ip=ip,
    )
    db.commit()
    logger.info(
        "脚本反馈, content_id=%s, accepted=%s, sample_id=%s",
        content.id,
        accepted,
        sample.id,
    )
    return {
        "content_id": content.id,
        "accepted": accepted,
        "reason": reason,
        "sample_id": sample.id,
        "status": content.status,
    }
