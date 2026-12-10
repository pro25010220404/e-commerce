"""大模型调用适配层。

默认使用确定性的 MockLLM，便于本地演示与测试；配置 ``LLM_PROVIDER=litellm``
且提供 ``LLM_API_KEY`` 时切换到 LiteLLM。任何一次真实/Mock 调用都会写
``ai_call_logs``，记录模型、提示词版本、token、成本与耗时。
"""
from __future__ import annotations

import json
import logging
import math
import re
import time
from typing import Any, Protocol, TypedDict

from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..models import AICallLog
from .system import daily_ai_used_cents

logger = logging.getLogger(__name__)

INSIGHT_PROMPT_VERSION = "insight.v1"
SELLING_POINT_PROMPT_VERSION = "selling_point.v1"
SCRIPT_PROMPT_VERSION = "script.v1"
WEEKLY_PROMPT_VERSION = "weekly.v1"

_PROMPT_VERSIONS = {
    "review_aspects": INSIGHT_PROMPT_VERSION,
    "insight_summary": INSIGHT_PROMPT_VERSION,
    "insight_angles": INSIGHT_PROMPT_VERSION,
    "selling_point_cards": SELLING_POINT_PROMPT_VERSION,
    "script_variants": SCRIPT_PROMPT_VERSION,
    "weekly_report": WEEKLY_PROMPT_VERSION,
}


def prompt_version_for(task: str) -> str:
    return _PROMPT_VERSIONS.get(task, INSIGHT_PROMPT_VERSION)



class LLMResult(TypedDict):
    text: str
    model: str
    prompt_version: str
    tokens_in: int
    tokens_out: int
    cost_cents: int
    latency_ms: int
    degraded: bool


class LLMProvider(Protocol):
    """底层模型提供方：只负责返回文本与调用指标，不访问数据库。"""

    name: str

    def complete(
        self,
        task: str,
        messages: list[dict[str, str]],
        schema: dict[str, Any] | None = None,
        temperature: float = 0.2,
    ) -> LLMResult: ...


def _json_payload(messages: list[dict[str, str]]) -> dict[str, Any]:
    """从最后一条消息中取业务 JSON；调用方约定 user content 直接是 JSON。"""
    for message in reversed(messages):
        content = (message.get("content") or "").strip()
        if not content:
            continue
        try:
            data = json.loads(content)
        except (TypeError, ValueError):
            start, end = content.find("{"), content.rfind("}")
            if start < 0 or end <= start:
                continue
            try:
                data = json.loads(content[start : end + 1])
            except (TypeError, ValueError):
                continue
        if isinstance(data, dict):
            return data
    return {}


def _approx_tokens(text: str) -> int:
    # 中文按 1.5 字/token、英文按 4 字符/token 粗略估算，只用于演示成本。
    chinese = len(re.findall(r"[一-鿿]", text or ""))
    other = max(0, len(text or "") - chinese)
    return max(1, math.ceil(chinese / 1.5 + other / 4))


def _clip(text: str, length: int = 120) -> str:
    value = (text or "").strip()
    return value if len(value) <= length else value[:length] + "…"


def _detect_persona(text: str) -> tuple[str, list[str]]:
    rules = [
        (("父母", "长辈"), "给父母选购的子女", ["看重舒适", "信任口碑"]),
        (("学生", "宿舍", "出租"), "学生与租房青年", ["预算敏感", "看重实用"]),
        (("回购", "再买", "再入"), "复购型老客", ["认可品质", "决策快"]),
    ]
    for keywords, name, traits in rules:
        if any(keyword in text for keyword in keywords):
            return name, traits
    return "注重贴身舒适的家庭用户", ["关注面料", "看重性价比"]


def _detect_scene(text: str) -> str:
    if any(keyword in text for keyword in ("父母", "长辈", "送")):
        return "送长辈"
    if any(keyword in text for keyword in ("宿舍", "出租", "租房")):
        return "宿舍/租房"
    if "换季" in text:
        return "换季换新"
    return "日常家用"


