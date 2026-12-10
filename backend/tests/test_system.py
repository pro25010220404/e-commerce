from datetime import datetime
from uuid import uuid4


def _db():
    from app.db import SessionLocal

    return SessionLocal()


def _create_prompt(client, headers, *, name: str, version: int) -> dict:
    response = client.post(
        "/api/v1/system/prompts",
        json={
            "name": name,
            "version": version,
            "category": "script",
            "content": f"{name} v{version} 提示词内容",
            "eval_score": 0.8,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()["prompt"]


def test_prompt_only_one_active_version_per_name(client, login):
    headers = login("admin", "yanxuan2026")
    name = f"test.prompt.{uuid4().hex[:8]}"

    first = _create_prompt(client, headers, name=name, version=1)
    second = _create_prompt(client, headers, name=name, version=2)
    assert first["status"] == "active"
    assert second["status"] == "active"

    listing = client.get("/api/v1/system/prompts", params={"name": name}, headers=headers)
    assert listing.status_code == 200, listing.text
    items = listing.json()["items"]
    active = [item for item in items if item["status"] == "active"]
    assert len(active) == 1
    assert active[0]["version"] == 2

    # 切回旧版本时，新版本自动停用，仍然只有一个 active
    patched = client.patch(
        f"/api/v1/system/prompts/{first['id']}",
        json={"status": "active", "eval_score": 0.86},
        headers=headers,
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["prompt"]["status"] == "active"
    assert patched.json()["prompt"]["eval_score"] == 0.86

    listing = client.get("/api/v1/system/prompts", params={"name": name}, headers=headers)
    active = [item for item in listing.json()["items"] if item["status"] == "active"]
    assert len(active) == 1
    assert active[0]["id"] == first["id"]

    # 同一 name+version 不允许重复
    duplicate = client.post(
        "/api/v1/system/prompts",
        json={"name": name, "version": 2, "content": "重复版本"},
        headers=headers,
    )
    assert duplicate.status_code == 409, duplicate.text

    # 非 admin/operator 不能写提示词
    editor = login("editor", "editor2026")
    forbidden = client.post(
        "/api/v1/system/prompts",
        json={"name": f"{name}.editor", "version": 1, "content": "x"},
        headers=editor,
    )
    assert forbidden.status_code == 403, forbidden.text


def test_audit_logs_admin_only_and_paginated(client, login):
    admin = login("admin", "yanxuan2026")
    editor = login("editor", "editor2026")
    name = f"test.audit.{uuid4().hex[:8]}"
    _create_prompt(client, admin, name=name, version=1)

    forbidden = client.get("/api/v1/audit-logs", headers=editor)
    assert forbidden.status_code == 403, forbidden.text

    response = client.get(
        "/api/v1/audit-logs",
        params={"object_type": "prompt", "page": 1, "page_size": 1},
        headers=admin,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"total", "page", "page_size", "items"}
    assert body["page"] == 1
    assert body["page_size"] == 1
    assert body["total"] >= 1
    assert len(body["items"]) == 1
    item = body["items"][0]
    assert item["object_type"] == "prompt"
    assert item["action"] == "CREATE"
    assert item["after"]["name"].startswith("test.audit.")
    assert item["created_at"]


def test_daily_budget_degrades_to_mock(client):
    from app.core.config import get_settings
    from app.models import AICallLog
    from app.services.llm import LLMClient, MockLLM

    class DummyProvider:
        name = "dummy-provider"

        def complete(self, task, messages, schema=None, temperature=0.2):
            return {
                "text": "{}",
                "model": "dummy-model",
                "prompt_version": "dummy.v1",
                "tokens_in": 10,
                "tokens_out": 5,
                "cost_cents": 500,
                "latency_ms": 1,
                "degraded": False,
            }

    settings = get_settings()
    original_budget = settings.daily_ai_budget_cents
    db = _db()
    try:
        db.add(
            AICallLog(
                task="budget_probe",
                model="dummy-model",
                cost_cents=99999,
                created_at=datetime.utcnow(),
            )
        )
        db.commit()

        settings.daily_ai_budget_cents = 1
        result = LLMClient(DummyProvider()).complete(
            db=db,
            task="budget_probe",
            messages=[{"role": "user", "content": "{}"}],
        )
        assert result["degraded"] is True
        assert result["model"] == MockLLM.name

        # 丢弃降级调用产生的未提交日志，再清理探测数据
        db.rollback()
        db.query(AICallLog).filter(AICallLog.task == "budget_probe").delete()
        db.commit()
    finally:
        settings.daily_ai_budget_cents = original_budget
        db.close()


def test_cost_summary_aggregates_by_task_and_model(client, login):
    from app.models import AICallLog

    admin = login("admin", "yanxuan2026")
    base = datetime(2024, 3, 1, 8, 0, 0)
    task_a = f"cost_task_a.{uuid4().hex[:6]}"
    task_b = f"cost_task_b.{uuid4().hex[:6]}"

    db = _db()
    try:
        db.add_all(
            [
                AICallLog(
                    task=task_a,
                    model="model_x",
                    tokens_in=100,
                    tokens_out=50,
                    cost_cents=7,
                    merchant_id=1,
                    created_at=base,
                ),
                AICallLog(
                    task=task_a,
                    model="model_x",
                    tokens_in=200,
                    tokens_out=100,
                    cost_cents=11,
                    merchant_id=1,
                    created_at=base,
                ),
                AICallLog(
                    task=task_b,
                    model="model_y",
                    tokens_in=50,
                    tokens_out=25,
                    cost_cents=3,
                    merchant_id=2,
                    created_at=base,
                ),
            ]
        )
        db.commit()
    finally:
        db.close()

    try:
        response = client.get(
            "/api/v1/system/costs",
            params={"from": "2024-03-01", "to": "2024-03-01"},
            headers=admin,
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["totals"] == {
            "calls": 3,
            "tokens_in": 350,
            "tokens_out": 175,
            "tokens": 525,
            "cost_cents": 21,
        }
        by_task = {row["task"]: row for row in body["by_task"]}
        assert by_task[task_a]["calls"] == 2
        assert by_task[task_a]["cost_cents"] == 18
        assert by_task[task_b]["cost_cents"] == 3
        by_model = {row["model"]: row for row in body["by_model"]}
        assert by_model["model_x"]["cost_cents"] == 18
        assert by_model["model_y"]["cost_cents"] == 3

        filtered = client.get(
            "/api/v1/system/costs",
            params={"from": "2024-03-01", "to": "2024-03-01", "merchant_id": 1},
            headers=admin,
        )
        assert filtered.status_code == 200, filtered.text
        assert filtered.json()["totals"]["calls"] == 2
        assert filtered.json()["totals"]["cost_cents"] == 18

        editor = login("editor", "editor2026")
        forbidden = client.get("/api/v1/system/costs", headers=editor)
        assert forbidden.status_code == 403, forbidden.text
    finally:
        db = _db()
        try:
            db.query(AICallLog).filter(AICallLog.task.in_([task_a, task_b])).delete(
                synchronize_session=False
            )
            db.commit()
        finally:
            db.close()


def test_system_info_is_dynamic_and_legacy_info_unchanged(client, login):
    admin = login("admin", "yanxuan2026")

    response = client.get("/api/v1/system/info", headers=admin)
    assert response.status_code == 200, response.text
    body = response.json()

    assert any(item["source"] == "config" for item in body["models"])
    assert any(item["source"] == "prompt_template" for item in body["models"])
    assert {item["mode"] for item in body["data_sources"]} >= {"manual-import", "api", "upload"}
    assert len(body["prompt_versions"]) >= 3
    limits = body["limits"]
    assert "daily_ai_budget_cents" in limits
    assert "daily_ai_used_cents" in limits
    assert "daily_ai_remaining_cents" in limits
    assert limits["daily_ai_remaining_cents"] >= 0

    # 旧接口保持原样，不受 v1 动态化影响
    legacy = client.get("/api/system/info", headers=admin)
    assert legacy.status_code == 200, legacy.text
    assert set(legacy.json()["limits"]) == {"daily_video_budget_cents", "max_scripts_per_request"}
