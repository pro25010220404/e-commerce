"""端到端流程测试：从商家建档一路走到周报生成。

链路：创建商家 → 导入评论 → 导入知识 → 洞察分析 → 生成卖点 → 生成脚本
→ 保存内容 → QC → 标 ready → 创建发布任务 → 导入指标 → 生成周报。

运行环境由 ``tests/conftest.py`` 提供：临时 SQLite + TestClient，
LLM / Embedding / ASR 均使用 mock provider，不访问外部服务。
"""
from uuid import uuid4

from app.models import Product

REVIEWS = [
    {"text": "面料摸起来很柔软，贴身睡了一晚没有闷汗", "rating": 5},
    {"text": "洗过一次没有掉色，做工不错", "rating": 5},
    {"text": "尺寸刚好，被套固定带很实用", "rating": 4},
    {"text": "用了两周没有起球，准备再入一套", "rating": 5},
    {"text": "给父母买的，他们说盖着舒服", "rating": 5},
    {"text": "颜色比想象中深一点，不过很耐脏", "rating": 4},
    {"text": "发货速度一般，东西本身没问题", "rating": 3},
    {"text": "第一次洗有轻微浮色，按说明冷水洗后就好了", "rating": 4},
]

KNOWLEDGE_ITEMS = [
    {
        "title": "60 支长绒棉",
        "content": "采用 60 支长绒棉，面料柔软亲肤，贴身使用不易闷汗。",
    },
    {
        "title": "活性印染工艺",
        "content": "活性印染工艺，洗后不易掉色，首洗轻微浮色属于正常现象。",
    },
    {
        "title": "做工细节",
        "content": "被套四角固定带，包边工艺，预缩水处理，尺寸稳定。",
    },
]


def _create_product(merchant_id: int) -> int:
    """脚本生成依赖商品，而当前没有商品创建接口，测试直接落库构造。"""
    from app.db import SessionLocal

    db = SessionLocal()
    try:
        product = Product(
            merchant_id=merchant_id,
            name="E2E 60支长绒棉四件套",
            sku=f"e2e-{uuid4().hex[:8]}",
            price=299,
            cost=150,
            commission_rate=0.2,
            stock=100,
            selling_points="面料柔软亲肤|洗后不易掉色",
            title="E2E 60支长绒棉四件套",
            attributes='{"material": "60支长绒棉"}',
            qualification='{"standard": "GB/T 22796"}',
        )
        db.add(product)
        db.commit()
        return product.id
    finally:
        db.close()


