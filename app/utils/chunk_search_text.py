"""构造索引与关键词检索使用的文本，证据内容仍单独保存。"""

SEARCH_CONTEXT_VERSION = "title-section-v1"


def chunk_search_text(content: str, metadata: dict) -> str:
    # 旧索引仍使用建立向量时的正文，重建后再启用上下文。
    if metadata.get("search_context_version") != SEARCH_CONTEXT_VERSION:
        return content

    fields = [
        (metadata.get("paper_title") or "")[:160],
        " › ".join(metadata.get("section_path") or [])[-120:],
    ]
    # 按顺序去重，空字段或标题与章节相同的情况只写一次。
    context = dict.fromkeys(value.strip() for value in fields if value.strip())
    return "\n".join([*context, content])
