import os

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.database import Base, get_engine
from app.services.embedding_service import get_embedding


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL",
        os.environ.get("RESEARCHFLOW_TEST_DATABASE_URL", f"sqlite:///{tmp_path}/test.db"),
    )
    monkeypatch.setenv("CHECKPOINT_PATH", str(tmp_path / "checkpoint.db"))
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("LLM_PROVIDER", "demo")
    monkeypatch.setenv("EMBEDDING_PROVIDER", "hash")
    monkeypatch.setenv("RERANKER_PROVIDER", "none")
    monkeypatch.setenv("LANGFUSE_ENABLED", "false")
    monkeypatch.setenv("ALLOW_REGISTRATION", "true")
    monkeypatch.setenv("TASK_BACKEND", "local")
    monkeypatch.setenv("APP_ENV", "test")
    get_settings.cache_clear()
    get_engine.cache_clear()
    get_embedding.cache_clear()
    import app.models
    from app.main import app

    if os.environ.get("RESEARCHFLOW_TEST_DATABASE_URL"):
        Base.metadata.drop_all(get_engine())
    Base.metadata.create_all(get_engine())
    with TestClient(app) as c:
        yield c
    get_engine().dispose()
    get_settings.cache_clear()
    get_engine.cache_clear()
    get_embedding.cache_clear()


def auth(client, email="reader@example.com"):
    response = client.post(
        "/api/v1/auth/register", json={"email": email, "password": "secure-password"}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": "Bearer " + response.json()["data"]["access_token"]}


def pdf_bytes(
    text="Gaussian splatting reconstructs medical images. Experiments evaluate accuracy.",
):
    import pymupdf

    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((40, 50), text)
        return doc.tobytes()
