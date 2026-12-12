"""聊天服务通过 stdio 调用独立的 FastMCP 进程。"""

import asyncio
import logging
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import get_default_environment, stdio_client

from app.core.exceptions import AppError
from app.services.paper_tools import PAPER_SEARCH, SEARCH_RATE_LIMITED, PaperSearchArguments


def search_papers_via_mcp(arguments: PaperSearchArguments):
    try:
        result = asyncio.run(call_search(arguments))
    except Exception as exc:
        logging.getLogger(__name__).exception("MCP paper_search failed")
        raise AppError(502, "MCP 论文搜索失败，请稍后重试") from exc
    if result.isError:
        message = " ".join(item.text for item in result.content if item.type == "text")
        if SEARCH_RATE_LIMITED in message:
            raise AppError(429, SEARCH_RATE_LIMITED)
        logging.getLogger(__name__).warning("MCP paper_search tool error: %s", message)
        raise AppError(502, "MCP 论文搜索失败，请稍后重试")
    payload = result.structuredContent
    results = payload.get("result") if payload else None
    if not isinstance(results, list) or not all(isinstance(item, dict) for item in results):
        raise AppError(502, "MCP 论文搜索返回了无效结果")
    return results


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
            return await session.call_tool(PAPER_SEARCH, arguments.model_dump())
