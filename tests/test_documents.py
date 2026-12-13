from conftest import auth, pdf_bytes


def test_document_lifecycle_and_isolation(client):
    headers = auth(client)
    response = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": ("../paper.pdf", pdf_bytes(), "application/pdf")},
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["status"] == "completed" and data["chunk_count"] > 0
    assert data["filename"] == "paper.pdf"
    outsider = auth(client, "other@example.com")
    path = "/api/v1/documents/" + data["id"]
    assert client.get(path, headers=outsider).status_code == 404
    assert client.get(path + "/chunks", headers=headers).json()["data"]
    assert client.delete(path, headers=headers).status_code == 200
    assert client.get(path, headers=headers).status_code == 404


def test_dedup_and_invalid_pdf(client):
    headers = auth(client)
    content = pdf_bytes()

    def upload():
        return client.post(
            "/api/v1/documents/upload", headers=headers, files={"file": ("p.pdf", content)}
        )

    assert upload().json()["data"]["id"] == upload().json()["data"]["id"]
    assert (
        client.post(
            "/api/v1/documents/upload", headers=headers, files={"file": ("x.pdf", b"bad")}
        ).status_code
        == 415
    )
    assert (
        client.post(
            "/api/v1/documents/upload", headers=headers, files={"file": ("x.pdf", b"%PDF-broken")}
        ).status_code
        == 422
    )
    assert any(
        d["status"] == "failed"
        for d in client.get("/api/v1/documents", headers=headers).json()["data"]
    )


def test_failed_upload_can_retry_same_document(client, monkeypatch):
    from app.core.exceptions import AppError
    from app.services import document_service

    headers = auth(client)
    content = pdf_bytes()
    original = document_service.get_embedding

    def unavailable():
        raise AppError(503, "BGE 模型暂不可用")

    def upload():
        return client.post(
            "/api/v1/documents/upload", headers=headers, files={"file": ("p.pdf", content)}
        )

    monkeypatch.setattr(document_service, "get_embedding", unavailable)
    assert upload().status_code == 503
    failed = client.get("/api/v1/documents", headers=headers).json()["data"][0]
    monkeypatch.setattr(document_service, "get_embedding", original)
    recovered = upload().json()["data"]
    assert recovered["id"] == failed["id"]
    assert recovered["status"] == "completed"


def test_cross_page_index_and_reindex_rollback(client, monkeypatch):
    import pymupdf

    from app.core.database import session_factory
    from app.core.exceptions import AppError
    from app.models import DocumentChunk
    from app.services import document_service

    headers = auth(client)
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((50, 130), "1. Methods", fontsize=12)
        page.insert_text((50, 160), "Structured retrieval begins on this page.", fontsize=10)
        page = pdf.new_page()
        page.insert_text((50, 140), "Structured retrieval continues on page two.", fontsize=10)
        payload = pdf.tobytes()

    result = client.post(
        "/api/v1/documents/upload", headers=headers, files={"file": ("sections.pdf", payload)}
    ).json()["data"]
    path = "/api/v1/documents/" + result["id"]
    chunks = client.get(path + "/chunks", headers=headers).json()["data"]
    assert len(chunks) == 1
    chunk = chunks[0]
    assert chunk["metadata"]["chunker_version"] == "sections-v1"
    assert chunk["metadata"]["section_path"] == ["1. Methods"]
    context = path + "/chunks/" + chunk["id"] + "/context"
    hit = client.get(context, headers=headers).json()["data"]["chunks"][0]
    assert (hit["page"], hit["page_end"]) == (1, 2)
    sources = client.post(
        "/api/v1/retrieval/search",
        headers=headers,
        json={"question": "Structured retrieval", "mode": "bm25"},
    ).json()["data"]
    assert sources[0]["page_end"] == 2

    def unavailable():
        raise AppError(503, "模型暂不可用")

    with monkeypatch.context() as failed:
        failed.setattr(document_service, "get_embedding", unavailable)
        assert client.post(path + "/reindex", headers=headers).status_code == 503
    assert client.get(path + "/chunks", headers=headers).json()["data"] == chunks

    # 模拟升级前只保存起始页的证据。
    from uuid import UUID

    with session_factory()() as db:
        stored = db.get(DocumentChunk, UUID(chunk["id"]))
        stored.metadata_json = {"page": 1}
        db.commit()
    legacy = client.get(context, headers=headers).json()["data"]["chunks"][0]
    assert legacy["page"] == 1 and legacy["page_end"] is None
    assert client.post(path + "/reindex", headers=headers).status_code == 200
    assert client.get(context, headers=headers).status_code == 404
    assert client.get(path + "/file", headers=headers).content.startswith(b"%PDF")
