import hashlib
import math
from functools import lru_cache
from typing import Protocol

from app.core.config import get_settings
from app.utils.tokenizer import tokenize

DIMENSION = 1024


class EmbeddingProvider(Protocol):
    identity: str

    def encode(self, texts: list[str]) -> list[list[float]]: ...


class HashEmbedding:
    """仅供离线验证工程流程的特征哈希，不具备 BGE 的语义理解能力。"""

    identity = "hash-v1:1024"

    def encode(self, texts):
        vectors = []
        for text in texts:
            vector = [0.0] * DIMENSION
            for token in tokenize(text):
                digest = hashlib.sha256(token.encode()).digest()
                index = int.from_bytes(digest[:4], "big") % DIMENSION
                vector[index] += 1 if digest[4] % 2 else -1
            norm = math.sqrt(sum(v * v for v in vector)) or 1
            vectors.append([v / norm for v in vector])
        return vectors


class BGEEmbedding:
    def __init__(self):
        from sentence_transformers import SentenceTransformer

        settings = get_settings()
        self.model = SentenceTransformer(
            settings.embedding_model,
            device=settings.model_device,
            local_files_only=settings.model_local_only,
        )
        if self.model.get_sentence_embedding_dimension() != DIMENSION:
            raise ValueError("Embedding 必须为 1024 维；更换维度需迁移数据库")
        self.identity = f"bge:{settings.embedding_model}:1024"

    def encode(self, texts):
        return self.model.encode(
            texts, batch_size=16, normalize_embeddings=True, show_progress_bar=False
        ).tolist()


@lru_cache
def get_embedding() -> EmbeddingProvider:
    return BGEEmbedding() if get_settings().embedding_provider == "bge" else HashEmbedding()
