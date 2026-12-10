import math

from app.services.embedding import MockEmbedding
from app.services.rag import chunk_item, search_knowledge


def test_chunk_item_respects_limit_and_product_fields():
    long_text = "工艺说明。" * 200
    chunks = chunk_item("craft", long_text)
    assert chunks
    assert all(len(chunk) <= 500 for chunk in chunks)

    product_chunks = chunk_item("product", "品名：四件套\n价格：299 元\n卖点：长绒棉|活性印染")
    assert product_chunks == ["品名：四件套", "价格：299 元", "卖点：长绒棉", "活性印染"]


def test_mock_embedding_is_deterministic_and_normalized():
    provider = MockEmbedding()
    first, second = provider.embed(["活性印染面料"])[0], provider.embed(["活性印染面料"])[0]
    assert first == second
    assert len(first) == 256
    assert math.isclose(math.sqrt(sum(value * value for value in first)), 1.0, rel_tol=1e-6)


def test_search_is_isolated_by_merchant(client):
    from app.db import SessionLocal
    from app.models import KnowledgeItem

    db = SessionLocal()
    try:
        merchant_two_count = (
            db.query(KnowledgeItem).filter(KnowledgeItem.merchant_id == 2).count()
        )
        assert merchant_two_count > 0
        results = search_knowledge(db, 1, "活性印染 会不会掉色", top_k=10)
    finally:
        db.close()

    assert results
    assert all(row["item"].merchant_id == 1 for row in results)
    assert all(0.0 <= row["score"] <= 1.5 for row in results)
    assert all(row["snippet"] for row in results)
