import json
from collections import Counter

import pytest
from conftest import auth, pdf_bytes
from pydantic import ValidationError

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.services.analysis_service import MISSING_COMPARISON, parse_analysis


def test_nine_findings_and_missing_comparison_preserve_all_content():
    raw = json.dumps(
        {"summary": "研究摘要 [1]", "findings": [f"发现 {i} [1]" for i in range(1, 10)]}
    )
    draft, notes = parse_analysis(raw)
    assert len(draft.findings) == 8
    assert "发现 8 [1]" in draft.findings[-1] and "发现 9 [1]" in draft.findings[-1]
    assert draft.comparison == MISSING_COMPARISON
    assert len(notes) == 2


def test_invalid_content_is_rejected_instead_of_fabricated():
    with pytest.raises(ValidationError):
        parse_analysis('{"summary":null,"findings":["结论"]}')
    with pytest.raises(ValidationError):
        parse_analysis('{"summary":"摘要","findings":[{"text":"结论"}],"comparison":"对比"}')
    with pytest.raises(ValidationError):
        parse_analysis('{"summary":"摘要","findings":[""],"comparison":"对比"}')
    with pytest.raises(AppError, match="有效 JSON"):
        parse_analysis("not json")


def test_analysis_failure_explains_fields_and_resumes_without_retrieval(client, monkeypatch):
    from app.agents import graph

    headers = auth(client)
    client.post("/api/v1/documents/upload", headers=headers, files={"file": ("p.pdf", pdf_bytes())})
    cid = client.post("/api/v1/conversations", headers=headers, json={}).json()["data"]["id"]
    monkeypatch.setattr(get_settings(), "llm_provider", "deepseek")
    calls = Counter()

    def chat(self, messages, purpose="answer"):
        calls[purpose] += 1
        if purpose == "planner":
            return json.dumps(
                {
                    "steps": ["检索与分析"],
                    "tools": [{"name": "knowledge_search", "arguments": {"query": "medical"}}],
                }
            )
        if purpose == "analysis":
            if calls[purpose] == 1:
                return '{"summary":null,"findings":["事实 [1]"],"comparison":"暂无对比"}'
            return json.dumps(
                {"summary": "证据分析", "findings": [f"保留发现 {i} [1]" for i in range(1, 10)]}
            )
        if purpose == "verification":
            if calls[purpose] == 1:
                raise AppError(502, "模型输出达到长度上限")
            return "仅有一篇文献，不能进行跨论文核验。"
        raise AssertionError(f"Unexpected model call: {purpose}")

    original_retrieve = graph.retrieve

    def retrieve(*args, **kwargs):
        calls["retrieval"] += 1
        return original_retrieve(*args, **kwargs)

    monkeypatch.setattr(graph.LLMService, "chat", chat)
    monkeypatch.setattr(graph, "retrieve", retrieve)
    created = client.post(
        "/api/v1/research/tasks",
        headers=headers,
        json={
            "conversation_id": cid,
            "question": "medical",
            "rerank": False,
            "expand_query": False,
        },
    )
    path = "/api/v1/research/tasks/" + created.json()["data"]["task_id"]
    failed = client.get(path, headers=headers).json()["data"]
    assert failed["status"] == "failed" and "summary" in failed["error"]
    assert "分析研究发现" in failed["error"]
    assert client.post(path + "/resume", headers=headers).status_code == 200
    verification_failed = client.get(path, headers=headers).json()["data"]
    assert verification_failed["status"] == "failed"
    assert "核验证据" in verification_failed["error"]
    assert client.post(path + "/resume", headers=headers).status_code == 200
    finished = client.get(path, headers=headers).json()["data"]
    assert finished["status"] == "completed" and finished["error"] is None
    assert calls == {"planner": 1, "retrieval": 1, "analysis": 2, "verification": 2}
    assert "保留发现 9 [1]" in finished["result"]["report"]
    assert MISSING_COMPARISON in finished["result"]["report"]
    assert len(finished["result"]["analysis_notes"]) == 2


@pytest.mark.parametrize("finish_reason", ["stop", "length"])
def test_verification_model_options_and_truncation_are_enforced(client, monkeypatch, finish_reason):
    import uuid
    from types import SimpleNamespace

    import openai
    from sqlalchemy import select

    from app.core.database import session_factory
    from app.models import ModelCall
    from app.services.llm_service import LLMService

    headers = auth(client)
    user_id = uuid.UUID(client.get("/api/v1/auth/me", headers=headers).json()["data"]["id"])
    monkeypatch.setattr(get_settings(), "llm_provider", "deepseek")
    captured = {}

    def create(**kwargs):
        captured.update(kwargs)
        return iter(
            [
                SimpleNamespace(
                    usage=SimpleNamespace(prompt_tokens=10, completion_tokens=20),
                    choices=[
                        SimpleNamespace(
                            finish_reason=finish_reason, delta=SimpleNamespace(content="简短核验")
                        )
                    ],
                )
            ]
        )

    class FakeClient:
        def __init__(self, **kwargs):
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=create))

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    monkeypatch.setattr(openai, "OpenAI", FakeClient)
    service = LLMService(user_id)
    if finish_reason == "length":
        with pytest.raises(AppError, match="长度上限"):
            service.chat([{"role": "user", "content": "核验证据"}], "verification")
    else:
        assert service.chat([{"role": "user", "content": "核验证据"}], "verification") == "简短核验"
    assert captured["extra_body"] == {"thinking": {"type": "disabled"}}
    assert captured["max_tokens"] == 4096
    assert "response_format" not in captured
    with session_factory()() as db:
        call = db.scalar(select(ModelCall).where(ModelCall.user_id == user_id))
        assert call.status == ("failed" if finish_reason == "length" else "completed")
        assert call.output_tokens == 20
