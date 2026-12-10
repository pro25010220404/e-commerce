from io import BytesIO

from openpyxl import Workbook


def test_json_import_cleans_desensitizes_and_dedupes(client, login):
    headers = {**login("operator", "operator2026"), "X-Request-ID": "test-review-import"}
    response = client.post(
        "/api/v1/reviews/import",
        json={
            "merchant_id": 1,
            "source": "json-test",
            "items": [
                {
                    "text": "<p>面料很棒 😀</p> 电话 13812345678，我住浙江省杭州市西湖区文三路88号2幢301室 @小王",
                    "rating": 5,
                    "source_id": "json-test-1",
                },
                {"text": "同一句重复评论", "rating": 4, "source_id": "json-test-2"},
                {"text": "同一句重复评论", "rating": 4, "source_id": "json-test-3"},
                {"text": "", "rating": 3},
            ],
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["imported"] == 2
    assert body["skipped"] == 1
    assert len(body["errors"]) == 1

    listed = client.get(
        "/api/v1/merchants/1/reviews",
        params={"limit": 50},
        headers=headers,
    )
    assert listed.status_code == 200
    imported = [row for row in listed.json()["items"] if row["source"] == "json-test"]
    assert len(imported) == 2
    sensitive = next(row for row in imported if row["source_id"] == "json-test-1")
    assert "138****5678" in sensitive["text"]
    assert "[地址已隐藏]" in sensitive["text"]
    assert "13812345678" not in sensitive["text"]
    assert "<p>" not in sensitive["text"]

    from app.db import SessionLocal
    from app.models import AuditLog

    db = SessionLocal()
    try:
        log = (
            db.query(AuditLog)
            .filter(AuditLog.action == "IMPORT", AuditLog.object_type == "review")
            .order_by(AuditLog.id.desc())
            .first()
        )
    finally:
        db.close()
    assert log is not None
    assert log.request_id == "test-review-import"


def test_xlsx_import(client, login):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["text", "rating", "source_id"])
    sheet.append(["xlsx 导入评论：面料舒适，物流很快", 5, "xlsx-1"])
    sheet.append(["xlsx 导入评论：尺寸合适", 4, "xlsx-2"])
    buffer = BytesIO()
    workbook.save(buffer)
    workbook.close()

    headers = login("operator", "operator2026")
    response = client.post(
        "/api/v1/reviews/import",
        data={"merchant_id": "1", "source": "xlsx-test"},
        files={
            "file": (
                "reviews.xlsx",
                buffer.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["imported"] == 2
    assert body["errors"] == []


def test_seed_reviews_are_desensitized(client):
    from app.db import SessionLocal
    from app.models import Review

    db = SessionLocal()
    try:
        rows = (
            db.query(Review)
            .filter(Review.merchant_id == 1, Review.source == "seed")
            .order_by(Review.id)
            .limit(3)
            .all()
        )
    finally:
        db.close()

    assert len(rows) == 3
    assert all("138****" in row.text for row in rows)
    assert all("[地址已隐藏]" in row.text for row in rows)
    assert all("1380000" not in row.text.replace("138****", "") for row in rows)


def test_operator_can_delete_review(client, login):
    headers = login("operator", "operator2026")
    imported = client.post(
        "/api/v1/reviews/import",
        json={
            "merchant_id": 1,
            "source": "delete-test",
            "items": [{"text": "待删除的测试评论", "rating": 3, "source_id": "delete-1"}],
        },
        headers=headers,
    )
    assert imported.status_code == 200
    listed = client.get("/api/v1/merchants/1/reviews", params={"limit": 20}, headers=headers).json()
    review = next(row for row in listed["items"] if row["source_id"] == "delete-1")

    deleted = client.delete(f"/api/v1/reviews/{review['id']}", headers=headers)
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] == review["id"]
