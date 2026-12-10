def test_login_success_and_me(client):
    response = client.post("/api/auth/login", json={"username": "admin", "password": "yanxuan2026"})
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["user"] == {"username": "admin", "name": "项目负责人", "role": "管理员"}

    headers = {"Authorization": f"Bearer {body['access_token']}"}
    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["username"] == "admin"


def test_login_wrong_password(client):
    response = client.post("/api/auth/login", json={"username": "admin", "password": "wrong"})
    assert response.status_code == 401
    body = response.json()
    assert body["code"] == 20001
    assert body["detail"] == "账号或密码不正确"
    assert body["request_id"]


def test_no_token_rejected(client):
    response = client.get("/api/v1/merchants")
    assert response.status_code == 401
    body = response.json()
    assert body["code"] == 20001
    assert response.headers["X-Request-ID"]


def test_operator_cannot_update_content(client, login):
    headers = login("operator", "operator2026")
    contents = client.get("/api/contents", headers=headers)
    assert contents.status_code == 200
    content_id = contents.json()[0]["id"]

    response = client.patch(
        f"/api/contents/{content_id}/status",
        json={"status": "ready"},
        headers=headers,
    )
    assert response.status_code == 403
    body = response.json()
    assert body["code"] == 20002


def test_write_operation_records_audit_log(client, login):
    from app.db import SessionLocal
    from app.models import AuditLog

    headers = {**login("operator", "operator2026"), "X-Request-ID": "test-audit-request"}
    response = client.post(
        "/api/merchants",
        json={"name": "审计测试商家", "category": "家居日用", "contact": "13800001234"},
        headers=headers,
    )
    assert response.status_code == 200

    db = SessionLocal()
    try:
        log = (
            db.query(AuditLog)
            .filter(AuditLog.action == "CREATE", AuditLog.object_type == "merchant")
            .order_by(AuditLog.id.desc())
            .first()
        )
    finally:
        db.close()

    assert log is not None
    assert log.username == "operator"
    assert log.request_id == "test-audit-request"
    assert "审计测试商家" in log.after
    # 联系人（可能含手机号）与手机号不得进入审计
    assert "13800001234" not in log.after
    assert "contact" not in log.after
