from conftest import auth, pdf_bytes


def test_durable_interrupt_resume_and_report(client):
    h = auth(client)
    client.post("/api/v1/documents/upload", headers=h, files={"file": ("p.pdf", pdf_bytes())})
    cid = client.post("/api/v1/conversations", headers=h, json={}).json()["data"]["id"]
    response = client.post(
        "/api/v1/research/tasks",
        headers=h,
        json={"question": "medical images", "conversation_id": cid, "require_approval": True},
    )
    path = "/api/v1/research/tasks/" + response.json()["data"]["task_id"]
    assert client.get(path, headers=h).json()["data"]["status"] == "interrupted"
    assert client.post(path + "/resume", headers=h).status_code == 200
    assert client.get(path, headers=h).json()["data"]["status"] == "completed"
    assert client.get(path + "/report", headers=h).status_code == 200
    assert client.get(path + "/report?format=pdf", headers=h).content.startswith(b"%PDF")
    assert client.get(path + "/events", headers=h).json()["data"]
    assert client.post(path + "/resume", headers=h).status_code == 409
    metric = client.get("/api/v1/metrics", headers=h).json()["data"]["task_execution"]
    assert metric["completed"] == 1 and metric["success_rate"] == 1
    other = auth(client, "other@example.com")
    assert client.get(path, headers=other).status_code == 404
    assert client.get(path + "/report", headers=other).status_code == 404
    assert (
        client.get("/api/v1/metrics", headers=other).json()["data"]["task_execution"]["completed"]
        == 0
    )


def test_failed_retrieval_reuses_expansion_on_resume(client, monkeypatch):
    from app.agents import graph
    from app.core.exceptions import AppError

    headers = auth(client)
    client.post("/api/v1/documents/upload", headers=headers, files={"file": ("p.pdf", pdf_bytes())})
    cid = client.post("/api/v1/conversations", headers=headers, json={}).json()["data"]["id"]
    expansions = []

    def expansion(*args):
        expansions.append(1)
        return {
            "queries": ["medical", "医学重建"],
            "warnings": [],
            "model_calls": 1,
            "elapsed_ms": 1,
        }

    real_retrieve = graph.retrieve
    attempts = []

    def transient(db, user_id, request, *args):
        assert request.rerank is False
        assert request.rerank_candidates == 15
        attempts.append(1)
        if len(attempts) == 1:
            raise AppError(502, "temporary test failure")
        return real_retrieve(db, user_id, request, *args)

    monkeypatch.setattr(graph, "expand_query", expansion)
    monkeypatch.setattr(graph, "retrieve", transient)
    created = client.post(
        "/api/v1/research/tasks",
        headers=headers,
        json={
            "conversation_id": cid,
            "question": "medical",
            "expand_query": True,
            "rerank": False,
            "rerank_candidates": 15,
        },
    )
    path = "/api/v1/research/tasks/" + created.json()["data"]["task_id"]
    assert client.get(path, headers=headers).json()["data"]["status"] == "failed"
    assert client.post(path + "/resume", headers=headers).status_code == 200
    assert client.get(path, headers=headers).json()["data"]["status"] == "completed"
    assert len(expansions) == 1


def test_legacy_external_search_checkpoint_uses_local_evidence(client):
    from uuid import UUID

    from app.agents.graph import build_graph
    from app.core.database import session_factory
    from app.models import Document

    headers = auth(client)
    doc = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": ("local.pdf", pdf_bytes())},
    ).json()["data"]
    with session_factory()() as db:
        from types import SimpleNamespace

        user_id = db.get(Document, UUID(doc["id"])).user_id
        run = SimpleNamespace(user_id=user_id, id=None, input={"external_search": True})
        graph = build_graph(db, run, saver=None)
        result = graph.nodes["retrieval"].invoke(
            {
                "question": "medical images",
                "plan": {"tools": [{"name": "paper_search", "arguments": {"query": "arXiv"}}]},
                "sources": [{"chunk_id": "legacy-arxiv", "document_id": None}],
            }
        )
        assert result["sources"]
        assert {source["document_id"] for source in result["sources"]} == {doc["id"]}
