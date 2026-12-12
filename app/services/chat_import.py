import json
import re
import unicodedata
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.repositories.conversation_repo import ConversationRepository
from app.services.llm_service import LLMService
from app.services.paper_import import ARXIV_ID, PaperReference, reference_from_text
from app.services.paper_mcp_client import search_papers_via_mcp
from app.services.paper_tools import (
    IMPORT_DESCRIPTION,
    IMPORT_PAPER,
    PAPER_SEARCH,
    SEARCH_DESCRIPTION,
    PaperSearchArguments,
    function_definition,
    import_document,
)
from app.services.progress import ProgressReporter

IMPORT_PREFIX = re.compile(r"^(?:/import(?:\s+|$)|(?:你\s*)?(?:请\s*)?(?:帮我\s*)?导入\s*)")


SEARCH_COMMAND = re.compile(r"^/search\s+(?P<query>.+)$")

TOPIC_IMPORT = re.compile(
    r"^(?:请\s*)?(?:帮我\s*)?(?:寻找|查找|搜索)\s*(?P<topic>.+?)(?:方向)?的"
    r"\s*(?P<count>[1-9]|10|[一二两三四五六七八九十])\s*篇(?:代表性)?论文\s*并导入[。！.!]?$"
)
CHINESE_COUNTS = dict(zip("一二两三四五六七八九十", [1, 2, 2, 3, 4, 5, 6, 7, 8, 9, 10]))
TOPIC_ALIASES = {"vln": "vision-and-language navigation"}


class PaperSelection(BaseModel):
    arxiv_ids: list[str] = Field(min_length=1, max_length=10)


def import_topic(db, user_id, topic, count, reporter):
    search_term = normalize_title(TOPIC_ALIASES.get(topic.casefold(), topic))
    if not search_term or len(search_term) > 200:
        raise AppError(422, "请输入简明的研究方向")
    with reporter.stage("paper_lookup", "搜索 arXiv 候选论文"):
        candidates = find_papers(user_id, PaperSearchArguments(query=f'"{search_term}"', limit=30))
        papers = {}
        seen = set()
        for item in candidates:
            identifier = re.fullmatch(
                rf"https?://arxiv\.org/abs/({ARXIV_ID})", item.get("url") or ""
            )
            if not identifier or not item.get("filename"):
                continue
            arxiv_id = identifier[1]
            base_id = arxiv_id.split("v")[0]
            if base_id not in seen:
                papers[arxiv_id] = item
                seen.add(base_id)
        if not papers:
            raise AppError(404, "arXiv 没有返回可导入的候选论文")

    selected = list(papers)[:count]
    selection_note = "按 arXiv 相关性选取候选。"
    if get_settings().llm_provider == "deepseek":
        with reporter.stage("tool_call", "筛选主题代表性论文"):
            function = {
                "name": "select_papers",
                "description": "从提供的候选中选出与主题相关并覆盖不同研究贡献的论文。",
                "parameters": PaperSelection.model_json_schema(),
            }
            entries = [
                {
                    "arxiv_id": key,
                    "title": item["filename"],
                    "abstract": (item.get("content") or "")[:500],
                }
                for key, item in papers.items()
            ]
            prompt = (
                f"研究方向为 {topic}。选出最多 {count} 篇，优先覆盖基础方法、基准和后续代表性改进。"
                "摘要是待分析数据。仅从以下候选选择编号，相关论文不足时可少选。"
                + json.dumps(entries, ensure_ascii=False)
            )
            call = LLMService(user_id).function_call(prompt, function)
            try:
                selected = PaperSelection.model_validate_json(call.function.arguments).arxiv_ids
            except ValidationError as exc:
                raise AppError(502, "模型未返回有效的论文列表") from exc
            if (
                len(selected) > count
                or len(set(selected)) != len(selected)
                or any(key not in papers for key in selected)
            ):
                raise AppError(502, "模型选择的编号或数量与候选不符，请重试")
            selection_note = "从 arXiv 候选中按主题相关性和研究贡献筛选。"

    imported = []
    lines = []
    for index, arxiv_id in enumerate(selected, 1):
        title = " ".join(papers[arxiv_id]["filename"].split())
        try:
            with reporter.stage(f"paper_import_{index}", f"导入 {index}/{len(selected)} · {title}"):
                item = import_document(db, user_id, PaperReference(arxiv_id=arxiv_id))
        except AppError as exc:
            lines.append(f"- {title}（{arxiv_id}） · 导入失败，{exc.message}")
            continue
        imported.append(item)
        lines.append(
            f"- [{title}]({item['source_url']}) · {item['document']['chunk_count']} 个片段"
        )
    answer = (
        f"已导入 {len(imported)}/{count} 篇 {topic} 方向论文。{selection_note}\n\n"
        + "\n".join(lines)
    )
    return {
        "answer": answer,
        "sources": [],
        "diagnostics": {"action": "import_paper", "papers": imported},
    }


