"""Compare three evidence configurations using a synthetic PDF in an isolated database."""

import argparse
import json
import re
import time
import uuid
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory

from sqlalchemy import create_engine, delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import Base
from app.models import DocumentChunk, User
from app.schemas.chat import SearchRequest
from app.services.chat_service import SYSTEM
from app.services.context_service import build_context
from app.services.document_service import DocumentService
from app.services.embedding_service import get_embedding
from app.services.llm_service import LLMService
from app.services.retrieval_service import reranker, retrieve
from app.services.vision_service import crop_key, review_sources
from evaluations.figure_fixture import PROSE, paper_pdf

CASES = [
    (
        "Which method has the highest success rate in Table 2, and what is its value?",
        [("table", "2")],
        r"\b91\.5\s*(?:%|percent)",
    ),
    (
        "What is the latency of the Static method in Table 2?",
        [("table", "2")],
        r"\b18\s*(?:ms|milliseconds?\b)",
    ),
    (
        "When does the blue curve in Figure 3 begin to decrease?",
        [("figure", "3")],
        r"\b6\s*(?:s\b|seconds?\b)",
    ),
    (
        "Based on Figure 3 and the text, which controller uses a warm-up phase and when does "
        "the curve start to decrease?",
        [("figure", "3"), ("text", PROSE)],
        r"\b6\s*(?:s\b|seconds?\b)",
    ),
]


def matches(source, target):
    kind, number_or_text = target
    return source["evidence_type"] == kind and (
        number_or_text in source["content"]
        if kind == "text"
        else number_or_text == source.get("evidence_number")
    )


def index_stats(db, document):
    crops = {}
    for metadata in db.scalars(
        select(DocumentChunk.metadata_json).where(DocumentChunk.document_id == document.id)
    ):
        if metadata.get("crop_box"):
            crops[crop_key(metadata)] = metadata
    return {
        "crops": len(crops),
        "calls": sum(crop["vision_index_calls"] for crop in crops.values()),
        "statuses": {
            status: sum(crop["vision_status"] == status for crop in crops.values())
            for status in sorted({crop["vision_status"] for crop in crops.values()})
        },
    }


def evaluate(db, user_id, document, top_k_mode, llm):
    results = []
    for question, targets, numeric_pattern in CASES:
        started = time.perf_counter()
        result = retrieve(
            db,
            user_id,
            SearchRequest(
                question=question,
                document_ids=[document.id],
                top_k=10,
                top_k_mode=top_k_mode,
                expand_query=False,
            ),
        )
        retrieval_ms = (time.perf_counter() - started) * 1000
        sources = result.sources
        review, _ = review_sources(db, user_id, sources, question)
        covered = [any(matches(source, target) for source in sources) for target in targets]
        figure_hits = [covered[i] for i, (kind, _) in enumerate(targets) if kind != "text"]
        answer = None
        if llm and sources:
            messages, _ = build_context(
                SYSTEM + " After your answer, append a line in the form VALUE: <number and unit> "
                "for the requested numerical answer, or VALUE: unconfirmed if it is unsupported.",
                question,
                sources,
                [],
            )
            answer = llm.chat(messages)
        citations = [int(index) for index in re.findall(r"\[(\d+)\]", answer or "")]
        supported = any(
            1 <= index <= len(sources) and matches(sources[index - 1], targets[0])
            for index in citations
        )
        results.append(
            {
                "question": question,
                "target_hit": any(figure_hits),
                "evidence_coverage": mean(covered),
                "actual_k": len(sources),
                "retrieval_ms": round(retrieval_ms, 2),
                "end_to_end_ms": round((time.perf_counter() - started) * 1000, 2),
                "visual_review_calls": review["calls"],
                "visual_review_ms": review["elapsed_ms"],
                "visual_review_statuses": list(review["statuses"].values()),
                "answer": answer,
                "numeric_unit_correct": bool(
                    re.search(r"^VALUE:\s*" + numeric_pattern, answer or "", re.I | re.M)
                )
                if llm
                else None,
                "target_cited": supported if llm else None,
            }
        )
    return {
        **{
            key: mean(row[key] for row in results)
            for key in (
                "target_hit",
                "evidence_coverage",
                "actual_k",
                "retrieval_ms",
                "end_to_end_ms",
                "visual_review_calls",
                "visual_review_ms",
            )
        },
        "numeric_unit_correct": mean(row["numeric_unit_correct"] for row in results)
        if llm
        else None,
        "target_citation_rate": mean(row["target_cited"] for row in results) if llm else None,
        "cases": results,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--generate", action="store_true", help="Use the configured text model for answer scoring"
    )
    parser.add_argument(
        "--deepseek-vision",
        action="store_true",
        help="Use the existing DeepSeek credentials for synthetic vision calls",
    )
    args = parser.parse_args()
    settings = get_settings()
    if args.generate and settings.llm_provider != "deepseek":
        parser.error("--generate requires the configured DeepSeek text model")
    if args.deepseek_vision:
        if not settings.deepseek_api_key:
            parser.error("--deepseek-vision requires a configured DEEPSEEK_API_KEY")
        settings.vision_base_url = settings.deepseek_base_url
        settings.vision_model = "deepseek-flash"
        settings.vision_api_key = settings.deepseek_api_key

    with TemporaryDirectory(prefix="researchflow-ablation-") as directory:
        settings.database_url = f"sqlite:///{directory}/evaluation.db"
        settings.upload_dir = Path(directory) / "uploads"
        settings.query_vector_cache = False
        engine = create_engine(settings.database_url)
        Base.metadata.create_all(engine)
        get_embedding().encode(["warmup"])
        if settings.reranker_provider == "bge":
            reranker().predict([("warmup", "warmup")])
        with Session(engine, expire_on_commit=False) as db:
            user = User(id=uuid.uuid4(), email="figures@eval.invalid", password_hash="unused")
            db.add(user)
            db.commit()
            service = DocumentService(db, user.id)
            original_key = settings.vision_api_key
            settings.vision_api_key = ""
            pdf = paper_pdf()
            document = service.upload("synthetic-controllers.pdf", pdf)
            db.execute(
                delete(DocumentChunk).where(
                    DocumentChunk.document_id == document.id,
                    DocumentChunk.metadata_json["evidence_type"]
                    .as_string()
                    .in_(("table", "figure")),
                )
            )
            db.commit()
            llm = LLMService(user.id) if args.generate else None
            results = {"text_fixed": evaluate(db, user.id, document, "fixed", llm)}
            settings.vision_api_key = original_key
            started = time.perf_counter()
            service.reindex(document.id)
            index = {
                **index_stats(db, document),
                "reindex_ms": round((time.perf_counter() - started) * 1000, 2),
            }
            for mode in ("fixed", "auto"):
                results[f"visual_{mode}"] = evaluate(db, user.id, document, mode, llm)
        engine.dispose()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(
            {
                "embedding": settings.embedding_provider,
                "reranker": settings.reranker_provider,
                "vision_model": settings.vision_model if settings.vision_api_key else None,
                "text_model": settings.deepseek_model if args.generate else None,
                "visual_index": index,
                "results": results,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n"
    )
    print(args.output)


if __name__ == "__main__":
    main()
