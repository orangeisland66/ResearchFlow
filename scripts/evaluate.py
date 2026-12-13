"""以人工标注 JSONL 运行检索消融；不调用 LLM，不伪造质量分数。"""

import argparse
import json
import math
import time
import uuid
from pathlib import Path

from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import session_factory
from app.models import Document, DocumentChunk
from app.schemas.chat import SearchRequest
from app.services.embedding_service import get_embedding
from app.services.retrieval_service import reranker, retrieve


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "dataset",
        help="JSONL: question + relevant_chunk_ids, or evidence (filename -> chunk indices)",
    )
    parser.add_argument("--user-id", required=True, type=uuid.UUID)
    parser.add_argument("--output", default="evaluations/results/retrieval.json")
    args = parser.parse_args()
    samples = [
        json.loads(line) for line in Path(args.dataset).read_text().splitlines() if line.strip()
    ]
    if not samples:
        raise ValueError("评估集不能为空")
    results = []
    with session_factory()() as db:
        rows = db.execute(
            select(Document.filename, DocumentChunk.chunk_index, DocumentChunk.id, Document.id)
            .join(Document)
            .where(Document.user_id == args.user_id, Document.status == "completed")
        ).all()
        by_index = {(filename, index): str(chunk_id) for filename, index, chunk_id, _ in rows}
        document_by_chunk = {str(chunk): str(doc) for _, _, chunk, doc in rows}
        if rows:
            get_embedding().encode(["warmup"])
            if get_settings().reranker_provider == "bge":
                reranker().predict([("warmup", "warmup")])
        for sample in samples:
            if "evidence" in sample:
                sample["relevant_chunk_ids"] = [
                    by_index[(filename, index)]
                    for filename, indices in sample["evidence"].items()
                    for index in indices
                ]
        for mode, rerank in [
            ("dense", False),
            ("bm25", False),
            ("hybrid", False),
            ("hybrid", True),
        ]:
            recalls = []
            paper_hits = []
            cross_coverage = []
            cross_complete = []
            reranked = 0
            rr = []
            ndcg = []
            latencies = []
            for sample in samples:
                relevant = set(sample["relevant_chunk_ids"])
                if not relevant:
                    raise ValueError("每个问题需要至少一个人工标注 chunk")
                start = time.perf_counter()
                result = retrieve(
                    db,
                    args.user_id,
                    SearchRequest(
                        question=sample["question"], mode=mode, rerank=rerank, expand_query=False
                    ),
                )
                latencies.append((time.perf_counter() - start) * 1000)
                hits = result.sources
                reranked += int(result.diagnostics["reranker_applied"])
                target_docs = {document_by_chunk[chunk_id] for chunk_id in relevant}
                returned_docs = {hit["document_id"] for hit in hits}
                paper_hits.append(bool(target_docs & returned_docs))
                if len(target_docs) > 1:
                    supported = {hit["document_id"] for hit in hits if hit["chunk_id"] in relevant}
                    cross_coverage.append(len(supported) / len(target_docs))
                    cross_complete.append(supported == target_docs)
                ranks = [i for i, h in enumerate(hits, 1) if h["chunk_id"] in relevant]
                recalls.append(len(ranks) / len(relevant))
                rr.append(1 / min(ranks) if ranks else 0)
                dcg = sum(1 / math.log2(i + 1) for i in ranks)
                ideal = sum(1 / math.log2(i + 1) for i in range(1, min(5, len(relevant)) + 1))
                ndcg.append(dcg / ideal)
            print(mode, rerank, "complete", flush=True)

            results.append(
                {
                    "mode": mode,
                    "rerank_requested": rerank,
                    "reranker": get_settings().reranker_provider,
                    "embedding": get_settings().embedding_provider,
                    "samples": len(samples),
                    "documents": len(set(document_by_chunk.values())),
                    "chunks": len(rows),
                    "reranked_queries": reranked,
                    "paper_hit_at_5": sum(paper_hits) / len(paper_hits),
                    "cross_questions": len(cross_coverage),
                    "cross_evidence_coverage_at_5": sum(cross_coverage) / len(cross_coverage)
                    if cross_coverage
                    else None,
                    "cross_all_evidence_at_5": sum(cross_complete) / len(cross_complete)
                    if cross_complete
                    else None,
                    "recall_at_5": sum(recalls) / len(samples),
                    "mrr_at_5": sum(rr) / len(samples),
                    "ndcg_at_5": sum(ndcg) / len(samples),
                    "mean_latency_ms": sum(latencies) / len(samples),
                }
            )
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(results, ensure_ascii=False, indent=2))
    print(path)


if __name__ == "__main__":
    main()
