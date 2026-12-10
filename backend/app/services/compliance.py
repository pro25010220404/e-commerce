"""内容合规质检。

规则库在 ``app/data/compliance_rules.json``，覆盖：
极限词、功效承诺、价格宣传、资质提醒与 AI 生成内容标识。

检查结果统一为::

    {
      "passed": bool,
      "risks": [{"level": "P0/P1", "rule": str, "excerpt": str, "suggestion": str}],
      "version": str,
      "checked_at": ISO8601
    }

``passed`` 只表示没有 P0 阻断项；P1 作为提醒保留，但允许内容进入 ready。
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from ..core.audit import record
from ..core.errors import AppError
from ..models import Content, Product, PublishTask, User

logger = logging.getLogger(__name__)

_RULES_PATH = Path(__file__).resolve().parent.parent / "data" / "compliance_rules.json"
_LEVEL_ORDER = {"P0": 0, "P1": 1}

_PRICE_RANGE_RE = re.compile(
    r"(\d+(?:\.\d{1,2})?)\s*(?:-|~|—|至|到)\s*(\d+(?:\.\d{1,2})?)\s*(?:元|块)"
)
_PRICE_SYMBOL_RE = re.compile(r"[¥￥]\s*(\d+(?:\.\d{1,2})?)")
_PRICE_UNIT_RE = re.compile(r"(\d+(?:\.\d{1,2})?)\s*(?:元|块)")


def _load_rules() -> dict[str, Any]:
    try:
        with _RULES_PATH.open("r", encoding="utf-8") as file:
            data = json.load(file)
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001 - 规则文件缺失时退回空规则，不能阻断服务启动
        logger.warning("合规规则加载失败, path=%s", _RULES_PATH, exc_info=True)
        return {"version": "compliance.v1", "rules": {}}


_RULES = _load_rules()


def _rule(name: str) -> dict[str, Any]:
    rules = _RULES.get("rules")
    if not isinstance(rules, dict):
        return {}
    value = rules.get(name)
    return value if isinstance(value, dict) else {}


def _rule_version() -> str:
    return str(_RULES.get("version") or "compliance.v1")


def _checked_at() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _excluded_spans(text: str, phrases: list[Any]) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    haystack = text.lower()
    for phrase in phrases:
        needle = str(phrase or "").strip().lower()
        if not needle:
            continue
        start = 0
        while True:
            index = haystack.find(needle, start)
            if index < 0:
                break
            spans.append((index, index + len(needle)))
            start = index + max(1, len(needle))
    return spans


def _overlaps(start: int, end: int, spans: list[tuple[int, int]]) -> bool:
    return any(start < span_end and end > span_start for span_start, span_end in spans)


def _term_spans(
    text: str,
    term: str,
    excluded: list[tuple[int, int]],
) -> list[tuple[int, int]]:
    needle = term.strip()
    if not needle:
        return []
    haystack = text.lower()
    needle = needle.lower()
    spans: list[tuple[int, int]] = []
    start = 0
    while True:
        index = haystack.find(needle, start)
        if index < 0:
            break
        end = index + len(needle)
        if not _overlaps(index, end, excluded):
            spans.append((index, end))
        start = index + max(1, len(needle))
    return spans


def _snippet(text: str, start: int, end: int, radius: int = 16) -> str:
    left = max(0, start - radius)
    right = min(len(text), end + radius)
    return re.sub(r"\s+", " ", text[left:right]).strip()


def _match_rule(text: str, name: str) -> list[tuple[str, str, int, int, str]]:
    """返回 (level, rule, start, end, suggestion)，同一规则内优先保留更长词。"""
    config = _rule(name)
    terms = [str(item) for item in config.get("terms") or [] if str(item).strip()]
    if not terms:
        return []
    default_level = str(config.get("level") or "P1")
    term_levels = config.get("term_levels") if isinstance(config.get("term_levels"), dict) else {}
    suggestion = str(config.get("suggestion") or "")
    excluded = _excluded_spans(text, config.get("exclude_terms") or [])

    matches: list[tuple[str, str, int, int, str]] = []
    for term in terms:
        level = str(term_levels.get(term) or default_level)
        for start, end in _term_spans(text, term, excluded):
            matches.append((level, name, start, end, suggestion))

    # “全网最低”已经覆盖“最低”，同规则内不再重复报短词。
    matches.sort(key=lambda item: (-(item[3] - item[2]), item[2]))
    kept: list[tuple[str, str, int, int, str]] = []
    for item in matches:
        _, _, start, end, _ = item
        if any(start < kept_end and end > kept_start for _, _, kept_start, kept_end, _ in kept):
            continue
        kept.append(item)
    kept.sort(key=lambda item: item[2])
    return kept


def _add_risk(
    risks: list[dict[str, str]],
    seen: set[tuple[str, str, str]],
    *,
    level: str,
    rule: str,
    excerpt: str,
    suggestion: str,
) -> None:
    key = (level, rule, excerpt)
    if key in seen:
        return
    seen.add(key)
    risks.append(
        {
            "level": level,
            "rule": rule,
            "excerpt": excerpt,
            "suggestion": suggestion,
        }
    )


def _product_value(product: Any, name: str) -> Any:
    if product is None:
        return None
    if isinstance(product, dict):
        return product.get(name)
    return getattr(product, name, None)


def _to_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _format_amount(value: float) -> str:
    if abs(value - round(value)) < 0.001:
        return str(int(round(value)))
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _extract_prices(text: str) -> list[float]:
    amounts: set[float] = set()

    def add(raw: str) -> None:
        value = _to_float(raw)
        if value is not None and value >= 0:
            amounts.add(round(value, 2))

    for match in _PRICE_RANGE_RE.finditer(text):
        add(match.group(1))
        add(match.group(2))
    for match in _PRICE_SYMBOL_RE.finditer(text):
        add(match.group(1))
    for match in _PRICE_UNIT_RE.finditer(text):
        add(match.group(1))

    return sorted(amounts)


def _is_empty_value(value: Any) -> bool:
    if value is None or value is False:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, tuple, set)):
        return all(_is_empty_value(item) for item in value)
    if isinstance(value, dict):
        return all(_is_empty_value(item) for item in value.values())
    return False


def _qualification_empty(value: Any) -> bool:
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return True
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError):
            return False
        return _is_empty_value(parsed)
    return _is_empty_value(value)


def _is_ai_generated(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"1", "true", "yes", "y"}


def check_text(
    text: str,
    product: Any = None,
    *,
    ai_generated: bool = False,
    ai_label_text: str | None = None,
) -> dict[str, Any]:
    """检查一段文案。

    - 极限词、价格宣传、功效承诺按规则库命中；
    - 出现 “199 元/¥199/199块” 等价格时与 ``product.price`` 比对，不一致记 P0；
    - 商品 ``qualification`` 为空时，A 类/抗菌/防螨等表述记 P1；
    - AI 生成内容缺少 ``ai_label_text`` 时记 P1。
    """
    content = str(text or "")
    risks: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()

    for rule_name in ("absolute_terms", "efficacy_claims", "price_claims"):
        for level, rule, start, end, suggestion in _match_rule(content, rule_name):
            _add_risk(
                risks,
                seen,
                level=level,
                rule=rule,
                excerpt=_snippet(content, start, end),
                suggestion=suggestion,
            )

    product_price = _to_float(_product_value(product, "price"))
    if product_price is not None:
        for amount in _extract_prices(content):
            if abs(amount - product_price) <= 0.01:
                continue
            _add_risk(
                risks,
                seen,
                level="P0",
                rule="price_consistency",
                excerpt=f"{_format_amount(amount)} 元",
                suggestion=(
                    f"正文价格 {_format_amount(amount)} 元与商品价格 "
                    f"{_format_amount(product_price)} 元不一致，请统一价格后再发布"
                ),
            )

    qualification = _rule("qualification")
    product_qualification = _product_value(product, "qualification")
    if product is not None and _qualification_empty(product_qualification):
        for trigger in qualification.get("trigger_terms") or []:
            spans = _term_spans(content, str(trigger), [])
            if not spans:
                continue
            start, end = spans[0]
            _add_risk(
                risks,
                seen,
                level=str(qualification.get("level") or "P1"),
                rule="qualification",
                excerpt=_snippet(content, start, end),
                suggestion=str(qualification.get("suggestion") or ""),
            )

    if _is_ai_generated(ai_generated) and not str(ai_label_text or "").strip():
        ai_rule = _rule("ai_label")
        _add_risk(
            risks,
            seen,
            level=str(ai_rule.get("level") or "P1"),
            rule="ai_label",
            excerpt="AI 生成内容",
            suggestion=str(ai_rule.get("suggestion") or ""),
        )

    risks.sort(key=lambda item: (_LEVEL_ORDER.get(item["level"], 9), item["rule"], item["excerpt"]))
    return {
        "passed": not any(item["level"] == "P0" for item in risks),
        "risks": risks,
        "version": _rule_version(),
        "checked_at": _checked_at(),
    }


def _load_json(value: str | None) -> dict[str, Any]:
    try:
        data = json.loads(value) if value else {}
        return data if isinstance(data, dict) else {}
    except (TypeError, ValueError):
        return {}


def _collect_strings(value: Any, output: list[str]) -> None:
    if isinstance(value, str):
        text = value.strip()
        if text:
            output.append(text)
    elif isinstance(value, dict):
        for item in value.values():
            _collect_strings(item, output)
    elif isinstance(value, (list, tuple, set)):
        for item in value:
            _collect_strings(item, output)


def content_text(content: Content) -> str:
    """把标题、钩子与脚本 JSON 里的可读文案拼成质检文本。"""
    parts: list[str] = []
    _collect_strings(content.title, parts)
    _collect_strings(content.hook, parts)
    _collect_strings(_load_json(content.script_json), parts)
    return "\n".join(dict.fromkeys(parts))


def _latest_ai_label_text(db: Session, content_id: int) -> str:
    task = (
        db.query(PublishTask)
        .filter(PublishTask.content_id == content_id)
        .order_by(PublishTask.id.desc())
        .first()
    )
    return (task.ai_label_text or "") if task else ""


def check_content(
    db: Session,
    *,
    content: Content,
    user: User | None = None,
    request_id: str = "",
    ip: str = "",
) -> dict[str, Any]:
    """对内容执行质检，把完整结果写入 ``Content.qc`` 并记录审计。"""
    try:
        product = db.get(Product, content.product_id) if content.product_id else None
        result = check_text(
            content_text(content),
            product,
            ai_generated=content.ai_generated,
            ai_label_text=_latest_ai_label_text(db, content.id),
        )
        result["content_id"] = content.id

        previous = _load_json(content.qc)
        content.qc = json.dumps(result, ensure_ascii=False)
        p0_count = sum(1 for risk in result["risks"] if risk["level"] == "P0")
        record(
            db,
            user,
            "QC",
            "content",
            content.id,
            before={
                "passed": previous.get("passed"),
                "risk_count": len(previous.get("risks") or []),
            },
            after={
                "passed": result["passed"],
                "risk_count": len(result["risks"]),
                "p0_count": p0_count,
                "version": result["version"],
            },
            request_id=request_id,
            ip=ip,
        )
        db.commit()
        db.refresh(content)
        logger.info(
            "内容质检完成, content_id=%s, passed=%s, risks=%s, p0=%s, version=%s",
            content.id,
            result["passed"],
            len(result["risks"]),
            p0_count,
            result["version"],
        )
        return result
    except Exception:
        db.rollback()
        raise


def assert_content_ready(
    db: Session,
    *,
    content: Content,
    user: User | None = None,
    request_id: str = "",
    ip: str = "",
) -> dict[str, Any]:
    """ready 前置质检：重新检查当前内容，存在 P0 时抛 409 并携带风险列表。"""
    result = check_content(
        db,
        content=content,
        user=user,
        request_id=request_id,
        ip=ip,
    )
    p0_risks = [risk for risk in result["risks"] if risk["level"] == "P0"]
    if p0_risks:
        message = "合规质检未通过，存在 P0 风险：" + json.dumps(p0_risks, ensure_ascii=False)
        raise AppError(40001, message, 409, detail=p0_risks)
    return result
