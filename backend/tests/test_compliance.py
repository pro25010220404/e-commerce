import json
from types import SimpleNamespace

from app.services.compliance import check_text


def _rules(result: dict) -> set[str]:
    return {risk["rule"] for risk in result["risks"]}


def test_absolute_and_lowest_price_terms_hit():
    result = check_text("全网最低价，绝对好用")

    assert result["passed"] is False
    assert result["version"]
    assert result["checked_at"]
    assert "absolute_terms" in _rules(result)
    assert "price_claims" in _rules(result)
    assert all({"level", "rule", "excerpt", "suggestion"} <= set(risk) for risk in result["risks"])


def test_price_inconsistent_with_product_reports_p0():
    product = SimpleNamespace(price=299, qualification="检测报告 QC-001")

    result = check_text("现在到手只要 199 元，还有 ¥99 优惠券", product)

    price_risks = [risk for risk in result["risks"] if risk["rule"] == "price_consistency"]
    assert result["passed"] is False
    assert price_risks
    assert all(risk["level"] == "P0" for risk in price_risks)
    assert any("199" in risk["excerpt"] for risk in price_risks)


def test_same_price_passes_price_consistency():
    product = SimpleNamespace(price=199, qualification="检测报告 QC-001")

    result = check_text("到手价 ¥199", product)

    assert "price_consistency" not in _rules(result)


def test_qualification_empty_flags_class_and_efficacy_claims():
    product = SimpleNamespace(price=199, qualification="")

    result = check_text("A类抗菌面料，防螨更安心", product)

    qualification = [risk for risk in result["risks"] if risk["rule"] == "qualification"]
    assert qualification
    assert all(risk["level"] == "P1" for risk in qualification)


def test_ai_generated_requires_label_text():
    missing = check_text("日常换洗方便", ai_generated=True)
    labeled = check_text("日常换洗方便", ai_generated=True, ai_label_text="本视频由 AI 辅助制作")

    assert "ai_label" in _rules(missing)
    assert "ai_label" not in _rules(labeled)


def test_compliant_text_passes():
    result = check_text("这款四件套采用纯棉面料，尺寸 200x230cm，适合家庭日常换洗。")

    assert result["passed"] is True
    assert result["risks"] == []


def test_qc_result_persisted_and_ready_blocked(client, login):
    from app.db import SessionLocal
    from app.models import Content

    headers = login("editor", "editor2026")
    created = client.post(
        "/api/contents",
        json={
            "merchant_id": 1,
            "title": "合规质检落库测试",
            "hook": "全网最低价，199 元到手",
            "script": {"voiceover": "全网最低价，199 元到手"},
            "ai_generated": False,
        },
        headers=headers,
    )
    assert created.status_code == 200, created.text
    content_id = created.json()["id"]

    checked = client.post("/api/v1/qc/check", json={"content_id": content_id}, headers=headers)
    assert checked.status_code == 200, checked.text
    result = checked.json()
    assert result["passed"] is False
    assert result["content_id"] == content_id
    assert any(risk["level"] == "P0" for risk in result["risks"])

    db = SessionLocal()
    try:
        stored = db.get(Content, content_id)
        qc = json.loads(stored.qc)
        assert qc["content_id"] == content_id
        assert qc["passed"] is False
        assert qc["risks"] == result["risks"]
        assert stored.status == "review"
    finally:
        db.close()

    blocked = client.patch(
        f"/api/contents/{content_id}/status",
        json={"status": "ready"},
        headers=headers,
    )
    assert blocked.status_code == 409
    body = blocked.json()
    assert "P0" in body["message"]
    assert body["detail"]


def test_compliant_content_can_become_ready(client, login):
    headers = login("editor", "editor2026")
    created = client.post(
        "/api/contents",
        json={
            "merchant_id": 1,
            "title": "日常换洗说明",
            "hook": "纯棉面料，适合日常换洗",
            "script": {"voiceover": "尺寸 200x230cm，铺床平整"},
            "ai_generated": False,
        },
        headers=headers,
    )
    assert created.status_code == 200, created.text
    content_id = created.json()["id"]

    response = client.patch(
        f"/api/contents/{content_id}/status",
        json={"status": "ready"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "ready"
    assert body["qc"]["passed"] is True
