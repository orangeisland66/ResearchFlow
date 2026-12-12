import httpx
from defusedxml import ElementTree


def paper_search(query, *, exact_title=False, limit=5):
    """只调用固定 arXiv 地址，不允许模型提供任意 URL。摘要不是全文证据。"""
    response = httpx.get(
        "https://export.arxiv.org/api/query",
        params={
            "search_query": f'ti:"{query}"' if exact_title else "all:" + query,
            "max_results": limit,
        },
        timeout=20,
    )
    response.raise_for_status()
    root = ElementTree.fromstring(response.content)
    ns = {"a": "http://www.w3.org/2005/Atom"}
    return [
        {
            "chunk_id": e.findtext("a:id", namespaces=ns),
            "document_id": None,
            "filename": e.findtext("a:title", namespaces=ns),
            "page": None,
            "content": e.findtext("a:summary", namespaces=ns),
            "url": e.findtext("a:id", namespaces=ns),
        }
        for e in root.findall("a:entry", ns)
    ]
