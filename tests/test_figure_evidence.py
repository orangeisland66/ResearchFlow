import base64
import json
import uuid
from types import SimpleNamespace

import httpx
import pymupdf
import pytest
from conftest import auth
from openai import AsyncOpenAI
from sqlalchemy import select
from test_retrieval_progress import events

from app.core.database import session_factory
from app.models import DocumentChunk
from app.schemas.chat import SearchRequest
from app.services import vision_service
from app.services.evidence_selection import select_evidence
from evaluations.figure_fixture import PROSE, TREND, paper_pdf


def upload(client, headers):
    result = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": ("controllers.pdf", paper_pdf())},
    )
    assert result.status_code == 200, result.text
    return result.json()["data"]["id"]


def search(client, headers, question, **options):
    result = client.post(
        "/api/v1/retrieval/search/stream",
        headers=headers,
        json={"question": question, "mode": "bm25", "expand_query": False, **options},
    )
    return next(data for kind, data in events(result.text) if kind == "done")


def test_extraction_crop_isolation_legacy_and_reindex(client):
    headers = auth(client)
    document_id = upload(client, headers)
    # Existing text indexes do not carry evidence_type.
    with session_factory()() as db:
        chunks = db.scalars(select(DocumentChunk)).all()
        for chunk in chunks:
            if chunk.metadata_json["evidence_type"] == "text":
                chunk.metadata_json = {
                    key: value
                    for key, value in chunk.metadata_json.items()
                    if key != "evidence_type"
                }
        db.commit()
    for parameters in ({}, {"top_k_mode": "auto"}):
        response = client.post(
            "/api/v1/retrieval/search",
            headers=headers,
            json={"question": "Table 2", "mode": "bm25", "expand_query": False, **parameters},
        ).json()
        assert isinstance(response["data"], list)
        assert ("diagnostics" in response) == bool(parameters)
        if parameters:
            assert response["diagnostics"]["selection"]["actual_count"] == len(response["data"])

    table = search(client, headers, "根据表2哪个方法成功率最高？")["sources"][0]
    assert table["evidence_type"] == "table"
    assert table["table_headers"] == [
        ["Controller", "Measurements", None],
        ["Method", "Success rate (%)", "Latency (ms)"],
    ]
    assert table["table_rows"][0] == ["Adaptive", "91.5", "24"]
    assert table["page"] == 1
    assert search(client, headers, "warm-up phase")["sources"][0]["evidence_type"] == "text"

    outcome = search(client, headers, "图3的曲线什么时候下降？", top_k=10, top_k_mode="auto")
    figures = [s for s in outcome["sources"] if s.get("evidence_number") == "3"]
    assert len(figures) == 1
    vector = figures[0]
    assert vector["page"] == 2
    assert vector["crop_box"][0] <= 90 and vector["crop_box"][3] >= 430
    fixed = search(client, headers, "Figure 3. Response load sweep", top_k=10)
    assert fixed["diagnostics"]["selection"]["mode"] == "fixed"
    assert {s["page"] for s in fixed["sources"] if s.get("evidence_number") == "3"} == {2, 3}
    scanned = search(client, headers, "Table 4")["sources"][0]
    assert scanned["extraction_limited"] and scanned["page"] == 3

    path = f"/api/v1/documents/{document_id}/chunks/{vector['crop_id']}/crop"
    preview = client.get(path, headers=headers)
    assert preview.status_code == 200 and preview.headers["content-type"] == "image/png"
    assert pymupdf.Pixmap(preview.content).width > 100
    other = auth(client, "other@example.com")
    other_doc = upload(client, other)
    assert client.get(path, headers=other).status_code == 404
    assert client.get(path.replace(document_id, other_doc), headers=other).status_code == 404
    assert client.get(path).status_code == 401
    assert (
        client.post(f"/api/v1/documents/{document_id}/reindex", headers=headers).status_code == 200
    )
    assert client.get(path, headers=headers).status_code == 404
    assert search(client, headers, "Table 2")["sources"][0]["table_rows"] == table["table_rows"]


