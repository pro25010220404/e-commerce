import json

from app.db import SessionLocal
from app.models import AISample, Content, Merchant


def _fake_variant(label: str, hook: str) -> dict:
    return {
        "label": label,
        "hook": hook,
        "angle": "痛点开场 → 证据对比 → 商品卡",
        "scenes": [
            {"range": "0-3s", "visual": "产品实拍", "voiceover": hook},
            {"range": "3-10s", "visual": "面料细节", "voiceover": "看面料和走线，再决定要不要下单。"},
        ],
        "duration": 30,
        "tone": "真实、克制、不夸张",
        "objective": "卖点种草",
        "selling_points": ["60支长绒棉"],
        "evidence": ["评论原话：面料摸起来很舒服"],
        "confidence": "中",
        "ai_generated": True,
        "model": "placeholder",
        "prompt_version": "placeholder",
    }


class _FakeLLM:
    name = "fake-llm"

    def __init__(self, texts: list[str]) -> None:
        self.texts = texts
        self.calls = 0

    def complete(self, **kwargs) -> dict:
        text = self.texts[min(self.calls, len(self.texts) - 1)]
        self.calls += 1
        return {
            "text": text,
            "model": "fake-llm-v1",
            "prompt_version": "script.v1",
            "tokens_in": 10,
            "tokens_out": 20,
            "cost_cents": 3,
            "latency_ms": 7,
        }