def _detect_pain(text: str) -> str | None:
    negative_pairs = [
        ("味道", ("没有味道", "没味道", "无异味", "没有异味", "通风一天就没了")),
        ("掉色", ("没有掉色", "没掉色", "不掉色", "未掉色")),
        ("浮色", ("没有浮色", "无浮色")),
        ("起球", ("没有起球", "没起球", "不起球")),
        ("皱", ("不皱", "没有皱")),
    ]
    if "尺寸" in text and any(
        phrase in text for phrase in ("不合", "小一圈", "大一号", "不知道", "怎么选", "偏小", "偏大", "买大", "买小")
    ):
        return "不确定尺寸怎么选"
    if any(keyword in text for keyword in ("发货", "物流")) and not any(
        phrase in text for phrase in ("发货很快", "发货及时", "物流很快", "物流及时")
    ):
        return "对发货时效不满意"

    rules = [
        ("味道", "担心新品有异味"),
        ("掉色", "担心清洗掉色"),
        ("浮色", "担心首次清洗浮色"),
        ("起球", "担心起球"),
        ("皱", "担心洗后起皱"),
        ("颜色", "担心实物色差"),
    ]
    for keyword, pain in rules:
        if keyword not in text:
            continue
        if any(phrase in text for phrase in dict(negative_pairs).get(keyword, ())):
            continue
        if keyword == "颜色" and any(phrase in text for phrase in ("颜色一致", "颜色也和图片一致", "颜色很好看")):
            continue
        return pain
    return None


def _detect_selling_point(text: str) -> str | None:
    rules = [
        (("没有掉色", "没掉色", "不掉色"), "洗后不易掉色"),
        (("没有起球", "没起球", "不起球"), "使用后不易起球"),
        (("柔软", "手感", "贴身", "舒服", "舒适"), "面料柔软亲肤"),
        (("走线", "做工", "包边", "线头"), "走线做工整齐"),
        (("尺寸刚好", "尺寸合适", "固定带", "平整"), "尺寸贴合、铺床平整"),
        (("颜色也和图片一致", "颜色一致", "和图片一致"), "颜色与图片一致"),
        (("耐脏",), "颜色耐脏"),
        (("颜色",), "颜色耐看"),
        (("厚实", "耐用"), "面料厚实耐用"),
        (("性价比", "价格"), "性价比符合预期"),
        (("纯棉",), "纯棉材质"),
        (("满意", "不错", "没问题", "还行"), "整体体验符合预期"),
    ]
    for keywords, point in rules:
        if any(keyword in text for keyword in keywords):
            return point
    return None


def local_aspect(text: str, rating: int | None) -> dict[str, Any]:
    """规则版方面抽取；MockLLM 与真实模型失败时的兜底共用。"""
    persona, traits = _detect_persona(text)
    pain = _detect_pain(text)
    sentiment = "positive" if (rating or 0) >= 4 else "negative" if (rating or 5) <= 2 else "neutral"
    return {
        "persona": persona,
        "persona_traits": traits,
        "scene": _detect_scene(text),
        "pain": pain,
        "selling_point": _detect_selling_point(text),
        "sentiment": sentiment,
    }