@pytest.mark.parametrize("mode", ["success", "timeout", "invalid"])
def test_chat_vision_provider_pipeline(client, monkeypatch, mode):
    from app.core.config import get_settings
    from app.services.llm_service import LLMService

    settings = get_settings()
    monkeypatch.setattr(settings, "vision_base_url", "https://vision.example/v1")
    monkeypatch.setattr(settings, "vision_api_key", "test")
    monkeypatch.setattr(settings, "vision_model", "test-vision")
    calls = []

    def respond(request):
        body = json.loads(request.content)
        text, image = body["messages"][-1]["content"]
        assert base64.b64decode(image["image_url"]["url"].split(",")[1]).startswith(b"\x89PNG")
        details = json.loads(text["text"])
        assert set(details) <= {"caption", "question"}
        calls.append(details)
        if mode == "timeout":
            raise httpx.ReadTimeout("simulated timeout", request=request)
        content = (
            json.dumps(
                {
                    "description": TREND
                    if details["caption"].startswith("Figure 3")
                    else "Visible crop.",
                    "labels": ["Adaptive"],
                    "trends": [],
                    "limitations": ["The exact vertical scale is unclear."],
                }
            )
            if mode == "success"
            else '{"description":false}'
        )
        return httpx.Response(
            200, json={"choices": [{"finish_reason": "stop", "message": {"content": content}}]}
        )

    def factory(**kwargs):
        return AsyncOpenAI(
            **kwargs, http_client=httpx.AsyncClient(transport=httpx.MockTransport(respond))
        )

    monkeypatch.setattr(vision_service, "AsyncOpenAI", factory)
    headers = auth(client)
    upload(client, headers)
    assert calls and all("question" not in item for item in calls)
    conversation = client.post("/api/v1/conversations", headers=headers, json={}).json()["data"][
        "id"
    ]

    def generate(self, messages, purpose="answer"):
        context = messages[-1]["content"]
        if "warm-up" in context.splitlines()[0]:
            assert PROSE in context
            assert "Figure 3" in context
        if "Table 2" in context.splitlines()[0]:
            assert "Success rate (%)" in context and "Adaptive | 91.5" in context
            index = next(
                line.split("]")[0] + "]"
                for line in context.splitlines()
                if line.startswith("[") and line.endswith("Table 2")
            )
            yield f"Adaptive achieved 91.5% {index}."
        elif mode == "success":
            assert TREND in context
            index = next(
                line.split("]")[0] + "]"
                for line in context.splitlines()
                if line.startswith("[") and line.endswith("Figure 3")
            )
            yield f"{TREND} {index}"
        else:
            assert "未辨认的图例、条件和数值不可确认" in context
            yield "曲线开始下降的条件无法确认。"

    monkeypatch.setattr(LLMService, "stream", generate)
    questions = (
        [
            "What is the highest success rate in Table 2?",
            "When does the curve in Figure 3 begin to decrease?",
            "Combine Figure 3 with the adaptive controller warm-up phase.",
        ]
        if mode == "success"
        else ["When does the curve in Figure 3 begin to decrease?"]
    )
    for question in questions:
        response = client.post(
            "/api/v1/chat/stream",
            headers=headers,
            json={
                "conversation_id": conversation,
                "question": question,
                "mode": "hybrid",
                "top_k": 10,
                "top_k_mode": "auto",
                "expand_query": False,
            },
        )
        stream = events(response.text)
        final = next(data for kind, data in stream if kind == "done")
        answer = "".join(data["text"] for kind, data in stream if kind == "token")
        assert any(
            data.get("stage") == "figure_review" for kind, data in stream if kind == "progress"
        )
        review = final["diagnostics"]["vision"]
        assert 1 <= review["calls"] <= 3
        expected_status = {
            "success": "completed",
            "timeout": "timeout",
            "invalid": "invalid_response",
        }[mode]
        actual_statuses = set(review["statuses"].values())
        assert expected_status in actual_statuses <= {expected_status, "review_limit"}
        assert len(next(data for kind, data in stream if kind == "sources")) <= 10
        if mode != "success":
            assert "无法确认" in answer
        elif "Table 2" in question:
            assert "91.5%" in answer
        else:
            assert TREND in answer


def test_dynamic_selection_edges():
    def candidate(index, score, doc, **details):
        return (
            {
                "chunk_id": str(index),
                "filename": f"{doc}.pdf",
                "document_id": str(doc),
                "evidence_type": "text",
                "page": 1,
                "content": f"passage {index}",
                **details,
            },
            score,
        )

    docs = [uuid.uuid4(), uuid.uuid4()]
    request = SearchRequest(question="根据图3分析", top_k=4, top_k_mode="auto")
    a = candidate(1, 1, docs[0])
    duplicate = candidate(2, 0.99, docs[0], content=a[0]["content"])
    b = candidate(3, 0.98, docs[0])
    noisy = candidate(4, 0.05, docs[0])
    fig = candidate(5, 0.02, docs[0], evidence_type="figure", evidence_number="3")
    cross = candidate(6, 0, docs[1])
    data = [a, duplicate, b, noisy, fig, cross]

    def run(rows, **changes):
        sources, diagnostics = select_evidence(rows, request.model_copy(update=changes))
        return [s["chunk_id"] for s in sources], diagnostics

    assert run([])[1]["stop_reason"] == "no_candidates"
    assert run(data)[0] == ["1", "3", "5"]
    assert run(data)[1]["stop_reason"] == "score_gap"
    assert run(data, document_ids=docs)[0] == ["1", "3", "5", "6"]
    assert run(data, document_ids=docs[:1])[0] == ["1", "3", "5"]
    assert run(data, top_k=1)[0] == ["5"]
    assert run(data, top_k_mode="fixed")[0] == ["1", "2", "3", "4"]
    assert run([(source, 1) for source, _ in data], top_k=10)[0] == ["1", "3", "4", "5", "6"]


