import os
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Lock

import pytest
from conftest import auth
from sqlalchemy import event, select

from app.core.config import get_settings
from app.core.database import get_engine, session_factory
from app.models import ModelCall, User


@pytest.mark.skipif(not os.getenv("RF_TEST_CACHE_URL"), reason="需要独立 Redis 实例")
def test_metrics_burst_uses_one_snapshot(client, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "query_cache_url", os.environ["RF_TEST_CACHE_URL"])
    headers = auth(client)
    other = auth(client, "another@example.com")
    counts = Counter()
    guard = Lock()

    def count_sql(conn, cursor, statement, parameters, context, executemany):
        with guard:
            for table in ("model_calls", "agent_runs"):
                if f"FROM {table}" in statement:
                    counts[table] += 1

    def burst():
        barrier = Barrier(8)

        def read(_):
            barrier.wait()
            response = client.get("/api/v1/metrics", headers=headers)
            assert response.status_code == 200
            return response

        with ThreadPoolExecutor(8) as pool:
            return list(pool.map(read, range(8)))

    engine = get_engine()
    event.listen(engine, "before_cursor_execute", count_sql)
    try:
        monkeypatch.setattr(settings, "metrics_cache", False)
        baseline = burst()
        assert counts == {"model_calls": 8, "agent_runs": 8}
        counts.clear()
        monkeypatch.setattr(settings, "metrics_cache", True)
        cached = burst()
        assert counts == {"model_calls": 1, "agent_runs": 1}
        assert all(r.json() == baseline[0].json() for r in cached)
        assert (
            client.get("/api/v1/metrics", headers=other).headers["X-ResearchFlow-Cache"] == "miss"
        )
        assert counts == {"model_calls": 2, "agent_runs": 2}
    finally:
        event.remove(engine, "before_cursor_execute", count_sql)


def test_metrics_redis_outage(client, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "metrics_cache", True)
    monkeypatch.setattr(settings, "query_cache_url", "redis://127.0.0.1:1")
    response = client.get("/api/v1/metrics", headers=auth(client))
    assert response.status_code == 200
    assert response.headers["X-ResearchFlow-Cache"] == "unavailable"


@pytest.mark.skipif(not os.getenv("RF_TEST_CACHE_URL"), reason="需要独立 Redis 实例")
def test_metrics_refresh_after_write_and_expiry(client, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "metrics_cache", True)
    monkeypatch.setattr(settings, "metrics_cache_ttl", 1)
    monkeypatch.setattr(settings, "query_cache_url", os.environ["RF_TEST_CACHE_URL"])
    headers = auth(client)

    def snapshot():
        return client.get("/api/v1/metrics", headers=headers).json()["data"]

    assert snapshot()["calls"] == 0
    with session_factory()() as db:
        user = db.scalar(select(User).where(User.email == "reader@example.com"))
        db.add(
            ModelCall(
                user_id=user.id,
                provider="demo",
                model="demo",
                purpose="chat",
                input_tokens=17,
                latency_ms=30,
                status="completed",
            )
        )
        db.commit()
    time.sleep(1.1)
    refreshed = snapshot()
    assert refreshed["calls"] == 1 and refreshed["input_tokens"] == 17
