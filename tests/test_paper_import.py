import json
from types import SimpleNamespace

import pytest
from conftest import auth, pdf_bytes

from app.core.config import get_settings
from app.services import paper_import
from app.services.llm_service import LLMService


def test_chat_import_and_retrieve(client, monkeypatch):
    content = pdf_bytes("ResearchFlow imports papers and retrieves citations.")
    monkeypatch.setattr(paper_import, "download_pdf", lambda _: content)
    headers = auth(client)
    other = auth(client, "other@example.com")
    conversation = client.post("/api/v1/conversations", json={}, headers=headers).json()["data"]
    body = {
        "conversation_id": conversation["id"],
        "question": "/import https://arxiv.org/abs/1706.03762v7",
    }
    assert client.post("/api/v1/chat", json=body, headers=other).status_code == 404
    stream = client.post("/api/v1/chat/stream", json=body, headers=headers)
    assert "event: paper_imported" in stream.text and "event: done" in stream.text
    assert "paper_index" in stream.text
    path = "/api/v1/documents/import"
    receipt = client.post(path, json={"arxiv_id": "1706.03762v7"}, headers=headers).json()["data"]
    docs = client.get("/api/v1/documents", headers=headers).json()["data"]
    assert len(docs) == 1 and docs[0]["id"] == receipt["document"]["id"]
    assert client.get("/api/v1/documents", headers=other).json()["data"] == []
    assert client.post(path, json={"arxiv_id": "1706.03762v7"}).status_code == 401
    assert (
        client.post(path, json={"arxiv_id": "https://example.org/x"}, headers=headers).status_code
        == 422
    )
    result = client.post(
        "/api/v1/chat", headers=headers, json={**body, "question": "citations", "mode": "bm25"}
    ).json()
    assert result["data"]["sources"][0]["document_id"] == docs[0]["id"]


def test_mismatched_model_argument_rejected(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "llm_provider", "deepseek")
    monkeypatch.setattr(LLMService, "chat", lambda *args, **kwargs: '{"action":"import_paper"}')
    call = SimpleNamespace(
        id="call1", function=SimpleNamespace(arguments='{"arxiv_id":"1806.00001"}')
    )
    monkeypatch.setattr(LLMService, "function_call", lambda *args: call)

    def unexpected(_):
        raise AssertionError("工具参数错误时不应下载")

    monkeypatch.setattr(paper_import, "download_pdf", unexpected)
    headers = auth(client)
    cid = client.post("/api/v1/conversations", headers=headers, json={}).json()["data"]["id"]
    result = client.post(
        "/api/v1/chat",
        headers=headers,
        json={"conversation_id": cid, "action": "import_paper", "question": "导入 1706.03762"},
    )
    assert result.status_code == 422


def test_arxiv_routing_and_limits():
    from app.core.exceptions import AppError

    with pytest.raises(AppError):
        paper_import.reference_from_text("/import 1706.03762 和 1706.03763")


def test_chat_import_by_exact_title(client, monkeypatch):
    from app.services import chat_import

    def search(args):
        title, exact_title = args.query, args.exact_title
        assert title == "attention is all you need" and exact_title
        return [
            {
                "filename": "Attention Is All You Need: A Survey",
                "url": "https://arxiv.org/abs/1806.00001",
            },
            {"filename": "Attention Is All You Need", "url": "https://arxiv.org/abs/1706.03762v7"},
        ]

    def download(arxiv_id):
        assert arxiv_id == "1706.03762v7"
        return pdf_bytes()

    monkeypatch.setattr(chat_import, "search_papers_via_mcp", search)
    monkeypatch.setattr(paper_import, "download_pdf", download)
    headers = auth(client)
    cid = client.post("/api/v1/conversations", headers=headers, json={}).json()["data"]["id"]
    response = client.post(
        "/api/v1/chat",
        headers=headers,
        json={
            "conversation_id": cid,
            "question": "你 帮我导入attention is all you need",
        },
    )
    assert response.status_code == 200
    assert response.json()["data"]["diagnostics"]["source_url"].endswith("1706.03762v7")