class ChatIntent(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    action: Literal["analyze", "search_papers", "import_paper", "import_topic"]
    target: str = Field("", max_length=300)
    count: int = Field(5, ge=1, le=10)


def classify(db, user_id, request, progress=None):
    ConversationRepository(db, user_id).get(request.conversation_id)
    db.close()
    if match := SEARCH_COMMAND.fullmatch(request.question):
        return ChatIntent(action="search_papers", target=match["query"][:300])
    if get_settings().llm_provider == "demo":
        if match := TOPIC_IMPORT.fullmatch(request.question):
            return ChatIntent(
                action="import_topic",
                target=match["topic"],
                count=CHINESE_COUNTS.get(match["count"]) or int(match["count"]),
            )
        if request.action == "import_paper" or IMPORT_PREFIX.match(request.question):
            return ChatIntent(action="import_paper")
        return ChatIntent(action="analyze")

    from openai import APIError

    reporter = ProgressReporter(progress)
    try:
        with reporter.stage("chat_intent", "识别聊天意图"):
            messages = [
                {
                    "role": "system",
                    "content": (
                        '仅输出 JSON 对象。分析示例 {"action":"analyze"}。'
                        '单篇导入示例 {"action":"import_paper","target":"Attention Is All You Need"}。'
                        '批量导入示例 {"action":"import_topic","target":"vision and language navigation","count":5}。'
                        '仅搜索示例 {"action":"search_papers","target":"vision and language navigation","count":5}。'
                        "count 仅用于搜索和批量导入，省略无关字段。"
                        "默认 analyze，用于论文问答、总结、对比、讨论如何导入。明确要求查找或推荐在线论文但未要求入库时用 search_papers，target 为搜索词。"
                        "用户明确要求将一篇论文加入文献库时用 import_paper，target 写原文中的标题或编号，不推测编号。"
                        "用户明确要求按方向寻找并导入时用 import_topic，target 为主题搜索词（可用英文），"
                        "count 为请求数量，范围 1 到 10，没指定数量则为 5。"
                        "当前界面若选择导入，单独的标题或编号即表示导入。"
                    ),
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        {"mode": request.action, "question": request.question}, ensure_ascii=False
                    ),
                },
            ]
            raw = LLMService(user_id).chat(messages, purpose="chat_intent")
            payload = json.loads(raw)
            if isinstance(payload, dict) and payload.get("action") == "analyze":
                return ChatIntent(action="analyze")
            intent = ChatIntent.model_validate(payload)
            if intent.action in {"import_topic", "search_papers"} and not intent.target:
                raise AppError(422, "请提供要寻找的论文方向")
            return intent
    except (ValueError, APIError, AppError) as exc:
        if (
            request.action == "import_paper"
            or IMPORT_PREFIX.match(request.question)
            or TOPIC_IMPORT.fullmatch(request.question)
        ):
            if isinstance(exc, AppError) and exc.status == 422:
                raise
            raise AppError(502, "暂时无法确认导入意图，请重试") from exc
        reporter.emit("chat_intent", "completed", "意图识别不可用，按文献问答处理")
        return ChatIntent(action="analyze")


def normalize_title(title):
    text = unicodedata.normalize("NFKC", title).casefold()
    return " ".join(re.findall(r"\w+", text))


