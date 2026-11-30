"""在隔离数据库中验证真实 DeepSeek + 上传、问答、研究报告。消耗少量 API Token。

python -m scripts.smoke_live
不会把凭据或模型正文输出到日志，也不会修改日常数据库。
"""

import argparse
import logging
import os
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--real-retrieval", action="store_true", help="使用预下载的 BGE 和 Reranker"
    )
    parser.add_argument("--expand-query", action="store_true", help="验证可选中英查询扩展")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="researchflow-live-") as directory:
        os.environ.update(
            DATABASE_URL=f"sqlite:///{directory}/live.db",
            CHECKPOINT_PATH=f"{directory}/checkpoints.db",
            UPLOAD_DIR=f"{directory}/uploads",
            LLM_PROVIDER="deepseek",
            EMBEDDING_PROVIDER="bge" if args.real_retrieval else "hash",
            RERANKER_PROVIDER="bge" if args.real_retrieval else "none",
            MODEL_LOCAL_ONLY="true" if args.real_retrieval else "false",
            TASK_BACKEND="local",
            APP_ENV="test",
        )
        from app.core.config import get_settings
        from app.core.database import Base, get_engine

        get_settings.cache_clear()
        import app.models  # noqa: F401

        Base.metadata.create_all(get_engine())
        import pymupdf
        from fastapi.testclient import TestClient

        from app.main import app

        logging.getLogger("researchflow").setLevel(logging.WARNING)
        with TestClient(app) as client:
            result = client.post(
                "/api/v1/auth/register",
                json={"email": "live@example.com", "password": "live-smoke-password"},
            )
            headers = {"Authorization": "Bearer " + result.json()["data"]["access_token"]}
            with pymupdf.open() as pdf:
                page = pdf.new_page()
                page.insert_text(
                    (40, 50),
                    "Synthetic engineering test. Gaussian splatting reconstructs images.\nNo clinical outcomes or comparative experiments are reported.",
                )
                content = pdf.tobytes()
            uploaded = client.post(
                "/api/v1/documents/upload",
                headers=headers,
                files={"file": ("synthetic-test.pdf", content)},
            )
            assert uploaded.status_code == 200
            cid = client.post("/api/v1/conversations", headers=headers, json={}).json()["data"][
                "id"
            ]
            body = {
                "conversation_id": cid,
                "expand_query": args.expand_query,
                "question": "Summarize the method and evidence limitations, using citations. Keep under 120 words.",
            }
            answer = client.post("/api/v1/chat", headers=headers, json=body)
            assert answer.status_code == 200 and answer.json()["data"]["sources"]
            if args.expand_query:
                assert answer.json()["data"]["diagnostics"]["expansion"]["model_calls"] == 1
                assert len(answer.json()["data"]["diagnostics"]["queries"]) > 1
            task = client.post("/api/v1/research/tasks", headers=headers, json=body)
            task_id = task.json()["data"]["task_id"]
            status = client.get(f"/api/v1/research/tasks/{task_id}", headers=headers).json()[
                "data"
            ]["status"]
            assert status == "completed", status
            assert (
                client.get(f"/api/v1/research/tasks/{task_id}/report", headers=headers).status_code
                == 200
            )
            metrics = client.get("/api/v1/metrics", headers=headers).json()["data"]
            print(
                {
                    "upload": "passed",
                    "chat": "passed",
                    "research_report": status,
                    "model_calls": metrics["calls"],
                    "tokens": metrics["input_tokens"] + metrics["output_tokens"],
                    "retrieval": "BGE-M3 + BGE Reranker" if args.real_retrieval else "hash",
                    "quality_evaluation": "not measured; synthetic engineering test only",
                }
            )
        get_engine().dispose()


if __name__ == "__main__":
    main()
