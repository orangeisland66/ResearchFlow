import uuid
from types import SimpleNamespace

from conftest import auth, pdf_bytes
from test_retrieval_progress import events

from app.core.config import get_settings
from app.core.database import session_factory
from app.models import DocumentChunk
from app.services.context_service import build_context


def test_evidence_context_has_bounds_and_owner_isolation(client):
    headers = auth(client)
    document = client.post(
        "/api/v1/documents/upload", headers=headers, files={"file": ("evidence.pdf", pdf_bytes())}
    ).json()["data"]
    document_id = document["id"]
    original = client.get(f"/api/v1/documents/{document_id}/chunks", headers=headers).json()[
        "data"
    ][0]
    with session_factory()() as db:
        for index in range(1, 5):
            db.add(
                DocumentChunk(
                    document_id=uuid.UUID(document_id),
                    chunk_index=index,
                    content=f"medical context {index}",
                    embedding=[0.0] * 1024,
                    metadata_json={"page": 1 + index // 2},
                )
            )
        db.commit()
        middle = (
            db.query(DocumentChunk)
            .filter_by(document_id=uuid.UUID(document_id), chunk_index=2)
            .one()
            .id
        )
    path = f"/api/v1/documents/{document_id}/chunks/{middle}/context"
    response = client.get(path, headers=headers)
    assert response.status_code == 200
    chunks = response.json()["data"]["chunks"]
    assert [c["chunk_index"] for c in chunks] == [1, 2, 3]
    assert [c["is_match"] for c in chunks] == [False, True, False]
    assert client.get(path + "?radius=3", headers=headers).status_code == 422
    assert client.get(path, headers=auth(client, "outsider@example.com")).status_code == 404
    stale = f"/api/v1/documents/{document_id}/chunks/{uuid.uuid4()}/context"
    assert client.get(stale, headers=headers).status_code == 404
    # 边界片段只有实际存在的邻居，不跨文档读取。
    edge = client.get(
        f"/api/v1/documents/{document_id}/chunks/{original['id']}/context", headers=headers
    )
    assert len(edge.json()["data"]["chunks"]) == 2


def test_rerank_budget_batch_progress_and_displayed_scores(client, monkeypatch):
    headers = auth(client)
    document = client.post(
        "/api/v1/documents/upload", headers=headers, files={"file": ("evidence.pdf", pdf_bytes())}
    ).json()["data"]
    with session_factory()() as db:
        for index in range(1, 13):
            db.add(
                DocumentChunk(
                    document_id=uuid.UUID(document["id"]),
                    chunk_index=index,
                    content=f"medical evidence candidate {index}",
                    embedding=[0.0] * 1024,
                    metadata_json={"page": 1},
                )
            )
        db.commit()
    from app.services import retrieval_service

    batches = []

    def predict(pairs):
        start = sum(batches)
        batches.append(len(pairs))
        return list(range(start, start + len(pairs)))

    monkeypatch.setattr(get_settings(), "reranker_provider", "bge")
    monkeypatch.setattr(retrieval_service, "reranker", lambda: SimpleNamespace(predict=predict))
    response = client.post(
        "/api/v1/retrieval/search/stream",
        headers=headers,
        json={"question": "medical", "mode": "bm25", "top_k": 3, "rerank_candidates": 9},
    )
    parsed = events(response.text)
    result = next(data for kind, data in parsed if kind == "done")
    assert batches == [8, 1]
    assert result["diagnostics"]["candidate_counts"]["rerank"] == 9
    sources = result["sources"]
    assert [source["score"] for source in sources] == [8.0, 7.0, 6.0]
    assert all(
        s["score_kind"] == "reranker" and s["scores"]["reranker"] == s["score"] for s in sources
    )
    assert any(
        data.get("completed") == 8 and data.get("total") == 9
        for kind, data in parsed
        if kind == "progress" and data.get("stage") == "reranking"
    )
    plain = client.post(
        "/api/v1/retrieval/search",
        headers=headers,
        json={"question": "medical", "mode": "bm25", "rerank": False},
    ).json()["data"]
    assert all(s["score_kind"] == "bm25" and s["score"] == s["scores"]["bm25"] for s in plain)


def test_context_budget_preserves_source_numbers_without_mutating_evidence():
    sources = [
        {"filename": "研究论文.pdf", "page": 1, "content": "原始证据" * 10000} for _ in range(20)
    ]
    history = [{"role": role, "content": "早期对话" * 1000} for role in ("user", "assistant") * 6]
    messages, diagnostics = build_context(
        "系统规则", "研究问题" * 1000, sources, history, max_chars=12000, history_chars=2000
    )
    assert sum(len(m["content"]) for m in messages) <= 12000
    assert diagnostics["input_characters"] <= diagnostics["limit"]
    assert diagnostics["truncated_sources"] == list(range(1, 21))
    assert diagnostics["dropped_history_messages"] == 12
    assert "[1]" in messages[-1]["content"] and "[20]" in messages[-1]["content"]
    assert len(sources[0]["content"]) == 40000
    assert messages[0]["role"] == "system" and messages[-1]["role"] == "user"
