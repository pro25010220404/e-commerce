def test_knowledge_crud_and_search(client, login):
    headers = login("operator", "operator2026")
    payload = {
        "type": "craft",
        "title": "测试专用工艺",
        "content": "zztestunique 防起球涂层工艺，经过两次预缩水处理。",
        "source": "test",
    }

    created = client.post("/api/v1/merchants/1/knowledge", json=payload, headers=headers)
    assert created.status_code == 200, created.text
    body = created.json()
    knowledge_id = body["id"]
    assert body["version"] == 1
    assert body["embedding_model"] == "mock-hash-256"
    assert body["merchant_id"] == 1

    updated = client.patch(
        f"/api/v1/knowledge/{knowledge_id}",
        json={"content": "zztestunique 更新后的防起球涂层工艺说明。"},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["version"] == 2

    listed = client.get(
        "/api/v1/merchants/1/knowledge",
        params={"type": "craft", "q": "zztestunique"},
        headers=headers,
    )
    assert listed.status_code == 200
    assert any(item["id"] == knowledge_id for item in listed.json())

    searched = client.get(
        "/api/v1/merchants/1/knowledge/search",
        params={"q": "zztestunique", "top_k": 5},
        headers=headers,
    )
    assert searched.status_code == 200
    assert any(row["item"]["id"] == knowledge_id for row in searched.json())

    deleted = client.delete(f"/api/v1/knowledge/{knowledge_id}", headers=headers)
    assert deleted.status_code == 200
    after = client.get(
        "/api/v1/merchants/1/knowledge",
        params={"q": "zztestunique"},
        headers=headers,
    )
    assert all(item["id"] != knowledge_id for item in after.json())


def test_clipper_cannot_create_knowledge(client, login):
    headers = login("clipper", "clipper2026")
    response = client.post(
        "/api/v1/merchants/1/knowledge",
        json={"type": "faq", "content": "测试内容"},
        headers=headers,
    )
    assert response.status_code == 403
    assert response.json()["code"] == 20002
