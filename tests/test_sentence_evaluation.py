from app.utils.evidence_metrics import sentence_score


def test_sentence_coverage_combines_fragments_and_credits_first_complete_rank():
    anchors = [
        ("A", 4, {"a1": {0, 1}, "a2": {2, 3}, "repeat": {0, 1}}),
        ("B", 2, {"b1": {0, 1}}),
    ]
    hits = [{"chunk_id": name} for name in ("a1", "repeat", "a2", "b1")]
    result = sentence_score(hits, anchors)
    assert result["recall_at_5"] == 1
    assert result["mrr_at_5"] == 1 / 3
    assert result["cross_evidence_coverage_at_5"] == 1
    assert sentence_score(hits[:2], anchors)["recall_at_5"] == 0