def test_generate_three_variants_with_traceability(client, login):
    headers = login("editor", "editor2026")

    response = client.post(
        "/api/v1/contents/generate",
        json={"merchant_id": 1, "product_id": 1},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["merchant"]["id"] == 1
    assert body["product"]["id"] == 1
    assert len(body["variants"]) == 3
    labels = {variant["label"] for variant in body["variants"]}
    hooks = {variant["hook"] for variant in body["variants"]}
    assert len(labels) == 3
    assert len(hooks) == 3
    for variant in body["variants"]:
        assert variant["scenes"]
        assert variant["evidence"]
        assert variant["model"] == "mock-llm-v1"
        assert variant["prompt_version"] == "script.v1"
        assert variant["latency_ms"] is not None
        assert variant["cost_cents"] >= 0
        assert variant["input_refs"]
        assert variant["qc"]["passed"] is True


def test_schema_failure_retries_once_then_502_and_writes_sample(client, login, monkeypatch):
    import app.services.scripts as scripts_service

    fake = _FakeLLM(["not-json", "still-not-json"])
    monkeypatch.setattr(scripts_service, "get_llm", lambda: fake)
    headers = login("editor", "editor2026")

    response = client.post(
        "/api/v1/contents/generate",
        json={"merchant_id": 1, "product_id": 1},
        headers=headers,
    )
    assert response.status_code == 502, response.text
    assert fake.calls == 2

    db = SessionLocal()
    try:
        sample = (
            db.query(AISample)
            .filter(AISample.task_type == "script_variants", AISample.accepted.is_(False))
            .order_by(AISample.id.desc())
            .first()
        )
        assert sample is not None
        assert "Schema 校验失败" in (sample.reason or "")
        assert sample.ai_output == "still-not-json"
    finally:
        db.close()


def test_p0_risk_is_returned_with_variant(client, login, monkeypatch):
    import app.services.scripts as scripts_service

    variants = [
        _fake_variant("A / 痛点型", "全网最低价，299 元到手"),
        _fake_variant("B / 反差型", "299 元预算，先看面料再下单"),
        _fake_variant("C / 场景型", "换季换新怎么选？先看支数"),
    ]
    fake = _FakeLLM([json.dumps({"variants": variants}, ensure_ascii=False)])
    monkeypatch.setattr(scripts_service, "get_llm", lambda: fake)
    headers = login("editor", "editor2026")

    response = client.post(
        "/api/v1/contents/generate",
        json={"merchant_id": 1, "product_id": 1},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    risky = [variant for variant in body["variants"] if not variant["qc"]["passed"]]
    assert risky
    rules = {risk["rule"] for risk in risky[0]["qc"]["risks"]}
    assert "price_claims" in rules
    assert any(risk["level"] == "P0" for risk in risky[0]["qc"]["risks"])

    saved = client.post(
        "/api/v1/contents",
        json={"merchant_id": 1, "product_id": 1, "variant": risky[0]},
        headers=headers,
    )
    assert saved.status_code == 200, saved.text
    blocked = client.patch(
        f"/api/v1/contents/{saved.json()['id']}/status",
        json={"status": "ready"},
        headers=headers,
    )
    assert blocked.status_code == 409
    assert blocked.json()["detail"]


def test_save_edit_ratio_and_feedback_persisted(client, login):
    headers = login("editor", "editor2026")

    generated = client.post(
        "/api/v1/contents/generate",
        json={"merchant_id": 1, "product_id": 1},
        headers=headers,
    )
    assert generated.status_code == 200, generated.text
    variant = generated.json()["variants"][0]

    saved = client.post(
        "/api/v1/contents",
        json={
            "merchant_id": 1,
            "product_id": 1,
            "title": "采纳脚本",
            "variant": variant,
        },
        headers=headers,
    )
    assert saved.status_code == 200, saved.text
    content = saved.json()
    content_id = content["id"]
    assert content["status"] == "review"
    assert content["model_version"] == "mock-llm-v1"
    assert content["prompt_version"] == "script.v1"
    assert content["input_refs"]
    assert content["human_edit_ratio"] == 0.0

    edited_variant = dict(variant)
    edited_variant["hook"] = "换季换新，先看这套四件套的面料细节"
    edited_variant["scenes"] = [
        dict(edited_variant["scenes"][0], voiceover=edited_variant["hook"]),
        *edited_variant["scenes"][1:],
    ]
    edited = client.patch(
        f"/api/v1/contents/{content_id}/script",
        json={"script": edited_variant},
        headers=headers,
    )
    assert edited.status_code == 200, edited.text
    edit_ratio = edited.json()["human_edit_ratio"]
    assert 0 < edit_ratio <= 1

    missing_reason = client.post(
        f"/api/v1/contents/{content_id}/feedback",
        json={"accepted": False, "reason": ""},
        headers=headers,
    )
    assert missing_reason.status_code == 400

    rejected = client.post(
        f"/api/v1/contents/{content_id}/feedback",
        json={"accepted": False, "reason": "钩子与目标人群不匹配"},
        headers=headers,
    )
    assert rejected.status_code == 200, rejected.text
    sample_id = rejected.json()["sample_id"]

    db = SessionLocal()
    try:
        sample = db.get(AISample, sample_id)
        assert sample is not None
        assert sample.accepted is False
        assert sample.reason == "钩子与目标人群不匹配"
        stored = db.get(Content, content_id)
        assert stored.reject_reason == "钩子与目标人群不匹配"
    finally:
        db.close()


def test_selling_point_crud_and_insufficient_evidence(client, login):
    headers = login("editor", "editor2026")

    generated = client.post(
        "/api/v1/selling-points/generate",
        json={"merchant_id": 1, "product_id": 1},
        headers=headers,
    )
    assert generated.status_code == 200, generated.text
    body = generated.json()
    assert body["cards"]
    first = body["cards"][0]
    assert first["evidence_refs"]
    assert all({"type", "id"} <= set(ref) for ref in first["evidence_refs"])

    listed = client.get(
        "/api/v1/merchants/1/selling-points?product_id=1",
        headers=headers,
    )
    assert listed.status_code == 200, listed.text
    assert any(row["id"] == first["id"] for row in listed.json())

    updated = client.patch(
        f"/api/v1/selling-points/{first['id']}",
        json={"persona": "新手妈妈", "proof": "评论原话：洗后不掉色"},
        headers=headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["persona"] == "新手妈妈"

    deleted = client.delete(f"/api/v1/selling-points/{first['id']}", headers=headers)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["status"] == "deleted"

    active = client.get(
        "/api/v1/merchants/1/selling-points?product_id=1",
        headers=headers,
    )
    assert all(row["id"] != first["id"] for row in active.json())
    with_deleted = client.get(
        "/api/v1/merchants/1/selling-points?product_id=1&include_deleted=true",
        headers=headers,
    )
    assert any(
        row["id"] == first["id"] and row["status"] == "deleted"
        for row in with_deleted.json()
    )

    db = SessionLocal()
    try:
        empty = Merchant(
            name="空资料商家",
            category="床品四件套",
            city="测试",
            contact="",
        )
        db.add(empty)
        db.commit()
        db.refresh(empty)
        empty_id = empty.id
    finally:
        db.close()

    insufficient = client.post(
        "/api/v1/selling-points/generate",
        json={"merchant_id": empty_id},
        headers=headers,
    )
    assert insufficient.status_code == 200, insufficient.text
    assert insufficient.json()["generated"] == 0
    assert insufficient.json()["message"] == "资料不足"
