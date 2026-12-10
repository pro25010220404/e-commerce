import json
import time
from uuid import uuid4

from app.db import SessionLocal
from app.models import Content, PublishTask

_SCRIPT = {
    "label": "A / 痛点型",
    "hook": "换季换新怎么选？先看面料和走线",
    "angle": "面料细节 → 场景代入",
    "scenes": [
        {"range": "0-3s", "visual": "产品实拍", "voiceover": "换季换新，先看面料和走线。"},
        {"range": "3-10s", "visual": "床品细节", "voiceover": "这套四件套是 60 支长绒棉，摸起来柔软。"},
    ],
    "duration": 30,
    "tone": "真实、克制、不夸张",
    "objective": "卖点种草",
    "selling_points": ["60支长绒棉"],
    "evidence": ["评论原话：摸起来很柔软"],
    "confidence": "中",
    "ai_generated": True,
    "model": "mock-llm-v1",
    "prompt_version": "script.v1",
}


def _create_content(*, status: str = "review") -> int:
    db = SessionLocal()
    try:
        content = Content(
            merchant_id=1,
            product_id=1,
            title=f"任务测试内容 {uuid4().hex[:6]}",
            content_type="video",
            hook=_SCRIPT["hook"],
            status=status,
            script_json=json.dumps(_SCRIPT, ensure_ascii=False),
            evidence=json.dumps(_SCRIPT["evidence"], ensure_ascii=False),
            confidence="中",
            ai_generated=True,
            ai_label=True,
            model_version="mock-llm-v1",
            prompt_version="script.v1",
        )
        db.add(content)
        db.commit()
        db.refresh(content)
        return content.id
    finally:
        db.close()


def _wait_task(client, headers, task_id: int, *, timeout: float = 20.0) -> dict:
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        response = client.get(f"/api/v1/tasks/{task_id}", headers=headers)
        assert response.status_code == 200, response.text
        last = response.json()
        if last["status"] in {"succeeded", "failed"}:
            return last
        time.sleep(0.05)
    raise AssertionError(f"任务未在 {timeout}s 内结束：{last}")


def test_produce_returns_202_and_reaches_succeeded(client, login):
    headers = login("editor", "editor2026")
    content_id = _create_content(status="review")

    response = client.post(f"/api/v1/contents/{content_id}/produce", headers=headers)
    assert response.status_code == 202, response.text
    task_id = response.json()["task_id"]

    task = _wait_task(client, headers, task_id)
    assert task["type"] == "media_produce"
    assert task["status"] == "succeeded"
    assert task["attempts"] == 1
    assert task["finished_at"]
    assert task["result"]["content_id"] == content_id
    assert task["result"]["asset_urls"]["cover"].startswith("/uploads/")
    assert task["result"]["asset_urls"]["video"]
    assert task["result"]["qc"]["passed"] is True

    detail = client.get(f"/api/v1/contents/{content_id}", headers=headers)
    assert detail.status_code == 200
    body = detail.json()
    assert body["asset_urls"]["audio"]
    assert body["status"] == "review"

    listed = client.get(
        "/api/v1/tasks?merchant_id=1&status=succeeded", headers=headers
    )
    assert listed.status_code == 200
    assert any(row["id"] == task_id for row in listed.json())


def test_retryable_failure_retries_three_times(client, login, monkeypatch):
    import app.services.tasks as tasks_service

    attempts: list[int] = []

    def _boom(db, task, payload):
        attempts.append(task.attempts)
        raise RuntimeError("模拟可重试失败")

    monkeypatch.setattr(tasks_service, "RETRY_BASE_SECONDS", 0.01)
    monkeypatch.setitem(tasks_service._handlers, "media_produce", _boom)

    headers = login("editor", "editor2026")
    content_id = _create_content(status="review")
    response = client.post(f"/api/v1/contents/{content_id}/produce", headers=headers)
    assert response.status_code == 202, response.text
    task = _wait_task(client, headers, response.json()["task_id"])

    assert task["status"] == "failed"
    assert task["attempts"] == 3
    assert task["max_attempts"] == 3
    assert "RuntimeError" in task["error"]
    assert len(attempts) == 3


def test_non_retryable_failure_fails_immediately(client, login, monkeypatch):
    import app.services.tasks as tasks_service

    def _fatal(db, task, payload):
        raise tasks_service.NonRetryableTaskError("参数不可恢复")

    monkeypatch.setitem(tasks_service._handlers, "media_produce", _fatal)

    headers = login("editor", "editor2026")
    content_id = _create_content(status="review")
    response = client.post(f"/api/v1/contents/{content_id}/produce", headers=headers)
    assert response.status_code == 202, response.text
    task = _wait_task(client, headers, response.json()["task_id"])

    assert task["status"] == "failed"
    assert task["attempts"] == 1
    assert "参数不可恢复" in task["error"]


def test_publish_is_idempotent_and_backfills(client, login):
    headers = login("editor", "editor2026")
    content_id = _create_content(status="ready")
    key = f"idem-{uuid4().hex}"
    payload = {
        "content_id": content_id,
        "account": "棉序家居官方号",
        "mode": "L1",
        "scheduled_at": "2026-12-11T10:00:00Z",
        "ai_label_text": "本内容由 AI 辅助生成",
    }

    first = client.post(
        "/api/v1/publish/tasks",
        json=payload,
        headers={**headers, "Idempotency-Key": key},
    )
    assert first.status_code == 200, first.text
    task = first.json()
    assert task["status"] == "pending"
    assert task["merchant_id"] == 1
    assert task["ai_label_text"] == "本内容由 AI 辅助生成"

    second = client.post(
        "/api/v1/publish/tasks",
        json=payload,
        headers={**headers, "Idempotency-Key": key},
    )
    assert second.status_code == 200, second.text
    assert second.json()["id"] == task["id"]

    db = SessionLocal()
    try:
        count = (
            db.query(PublishTask)
            .filter(PublishTask.idempotency_key == key)
            .count()
        )
        assert count == 1
    finally:
        db.close()

    listed = client.get(
        "/api/v1/publish/tasks?merchant_id=1&status=pending", headers=headers
    )
    assert listed.status_code == 200
    assert any(row["id"] == task["id"] for row in listed.json())

    patched = client.patch(
        f"/api/v1/publish/tasks/{task['id']}",
        json={
            "platform_video_id": "video-123",
            "filing_id": "filing-456",
            "published_at": "2026-12-11T10:05:00Z",
            "status": "succeeded",
        },
        headers=headers,
    )
    assert patched.status_code == 200, patched.text
    body = patched.json()
    assert body["platform_video_id"] == "video-123"
    assert body["filing_id"] == "filing-456"
    assert body["status"] == "succeeded"
    assert body["published_at"]

    content = client.get(f"/api/v1/contents/{content_id}", headers=headers)
    assert content.status_code == 200
    assert content.json()["status"] == "published"


def test_publish_rejects_content_not_ready(client, login):
    headers = login("editor", "editor2026")
    content_id = _create_content(status="review")

    response = client.post(
        "/api/v1/publish/tasks",
        json={
            "content_id": content_id,
            "account": "棉序家居官方号",
            "mode": "L0",
            "ai_label_text": "本内容由 AI 辅助生成",
        },
        headers=headers,
    )
    assert response.status_code == 409, response.text
    assert "ready" in response.json()["message"]
