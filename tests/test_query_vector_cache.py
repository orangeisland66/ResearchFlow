import os
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.services.embedding_service import HashEmbedding
from app.services.query_vector_cache import encode_queries


def test_unavailable_cache_falls_back():
    settings = Settings(query_vector_cache=True, query_cache_url="redis://127.0.0.1:1/0")
    model = HashEmbedding()
    assert encode_queries(model, ["paper"], "user", settings) == (
        model.encode(["paper"]),
        "unavailable",
    )


@pytest.mark.skipif(not os.getenv("RF_TEST_CACHE_URL"), reason="需要独立 Redis 实例")
def test_concurrent_queries_share_encoding_and_isolate_users():
    class CountingModel(HashEmbedding):
        calls = 0

        def encode(self, texts):
            self.calls += 1
            time.sleep(0.05)
            return super().encode(texts)

    model = CountingModel()
    settings = Settings(query_vector_cache=True, query_cache_url=os.environ["RF_TEST_CACHE_URL"])
    user = uuid4()
    barrier = Barrier(4)

    def search(_):
        barrier.wait()
        return encode_queries(model, ["paper"], user, settings)

    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(search, range(4)))
    assert model.calls == 1
    assert sum(status == "miss" for _, status in results) == 1
    assert all(vector == results[0][0] for vector, _ in results)
    assert encode_queries(model, ["paper"], uuid4(), settings)[1] == "miss"
    model.identity = "new-version"
    assert encode_queries(model, ["paper"], user, settings)[1] == "miss"
