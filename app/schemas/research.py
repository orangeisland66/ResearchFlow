from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.schemas.chat import ChatRequest


class ResearchRequest(ChatRequest):
    require_approval: bool = False
    external_search: bool = False


class ToolArguments(BaseModel):
    query: str = Field(min_length=1, max_length=1000)


class ToolCall(BaseModel):
    name: Literal["knowledge_search", "paper_search"]
    arguments: ToolArguments


class Plan(BaseModel):
    steps: list[str] = Field(min_length=1, max_length=6)
    tools: list[ToolCall] = Field(min_length=1, max_length=6)


class ReportAnalysis(BaseModel):
    """模型只提供内容，章节和版式由代码确定。"""

    summary: str = Field(min_length=1, max_length=12000)
    findings: list[Annotated[str, Field(min_length=1, max_length=12000)]] = Field(
        min_length=1, max_length=8
    )
    comparison: str = Field(min_length=1, max_length=16000)
