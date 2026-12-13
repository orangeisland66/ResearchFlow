import pymupdf
from conftest import auth

from app.services import document_service
from app.services.embedding_service import HashEmbedding
from app.utils.chunk_search_text import SEARCH_CONTEXT_VERSION, chunk_search_text


def test_context_is_used_for_embedding_and_bm25_but_not_evidence(client, monkeypatch):
    class RecordingEmbedding(HashEmbedding):
        def __init__(self):
            self.inputs = []

        def encode(self, texts):
            self.inputs.extend(texts)
            return super().encode(texts)

    embedding = RecordingEmbedding()
    monkeypatch.setattr(document_service, "get_embedding", lambda: embedding)
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((45, 115), "Panoramic Spatial Encoding", fontsize=20)
        page.insert_text((45, 220), "1. Methods", fontsize=14)
        page.insert_text(
            (45, 260), "The agent converts camera observations into compact features.", fontsize=10
        )
        content = pdf.tobytes()
    headers = auth(client)
    response = client.post(
        "/api/v1/documents/upload", headers=headers, files={"file": ("paper.pdf", content)}
    )
    assert response.status_code == 200
    assert len(embedding.inputs) == 1
    assert embedding.inputs[0].startswith("Panoramic Spatial Encoding\n1. Methods\n")
    sources = client.post(
        "/api/v1/retrieval/search",
        headers=headers,
        json={"question": "Panoramic Methods", "mode": "bm25"},
    ).json()["data"]
    assert sources[0]["content"] == "The agent converts camera observations into compact features."
    assert sources[0]["section_path"] == ["1. Methods"]


def test_title_and_section_only_enter_search_when_indexed():
    metadata = {"paper_title": "Duplicated", "section_path": ["Duplicated"]}
    assert chunk_search_text("body", metadata) == "body"
    metadata["search_context_version"] = SEARCH_CONTEXT_VERSION
    assert chunk_search_text("body", metadata) == "Duplicated\nbody"
