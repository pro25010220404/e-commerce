import json
import math
import re
from typing import Any

from sqlalchemy.orm import Session

from ..models import KnowledgeItem
from .embedding import get_embedding_provider

MAX_CHUNK_LENGTH = 500
KEYWORD_WEIGHT = 0.4
SEMANTIC_WEIGHT = 0.6
SENTENCE_BOUNDARIES = "。！？!?；;\n"
TERM_PATTERN = re.compile(r"[a-z0-9]+|[一-龥]{2}")


def _hard_split(text: str, limit: int = MAX_CHUNK_LENGTH) -> list[str]:
    """超长片段优先在句读处截断，兜底按长度强切，保证单块不超过 limit。"""
    remaining = text.strip()
    pieces = []
    while len(remaining) > limit:
        window = remaining[:limit]
        cut = max(window.rfind(char) for char in SENTENCE_BOUNDARIES)
        if cut < limit // 2:
            cut = limit - 1
        pieces.append(remaining[: cut + 1].strip())
        remaining = remaining[cut + 1 :].strip()
    if remaining:
        pieces.append(remaining)
    return [piece for piece in pieces if piece]


def _paragraph_chunks(text: str) -> list[str]:
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n+", text) if part.strip()] or [text.strip()]
    chunks: list[str] = []
    buffer = ""
    for paragraph in paragraphs:
        for sentence in re.split(r"(?<=[。！？!?；;])\s*", paragraph):
            for piece in _hard_split(sentence):
                if buffer and len(buffer) + len(piece) > MAX_CHUNK_LENGTH:
                    chunks.append(buffer)
                    buffer = ""
                buffer += piece
    if buffer:
        chunks.append(buffer)
    return chunks


def chunk_item(item_type: str, content: str) -> list[str]:
    """知识分块：product 按字段/行切，craft/faq 等按段落与句子切，单块 ≤500 字。"""
    text = (content or "").strip()
    if not text:
        return []
    if item_type == "product":
        fields = [part.strip() for part in re.split(r"[\n|；;]+", text) if part.strip()]
        return [piece for field in fields for piece in _hard_split(field)]
    return _paragraph_chunks(text)


def _load_vector(value: str | None) -> list[float]:
    if not value:
        return []
    try:
        vector = json.loads(value)
    except (TypeError, ValueError):
        return []
    if not isinstance(vector, list):
        return []
    return [float(item) for item in vector]


def _normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(item * item for item in vector))
    if norm == 0:
        return vector
    return [item / norm for item in vector]


def index_knowledge(db: Session, item: KnowledgeItem) -> KnowledgeItem:
    """对知识做分块向量化：块向量取均值后 L2 归一化，写入 embedding 与模型名。"""
    provider = get_embedding_provider()
    chunks = chunk_item(item.type, item.content) or [item.title or ""]
    vectors = provider.embed(chunks)
    dimension = max((len(vector) for vector in vectors), default=0)
    if dimension == 0:
        item.embedding = "[]"
    else:
        average = [0.0] * dimension
        for vector in vectors:
            for index, value in enumerate(vector):
                average[index] += value
        average = [value / len(vectors) for value in average]
        item.embedding = json.dumps(_normalize(average), ensure_ascii=False)
    item.embedding_model = provider.name
    db.flush()
    return item


def _terms(text: str) -> set[str]:
    lowered = text.lower()
    terms = set(TERM_PATTERN.findall(lowered))
    if not terms:
        terms = {token for token in lowered.split() if token}
    return terms


def _keyword_score(query: str, text: str) -> float:
    lowered_text = text.lower()
    if query.lower() in lowered_text:
        return 1.0
    terms = _terms(query)
    if not terms:
        return 0.0
    matched = sum(1 for term in terms if term in lowered_text)
    return matched / len(terms)


def _cosine(left: list[float], right: list[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    return sum(a * b for a, b in zip(left, right, strict=False))


def _snippet(query: str, text: str, width: int = 120) -> str:
    lowered = text.lower()
    positions = [lowered.find(term) for term in _terms(query)]
    positions = [position for position in positions if position >= 0]
    position = min(positions) if positions else 0
    start = max(0, position - 40)
    snippet = text[start : start + width].strip()
    if start > 0:
        snippet = f"…{snippet}"
    if start + width < len(text):
        snippet = f"{snippet}…"
    return snippet


def search_knowledge(
    db: Session,
    merchant_id: int,
    query: str,
    top_k: int = 5,
    types: list[str] | None = None,
) -> list[dict[str, Any]]:
    """关键词 + 余弦相似度混合检索，强制 merchant_id 过滤，禁止跨商家召回。"""
    question = (query or "").strip()
    if not question:
        return []
    q = db.query(KnowledgeItem).filter(
        KnowledgeItem.merchant_id == merchant_id,
        KnowledgeItem.status == "active",
    )
    if types:
        q = q.filter(KnowledgeItem.type.in_(types))
    items = q.all()
    if not items:
        return []

    query_vector = get_embedding_provider().embed([question])[0]
    results = []
    for item in items:
        keyword = _keyword_score(question, f"{item.title}\n{item.content}")
        cosine = max(_cosine(query_vector, _load_vector(item.embedding)), 0.0)
        score = KEYWORD_WEIGHT * keyword + SEMANTIC_WEIGHT * cosine
        results.append(
            {
                "item": item,
                "score": round(score, 4),
                "snippet": _snippet(question, item.content or item.title),
            }
        )
    results.sort(key=lambda row: (-row["score"], row["item"].id))
    return results[: max(1, min(top_k, 50))]