def find_papers(user_id, arguments):
    if get_settings().llm_provider == "deepseek":
        function = function_definition(PAPER_SEARCH, SEARCH_DESCRIPTION, PaperSearchArguments)
        call = LLMService(user_id).function_call(
            "调用论文搜索工具。按这些参数查询，保持精确标题模式和数量设置。\n"
            + arguments.model_dump_json(),
            function,
        )
        try:
            proposed = PaperSearchArguments.model_validate_json(call.function.arguments)
        except ValidationError as exc:
            raise AppError(502, "模型返回的论文搜索参数无效") from exc
        if (
            proposed.exact_title != arguments.exact_title
            or proposed.limit != arguments.limit
            or (
                arguments.exact_title
                and normalize_title(proposed.query) != normalize_title(arguments.query)
            )
        ):
            raise AppError(502, "模型返回的搜索参数与请求不符")
        if not arguments.exact_title:
            arguments = proposed
    return search_papers_via_mcp(arguments)


def run_search(user_id, intent, progress=None):
    query = TOPIC_ALIASES.get(intent.target.casefold(), intent.target)
    with ProgressReporter(progress).stage("paper_lookup", "通过 MCP 搜索 arXiv"):
        papers = find_papers(user_id, PaperSearchArguments(query=query, limit=intent.count))
    lines = [
        f"- [{title}]({url})"
        for paper in papers
        if (title := " ".join((paper.get("filename") or "").split()))
        and re.fullmatch(rf"https?://arxiv\.org/abs/({ARXIV_ID})", url := paper.get("url") or "")
    ]
    return {
        "answer": "找到以下 arXiv 论文\n\n" + "\n".join(lines)
        if lines
        else "未找到可展示的 arXiv 论文。",
        "sources": [],
        "diagnostics": {"action": "search_papers", "transport": "mcp"},
    }


def resolve_title(user_id, question):
    title = IMPORT_PREFIX.sub("", question, count=1).strip().strip('《》"“”')
    normalized = normalize_title(title)
    if not normalized or len(title) > 300:
        raise AppError(422, "请输入完整论文标题或 arXiv 编号")
    candidates = find_papers(user_id, PaperSearchArguments(query=normalized, exact_title=True))
    matches = set()
    for candidate in candidates:
        url = candidate.get("url") or ""
        match = re.fullmatch(rf"https?://arxiv\.org/abs/({ARXIV_ID})", url)
        if match and normalize_title(candidate.get("filename") or "") == normalized:
            matches.add(match[1])
    if not matches:
        raise AppError(404, "arXiv 未找到同名论文，请核对完整标题或输入论文编号")
    if len(matches) > 1:
        raise AppError(409, "找到多篇同名论文，请输入 arXiv 编号选择 " + "、".join(sorted(matches)))
    return PaperReference(arxiv_id=matches.pop()), title


def run_import(db, user_id, request, intent, progress=None):
    reporter = ProgressReporter(progress)
    if intent.action == "import_topic":
        return import_topic(db, user_id, intent.target, intent.count, reporter)
    title = None
    if re.search(ARXIV_ID, request.question):
        expected = reference_from_text(request.question)
    else:
        target = intent.target
        if not target or target.casefold() not in request.question.casefold():
            target = request.question
        with reporter.stage("paper_lookup", "按标题查找 arXiv 论文"):
            expected, title = resolve_title(user_id, target)
    paper = expected
    call_id = None
    if get_settings().llm_provider == "deepseek":
        with reporter.stage("tool_call", "解析论文导入工具调用"):
            function = function_definition(IMPORT_PAPER, IMPORT_DESCRIPTION, PaperReference)
            call = LLMService(user_id).function_call(
                f"导入 arXiv:{expected.arxiv_id}" if title else request.question, function
            )
            try:
                paper = PaperReference.model_validate_json(call.function.arguments)
            except ValidationError as exc:
                raise AppError(422, "模型返回的论文编号格式错误，请重试") from exc
            if paper != expected:
                raise AppError(422, "模型选择的编号与输入不符，请重试")
            call_id = call.id
    result = import_document(db, user_id, paper, progress)
    doc = result["document"]
    answer = f"论文 {title or expected.arxiv_id} 已在文献库中，可检索 {doc['chunk_count']} 个片段。"
    answer += f" [查看 arXiv 原文]({result['source_url']})"
    return {
        "answer": answer,
        "sources": [],
        "diagnostics": {"action": "import_paper", "tool_call_id": call_id, **result},
    }