def test_visual_index_caps_and_prioritizes_numbered(monkeypatch):
    settings = SimpleNamespace(
        vision_base_url="https://vision.example", vision_api_key="test", vision_model="test"
    )
    items = [
        {
            "page": index + 1,
            "crop_box": [0, 0, 50, 100],
            "evidence_number": "3" if index == 15 else None,
            "description_source": "caption",
            "caption": "Trend",
        }
        for index in range(16)
    ]
    seen = []

    async def _observe(jobs, _, question, budget):
        assert question is None and budget == 60
        seen.extend(key for key, _, _ in jobs)
        return {key: {"status": "completed", "calls": 1} for key, _, _ in jobs}

    monkeypatch.setattr(vision_service, "_observe", _observe)
    vision_service.enrich_index("paper.pdf", items, settings)
    assert len(seen) == 12 and seen[0][0] == 16
    assert items[11]["vision_status"] == "index_limit"


def test_report_keeps_final_budget_and_figure_reference(client):
    headers = auth(client)
    upload(client, headers)
    conversation = client.post("/api/v1/conversations", headers=headers, json={}).json()["data"][
        "id"
    ]
    created = client.post(
        "/api/v1/research/tasks",
        headers=headers,
        json={
            "conversation_id": conversation,
            "question": "Compare Table 2 and Figure 3.",
            "mode": "bm25",
            "expand_query": False,
            "top_k_mode": "auto",
            "top_k": 2,
        },
    )
    task_id = created.json()["data"]["task_id"]
    task = client.get(f"/api/v1/research/tasks/{task_id}", headers=headers).json()["data"]
    assert task["status"] == "completed"
    sources = task["result"]["sources"]
    assert len(sources) == task["result"]["evidence_selection"]["actual_count"] == 2
    assert {source["evidence_type"] for source in sources} == {"table", "figure"}
    for index, source in enumerate(sources, 1):
        assert source["crop_id"]
        assert (
            f"[{index}] controllers.pdf 第 {source['page']} 页 {source['evidence_label']}"
            in task["result"]["report"]
        )


def test_long_table_repeats_headers_without_losing_rows(tmp_path):
    from app.utils.pdf_evidence import extract_evidence

    path = tmp_path / "table.pdf"
    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text((70, 115), "Table 1. Timing measurements.")
        for index in range(15):
            y = 125 + 19 * index
            page.draw_line((70, y), (310, y))
            if index < 14:
                page.insert_text((80, y + 14), "Method" if not index else f"Model {index}")
                page.insert_text((210, y + 14), "Latency (ms)" if not index else str(index * 2))
        for x in (70, 195, 310):
            page.draw_line((x, 125), (x, 125 + 19 * 14))
        document.save(path)
    groups = [item for item in extract_evidence(path, 1) if item["evidence_type"] == "table"]
    assert len(groups) == 2
    assert all(group["table_headers"] == [["Method", "Latency (ms)"]] for group in groups)
    assert [row for group in groups for row in group["table_rows"]] == [
        [f"Model {index}", str(index * 2)] for index in range(1, 14)
    ]


def test_short_caption_keeps_both_panels_in_crop(tmp_path):
    from app.utils.pdf_evidence import extract_evidence

    path = tmp_path / "panels.pdf"
    with pymupdf.open() as document:
        page = document.new_page()
        for x in (75, 257):
            page.draw_rect((x, 160, x + 150, 300))
            page.draw_line((x, 280), (x + 140, 190))
        page.insert_text((75, 327), "Fig. 7. Results.")
        document.save(path)
    items = extract_evidence(path, 1)
    assert len(items) == 1
    figure = items[0]
    assert figure["evidence_number"] == "7"
    assert figure["crop_box"][0] <= 75 and figure["crop_box"][2] >= 407