def test_full_pipeline_from_merchant_to_weekly_report(client, login):
    from app.core.config import get_settings

    # 全程使用 mock 能力，测试不依赖外部 LLM / 向量 / 语音服务
    settings = get_settings()
    assert settings.llm_provider == "mock"
    assert settings.embedding_provider == "mock"
    assert settings.asr_provider == "mock"

    headers = login("admin", "yanxuan2026")
    suffix = uuid4().hex[:8]

    # 1. 创建商家
    response = client.post(
        "/api/merchants",
        json={
            "name": f"E2E 棉序家居 {suffix}",
            "category": "床品四件套",
            "city": "南通",
            "contact": "运营-小周",
            "store_url": "https://example.com/e2e-store",
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    merchant = response.json()
    merchant_id = merchant["id"]
    assert merchant["status"] == "pilot"
    assert merchant["name"].endswith(suffix)

    product_id = _create_product(merchant_id)

    # 2. 导入评论
    response = client.post(
        "/api/v1/reviews/import",
        json={
            "merchant_id": merchant_id,
            "source": "douyin",
            "product_id": product_id,
            "items": [
                {**item, "source_id": f"e2e-{suffix}-{index}"}
                for index, item in enumerate(REVIEWS)
            ],
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    imported = response.json()
    assert imported["imported"] == len(REVIEWS)
    assert imported["skipped"] == 0
    assert imported["errors"] == []

    # 3. 导入知识
    response = client.post(
        f"/api/v1/merchants/{merchant_id}/knowledge/import",
        json={"type": "craft", "items": KNOWLEDGE_ITEMS},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    knowledge = response.json()
    assert knowledge["type"] == "craft"
    assert knowledge["imported"] == len(KNOWLEDGE_ITEMS)

    # 4. 洞察分析
    response = client.post(
        "/api/v1/insights/analyze",
        json={"merchant_id": merchant_id, "product_id": product_id},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    insights = response.json()
    assert insights["merchant_id"] == merchant_id
    assert insights["count"] >= 1
    assert len(insights["items"]) == insights["count"]
    assert insights["model_version"] == "mock-llm-v1"
    assert insights["prompt_version"]
    assert len(insights["input_refs"]) == len(REVIEWS)
    for key in ("personas", "pains", "selling_points", "angles", "coverage"):
        assert key in insights

    # 5. 生成卖点卡（每张卡必须挂证据）
    response = client.post(
        "/api/v1/selling-points/generate",
        json={"merchant_id": merchant_id, "product_id": product_id},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    points = response.json()
    assert points["generated"] >= 1
    assert points["message"] == ""
    assert points["model"] == "mock-llm-v1"
    assert points["prompt_version"]
    assert len(points["cards"]) == points["generated"]
    for card in points["cards"]:
        assert card["evidence_refs"], "卖点卡必须引用评论或知识证据"
        assert card["evidence_refs"][0]["id"] >= 1

    # 6. 生成脚本（固定 3 版）
    response = client.post(
        "/api/v1/contents/generate",
        json={
            "merchant_id": merchant_id,
            "product_id": product_id,
            "objective": "卖点种草",
            "tone": "真实、克制、不夸张",
            "duration": 30,
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    scripts = response.json()
    assert len(scripts["variants"]) == 3
    assert scripts["model"] == "mock-llm-v1"
    assert scripts["prompt_version"]
    assert scripts["input_refs"]
    assert scripts["selling_point_ids"]
    for variant in scripts["variants"]:
        assert variant["scenes"]
        assert variant["model"] == "mock-llm-v1"
        assert variant["prompt_version"] == scripts["prompt_version"]
        assert isinstance(variant["qc"], dict)
        assert "passed" in variant["qc"]

    chosen = scripts["variants"][0]

    # 7. 保存内容
    response = client.post(
        "/api/v1/contents",
        json={
            "merchant_id": merchant_id,
            "product_id": product_id,
            "title": f"E2E 长绒棉四件套脚本 {suffix}",
            "content_type": "video",
            "variant": chosen,
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    content = response.json()
    content_id = content["id"]
    assert content["status"] == "review"
    assert content["ai_generated"] is True
    assert content["model_version"] == "mock-llm-v1"
    assert content["prompt_version"] == scripts["prompt_version"]
    assert content["qc"] is not None
    assert content["cost_cents"] >= 0

    # 8. QC 质检
    response = client.post(
        "/api/v1/qc/check",
        json={"content_id": content_id},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    qc = response.json()
    assert qc["passed"] is True
    assert qc["version"]
    assert isinstance(qc["risks"], list)

    # 9. 标 ready（会再次执行 P0 闸门）
    response = client.patch(
        f"/api/v1/contents/{content_id}/status",
        json={"status": "ready"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    ready = response.json()
    assert ready["status"] == "ready"
    assert ready["qc"]["passed"] is True

    # 10. 创建发布任务（幂等键重复请求返回同一任务）
    idempotency_key = f"e2e-publish-{suffix}"
    payload = {
        "content_id": content_id,
        "account": "E2E 棉序家居官方号",
        "mode": "L1",
        "scheduled_at": "2025-04-09T10:00:00Z",
        "ai_label_text": "本内容由 AI 辅助生成",
    }
    response = client.post(
        "/api/v1/publish/tasks",
        json=payload,
        headers={**headers, "Idempotency-Key": idempotency_key},
    )
    assert response.status_code == 200, response.text
    publish_task = response.json()
    assert publish_task["status"] == "pending"
    assert publish_task["content_id"] == content_id
    assert publish_task["merchant_id"] == merchant_id
    assert publish_task["ai_label_text"] == payload["ai_label_text"]

    duplicate = client.post(
        "/api/v1/publish/tasks",
        json=payload,
        headers={**headers, "Idempotency-Key": idempotency_key},
    )
    assert duplicate.status_code == 200, duplicate.text
    assert duplicate.json()["id"] == publish_task["id"]

    # 11. 导入指标（内容级 24h 窗口）
    response = client.post(
        "/api/v1/metrics/import",
        json={
            "merchant_id": merchant_id,
            "rows": [
                {
                    "content_id": content_id,
                    "window": "24h",
                    "captured_at": "2025-04-08T10:00:00Z",
                    "plays": 5000,
                    "likes": 480,
                    "comments": 40,
                    "shares": 20,
                    "followers_delta": 30,
                    "orders": 15,
                    "payers": 14,
                    "gmv": 4485,
                    "link_code": f"lc-{suffix}",
                }
            ],
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    metrics = response.json()
    assert metrics["merchant_id"] == merchant_id
    assert metrics["inserted"] == 1
    assert metrics["updated"] == 0
    assert len(metrics["snapshot_ids"]) == 1

    summary = client.get(
        "/api/v1/metrics/summary",
        params={
            "merchant_id": merchant_id,
            "from": "2025-04-07",
            "to": "2025-04-13",
        },
        headers=headers,
    )
    assert summary.status_code == 200, summary.text
    assert summary.json()["totals"]["plays"] == 5000
    assert summary.json()["totals"]["orders"] == 15

    # 12. 生成周报（数字来自已导入指标，AI 只负责组织语言）
    response = client.post(
        "/api/v1/reports/weekly/generate",
        json={"merchant_id": merchant_id, "week_start": "2025-04-07"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["saved"] is True
    assert report["week_start"] == "2025-04-07"
    assert report["metrics"]["plays"] == 5000
    assert report["metrics"]["likes"] == 480
    assert report["metrics"]["orders"] == 15
    assert report["metrics"]["gmv"] == 4485.0
    assert report["metrics"]["published"] == 0
    assert report["top_contents"][0]["content_id"] == content_id
    assert content_id in report["evidence"]
    assert report["ai"]["model"] == "mock-llm-v1"
    assert report["ai"]["prompt_version"] == "weekly.v1"
    assert report["ai"]["evidence"] == [content_id]
    assert report["summary"]

    fetched = client.get(
        "/api/v1/reports/weekly",
        params={"merchant_id": merchant_id, "week_start": "2025-04-07"},
        headers=headers,
    )
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["saved"] is True
    assert fetched.json()["report_id"] == report["report_id"]
    assert fetched.json()["metrics"]["plays"] == 5000
