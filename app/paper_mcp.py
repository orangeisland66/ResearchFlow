"""MCP stdio 入口。凭据由启动进程注入，用户身份由 ResearchFlow API 校验。"""

import os

import httpx
from mcp.server.fastmcp import FastMCP

from app.services.paper_import import PaperReference

server = FastMCP("ResearchFlow")


@server.tool()
async def import_paper(arxiv_id: str) -> dict:
    """将一篇 arXiv 论文导入当前账户，返回文献 ID、索引状态、片段数和来源地址。"""
    paper = PaperReference(arxiv_id=arxiv_id)
    token = os.environ.get("RESEARCHFLOW_TOKEN")
    if not token:
        raise ValueError("请在 MCP 客户端环境中配置 RESEARCHFLOW_TOKEN")
    api = os.getenv("RESEARCHFLOW_API_URL", "http://127.0.0.1:8000").rstrip("/")
    async with httpx.AsyncClient(timeout=300) as client:
        try:
            response = await client.post(
                f"{api}/api/v1/documents/import",
                headers={"Authorization": f"Bearer {token}"},
                json=paper.model_dump(),
            )
        except httpx.HTTPError as exc:
            raise ValueError("无法取得导入结果，请检查 API 连接和文献库状态") from exc
    if response.is_error:
        raise ValueError(response.json().get("message", "论文导入失败"))
    return response.json()["data"]


if __name__ == "__main__":
    server.run(transport="stdio")
