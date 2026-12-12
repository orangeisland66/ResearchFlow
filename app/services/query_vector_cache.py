"""缓存同一用户、同一模型的一批查询向量。文献内容与召回结果仍由数据库提供。"""

import hashlib
import json
import math

from app.services.embedding_service import DIMENSION
from app.services.read_cache import cached_read


def encode_queries(model, queries, user_id, settings):
    if not settings.query_vector_cache:
        return model.encode(queries), "disabled"
    identity = json.dumps([str(user_id), model.identity, queries], ensure_ascii=False)
    key = "researchflow:query:v1:" + hashlib.sha256(identity.encode()).hexdigest()

    def valid(vectors):
        return (
            isinstance(vectors, list)
            and len(vectors) == len(queries)
            and all(
                isinstance(v, list)
                and len(v) == DIMENSION
                and all(type(n) in (int, float) and math.isfinite(n) for n in v)
                for v in vectors
            )
        )

    return cached_read(
        settings.query_cache_url or settings.redis_url,
        key,
        settings.query_cache_ttl,
        lambda: model.encode(queries),
        valid,
    )
