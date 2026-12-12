"""MCP stdio 入口。凭据由启动进程注入，用户身份由 ResearchFlow API 校验。"""

import asyncio
import os
import sys
from typing import Annotated

import httpx
from mcp.server.fastmcp import FastMCP

from app.services.paper_import import PaperReference
from app.services.paper_tools import (
    IMPORT_DESCRIPTION,
    IMPORT_PAPER,
    PAPER_SEARCH,
    SEARCH_DESCRIPTION,
    SEARCH_RATE_LIMITED,
    PaperSearchArguments,
    search_papers,
)

server = FastMCP("ResearchFlow")


@server.tool(name=IMPORT_PAPER, description=IMPORT_DESCRIPTION)
async def import_paper(arxiv_id: Annotated[str, PaperReference.model_fields["arxiv_id"]]) -> dict:
    paper = PaperReference(arxiv_id=arxiv_id)
    return await call_api("/documents/import", paper.model_dump())


@server.tool(name=PAPER_SEARCH, description=SEARCH_DESCRIPTION)
async def paper_search(
    query: Annotated[str, PaperSearchArguments.model_fields["query"]],
    limit: Annotated[int, PaperSearchArguments.model_fields["limit"]] = 5,
    exact_title: bool = False,
) -> list[dict]:
    arguments = PaperSearchArguments(query=query, limit=limit, exact_title=exact_title)
    if "--local-search" in sys.argv[1:]:
        try:
            return await asyncio.to_thread(search_papers, arguments)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 429:
                raise ValueError(SEARCH_RATE_LIMITED) from exc
            raise
    return await call_api("/papers/search", arguments.model_dump())


async def call_api(path, payload):
    token = os.environ.get("RESEARCHFLOW_TOKEN")
    if not token:
        raise ValueError("请在 MCP 客户端环境中配置 RESEARCHFLOW_TOKEN")
    api = os.getenv("RESEARCHFLOW_API_URL", "http://127.0.0.1:8000").rstrip("/")
    async with httpx.AsyncClient(timeout=300) as client:
        try:
            response = await client.post(
                f"{api}/api/v1{path}",
                headers={"Authorization": f"Bearer {token}"},
                json=payload,
            )
        except httpx.HTTPError as exc:
            raise ValueError("无法取得导入结果，请检查 API 连接和文献库状态") from exc
    if response.is_error:
        raise ValueError(response.json().get("message", "论文导入失败"))
    return response.json()["data"]


if __name__ == "__main__":
    server.run(transport="stdio")
