"""对同一份证据句数据集测试中英查询扩展，逐题保存改写和指标。"""

import argparse
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import mean
from uuid import UUID

from app.core.config import get_settings
from app.core.database import session_factory
from app.schemas.chat import SearchRequest
from app.services.embedding_service import get_embedding
from app.services.query_service import expand_query
from app.services.retrieval_service import retrieve
from app.utils.evidence_metrics import map_sentences, sentence_score
from app.utils.lexical_tokenizer import lexical_tokens
from scripts.compare_chunkers import corpus


def evaluate(dataset, user_id, output):
    samples = [json.loads(line) for line in dataset.read_text().splitlines() if line.strip()]
    if not samples:
        raise ValueError("评估集不能为空")
    settings = get_settings()
    if settings.llm_provider != "deepseek" or not settings.deepseek_api_key:
        raise ValueError("查询扩展评估需要可用的 DeepSeek 配置")
    if settings.query_vector_cache:
        raise ValueError("评估前请设置 QUERY_VECTOR_CACHE=false")
    with session_factory()() as db:
        chunks = corpus(db, user_id)
        if not chunks:
            raise ValueError("评估账户下无已完成索引的论文")
        anchors = map_sentences(chunks, samples)

    def rewrite(sample):
        return expand_query(sample["question"], user_id, enabled=True)

    with ThreadPoolExecutor(max_workers=4) as pool:
        expansions = list(pool.map(rewrite, samples))

    get_embedding().encode(["warmup"])
    lexical_tokens("中文预热")
    rows = []
    with session_factory()() as db:
        for idx, (sample, evidence, expansion) in enumerate(
            zip(samples, anchors, expansions, strict=True), 1
        ):
            question = sample["question"]
            lang = "zh_or_mixed" if re.search(r"[\u4e00-\u9fff]", question) else "en"
            for mode in ("bm25", "hybrid"):
                for enabled in (False, True):
                    request = SearchRequest(
                        question=question, mode=mode, rerank=False, expand_query=enabled
                    )
                    start = time.perf_counter()
                    result = retrieve(
                        db, user_id, request, expansion=expansion if enabled else None
                    )
                    rows.append(
                        {
                            "question_id": idx,
                            "question": question,
                            "query_language": lang,
                            "mode": mode,
                            "expansion_enabled": enabled,
                            "queries": result.diagnostics["queries"],
                            "bm25_candidates": result.diagnostics["candidate_counts"].get(
                                "bm25", 0
                            ),
                            "retrieval_ms": (time.perf_counter() - start) * 1000,
                            **sentence_score(result.sources, evidence),
                        }
                    )
    summary = []
    metrics = (
        "recall_at_5",
        "mrr_at_5",
        "ndcg_at_5",
        "cross_evidence_coverage_at_5",
        "retrieval_ms",
    )
    for mode in ("bm25", "hybrid"):
        for enabled in (False, True):
            for language in ("all", "zh_or_mixed", "en"):
                group = [
                    row
                    for row in rows
                    if row["mode"] == mode
                    and row["expansion_enabled"] == enabled
                    and (language == "all" or row["query_language"] == language)
                ]
                if not group:
                    continue
                summary.append(
                    {
                        "mode": mode,
                        "expansion_enabled": enabled,
                        "query_language": language,
                        "questions": len(group),
                        "zero_bm25_candidates": sum(row["bm25_candidates"] == 0 for row in group),
                        **{
                            key: mean(values)
                            if (values := [row[key] for row in group if key in row])
                            else None
                            for key in metrics
                        },
                    }
                )

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(
            {
                "documents": len({name for name, _ in chunks}),
                "chunks": len(chunks),
                "questions": len(samples),
                "model": settings.deepseek_model,
                "expanded_questions": sum(len(item["queries"]) > 1 for item in expansions),
                "model_calls": sum(item["model_calls"] for item in expansions),
                "mean_expansion_ms": mean(item["elapsed_ms"] for item in expansions),
                "expansions": expansions,
                "summary": summary,
                "per_question": rows,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n"
    )
    print(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--user-id", required=True, type=UUID)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    evaluate(args.dataset, args.user_id, args.output)
