"""LangGraph 同步检索节点通过 stdio 调用独立的 FastMCP 进程。"""

import asyncio
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import get_default_environment, stdio_client

from app.core.exceptions import AppError
from app.services.paper_tools import PAPER_SEARCH, PaperSearchArguments


def search_papers_via_mcp(arguments: PaperSearchArguments):
    try:
        return asyncio.run(call_search(arguments))
    except Exception as exc:
        raise AppError(502, "MCP 论文搜索失败，请检查服务日志后重试") from exc


async def call_search(arguments):
    parameters = StdioServerParameters(
        command=sys.executable,
        args=["-m", "app.paper_mcp", "--local-search"],
        env={
            **get_default_environment(),
            **{key: os.environ[key] for key in ("HTTPS_PROXY", "NO_PROXY") if key in os.environ},
        },
    )
    async with asyncio.timeout(45):
        async with stdio_client(parameters) as streams, ClientSession(*streams) as session:
            await session.initialize()
            result = await session.call_tool(PAPER_SEARCH, arguments.model_dump())
            if result.isError:
                raise RuntimeError(str(result.content))
            payload = result.structuredContent
            results = payload.get("result") if payload else None
            if not isinstance(results, list):
                raise ValueError("MCP paper_search must return a list")
            return results
