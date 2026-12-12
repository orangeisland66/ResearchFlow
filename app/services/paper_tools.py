"""论文工具的参数契约和执行入口，供聊天、HTTP 与 MCP 共用。"""

from pydantic import BaseModel, ConfigDict, Field

from app.agents.tools.paper_search import paper_search
from app.services.paper_import import PaperReference, import_paper

PAPER_SEARCH = "paper_search"
SEARCH_RATE_LIMITED = "arXiv 限制了请求频率，请稍后重试"
IMPORT_PAPER = "import_paper"
SEARCH_DESCRIPTION = "在 arXiv 搜索论文，返回标题、摘要和来源。"
IMPORT_DESCRIPTION = "将指定编号的 arXiv 论文导入当前账户，返回索引状态和来源。"


class PaperSearchArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    query: str = Field(min_length=1, max_length=1000)
    limit: int = Field(5, ge=1, le=30)
    exact_title: bool = False


def function_definition(name, description, arguments):
    return {"name": name, "description": description, "parameters": arguments.model_json_schema()}


def search_papers(arguments: PaperSearchArguments):
    return paper_search(arguments.query, exact_title=arguments.exact_title, limit=arguments.limit)


def import_document(db, user_id, arguments: PaperReference, progress=None):
    return import_paper(db, user_id, arguments, progress)
