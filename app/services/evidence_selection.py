from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

from app.utils.pdf_evidence import REFERENCE, reference


def requested_figures(question):
    return {reference(match) for match in REFERENCE.finditer(question)}


def evidence_matches(source, references):
    return (source.get("evidence_type"), source.get("evidence_number")) in references


def duplicate(left, right):
    if left["chunk_id"] == right["chunk_id"]:
        return True
    if left["document_id"] != right["document_id"]:
        return False
    kind = left.get("evidence_type", "text")
    if kind != right.get("evidence_type", "text"):
        return False
    start, other_start = left.get("page"), right.get("page")
    same_page = bool(
        start
        and other_start
        and start <= (right.get("page_end") or other_start)
        and other_start <= (left.get("page_end") or start)
    )
    if kind == "text":
        if not same_page:
            return False
        a, b = (" ".join(item["content"].lower().split()) for item in (left, right))
        if a == b:
            return True
        # A short overlapping tail from the chunker should not hide a full new paragraph.
        return (
            min(len(a), len(b)) >= 60 and SequenceMatcher(None, a[:1600], b[:1600]).ratio() >= 0.85
        )
    number = left.get("evidence_number")
    same_crop = same_page and left.get("crop_box") and left["crop_box"] == right.get("crop_box")
    same_number = number and number == right.get("evidence_number")
    if not (same_crop or same_number):
        return False
    if kind == "table" and left.get("table_rows") and right.get("table_rows"):
        return left["table_rows"] == right["table_rows"]
    return True


def select_evidence(candidates, request, *, deduplicate_fixed=False):
    """Accept final-rank (source, score) pairs and keep citation order stable."""
    budget = request.top_k
    auto = request.top_k_mode == "auto"
    if not auto and not deduplicate_fixed:
        chosen = [source for source, _ in candidates[:budget]]
        reason = "budget" if len(chosen) == budget else "candidates_exhausted"
        return chosen, selection_diagnostics(chosen, request, reason)

    if not candidates:
        return [], selection_diagnostics([], request, "no_candidates")

    references = requested_figures(request.question)
    explicitly_scoped = {str(doc) for doc in request.document_ids or []}
    cover = set()
    if auto:
        for source, _ in candidates:
            document = source["document_id"]
            stem = Path(source["filename"]).stem.lower()
            if document in explicitly_scoped or (
                len(stem) >= 5 and stem in request.question.lower()
            ):
                cover.add(document)

    unique = []
    for source, score in candidates:
        if not any(duplicate(source, previous) for previous, _ in unique):
            unique.append((source, score))

    selected, covered, seen_refs = [], set(), set()
    scores = [score for _, score in candidates]
    threshold = (max(scores) - min(scores)) * 0.2
    cutoff = False
    for index, (source, score) in enumerate(unique):
        doc = source["document_id"]
        ref = (source.get("evidence_type"), source.get("evidence_number"))
        new_document = doc in cover and doc not in covered
        new_reference = evidence_matches(source, references) and (doc, ref) not in seen_refs
        if auto and threshold and index >= min(2, budget):
            cutoff |= unique[index - 1][1] - score > threshold + 1e-12
        if cutoff and len(selected) >= min(2, budget) and not (new_document or new_reference):
            continue
        selected.append(index)
        covered.add(doc)
        if new_reference:
            seen_refs.add((doc, ref))

    # Reserve slots for explicit references and selected papers, then restore final rank order.
    if auto and len(selected) > budget:
        required, seen_docs, refs = [], set(), set()
        for index in selected:
            source = unique[index][0]
            pair = (
                source["document_id"],
                (source.get("evidence_type"), source.get("evidence_number")),
            )
            if evidence_matches(source, references) and pair not in refs:
                required.append(index)
                refs.add(pair)
                seen_docs.add(pair[0])
        for index in selected:
            doc = unique[index][0]["document_id"]
            if doc in cover and doc not in seen_docs:
                required.append(index)
                seen_docs.add(doc)
        selected = sorted(list(dict.fromkeys([*required, *selected]))[:budget])
    reason = (
        "budget" if len(selected) >= budget else "score_gap" if cutoff else "candidates_exhausted"
    )
    chosen = [unique[index][0] for index in selected[:budget]]
    return chosen, selection_diagnostics(chosen, request, reason)


def selection_diagnostics(sources, request, reason):
    counts = Counter(source.get("evidence_type", "text") for source in sources)
    return {
        "mode": request.top_k_mode,
        "requested_limit": request.top_k,
        "actual_count": len(sources),
        "stop_reason": reason if sources else "no_candidates",
        "evidence_counts": {kind: counts[kind] for kind in ("text", "table", "figure")},
    }
