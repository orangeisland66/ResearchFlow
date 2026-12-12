"""使用专用 Redis 测试实例，验证真实入队、独立 worker、人工确认与 SSE。"""

import argparse
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--redis-url", required=True, help="仅用于本次验收的 Redis 实例")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="rf-queue-") as tmp:
        os.environ.update(
            REDIS_URL=args.redis_url,
            TASK_BACKEND="celery",
            APP_ENV="test",
            DATABASE_URL=f"sqlite:///{tmp}/research.db",
            CHECKPOINT_PATH=f"{tmp}/graph.db",
            UPLOAD_DIR=f"{tmp}/uploads",
            LLM_PROVIDER="demo",
            EMBEDDING_PROVIDER="hash",
            RERANKER_PROVIDER="none",
            LANGFUSE_ENABLED="false",
            ALLOW_REGISTRATION="true",
        )
        from fastapi.testclient import TestClient
        from redis import Redis

        from app.main import app
        from app.worker import celery_app
        from scripts.init_db import main as initialize

        initialize()
        with TestClient(app) as client, Redis.from_url(args.redis_url) as broker:
            queue = celery_app.conf.task_default_queue
            if broker.dbsize():
                raise RuntimeError("请使用独立、空的 Redis 测试库")
            assert client.get("/ready").status_code == 200
            token = client.post(
                "/api/v1/auth/register",
                json={"email": "queue@example.com", "password": "queue-test-password"},
            ).json()["data"]["access_token"]
            client.headers["Authorization"] = f"Bearer {token}"
            conversation = client.post("/api/v1/conversations", json={}).json()["data"]["id"]
            task = client.post(
                "/api/v1/research/tasks",
                json={
                    "conversation_id": conversation,
                    "question": "论文的研究方法",
                    "require_approval": True,
                },
            ).json()["data"]["task_id"]
            path = f"/api/v1/research/tasks/{task}"
            assert client.get(path).json()["data"]["status"] == "pending"
            assert broker.llen(queue) == 1
            with (Path(tmp) / "worker.log").open("w") as log:
                worker = subprocess.Popen(
                    [
                        sys.executable,
                        "-m",
                        "celery",
                        "-A",
                        "app.worker.celery_app",
                        "worker",
                        "--pool=solo",
                        "--concurrency=1",
                        "-Q",
                        queue,
                        "--without-gossip",
                        "--without-mingle",
                        "--without-heartbeat",
                    ],
                    stdout=log,
                    stderr=log,
                )
                try:
                    for expected in ("interrupted", "completed"):
                        deadline = time.monotonic() + 45
                        while time.monotonic() < deadline:
                            state = client.get(path).json()["data"]
                            if state["status"] == expected:
                                break
                            if state["status"] == "failed" or worker.poll() is not None:
                                raise RuntimeError(f"worker 执行失败，状态 {state['status']}")
                            time.sleep(0.15)
                        else:
                            raise TimeoutError(f"等待 {expected} 超时")
                        if expected == "interrupted":
                            assert client.post(path + "/resume").status_code == 200
                    assert "event: completed" in client.get(path + "/events/stream").text
                    assert client.get(path + "/report").status_code == 200
                    print(
                        "通过：Redis 实际入队 → 独立 Celery worker → 计划确认 → 恢复 → SSE 完成事件与报告"
                    )
                finally:
                    worker.terminate()
                    try:
                        worker.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        worker.kill()
                        worker.wait()


if __name__ == "__main__":
    main()