def _reviews(payload: dict[str, Any]) -> list[dict[str, Any]]:
    rows = payload.get("reviews")
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def _count(items: list[Any]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in items:
        if not item:
            continue
        key = str(item)
        counts[key] = counts.get(key, 0) + 1
    return counts


def _top(counts: dict[str, int]) -> tuple[str | None, int]:
    if not counts:
        return None, 0
    name = sorted(counts, key=lambda key: (-counts[key], key))[0]
    return name, counts[name]


def _quotes_for(
    reviews: list[dict[str, Any]],
    *,
    field: str,
    value: str | None,
    fallback: bool = False,
    limit: int = 4,
) -> list[str]:
    quotes = []
    for review in reviews:
        aspects = review.get("aspects") or {}
        if value is not None and aspects.get(field) != value:
            continue
        text = str(review.get("text") or "").strip()
        if text:
            quotes.append(text)
        if len(quotes) >= limit:
            break
    if not quotes and fallback:
        for review in reviews:
            text = str(review.get("text") or "").strip()
            if text:
                quotes.append(text)
            if len(quotes) >= limit:
                break
    return quotes


def _mock_aspects(payload: dict[str, Any]) -> dict[str, Any]:
    aspects = []
    for review in _reviews(payload):
        text = str(review.get("text") or "")
        rating = review.get("rating")
        aspects.append(
            {
                "review_id": review.get("id"),
                "text": _clip(text, 80),
                "aspects": local_aspect(text, int(rating) if isinstance(rating, int) else None),
            }
        )
    return {"task": "review_aspects", "aspects": aspects}


def _mock_summary(payload: dict[str, Any]) -> dict[str, Any]:
    reviews = _reviews(payload)
    aspects = [review.get("aspects") or {} for review in reviews]

    personas = [item.get("persona") for item in aspects]
    pains = [item.get("pain") for item in aspects if item.get("pain")]
    points = [item.get("selling_point") for item in aspects if item.get("selling_point")]

    persona, persona_count = _top(_count(personas))
    pain, _ = _top(_count(pains))
    point, _ = _top(_count(points))

    conclusions: list[dict[str, Any]] = []
    if persona:
        persona_aspect = next(
            (item for item in aspects if item.get("persona") == persona),
            {},
        )
        conclusions.append(
            {
                "kind": "persona",
                "name": persona,
                "traits": persona_aspect.get("persona_traits") or [],
                "quotes": _quotes_for(reviews, field="persona", value=persona, fallback=True),
                "count": persona_count,
            }
        )
    if pain:
        conclusions.append(
            {
                "kind": "pain",
                "text": pain,
                "quotes": _quotes_for(reviews, field="pain", value=pain, fallback=True),
                "count": _count(pains)[pain],
            }
        )
    if point:
        quotes = _quotes_for(reviews, field="selling_point", value=point, fallback=True)
        conclusions.append(
            {
                "kind": "selling_point",
                "point": point,
                "evidence": quotes[0] if quotes else "",
                "quotes": quotes,
                "persona": persona or "注重贴身舒适的家庭用户",
                "angle": f"{point}：实拍对比 + 细节特写",
                "count": _count(points)[point],
            }
        )
    return {
        "task": "insight_summary",
        "cluster_id": payload.get("cluster_id"),
        "conclusions": conclusions[:3],
    }


def _mock_angles(payload: dict[str, Any]) -> dict[str, Any]:
    angles = []
    for item in payload.get("points") or []:
        if not isinstance(item, dict):
            continue
        point = str(item.get("point") or "").strip()
        quotes = [str(quote).strip() for quote in item.get("quotes") or [] if str(quote).strip()]
        if not point or not quotes:
            continue
        angles.append(
            {
                "title": f"{point}：3 秒对比镜头",
                "detail": f"先给判断标准，再用洗前洗后或实物细节证明“{point}”，避免只口播参数。",
                "persona": item.get("persona") or "",
                "point": point,
                "quotes": quotes[:3],
            }
        )
    return {"task": "insight_angles", "angles": angles[:4]}


def _mock_evidence(payload: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for item in payload.get("evidence") or []:
        if not isinstance(item, dict):
            continue
        try:
            ref_id = int(item.get("ref_id"))
        except (TypeError, ValueError):
            continue
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        rows.append(
            {
                "ref_type": str(item.get("ref_type") or "review"),
                "ref_id": ref_id,
                "title": str(item.get("title") or "").strip(),
                "text": text,
            }
        )
    return rows


def _evidence_score(point: str, evidence: dict[str, Any]) -> int:
    haystack = f"{evidence.get('title') or ''}\n{evidence.get('text') or ''}".lower()
    terms: list[str] = []
    for run in re.findall(r"[一-鿿]{2,}|[a-z0-9]+", point.lower()):
        if not run:
            continue
        terms.append(run)
        # 中文没有空格，补二元片段，让「颜色耐脏」能命中「颜色…耐脏」
        if re.fullmatch(r"[一-鿿]{3,}", run):
            terms.extend(run[start : start + 2] for start in range(len(run) - 1))
    return sum(1 for term in terms if term in haystack)


def _pick_evidence(
    point: str, evidence: list[dict[str, Any]], index: int
) -> dict[str, Any] | None:
    ranked = sorted(
        evidence,
        key=lambda item: (-_evidence_score(point, item), int(item["ref_id"])),
    )
    best_score = _evidence_score(point, ranked[0]) if ranked else 0
    if best_score <= 0:
        # 无证据支撑的卖点不生成
        return None
    # 同分证据轮换，避免所有卖点都引用同一条知识
    best = [item for item in ranked if _evidence_score(point, item) == best_score]
    return best[index % len(best)]


def _mock_selling_point_cards(payload: dict[str, Any]) -> dict[str, Any]:
    evidence = _mock_evidence(payload)
    if not evidence:
        return {"task": "selling_point_cards", "cards": []}

    hints = [
        str(item).strip()
        for item in payload.get("selling_points_hint") or []
        if str(item).strip()
    ]
    insights = [item for item in payload.get("insights") or [] if isinstance(item, dict)]
    persona_titles = [
        str(item.get("title") or "").strip()
        for item in insights
        if item.get("kind") == "persona" and str(item.get("title") or "").strip()
    ]
    insight_points = [
        str(item.get("title") or "").strip()
        for item in insights
        if item.get("kind") == "selling_point" and str(item.get("title") or "").strip()
    ]

    points = list(
        dict.fromkeys(
            hints or insight_points or [item.get("title") or "" for item in evidence]
        )
    )
    points = [point for point in points if point]
    presentable = [
        point for point in points if not re.search(r"\d+(?:\.\d+)?\s*[/x×]\s*\d", point)
    ]
    points = (presentable or points)[:4]
    personas = persona_titles or ["注重贴身舒适的家庭用户", "预算敏感的学生与租房青年"]
    scenes = ["日常家用", "换季换新", "宿舍/租房"]

    cards = []
    for index, point in enumerate(points):
        source = _pick_evidence(point, evidence, index)
        if source is None:
            continue
        cards.append(
            {
                "point": point[:255],
                "persona": personas[index % len(personas)][:120],
                "scene": scenes[index % len(scenes)][:120],
                "proof": _clip(source["text"], 160),
                "evidence_refs": [
                    {"type": source["ref_type"], "id": source["ref_id"]}
                ],
                "confidence": "高" if index == 0 else "中",
            }
        )
    return {"task": "selling_point_cards", "cards": cards}


def _mock_script_variants(payload: dict[str, Any]) -> dict[str, Any]:
    cards = [item for item in payload.get("selling_points") or [] if isinstance(item, dict)]
    cards = [item for item in cards if str(item.get("point") or "").strip()]
    if not cards:
        return {"task": "script_variants", "variants": []}

    product = payload.get("product") if isinstance(payload.get("product"), dict) else {}
    price = product.get("price")
    price_text = str(int(price)) if isinstance(price, (int, float)) and float(price).is_integer() else str(price or "")
    duration = int(payload.get("duration") or 30)
    tone = str(payload.get("tone") or "真实、克制、不夸张")
    objective = str(payload.get("objective") or "卖点种草")

    personas = [str(item.get("persona") or "").strip() for item in cards]
    personas += ["注重贴身舒适的家庭用户", "预算敏感的学生与租房青年", "给父母选购的子女"]
    personas = [item for item in dict.fromkeys(personas) if item]
    proof_methods = ["实拍对比", "细节特写", "用户原话与售后说明"]
    hooks = [
        "为什么{persona}更在意{point}？",
        "{price} 元的四件套，差别真的在{point}吗？",
        "{scene}怎么选？先看{point}再下单",
    ]
    angles = ["痛点开场 → 证据对比 → 商品卡", "价格反差 → 拆解参数 → 实拍证明", "场景代入 → 细节特写 → 行动引导"]
    labels = ["A / 痛点型", "B / 反差型", "C / 场景型"]

    variants = []
    for index in range(3):
        card = cards[index % len(cards)]
        second = cards[(index + 1) % len(cards)]
        point = str(card.get("point") or "").strip()
        second_point = str(second.get("point") or "").strip()
        persona = personas[index % len(personas)]
        scene = str(card.get("scene") or "日常家用").strip()
        proof = str(card.get("proof") or "").strip()
        proof_method = proof_methods[index]
        hook = hooks[index].format(persona=persona, point=point, scene=scene, price=price_text)
        ref_keys: set[tuple[str, int]] = set()
        for item in (card, second):
            for ref in item.get("evidence_refs") or []:
                if isinstance(ref, dict):
                    try:
                        ref_keys.add((str(ref.get("type") or "review"), int(ref.get("id"))))
                    except (TypeError, ValueError):
                        continue
                elif str(ref).isdigit():
                    ref_keys.add(("review", int(ref)))
        refs = [{"type": ref_type, "id": ref_id} for ref_type, ref_id in sorted(ref_keys)]
        evidence = [text for text in (proof, str(second.get("proof") or "").strip()) if text]
        variants.append(
            {
                "label": labels[index],
                "hook": hook,
                "angle": angles[index],
                "scenes": [
                    {
                        "range": "0-3s",
                        "visual": f"{persona}使用场景 + 字幕钩子",
                        "voiceover": hook,
                    },
                    {
                        "range": "3-10s",
                        "visual": f"{point}细节特写",
                        "voiceover": f"先看{point}，{scene}场景里很容易被忽略的是这一步。",
                    },
                    {
                        "range": "10-20s",
                        "visual": f"{proof_method}：{scene}实拍",
                        "voiceover": f"用{proof_method}证明：{proof}",
                    },
                    {
                        "range": f"20-{duration}s",
                        "visual": "商品卡 + 价格与售后信息",
                        "voiceover": f"{price_text} 元，先把参数和售后看清楚再下单。",
                    },
                ],
                "duration": duration,
                "tone": tone,
                "objective": objective,
                "selling_points": list(dict.fromkeys([point, second_point])),
                "evidence": list(dict.fromkeys(evidence)),
                "confidence": ["高", "中", "中"][index],
                "cost_cents": 5 + index,
                "ai_generated": True,
                "model": "mock-llm-v1",
                "prompt_version": prompt_version_for("script_variants"),
                "input_refs": refs,
            }
        )
    return {"task": "script_variants", "variants": variants}


def _mock_weekly_report(payload: dict[str, Any]) -> dict[str, Any]:
    """周报 Mock：只复述 payload 中已经算好的数字，不推导、不编造。"""
    metrics = payload.get("metrics") if isinstance(payload.get("metrics"), dict) else {}
    top_contents = [item for item in payload.get("top_contents") or [] if isinstance(item, dict)]
    if not metrics or not int(metrics.get("snapshots") or 0):
        return {
            "task": "weekly_report",
            "summary": "本周暂无指标数据，无法生成有依据的周报结论，建议先完成指标导入。",
            "next_actions": ["导入本周 24h/7d 指标快照", "补齐内容归因与发布记录"],
        }

    published = int(metrics.get("published") or 0)
    plays = int(metrics.get("plays") or 0)
    likes = int(metrics.get("likes") or 0)
    followers = int(metrics.get("followers") or 0)
    orders = int(metrics.get("orders") or 0)
    gmv = float(metrics.get("gmv") or 0)
    parts = [
        f"本周发布 {published} 条内容，播放 {plays:,}，点赞 {likes:,}，"
        f"涨粉 {followers:+,}，成交 {orders:,} 单，GMV {gmv:,.2f} 元。"
    ]
    if top_contents:
        leader = top_contents[0]
        parts.append(
            f"播放最高的是《{leader.get('title') or '未命名内容'}》，"
            f"本周 {int(leader.get('plays') or 0):,} 次播放、"
            f"GMV {float(leader.get('gmv') or 0):,.2f} 元。"
        )
    return {
        "task": "weekly_report",
        "summary": "".join(parts),
        "next_actions": [
            "围绕本周播放最高的内容拆出 3 个新开头继续测试",
            "对播放垫底内容复盘前 3 秒钩子与选题",
            "把直播高光切片优先排入下周发布队列",
        ],
    }


class MockLLM:
    """确定性 Mock：同一输入永远产出同一 JSON，便于测试与离线演示。"""

    name = "mock-llm-v1"

    def complete(
        self,
        task: str,
        messages: list[dict[str, str]],
        schema: dict[str, Any] | None = None,
        temperature: float = 0.2,
    ) -> LLMResult:
        payload = _json_payload(messages)
        if task == "review_aspects":
            data = _mock_aspects(payload)
        elif task == "insight_summary":
            data = _mock_summary(payload)
        elif task == "insight_angles":
            data = _mock_angles(payload)
        elif task == "selling_point_cards":
            data = _mock_selling_point_cards(payload)
        elif task == "script_variants":
            data = _mock_script_variants(payload)
        elif task == "weekly_report":
            data = _mock_weekly_report(payload)
        else:
            data = {"task": task, "summary": "MockLLM 未实现的 task", "items": []}
        text = json.dumps(data, ensure_ascii=False, sort_keys=True)
        tokens_in = sum(_approx_tokens(message.get("content") or "") for message in messages)
        tokens_out = _approx_tokens(text)
        return {
            "text": text,
            "model": self.name,
            "prompt_version": prompt_version_for(task),
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "cost_cents": max(1, math.ceil((tokens_in + tokens_out) / 1000)),
            "latency_ms": 1 + (len(text) % 9),
            "degraded": False,
        }


class LiteLLMProvider:
    """LiteLLM 网关适配器；key/model 全部来自环境变量。"""

    name = "litellm"

    def __init__(self, *, model: str, api_key: str, api_base: str = "") -> None:
        self.model = model
        self.api_key = api_key
        self.api_base = api_base

    def complete(
        self,
        task: str,
        messages: list[dict[str, str]],
        schema: dict[str, Any] | None = None,
        temperature: float = 0.2,
    ) -> LLMResult:
        import litellm  # 延迟导入：未安装时不影响 mock 模式

        params: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "api_key": self.api_key,
        }
        if self.api_base:
            params["api_base"] = self.api_base
        if schema is not None:
            params["response_format"] = {"type": "json_object"}

        started = time.perf_counter()
        response = litellm.completion(**params)
        latency_ms = max(1, int((time.perf_counter() - started) * 1000))
        text = response.choices[0].message.content or ""
        usage = getattr(response, "usage", None)
        tokens_in = int(getattr(usage, "prompt_tokens", 0) or 0)
        tokens_out = int(getattr(usage, "completion_tokens", 0) or 0)
        cost_cents = 0
        try:
            cost_cents = max(0, math.ceil(float(litellm.completion_cost(completion_response=response)) * 100))
        except Exception:  # noqa: BLE001 - 成本统计失败不能阻断主流程
            logger.warning("LiteLLM 成本计算失败, task=%s", task, exc_info=True)
        return {
            "text": text,
            "model": str(getattr(response, "model", "") or self.model),
            "prompt_version": prompt_version_for(task),
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "cost_cents": cost_cents,
            "latency_ms": latency_ms,
            "degraded": False,
        }


class LLMClient:
    """统一调用入口：屏蔽提供方差异，并保证每次调用写 AICallLog。"""

    def __init__(self, provider: LLMProvider) -> None:
        self.provider = provider
        self.name = provider.name

    def complete(
        self,
        *,
        db: Session,
        task: str,
        messages: list[dict[str, str]],
        schema: dict[str, Any] | None = None,
        temperature: float = 0.2,
        merchant_id: int | None = None,
        ref_type: str | None = None,
        ref_id: int | None = None,
    ) -> LLMResult:
        settings = get_settings()
        provider = self.provider
        degraded = False
        budget = int(settings.daily_ai_budget_cents or 0)
        if budget > 0 and not isinstance(provider, MockLLM):
            used = daily_ai_used_cents(db)
            if used >= budget:
                logger.warning(
                    "AI 日预算已用尽，自动降级 MockLLM, task=%s, used_cents=%s, budget_cents=%s",
                    task,
                    used,
                    budget,
                )
                provider = MockLLM()
                degraded = True

        result = provider.complete(
            task=task,
            messages=messages,
            schema=schema,
            temperature=temperature,
        )
        if degraded:
            result["degraded"] = True
        db.add(
            AICallLog(
                task=task,
                model=result["model"],
                prompt_version=result.get("prompt_version") or prompt_version_for(task),
                tokens_in=int(result.get("tokens_in") or 0),
                tokens_out=int(result.get("tokens_out") or 0),
                cost_cents=int(result.get("cost_cents") or 0),
                latency_ms=int(result.get("latency_ms") or 0),
                merchant_id=merchant_id,
                ref_type=ref_type,
                ref_id=ref_id,
            )
        )
        db.flush()
        logger.info(
            "大模型调用完成, task=%s, model=%s, tokens_in=%s, tokens_out=%s, cost_cents=%s, latency_ms=%s",
            task,
            result["model"],
            result.get("tokens_in"),
            result.get("tokens_out"),
            result.get("cost_cents"),
            result.get("latency_ms"),
        )
        return result


def get_llm() -> LLMClient:
    """按配置返回 LLM 客户端；LiteLLM 不可用或未配置 key 时回退 Mock。"""
    settings = get_settings()
    provider_name = (settings.llm_provider or "mock").strip().lower()
    if provider_name == "litellm" and settings.llm_api_key and settings.llm_model:
        try:
            import litellm  # noqa: F401  - 仅验证依赖可用
        except ImportError:
            logger.warning("LLM_PROVIDER=litellm 但未安装 litellm，回退 MockLLM")
        else:
            return LLMClient(
                LiteLLMProvider(
                    model=settings.llm_model,
                    api_key=settings.llm_api_key,
                    api_base=settings.llm_api_base,
                )
            )
    elif provider_name == "litellm":
        logger.warning("LLM_PROVIDER=litellm 但未配置 LLM_API_KEY/LLM_MODEL，回退 MockLLM")
    return LLMClient(MockLLM())
