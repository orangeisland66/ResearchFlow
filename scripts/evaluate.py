"""以人工标注 JSONL 运行检索消融；不调用 LLM，不伪造质量分数。"""

import argparse
import json
import math
import time
import uuid
from pathlib import Path

from app.core.database import session_factory
from app.schemas.chat import SearchRequest
from app.services.retrieval_service import search


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("dataset", help="JSONL: question, relevant_chunk_ids")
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
        for mode, rerank in [
            ("dense", False),
            ("bm25", False),
            ("hybrid", False),
            ("hybrid", True),
        ]:
            recalls = []
            rr = []
            ndcg = []
            latencies = []
            for sample in samples:
                relevant = set(sample["relevant_chunk_ids"])
                if not relevant:
                    raise ValueError("每个问题需要至少一个人工标注 chunk")
                start = time.perf_counter()
                hits = search(
                    db,
                    args.user_id,
                    SearchRequest(question=sample["question"], mode=mode, rerank=rerank),
                )
                latencies.append((time.perf_counter() - start) * 1000)
                ranks = [i for i, h in enumerate(hits, 1) if h["chunk_id"] in relevant]
                recalls.append(len(ranks) / len(relevant))
                rr.append(1 / min(ranks) if ranks else 0)
                dcg = sum(1 / math.log2(i + 1) for i in ranks)
                ideal = sum(1 / math.log2(i + 1) for i in range(1, min(5, len(relevant)) + 1))
                ndcg.append(dcg / ideal)
            from app.core.config import get_settings

            results.append(
                {
                    "mode": mode,
                    "rerank_requested": rerank,
                    "reranker": get_settings().reranker_provider,
                    "embedding": get_settings().embedding_provider,
                    "samples": len(samples),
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
