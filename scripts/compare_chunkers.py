"""用同一组页码和原文证据对比多套索引。兼容旧片段标注。"""

import argparse
import json
import time
from pathlib import Path
from statistics import mean
from uuid import UUID

from sqlalchemy import select

from app.core.database import session_factory
from app.models import Document, DocumentChunk
from app.schemas.chat import SearchRequest
from app.services.embedding_service import get_embedding
from app.services.retrieval_service import retrieve
from app.utils.evidence_metrics import map_evidence, map_sentences, score, sentence_score


def corpus(db, user_id):
    rows = db.execute(
        select(Document.filename, DocumentChunk)
        .join(Document)
        .where(Document.user_id == user_id, Document.status == "completed")
    )
    return {(name, chunk.chunk_index): chunk for name, chunk in rows}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--legacy-user", required=True, type=UUID)
    parser.add_argument("--sections-user", required=True, type=UUID)
    parser.add_argument("--context-user", type=UUID)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    samples = [json.loads(line) for line in args.dataset.read_text().splitlines() if line.strip()]
    if not samples:
        raise ValueError("评估集不能为空")
    get_embedding().encode(["warmup"])
    with session_factory()() as db:
        baseline = corpus(db, args.legacy_user)
        results = []
        variants = [("legacy", args.legacy_user), ("sections", args.sections_user)]
        if args.context_user:
            variants.append(("sections_context", args.context_user))
        sentence_mode = "support" in samples[0]
        for label, user_id in variants:
            chunks = baseline if label == "legacy" else corpus(db, user_id)
            if {name for name, _ in chunks} != {name for name, _ in baseline}:
                raise ValueError("两套语料必须包含相同文件")
            if sentence_mode:
                mapped = map_sentences(chunks, samples)
                mapped_anchors = sum(
                    len(set().union(*matches.values())) >= threshold
                    for anchors in mapped
                    for _, threshold, matches in anchors
                )
                total_anchors = sum(map(len, mapped))
            else:
                mapped = map_evidence(baseline, chunks, samples)
                mapped_anchors = sum(len(set().union(*matches.values())) for _, matches in mapped)
                total_anchors = sum(len(canonical) for canonical, _ in mapped)
            for mode in ("dense", "bm25", "hybrid"):
                values = []
                for sample, evidence in zip(samples, mapped, strict=True):
                    start = time.perf_counter()
                    hits = retrieve(
                        db,
                        user_id,
                        SearchRequest(
                            question=sample["question"], mode=mode, rerank=False, expand_query=False
                        ),
                    ).sources
                    elapsed = (time.perf_counter() - start) * 1000
                    metrics = (
                        sentence_score(hits, evidence) if sentence_mode else score(hits, *evidence)
                    )
                    values.append({**metrics, "mean_latency_ms": elapsed})
                results.append(
                    {
                        "chunker": label,
                        "mode": mode,
                        "questions": len(samples),
                        "chunks": len(chunks),
                        "evidence_anchors": total_anchors,
                        "mapped_anchors": mapped_anchors,
                        **{
                            key: mean(row[key] for row in values if key in row)
                            for key in sorted({key for row in values for key in row})
                        },
                    }
                )
                print(label, mode, "complete", flush=True)
    args.output.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
