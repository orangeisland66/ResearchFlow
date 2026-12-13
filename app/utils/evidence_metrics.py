"""按带页码的证据锚点对检索结果计分。"""

import math
import re
import unicodedata

MATCH_THRESHOLD = 0.55
SENTENCE_THRESHOLD = 0.95


def normalize(text):
    return re.sub(r"[^\w]+|_", "", unicodedata.normalize("NFKC", text).casefold())


def gram_sequence(text):
    text = normalize(text)
    return [text[i : i + 5] for i in range(len(text) - 4)] or [text]


def grams(text):
    return set(gram_sequence(text))


def map_evidence(baseline, variants, samples):
    """锚点对应原文页码和摘录，重叠窗口可覆盖同一锚点。"""
    grams_by_chunk = {key: grams(chunk.content) for key, chunk in variants.items()}
    samples_mapped = []
    for sample in samples:
        canonical = []
        hits_by_chunk = {}
        for name, indices in sample["evidence"].items():
            for index in indices:
                original = baseline[name, index]
                page = original.metadata_json["page"]
                anchor = grams(original.content)
                evidence_id = len(canonical)
                canonical.append(name)
                for key, candidate in variants.items():
                    start = candidate.metadata_json["page"]
                    end = candidate.metadata_json.get("page_end") or start
                    if key[0] != name or not start <= page <= end:
                        continue
                    if len(anchor & grams_by_chunk[key]) / len(anchor) >= MATCH_THRESHOLD:
                        hits_by_chunk.setdefault(str(candidate.id), set()).add(evidence_id)
        samples_mapped.append((canonical, hits_by_chunk))
    return samples_mapped


def map_sentences(variants, samples):
    """把证据句切成字符五元组，保留每个候选覆盖的证据位置。"""
    candidates = {}
    for (name, _), chunk in variants.items():
        start = chunk.metadata_json["page"]
        end = chunk.metadata_json.get("page_end") or start
        item = str(chunk.id), grams(chunk.content)
        for page in range(start, end + 1):
            candidates.setdefault((name, page), []).append(item)
    mapped = []
    for sample in samples:
        anchors = []
        for support in sample["support"]:
            positions = gram_sequence(support["text"])
            matches = {}
            for chunk_id, terms in candidates.get((support["filename"], support["page"]), []):
                covered = {index for index, term in enumerate(positions) if term in terms}
                if covered:
                    matches[chunk_id] = covered
            anchors.append(
                (support["filename"], math.ceil(SENTENCE_THRESHOLD * len(positions)), matches)
            )
        if not anchors:
            raise ValueError("每个问题至少需要一个证据句")
        mapped.append(anchors)
    return mapped


def sentence_score(hits, anchors):
    canonical = [filename for filename, _, _ in anchors]
    coverage = [set() for _ in anchors]
    credited = [False] * len(anchors)
    newly_covered = {}
    for hit in hits:
        chunk_id = hit["chunk_id"]
        for index, (_, threshold, matches) in enumerate(anchors):
            if not credited[index]:
                coverage[index].update(matches.get(chunk_id, ()))
                if len(coverage[index]) >= threshold:
                    newly_covered.setdefault(chunk_id, set()).add(index)
                    credited[index] = True
    return score(hits, canonical, newly_covered)


def score(hits, canonical, hits_by_chunk):
    seen = set()
    ranks = []
    for rank, hit in enumerate(hits, 1):
        covered = hits_by_chunk.get(hit["chunk_id"], set())
        if covered - seen:
            ranks.append(rank)
        seen.update(covered)
    ideal = sum(1 / math.log2(rank + 1) for rank in range(1, min(5, len(canonical)) + 1))
    target = set(canonical)
    return {
        "recall_at_5": len(seen) / len(canonical),
        "mrr_at_5": 1 / ranks[0] if ranks else 0,
        "ndcg_at_5": min(1.0, sum(1 / math.log2(rank + 1) for rank in ranks) / ideal),
        **(
            {"cross_evidence_coverage_at_5": len({canonical[i] for i in seen}) / len(target)}
            if len(target) > 1
            else {}
        ),
    }
