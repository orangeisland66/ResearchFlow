import uuid
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class SearchRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    document_ids: list[uuid.UUID] | None = Field(None, max_length=50)
    top_k: int = Field(5, ge=1, le=20)
    top_k_mode: Literal["fixed", "auto"] = "fixed"
    mode: Literal["dense", "bm25", "hybrid"] = "hybrid"
    rerank: bool = True
    rerank_candidates: int = Field(20, ge=5, le=100)
    expand_query: bool = True

    @field_validator("question")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("问题不能为空")
        return value.strip()


class ChatRequest(SearchRequest):
    action: Literal["ask", "import_paper"] = "ask"
    conversation_id: uuid.UUID


class ConversationCreate(BaseModel):
    title: str = Field("新对话", min_length=1, max_length=255)
