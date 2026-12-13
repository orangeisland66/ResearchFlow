"""三种策略共享范围和结果格式；BM25 本身不依赖任何向量模型。"""

import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.repositories.chunk_repo import ChunkRepository
from app.repositories.document_repo import DocumentRepository
from app.services.embedding_service import get_embedding
from app.services.evidence_selection import evidence_matches, requested_figures, select_evidence
from app.services.progress import ProgressReporter
from app.services.query_service import expand_query
from app.services.query_vector_cache import encode_queries
from app.utils.chunk_search_text import chunk_search_text
from app.utils.lexical_tokenizer import lexical_tokens


@lru_cache
def reranker():
    from sentence_transformers import CrossEncoder

    settings = get_settings()
    return CrossEncoder(
        settings.reranker_model,
        device=settings.model_device,
        local_files_only=settings.model_local_only,
    )


@dataclass
class RetrievalResult:
    sources: list[dict]
    diagnostics: dict


EMPTY_MESSAGES = {
    "empty_scope": "没有选择文档，请调整检索范围。",
    "no_indexed_documents": "当前范围没有已完成索引的文档，请先上传论文或等待处理完成。",
    "no_keyword_overlap": "BM25 未匹配到关键词。可使用论文原文术语、开启中英扩展，或手动切换 Hybrid。",
    "empty_query_terms": "问题中没有可用于关键词检索的词语，请输入具体研究术语。",
}


def bm25_ranking(corpus, question, limit):
    tokens = [
        Counter(lexical_tokens(chunk_search_text(chunk.content, chunk.metadata_json)))
        for chunk, _ in corpus
    ]
    lengths = [sum(t.values()) for t in tokens]
    average = sum(lengths) / max(len(lengths), 1) or 1
    query = set(lexical_tokens(question))
    frequency = {word: sum(word in t for t in tokens) for word in query}
    values = []
    # k1 控制词频饱和，b 控制片段长度惩罚。
    k1, b = 1.5, 0.75
    for counts, length in zip(tokens, lengths):
        score = 0.0
        for word in query:
            tf = counts[word]
            idf = math.log(1 + (len(tokens) - frequency[word] + 0.5) / (frequency[word] + 0.5))
            score += idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * length / average))
        values.append(score)
    return [
        (corpus[i], values[i])
        for i in sorted(range(len(corpus)), key=lambda i: values[i], reverse=True)
        if values[i] > 0
    ][:limit]


