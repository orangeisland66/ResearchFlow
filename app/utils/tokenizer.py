import re


def tokenize(text: str) -> list[str]:
    """英文词 + 中文单字/双字，保留离线 Hash Embedding 的分词行为。"""
    text = text.lower()
    words = re.findall(r"[a-z0-9]+", text)
    for sequence in re.findall(r"[\u4e00-\u9fff]+", text):
        words.extend(sequence)
        words.extend(sequence[i : i + 2] for i in range(len(sequence) - 1))
    return words
