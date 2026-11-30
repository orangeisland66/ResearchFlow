import json

from conftest import auth, pdf_bytes

from app.core.database import session_factory
from app.models import Document


def events(text):
    result = []
    for block in text.split("\n\n"):
        lines = block.splitlines()
        kind = next((line[7:] for line in lines if line.startswith("event: ")), None)
        raw = next((line[6:] for line in lines if line.startswith("data: ")), None)
        if kind and raw:
            result.append((kind, json.loads(raw)))
    return result


def test_bm25_is_independent_of_embedding_model(client, monkeypatch):
    headers = auth(client)
    client.post("/api/v1/documents/upload", headers=headers, files={"file": ("p.pdf", pdf_bytes())})
    from app.services import retrieval_service

    def forbidden():
        raise AssertionError("BM25 must not load Embedding")

    monkeypatch.setattr(retrieval_service, "get_embedding", forbidden)
    with session_factory()() as db:
        document = db.query(Document).first()
        document.embedding_model = "old-model:768"
        db.commit()
    result = client.post(
        "/api/v1/retrieval/search",
        headers=headers,
        json={"question": "medical", "mode": "bm25", "rerank": False},
    )
    assert result.status_code == 200 and result.json()["data"]
    response = client.post(
        "/api/v1/retrieval/search/stream",
        headers=headers,
        json={"question": "论文创新点", "mode": "bm25", "rerank": False},
    )
    parsed = events(response.text)
    assert parsed[0][0] == "progress"
    final = next(data for kind, data in parsed if kind == "done")
    assert final["sources"] == []
    assert final["diagnostics"]["no_results_reason"] == "no_keyword_overlap"
    assert not any(
        data.get("stage") == "embedding_model" for kind, data in parsed if kind == "progress"
    )


def test_compare_scope_and_stream_order(client):
    headers = auth(client)
    client.post("/api/v1/documents/upload", headers=headers, files={"file": ("p.pdf", pdf_bytes())})
    cid = client.post("/api/v1/conversations", headers=headers, json={}).json()["data"]["id"]
    response = client.post(
        "/api/v1/chat/stream", headers=headers, json={"conversation_id": cid, "question": "medical"}
    )
    parsed = events(response.text)
    assert parsed[0][0] == "progress"
    assert next(i for i, (kind, _) in enumerate(parsed) if kind == "token") > next(
        i for i, (kind, _) in enumerate(parsed) if kind == "sources"
    )
    comparison = client.post(
        "/api/v1/retrieval/compare/stream",
        headers=headers,
        json={"question": "medical", "expand_query": True},
    )
    final = next(data for kind, data in events(comparison.text) if kind == "done")
    assert set(final["comparison"]) == {"dense", "bm25", "hybrid"}
    assert all(
        item["diagnostics"]["queries"] == ["medical"] for item in final["comparison"].values()
    )
    assert all(item["diagnostics"]["warnings"] for item in final["comparison"].values())


def test_expansion_validation_and_failure(monkeypatch):
    from types import SimpleNamespace

    from app.services import query_service

    monkeypatch.setattr(
        query_service, "get_settings", lambda: SimpleNamespace(llm_provider="deepseek")
    )
    monkeypatch.setattr(
        query_service.LLMService,
        "chat",
        lambda *args: '{"queries":["medical reconstruction","医学重建"]}',
    )
    result = query_service.expand_query("研究方法", None, True)
    assert result["queries"] == ["研究方法", "medical reconstruction", "医学重建"]
    monkeypatch.setattr(query_service.LLMService, "chat", lambda *args: '{"queries":[null]}')
    result = query_service.expand_query("研究方法", None, True)
    assert result["queries"] == ["研究方法"] and result["warnings"]
