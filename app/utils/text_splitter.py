import re


def split_text(text: str, chunk_size=800, overlap=120) -> list[str]:
    """字符上限 + 句子边界，优先在后半段句尾断开；每次都保证向前移动。"""
    if chunk_size <= 0 or overlap < 0 or overlap >= chunk_size:
        raise ValueError("需要 chunk_size > overlap >= 0")
    text = re.sub(r"[ \t]+", " ", text).strip()
    chunks = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        if end < len(text):
            boundaries = list(re.finditer(r"[。！？.!?\n]", text[start + chunk_size // 2 : end]))
            if boundaries:
                end = start + chunk_size // 2 + boundaries[-1].end()
        if part := text[start:end].strip():
            chunks.append(part)
        if end == len(text):
            break
        next_start = max(start + 1, end - overlap)
        # overlap 不应从英文单词中间开始，避免出现 "ic discrepancies" 之类残词。
        while (
            0 < next_start < end
            and re.match(r"[A-Za-z0-9]", text[next_start - 1])
            and re.match(r"[A-Za-z0-9]", text[next_start])
        ):
            next_start += 1
        start = next_start
    return chunks


def guess_section(text: str) -> str | None:
    match = re.search(
        r"(?im)^\s*(?:\d[\d.]*\s+)?(abstract|introduction|related work|"
        r"methods?|experiments?|results?|discussion|conclusion|references|"
        r"摘要|引言|方法|实验|结论)\b",
        text,
    )
    return match.group(1)[:100] if match else None


def iter_windows(text: str, chunk_size: int, overlap: int):
    """返回段落内的半开区间，保留偏移以便测试覆盖和边界。"""
    if not 0 <= overlap < chunk_size:
        raise ValueError("需要 chunk_size > overlap >= 0")
    start = previous_end = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        if end < len(text):
            minimum = max(start + chunk_size // 2, previous_end)
            tail = text[minimum:end]
            sentences = list(re.finditer(r"[。！？!?]|\.(?=\s)|\n", tail))
            breaks = sentences or list(re.finditer(r"[\s，、；：,;:]", tail))
            if breaks:
                end = minimum + breaks[-1].end()
        yield start, end
        if end == len(text):
            break
        next_start = max(start + 1, end - overlap)
        while (
            next_start < end
            and re.fullmatch(r"[A-Za-z0-9]", text[next_start - 1])
            and re.fullmatch(r"[A-Za-z0-9]", text[next_start])
        ):
            next_start += 1
        previous_end, start = end, next_start