def retrieve(db, user_id, request, progress=None, expansion=None):
    settings = get_settings()
    reporter = ProgressReporter(progress)
    with reporter.stage("validation", "检查文档范围"):
        DocumentRepository(db, user_id).validate_scope(request.document_ids)
        repo = ChunkRepository(db, user_id, request.document_ids)
        identities = repo.model_identities()
    if expansion is None:
        with reporter.stage("query_expansion", "准备检索查询"):
            expansion = expand_query(request.question, user_id, request.expand_query)
    queries = expansion["queries"]
    diagnostics = {
        "mode": request.mode,
        "queries": queries,
        "expansion": expansion,
        "candidate_counts": {},
        "timings": reporter.timings,
        "no_results_reason": None,
        "warnings": list(expansion.get("warnings", [])),
        "reranker_applied": False,
        "configuration": {
            "mode": request.mode,
            "top_k": request.top_k,
            "top_k_mode": request.top_k_mode,
            "candidate_limit": settings.retrieval_candidates,
            "rerank_requested": request.rerank,
            "rerank_candidates_requested": request.rerank_candidates,
            "reranker_model": settings.reranker_model
            if settings.reranker_provider == "bge" and request.rerank
            else None,
            "embedding_models": sorted(identities) if request.mode != "bm25" else [],
        },
    }
    if request.document_ids == [] or not identities:
        reason = "empty_scope" if request.document_ids == [] else "no_indexed_documents"
        diagnostics.update(no_results_reason=reason, message=EMPTY_MESSAGES[reason])
        reporter.emit("retrieval", "completed", EMPTY_MESSAGES[reason], completed=0, total=0)
        with reporter.stage("evidence_selection", "选择证据") as counts:
            _, diagnostics["selection"] = select_evidence([], request)
            counts.update(completed=0, total=request.top_k)
        return RetrievalResult([], diagnostics)
    corpus = []
    if request.mode != "dense" or db.bind.dialect.name != "postgresql":
        with reporter.stage("corpus", "读取可检索片段") as counts:
            corpus = repo.corpus(settings.lexical_corpus_limit + 1)
            if len(corpus) > settings.lexical_corpus_limit:
                raise AppError(409, "超过当前内存检索上限，请缩小文档范围")
            counts["completed"] = len(corpus)
    rankings = []
    if request.mode in ("dense", "hybrid"):
        with reporter.stage("embedding_model", "准备向量模型"):
            embedding = get_embedding()
            if any(model != embedding.identity for model in identities):
                raise AppError(409, "Embedding 模型已变更，请重建文档索引；BM25 仍可独立使用")
        with reporter.stage("embedding", "编码检索问题") as counts:
            vectors, diagnostics["query_vector_cache"] = encode_queries(
                embedding, queries, user_id, settings
            )
            counts.update(completed=len(queries), total=len(queries))
        with reporter.stage("dense_retrieval", "召回语义相关片段") as counts:
            for vector in vectors:
                if db.bind.dialect.name == "postgresql":
                    rows = repo.dense(vector, embedding.identity, settings.retrieval_candidates)
                else:
                    rows = sorted(
                        corpus,
                        key=lambda row: sum(a * b for a, b in zip(row[0].embedding, vector)),
                        reverse=True,
                    )[: settings.retrieval_candidates]
                rankings.append(
                    (
                        "dense",
                        [
                            (
                                row,
                                max(
                                    -1.0,
                                    min(1.0, sum(a * b for a, b in zip(row[0].embedding, vector))),
                                ),
                            )
                            for row in rows
                        ],
                    )
                )
            counts["completed"] = sum(len(rows) for _, rows in rankings)
    if request.mode in ("bm25", "hybrid"):
        with reporter.stage("bm25_retrieval", "匹配关键词") as counts:
            for query in queries:
                ranked = bm25_ranking(corpus, query, settings.retrieval_candidates)
                rankings.append(("bm25", ranked))
            counts["completed"] = sum(len(rows) for kind, rows in rankings if kind == "bm25")
            diagnostics["query_terms"] = list(
                dict.fromkeys(t for query in queries for t in lexical_tokens(query))
            )[:100]
    references = requested_figures(request.question)
    if references:
        with reporter.stage("figure_retrieval", "匹配指定图表编号") as counts:
            reference_rows = corpus or repo.visual_candidates()
            matches = [
                (row, None)
                for row in reference_rows
                if evidence_matches(row[0].metadata_json, references)
            ]
            if matches:
                rankings.append(("figure_reference", matches[: settings.retrieval_candidates]))
            counts["completed"] = len(matches)
    scores, rows, breakdown = defaultdict(float), {}, defaultdict(dict)
    with reporter.stage("fusion", "合并候选排名") as counts:
        for kind, ranking in rankings:
            diagnostics["candidate_counts"].setdefault(kind, 0)
            diagnostics["candidate_counts"][kind] += len(ranking)
            for position, (row, raw_score) in enumerate(ranking, 1):
                key = str(row[0].id)
                rows[key] = row
                scores[key] += 1 / (60 + position)
                if raw_score is not None:
                    breakdown[key][kind] = max(breakdown[key].get(kind, float("-inf")), raw_score)
        keys = sorted(
            scores,
            key=lambda key: (evidence_matches(rows[key][0].metadata_json, references), scores[key]),
            reverse=True,
        )[: settings.retrieval_candidates]
        counts["completed"] = len(keys)
    if request.rerank and settings.reranker_provider == "bge" and keys:
        # 先融合，再在明确预算内精排；top_k 是输出数量，不能大于精排数量。
        keys = keys[: max(request.top_k, request.rerank_candidates)]
        diagnostics["candidate_counts"]["rerank"] = len(keys)
        with reporter.stage("reranker_model", "准备重排序模型"):
            model = reranker()
        with reporter.stage("reranking", "精排候选证据") as counts:
            # 每个实际批次结束后报告计数，CPU 推理期间也能看到真实进展。
            for start in range(0, len(keys), 8):
                batch = keys[start : start + 8]
                values = model.predict([(request.question, rows[k][0].content) for k in batch])
                if len(values) != len(batch) or any(not math.isfinite(float(v)) for v in values):
                    raise AppError(502, "重排序模型返回了无效分数")
                for key, value in zip(batch, values, strict=True):
                    breakdown[key]["reranker"] = float(value)
                reporter.emit(
                    "reranking",
                    "running",
                    "精排候选证据",
                    completed=start + len(batch),
                    total=len(keys),
                )
            keys = sorted(keys, key=lambda key: breakdown[key]["reranker"], reverse=True)
            diagnostics["reranker_applied"] = True
            counts.update(completed=len(keys), total=len(keys))
    candidates = []
    for key in keys:
        chunk, filename = rows[key]
        score_kind = (
            "reranker"
            if diagnostics["reranker_applied"]
            else request.mode
            if request.mode in {"dense", "bm25"} and len(queries) == 1
            else "rrf"
        )
        if score_kind != "rrf" and score_kind not in breakdown[key]:
            score_kind = "rrf"
        metadata = chunk.metadata_json
        source = dict(
            chunk_id=key,
            document_id=str(chunk.document_id),
            filename=filename,
            page=chunk.metadata_json.get("page"),
            page_end=chunk.metadata_json.get("page_end"),
            section=chunk.section,
            section_path=chunk.metadata_json.get("section_path"),
            chunker_version=chunk.metadata_json.get("chunker_version"),
            content=chunk.content,
            parser_version=chunk.metadata_json.get("parser_version"),
            extraction_warnings=chunk.metadata_json.get("extraction_warnings", []),
            score=scores[key] if score_kind == "rrf" else breakdown[key][score_kind],
            score_kind=score_kind,
            scores={"rrf": scores[key], **breakdown[key]},
        )
        source["evidence_type"] = metadata.get("evidence_type", "text")
        if source["evidence_type"] != "text":
            source.update(
                {
                    name: metadata[name]
                    for name in (
                        "evidence_number",
                        "evidence_label",
                        "caption",
                        "crop_box",
                        "description_source",
                        "extraction_limited",
                        "table_headers",
                        "table_rows",
                        "table_row_start",
                        "vision_status",
                        "visual_observation",
                        "vision_index_calls",
                        "vision_index_elapsed_ms",
                    )
                    if name in metadata
                }
            )
            source["crop_id"] = key
        selection_score = breakdown[key].get("reranker", scores[key])
        candidates.append((source, selection_score))
    with reporter.stage("evidence_selection", "选择证据") as counts:
        sources, diagnostics["selection"] = select_evidence(candidates, request)
        counts.update(
            completed=len(sources), total=request.top_k, selection=diagnostics["selection"]
        )
    if not sources:
        reason = (
            "empty_query_terms"
            if not any(lexical_tokens(q) for q in queries)
            else "no_keyword_overlap"
        )
        diagnostics.update(no_results_reason=reason, message=EMPTY_MESSAGES[reason])
    reporter.emit("retrieval", "completed", f"召回 {len(sources)} 条证据", completed=len(sources))
    return RetrievalResult(sources, diagnostics)


def search(db, user_id, request):
    """兼容原接口和评估脚本，仍然返回来源列表。"""
    return retrieve(db, user_id, request).sources
