from uuid import uuid4


def _quotes_of(item):
    quotes = item.get("quotes")
    if quotes:
        return quotes
    evidence = item.get("evidence")
    return [evidence] if evidence else []


def _review_texts(merchant_id: int):
    from app.db import SessionLocal
    from app.models import Review

    db = SessionLocal()
    try:
        return {row.text for row in db.query(Review).filter(Review.merchant_id == merchant_id).all()}
    finally:
        db.close()


def _normalize_result(body):
    return {
        "coverage": body["coverage"],
        "personas": body["personas"],
        "pains": body["pains"],
        "selling_points": body["selling_points"],
        "angles": body["angles"],
        "prompt_version": body["prompt_version"],
        "model_version": body["model_version"],
    }


def test_mock_analysis_structure_and_evidence(client, login):
    headers = login("operator", "operator2026")
    response = client.post(
        "/api/v1/insights/analyze",
        json={"merchant_id": 1},
        headers={**headers, "X-Request-ID": "test-insight-run"},
    )
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["coverage"]["reviews"] >= 5
    assert body["coverage"]["clusters"] >= 1
    assert body["prompt_version"] == "insight.v1"
    assert body["model_version"].startswith("mock")
    assert body["input_refs"]
    assert body["count"] == len(body["items"])
    assert body["items"]

    texts = _review_texts(1)
    for kind in ("personas", "pains", "selling_points", "angles"):
        assert body[kind], f"{kind} 不应为空"
        for item in body[kind]:
            quotes = _quotes_of(item)
            assert quotes, f"{kind} 缺少原话证据: {item}"
            assert all(any(quote in text for text in texts) for quote in quotes), item

    for item in body["items"]:
        assert item["evidence"].strip()
        assert item["payload"]
        assert item["kind"] in {"persona", "pain", "selling_point", "angle"}
        assert item["confidence"] in {"高", "中", "低"}

    from app.db import SessionLocal
    from app.models import AICallLog, AISample, AuditLog, Insight

    db = SessionLocal()
    try:
        sample = (
            db.query(AISample)
            .filter(AISample.merchant_id == 1, AISample.task_type == "insight")
            .order_by(AISample.id.desc())
            .first()
        )
        assert sample is not None
        assert sample.input and sample.ai_output and sample.model_version

        assert db.query(AICallLog).filter(AICallLog.merchant_id == 1).count() > 0
        assert db.query(Insight).filter(Insight.merchant_id == 1).count() == body["count"]
        log = (
            db.query(AuditLog)
            .filter(AuditLog.action == "ANALYZE", AuditLog.object_type == "merchant")
            .order_by(AuditLog.id.desc())
            .first()
        )
    finally:
        db.close()
    assert log is not None
    assert log.request_id == "test-insight-run"


def test_fewer_than_five_reviews_returns_422(client, login):
    headers = login("operator", "operator2026")
    created = client.post(
        "/api/merchants",
        json={"name": f"少量评论商家-{uuid4().hex[:6]}"},
        headers=headers,
    )
    assert created.status_code == 200, created.text
    merchant_id = created.json()["id"]

    imported = client.post(
        "/api/v1/reviews/import",
        json={
            "merchant_id": merchant_id,
            "source": "few-reviews",
            "items": [
                {"text": f"少量评论测试第{index}条，面料还行。", "rating": 4, "source_id": f"few-{index}"}
                for index in range(4)
            ],
        },
        headers=headers,
    )
    assert imported.status_code == 200, imported.text
    assert imported.json()["imported"] == 4

    response = client.post(
        "/api/v1/insights/analyze",
        json={"merchant_id": merchant_id},
        headers=headers,
    )
    assert response.status_code == 422
    assert response.json()["message"] == "资料不足：有效评论少于 5 条"

    from app.db import SessionLocal
    from app.models import Insight

    db = SessionLocal()
    try:
        assert db.query(Insight).filter(Insight.merchant_id == merchant_id).count() == 0
    finally:
        db.close()