def test_topic_import_continues_after_one_failure(client, monkeypatch):
    from app.core.exceptions import AppError
    from app.services import chat_import

    def search(args):
        query, limit = args.query, args.limit
        assert query == '"vision and language navigation"' and limit == 30
        return [
            {"filename": f"VLN paper {i}", "url": f"https://arxiv.org/abs/1706.0000{i}"}
            for i in range(1, 6)
        ]

    def download(identifier):
        if identifier.endswith("3"):
            raise AppError(502, "下载失败")
        return pdf_bytes(f"PDF fixture {identifier}")

    monkeypatch.setattr(chat_import, "search_papers_via_mcp", search)
    monkeypatch.setattr(paper_import, "download_pdf", download)
    monkeypatch.setattr(get_settings(), "llm_provider", "deepseek")
    monkeypatch.setattr(
        LLMService, "chat", lambda *a, **k: '{"action":"import_topic","target":"vln","count":5}'
    )

    def function_call(_self, _prompt, function):
        if function["name"] == "paper_search":
            arguments = json.dumps({"query": '"vision and language navigation"', "limit": 30})
        else:
            assert function["name"] == "select_papers"
            arguments = (
                '{"arxiv_ids":["1706.00001","1706.00002","1706.00003","1706.00004","1706.00005"]}'
            )
        return SimpleNamespace(function=SimpleNamespace(arguments=arguments))

    monkeypatch.setattr(LLMService, "function_call", function_call)
    headers = auth(client)
    cid = client.post("/api/v1/conversations", headers=headers, json={}).json()["data"]["id"]
    response = client.post(
        "/api/v1/chat",
        headers=headers,
        json={
            "conversation_id": cid,
            "question": "给我的知识库加五篇视觉语言导航方面的经典论文",
        },
    )
    assert response.status_code == 200
    result = response.json()["data"]
    assert len(result["diagnostics"]["papers"]) == 4
    assert "已导入 4/5" in result["answer"] and "1706.00003" in result["answer"]


@pytest.mark.parametrize("reply", ['{"action":"analyze","count":null}', "invalid JSON"])
def test_summary_continues_when_intent_has_invalid_fields(client, monkeypatch, reply):
    monkeypatch.setattr(get_settings(), "llm_provider", "deepseek")
    monkeypatch.setattr(LLMService, "chat", lambda *args, **kwargs: reply)
    headers = auth(client)
    cid = client.post("/api/v1/conversations", headers=headers, json={}).json()["data"]["id"]
    result = client.post(
        "/api/v1/chat",
        headers=headers,
        json={"conversation_id": cid, "question": "总结这三篇论文的创新点"},
    )
    assert result.status_code == 200
    assert result.json()["data"]["diagnostics"]["no_results_reason"] == "no_indexed_documents"


def test_chat_search_uses_function_arguments_with_mcp_and_does_not_import(client, monkeypatch):
    from app.services import chat_import

    monkeypatch.setattr(get_settings(), "llm_provider", "deepseek")
    monkeypatch.setattr(
        LLMService,
        "chat",
        lambda *args, **kwargs: '{"action":"search_papers","target":"VLN","count":2}',
    )

    def function_call(_self, _prompt, function):
        assert function["name"] == "paper_search"
        return SimpleNamespace(
            function=SimpleNamespace(arguments='{"query":"VLN benchmarks","limit":2}')
        )

    def mcp_search(arguments):
        assert arguments.query == "VLN benchmarks" and arguments.limit == 2
        return [{"filename": "Room-to-Room", "url": "https://arxiv.org/abs/1711.07280"}]

    monkeypatch.setattr(LLMService, "function_call", function_call)
    monkeypatch.setattr(chat_import, "search_papers_via_mcp", mcp_search)
    headers = auth(client)
    cid = client.post("/api/v1/conversations", headers=headers, json={}).json()["data"]["id"]
    response = client.post(
        "/api/v1/chat/stream",
        headers=headers,
        json={"conversation_id": cid, "question": "帮我找两篇 VLN 方向的在线论文"},
    )
    assert response.status_code == 200
    assert "Room-to-Room" in response.text and "event: done" in response.text
    assert "event: paper_imported" not in response.text
    assert client.get("/api/v1/documents", headers=headers).json()["data"] == []
