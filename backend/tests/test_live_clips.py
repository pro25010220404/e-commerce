import time
from uuid import uuid4

from app.services.asr import MockASR
from app.services.clips import build_clips, segment_windows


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


def _create_session(client, headers, *, duration_min: int = 120) -> int:
    response = client.post(
        "/api/v1/live/sessions",
        json={
            "merchant_id": 1,
            "title": f"切片测试直播 {uuid4().hex[:6]}",
            "started_at": "2026-12-10T12:00:00Z",
            "duration_min": duration_min,
            "recording_url": "https://cdn.example.com/yanxuan/live/test.mp4",
            "store_id": 1,
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["merchant_id"] == 1
    assert body["status"] == "recorded"
    assert body["asr_status"] == "pending"
    return body["id"]


def _processed_session(client, headers) -> tuple[int, dict, list[dict]]:
    session_id = _create_session(client, headers)
    response = client.post(
        f"/api/v1/live/sessions/{session_id}/process",
        headers=headers,
    )
    assert response.status_code == 202, response.text
    task_id = response.json()["task_id"]

    task = _wait_task(client, headers, task_id)
    assert task["status"] == "succeeded", task
    assert task["type"] == "live_process"

    clips = client.get(
        f"/api/v1/live/sessions/{session_id}/clips",
        headers=headers,
    )
    assert clips.status_code == 200, clips.text
    return session_id, task, clips.json()


def test_mock_asr_generates_at_least_twenty_good_clips():
    segments = MockASR().transcribe(
        "https://cdn.example.com/live/test.mp4",
        session_id=7,
        duration_ms=120 * 60 * 1000,
    )
    assert len(segments) >= 100
    assert len(segment_windows(segments)) >= 20

    class _Session:
        id = 7
        duration_min = 120

    class _Product:
        id = 1
        name = "60支长绒棉四件套·奶白"
        title = "长绒棉四件套"
        selling_points = "60支长绒棉|活性印染|亲肤透气"

    clips = build_clips(
        session=_Session(),
        segments=segments,
        products=[_Product()],
    )
    assert len(clips) == 20
    assert [row["score"] for row in clips] == sorted(
        [row["score"] for row in clips], reverse=True
    )
    for row in clips:
        assert row["start_ms"] < row["end_ms"]
        assert 0 <= row["score"] <= 100
        assert row["reason"]
        assert row["transcript"]
        assert row["product_id"] == 1


def test_process_creates_ranked_clips_and_updates_session(client, login):
    headers = login("clipper", "clipper2026")
    session_id, task, clips = _processed_session(client, headers)

    assert task["result"]["clip_count"] >= 20
    assert len(task["result"]["clip_ids"]) >= 20
    assert len(clips) >= 20

    scores = [row["score"] for row in clips]
    assert scores == sorted(scores, reverse=True)
    for row in clips:
        assert row["session_id"] == session_id
        assert row["start_ms"] < row["end_ms"]
        assert row["transcript"]
        assert row["reason"]
        assert row["status"] == "candidate"
        assert row["product_id"]

    sessions = client.get(
        "/api/v1/live/sessions?merchant_id=1", headers=headers
    )
    assert sessions.status_code == 200, sessions.text
    matched = [row for row in sessions.json() if row["id"] == session_id]
    assert matched
    assert matched[0]["asr_status"] == "done"
    assert matched[0]["status"] == "done"
    assert matched[0]["clip_count"] >= 20
    assert matched[0]["summary"]


def test_reject_reason_persisted_and_approved_clip_to_content(client, login):
    headers = login("clipper", "clipper2026")
    session_id, _task, clips = _processed_session(client, headers)
    assert len(clips) >= 2

    rejected_id = clips[0]["id"]
    reason = "价格口播不完整，含口误"
    rejected = client.patch(
        f"/api/v1/live/clips/{rejected_id}",
        json={"status": "rejected", "reason": reason},
        headers=headers,
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["status"] == "rejected"
    assert rejected.json()["reason"] == reason

    listed = client.get(
        f"/api/v1/live/sessions/{session_id}/clips", headers=headers
    )
    assert listed.status_code == 200
    saved = [row for row in listed.json() if row["id"] == rejected_id][0]
    assert saved["reason"] == reason

    approved_id = clips[1]["id"]
    approved = client.patch(
        f"/api/v1/live/clips/{approved_id}",
        json={"status": "approved", "reason": "卖点完整，可二创"},
        headers=headers,
    )
    assert approved.status_code == 200, approved.text

    converted = client.post(
        f"/api/v1/live/clips/{approved_id}/to-content", headers=headers
    )
    assert converted.status_code == 200, converted.text
    body = converted.json()
    assert body["created"] is True
    assert body["clip_id"] == approved_id
    assert body["status"] == "draft"
    assert body["merchant_id"] == 1
    assert body["product_id"]
    assert body["script"]["source"]["type"] == "live_clip"

    clip = client.get(
        f"/api/v1/live/sessions/{session_id}/clips", headers=headers
    ).json()
    saved_clip = [row for row in clip if row["id"] == approved_id][0]
    assert saved_clip["content_id"] == body["id"]

    repeat = client.post(
        f"/api/v1/live/clips/{approved_id}/to-content", headers=headers
    )
    assert repeat.status_code == 200, repeat.text
    assert repeat.json()["id"] == body["id"]
    assert repeat.json()["created"] is False


def test_rejection_requires_reason(client, login):
    headers = login("clipper", "clipper2026")
    _session_id, _task, clips = _processed_session(client, headers)

    response = client.patch(
        f"/api/v1/live/clips/{clips[0]['id']}",
        json={"status": "rejected", "reason": ""},
        headers=headers,
    )
    assert response.status_code == 400, response.text
    assert "原因" in response.json()["message"]
