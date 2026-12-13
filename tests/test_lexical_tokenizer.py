from collections import Counter
from types import SimpleNamespace

from app.services.retrieval_service import bm25_ranking
from app.utils.lexical_tokenizer import lexical_tokens


def test_bm25_keeps_chinese_research_terms_and_model_identifiers():
    tokens = lexical_tokens("ＤＵＥＴ 如何结合全局图规划与局部的跨模态理解？R2R-CE")
    assert {"duet", "全局图规划", "跨模态", "r2r", "ce"} <= set(tokens)
    assert {"的", "与", "如何", "跨", "模态"}.isdisjoint(tokens)
    assert Counter(lexical_tokens("跨模态 跨模态"))["跨模态"] == 2


def test_bm25_does_not_match_unrelated_text_on_shared_single_characters():
    unrelated = SimpleNamespace(content="视觉系统和语言理解是两个问题。", metadata_json={})
    related = SimpleNamespace(
        content="研究提出了面向视觉语言导航的候选航点预测。", metadata_json={}
    )
    corpus = [(unrelated, "a.pdf"), (related, "b.pdf")]
    assert [row[1] for row, _ in bm25_ranking(corpus, "如何进行视觉语言导航？", 5)] == ["b.pdf"]
    assert bm25_ranking(corpus, "的 与 如何？", 5) == []
