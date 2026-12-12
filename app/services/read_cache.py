"""Cache Aside：热点键由持锁请求回源，等待有上限，缓存故障时继续提供服务。"""

import json
import random
from functools import lru_cache

from redis import Redis
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from redis.retry import Retry


@lru_cache(maxsize=1)
def cache_client(url):
    return Redis.from_url(
        url, socket_timeout=0.25, socket_connect_timeout=0.25, retry=Retry(NoBackoff(), 0)
    )


def cached_read(url, key, ttl, load, valid):
    client = cache_client(url)

    def read():
        raw = client.get(key)
        if raw is not None:
            try:
                value = json.loads(raw)
                if valid(value):
                    return value
            except (ValueError, OverflowError, RecursionError):
                pass
        return None

    value = None
    try:
        cached = read()
        if cached is not None:
            return cached, "hit"
        lock = client.lock(key + ":lock", timeout=30, blocking_timeout=0.6)
        if lock.acquire():
            try:
                cached = read()
                if cached is not None:
                    return cached, "hit_after_wait"
                value = load()
                client.set(key, json.dumps(value), ex=ttl + random.randint(0, ttl // 5))
                return value, "miss"
            finally:
                # redis-py 用 Lua 校验持有者 token 后释放锁。
                lock.release()
        cached = read()
        if cached is not None:
            return cached, "hit_after_wait"
        status = "busy_fallback"
    except RedisError:
        status = "unavailable"
    return value if value is not None else load(), status