def test_analysis_is_merchant_isolated(client, login):
    headers = login("operator", "operator2026")

    first = client.post("/api/v1/insights/analyze", json={"merchant_id": 1}, headers=headers)
    assert first.status_code == 200, first.text

    from app.db import SessionLocal
    from app.models import Insight

    db = SessionLocal()
    try:
        before = db.query(Insight).filter(Insight.merchant_id == 1).count()
    finally:
        db.close()

    second = client.post("/api/v1/insights/analyze", json={"merchant_id": 2}, headers=headers)
    assert second.status_code == 200, second.text

    db = SessionLocal()
    try:
        after = db.query(Insight).filter(Insight.merchant_id == 1).count()
    finally:
        db.close()
    assert after == before

    listed_1 = client.get("/api/v1/merchants/1/insights", headers=headers)
    listed_2 = client.get("/api/v1/merchants/2/insights", headers=headers)
    assert listed_1.status_code == 200 and listed_2.status_code == 200
    rows_1 = listed_1.json()["items"]
    rows_2 = listed_2.json()["items"]
    assert rows_1 and rows_2
    assert all(row["merchant_id"] == 1 for row in rows_1)
    assert all(row["merchant_id"] == 2 for row in rows_2)
    assert {row["id"] for row in rows_1}.isdisjoint({row["id"] for row in rows_2})


def test_repeated_analysis_is_stable(client, login):
    headers = login("operator", "operator2026")
    first = client.post("/api/v1/insights/analyze", json={"merchant_id": 1}, headers=headers)
    second = client.post("/api/v1/insights/analyze", json={"merchant_id": 1}, headers=headers)
    assert first.status_code == 200 and second.status_code == 200
    assert _normalize_result(first.json()) == _normalize_result(second.json())


def test_manual_edit_merge_split_writes_audit(client, login):
    headers = login("operator", "operator2026")
    listed = client.get(
        "/api/v1/merchants/1/insights",
        params={"kind": "pain"},
        headers=headers,
    )
    assert listed.status_code == 200
    pains = listed.json()["items"]
    assert len(pains) >= 2

    edited = client.patch(
        f"/api/v1/insights/{pains[0]['id']}",
        json={"title": "人工修正后的痛点", "evidence": ["人工补充原话"]},
        headers=headers,
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["title"] == "人工修正后的痛点"
    assert "人工补充原话" in edited.json()["evidence"]

    merged = client.patch(
        f"/api/v1/insights/{pains[0]['id']}",
        json={"action": "merge", "merge_ids": [pains[1]["id"]]},
        headers=headers,
    )
    assert merged.status_code == 200, merged.text
    assert merged.json()["source_count"] >= pains[0]["source_count"] + pains[1]["source_count"]

    second_after = client.get(
        "/api/v1/merchants/1/insights",
        params={"kind": "pain"},
        headers=headers,
    ).json()["items"]
    assert pains[1]["id"] not in {row["id"] for row in second_after}

    points = client.get(
        "/api/v1/merchants/1/insights",
        params={"kind": "selling_point"},
        headers=headers,
    ).json()["items"]
    assert points
    split = client.patch(
        f"/api/v1/insights/{points[0]['id']}",
        json={
            "action": "split",
            "split_items": [
                {"title": "拆分结论一"},
                {"title": "拆分结论二"},
            ],
        },
        headers=headers,
    )
    assert split.status_code == 200, split.text
    assert split.json()["title"] == "拆分结论一"

    from app.db import SessionLocal
    from app.models import AuditLog

    db = SessionLocal()
    try:
        actions = {
            row.action
            for row in db.query(AuditLog)
            .filter(AuditLog.object_type == "insight", AuditLog.object_id == pains[0]["id"])
            .all()
        }
        split_actions = {
            row.action
            for row in db.query(AuditLog)
            .filter(AuditLog.object_type == "insight", AuditLog.object_id == points[0]["id"])
            .all()
        }
    finally:
        db.close()
    assert {"UPDATE", "MERGE"} <= actions
    assert "SPLIT" in split_actions
