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
