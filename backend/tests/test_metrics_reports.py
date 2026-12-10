import json
from datetime import datetime
from io import BytesIO
from uuid import uuid4

from openpyxl import Workbook


def _db():
    from app.db import SessionLocal

    return SessionLocal()


def _make_content(*, title: str, status: str = "published", published_at: datetime | None = None):
    from app.models import Content

    db = _db()
    try:
        content = Content(
            merchant_id=1,
            title=title,
            content_type="video",
            status=status,
            published_at=published_at,
        )
        db.add(content)
        db.commit()
        db.refresh(content)
        return content.id
    finally:
        db.close()


def _import(client, headers, rows, *, merchant_id: int | None = 1) -> dict:
    body = {"merchant_id": merchant_id, "rows": rows} if merchant_id else {"rows": rows}
    response = client.post("/api/v1/metrics/import", json=body, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_import_is_idempotent_and_attributes_by_priority(client, login):
    from app.models import MetricSnapshot, PublishTask

    headers = login("admin", "yanxuan2026")
    captured_at = "2025-04-08T10:00:00Z"

    link_content = _make_content(title=f"链接归因内容 {uuid4().hex[:6]}")
    video_content = _make_content(title=f"视频归因内容 {uuid4().hex[:6]}")
    window_content = _make_content(
        title=f"时间窗口内容 {uuid4().hex[:6]}",
        published_at=datetime(2025, 4, 8, 9, 0, 0),
    )
    manual_content = _make_content(title=f"商家确认内容 {uuid4().hex[:6]}")

    link_code = f"lc-{uuid4().hex[:8]}"
    video_id = f"vid-{uuid4().hex[:8]}"
    db = _db()
    try:
        db.add(
            PublishTask(
                content_id=video_content,
                merchant_id=1,
                platform_video_id=video_id,
                status="published",
            )
        )
        db.commit()
    finally:
        db.close()

    rows = [
        {
            "content_id": link_content,
            "window": "24h",
            "captured_at": captured_at,
            "plays": 10,
            "link_code": link_code,
        },
        {
            "platform_video_id": video_id,
            "window": "24h",
            "captured_at": captured_at,
            "plays": 20,
        },
        {"window": "24h", "captured_at": captured_at, "plays": 30},
        {"content_id": manual_content, "window": "24h", "captured_at": captured_at, "plays": 40},
    ]

    first = _import(client, headers, rows)
    assert first["inserted"] == 4
    assert first["updated"] == 0
    assert first["attribution"] == {
        "link_code": 1,
        "platform_video_id": 1,
        "time_window": 1,
        "merchant_confirmed": 1,
    }

    # 同一 (content_id, window, captured_at) 再导入只更新，不新增
    rows[0]["plays"] = 15
    second = _import(client, headers, rows)
    assert second["inserted"] == 0
    assert second["updated"] == 4

    summary = client.get(
        "/api/v1/metrics/summary",
        params={"merchant_id": 1, "from": "2025-04-08", "to": "2025-04-08"},
        headers=headers,
    )
    assert summary.status_code == 200, summary.text
    body = summary.json()
    assert body["totals"]["plays"] == 105
    assert len(body["by_content"]) == 4
    assert body["by_attribution"] == {
        "link_code": 1,
        "platform_video_id": 1,
        "time_window": 1,
        "merchant_confirmed": 1,
    }

    db = _db()
    try:
        stored = {
            row.content_id: row.attribution
            for row in db.query(MetricSnapshot)
            .filter(MetricSnapshot.captured_at == datetime(2025, 4, 8, 10, 0, 0))
            .all()
        }
    finally:
        db.close()
    assert stored[link_content] == "link_code"
    assert stored[video_content] == "platform_video_id"
    assert stored[window_content] == "time_window"
    assert stored[manual_content] == "merchant_confirmed"


def test_weekly_report_numbers_match_snapshots_and_upsert(client, login):
    from app.models import Report

    headers = login("admin", "yanxuan2026")
    leader = _make_content(title=f"周报 TOP 内容 {uuid4().hex[:6]}")
    trailer = _make_content(title=f"周报垫底内容 {uuid4().hex[:6]}")

    captured_at = "2025-05-06T08:00:00Z"
    imported = _import(
        client,
        headers,
        [
            {
                "content_id": leader,
                "window": "24h",
                "captured_at": captured_at,
                "plays": 3000,
                "likes": 300,
                "comments": 30,
                "shares": 12,
                "followers_delta": 40,
                "orders": 30,
                "payers": 28,
                "gmv": 9000,
            },
            {
                "content_id": trailer,
                "window": "24h",
                "captured_at": captured_at,
                "plays": 1000,
                "likes": 80,
                "orders": 10,
                "gmv": 2000,
            },
        ],
    )
    assert imported["inserted"] == 2

    # 未生成前 GET 返回实时预览，数字与导入快照一致且不落库
    preview = client.get(
        "/api/v1/reports/weekly",
        params={"merchant_id": 1, "week_start": "2025-05-05"},
        headers=headers,
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["saved"] is False
    assert preview.json()["metrics"]["plays"] == 4000
    assert preview.json()["top_contents"][0]["content_id"] == leader

    generated = client.post(
        "/api/v1/reports/weekly/generate",
        json={"merchant_id": 1, "week_start": "2025-05-05"},
        headers=headers,
    )
    assert generated.status_code == 200, generated.text
    report = generated.json()

    metrics = report["metrics"]
    assert metrics["snapshots"] == 2
    assert metrics["plays"] == 4000
    assert metrics["likes"] == 380
    assert metrics["orders"] == 40
    assert metrics["gmv"] == 11000
    assert metrics["followers"] == 40
    assert report["top_contents"][0]["content_id"] == leader
    assert report["top_contents"][0]["plays"] == 3000
    assert report["bottom_contents"][0]["content_id"] == trailer
    assert report["saved"] is True
    assert report["summary_source"] == "llm"
    assert "4,000" in report["summary"]
    assert report["ai"]["prompt_version"] == "weekly.v1"
    assert report["ai"]["generated"] is True

    # 重复生成应更新同一份周报，而不是插入第二条
    again = client.post(
        "/api/v1/reports/weekly/generate",
        json={"merchant_id": 1, "week_start": "2025-05-05"},
        headers=headers,
    )
    assert again.status_code == 200, again.text
    assert again.json()["report_id"] == report["report_id"]

    db = _db()
    try:
        rows = (
            db.query(Report)
            .filter(
                Report.merchant_id == 1,
                Report.type == "weekly",
                Report.period_start == datetime(2025, 5, 5, 0, 0, 0),
            )
            .all()
        )
        assert len(rows) == 1
        payload = json.loads(rows[0].payload)
        assert payload["metrics"]["plays"] == 4000
        assert payload["top_contents"][0]["content_id"] == leader
    finally:
        db.close()

    # GET 读取已保存周报
    loaded = client.get(
        "/api/v1/reports/weekly",
        params={"merchant_id": 1, "week_start": "2025-05-05"},
        headers=headers,
    )
    assert loaded.status_code == 200, loaded.text
    assert loaded.json()["saved"] is True
    assert loaded.json()["metrics"]["plays"] == 4000


def test_weekly_report_empty_week_returns_structure(client, login):
    headers = login("admin", "yanxuan2026")

    preview = client.get(
        "/api/v1/reports/weekly",
        params={"merchant_id": 1, "week_start": "2030-01-07"},
        headers=headers,
    )
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["saved"] is False
    assert body["metrics"]["snapshots"] == 0
    assert body["metrics"]["plays"] == 0
    assert body["top_contents"] == []
    assert body["bottom_contents"] == []
    assert body["summary"]

    generated = client.post(
        "/api/v1/reports/weekly/generate",
        json={"merchant_id": 1, "week_start": "2030-01-07"},
        headers=headers,
    )
    assert generated.status_code == 200, generated.text
    report = generated.json()
    assert report["saved"] is True
    assert report["ai"]["generated"] is False
    assert "暂无" in report["summary"]


def test_csv_and_xlsx_import(client, login):
    headers = login("admin", "yanxuan2026")
    csv_content = _make_content(title=f"CSV 导入内容 {uuid4().hex[:6]}")
    xlsx_content = _make_content(title=f"XLSX 导入内容 {uuid4().hex[:6]}")

    csv_text = (
        "content_id,window,captured_at,plays,likes,orders,gmv\n"
        f"{csv_content},24h,2025-06-03T08:00:00Z,50,5,1,100\n"
    )
    response = client.post(
        "/api/v1/metrics/import",
        files={"file": ("metrics.csv", csv_text.encode("utf-8"), "text/csv")},
        data={"merchant_id": "1", "source": "douyin"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["inserted"] == 1

    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["content_id", "window", "captured_at", "plays", "orders", "gmv"])
    sheet.append([xlsx_content, "24h", "2025-06-03T09:00:00Z", 80, 2, 200])
    buffer = BytesIO()
    workbook.save(buffer)
    response = client.post(
        "/api/v1/metrics/import",
        files={
            "file": (
                "metrics.xlsx",
                buffer.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        data={"merchant_id": "1"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["inserted"] == 1

    summary = client.get(
        "/api/v1/metrics/summary",
        params={"merchant_id": 1, "from": "2025-06-03", "to": "2025-06-03"},
        headers=headers,
    )
    assert summary.status_code == 200, summary.text
    assert summary.json()["totals"]["plays"] == 130


def test_legacy_weekly_response_fields_unchanged(client, login):
    headers = login("admin", "yanxuan2026")
    response = client.get("/api/reports/weekly?merchant_id=1", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {
        "period",
        "metrics",
        "by_merchant",
        "top_contents",
        "summary",
        "next_actions",
    }
    assert set(body["metrics"]) == {
        "plays",
        "likes",
        "followers",
        "orders",
        "gmv",
        "contents",
        "sessions",
    }
