"""BM25 使用词级中文分词，其他使用方保留原来的分词契约。"""

import re
import unicodedata
from functools import lru_cache

import jieba

_WORDS = re.compile(r"[a-z0-9]+|[\u3400-\u4dbf\u4e00-\u9fff]+")
_STOP_WORDS = frozenset(
    "的 了 和 与 及 或 在 为 对 中 上 下 是 该 这 那 有 被 把 从 到 以 于 吗 呢 啊 "
    "哪些 什么 如何 怎么 是否 哪个 哪篇 论文 帮 请 一下 进行 通过".split()
)
_RESEARCH_TERMS = (
    "视觉语言导航",
    "视觉语言模型",
    "全局图规划",
    "跨模态",
    "多模态",
    "航点预测",
    "候选航点",
    "语义检索",
    "混合检索",
    "消融实验",
    "医学影像",
)


@lru_cache(maxsize=1)
def _segmenter() -> jieba.Tokenizer:
    tokenizer = jieba.Tokenizer()
    tokenizer.initialize()
    for term in _RESEARCH_TERMS:
        tokenizer.add_word(term)
    return tokenizer


def lexical_tokens(text: str) -> list[str]:
    tokens = []
    for match in _WORDS.finditer(unicodedata.normalize("NFKC", text).lower()):
        word = match.group()
        if word.isascii():
            tokens.append(word)
        else:
            tokens.extend(
                token for token in _segmenter().cut(word, HMM=False) if token not in _STOP_WORDS
            )
    return tokens
