from conftest import auth, pdf_bytes


def test_rag_and_stream(client):
    h = auth(client)
    client.post("/api/v1/documents/upload", headers=h, files={"file": ("p.pdf", pdf_bytes())})
    cid = client.post("/api/v1/conversations", headers=h, json={"title": "研究"}).json()["data"][
        "id"
    ]
    body = {"question": "medical images", "conversation_id": cid}
    for mode in ("dense", "bm25", "hybrid"):
        r = client.post("/api/v1/retrieval/search", headers=h, json={**body, "mode": mode})
        assert r.status_code == 200 and r.json()["data"]
    assert client.post("/api/v1/chat", headers=h, json=body).json()["data"]["sources"]
    streamed = client.post("/api/v1/chat/stream", headers=h, json=body)
    assert "event: token" in streamed.text and "event: done" in streamed.text
    empty = client.post("/api/v1/retrieval/search", headers=h, json={**body, "document_ids": []})
    assert empty.json()["data"] == []
    outsider = auth(client, "other@example.com")
    assert client.post("/api/v1/chat", headers=outsider, json=body).status_code == 404
