import hashlib
import math
import re
from functools import lru_cache
from typing import Protocol

from ..core.config import get_settings

DIMENSION = 256
LATIN_PATTERN = re.compile(r"[a-z0-9]+")
CHINESE_RUN_PATTERN = re.compile(r"[一-龥]+")


class EmbeddingProvider(Protocol):
    name: str

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class MockEmbedding:
    """确定性哈希向量：不访问外网，同一文本永远得到同一向量，并做 L2 归一化。"""

    name = "mock-hash-256"
    dimension = DIMENSION

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(text or "") for text in texts]

    def _tokens(self, text: str) -> list[tuple[str, float]]:
        lowered = text.lower()
        tokens: list[tuple[str, float]] = [(word, 1.0) for word in LATIN_PATTERN.findall(lowered)]
        for run in CHINESE_RUN_PATTERN.findall(lowered):
            tokens.extend((char, 1.0) for char in run)
            tokens.extend((run[i : i + 2], 1.5) for i in range(len(run) - 1))
        return tokens

    def _embed_one(self, text: str) -> list[float]:
        vector = [0.0] * self.dimension
        for token, weight in self._tokens(text):
            digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
            value = int.from_bytes(digest, "big")
            index = value % self.dimension
            sign = 1.0 if (value >> 8) & 1 else -1.0
            vector[index] += sign * weight
        norm = math.sqrt(sum(item * item for item in vector))
        if norm == 0:
            return vector
        return [item / norm for item in vector]


class BGEEmbedding:
    """BGE-M3 接入位：实现时在此读取模型/服务配置并调用本地或远程推理。"""

    name = "bge-m3"

    def embed(self, texts: list[str]) -> list[list[float]]:
        raise NotImplementedError("BGE-M3 embedding provider 尚未接入，请使用 embedding_provider=mock")


@lru_cache
def get_embedding_provider() -> EmbeddingProvider:
    provider = get_settings().embedding_provider.strip().lower()
    if provider in {"bge", "bge-m3"}:
        return BGEEmbedding()
    return MockEmbedding()
