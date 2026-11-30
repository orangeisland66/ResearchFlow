"""一次受校验的查询扩展；原问题保留，失败也不改变用户选择的检索策略。"""

import logging
import time

from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.services.llm_service import LLMService


class ExpandedQueries(BaseModel):
    queries: list[str] = Field(min_length=1, max_length=2)


def expand_query(question, user_id, enabled=False, run_id=None):
    result = {"queries": [question], "warnings": [], "model_calls": 0, "elapsed_ms": 0}
    if not enabled:
        return result
    started = time.perf_counter()
    if get_settings().llm_provider == "demo":
        result["warnings"].append("离线模式不调用模型改写，已使用原始问题。")
    else:
        result["model_calls"] = 1
        try:
            raw = LLMService(user_id, run_id).chat(
                [
                    {
                        "role": "system",
                        "content": '提取科研检索用的中英文关键词。只输出 JSON 对象，示例 {"queries":["medical image reconstruction limitations","医学影像 重建 局限"]}。queries 数组必须只有两个字符串：一个英文查询字符串，一个中文查询字符串。多个关键词用空格组合在一个字符串中，不得每个关键词各占一个数组元素。每个字符串不超过1000字符。保留具体模型名和缩写，不回答问题，不输出代码围栏。',
                    },
                    {"role": "user", "content": question},
                ],
                "query_expansion",
            )
            expanded = ExpandedQueries.model_validate_json(raw)
            for value in expanded.queries:
                value = value.strip()
                if not value or len(value) > 1000:
                    raise ValueError("Invalid expanded query")
                if value.casefold() not in {q.casefold() for q in result["queries"]}:
                    result["queries"].append(value)
        except Exception as exc:
            logging.getLogger("researchflow").warning(
                "query_expansion_failed type=%s", type(exc).__name__
            )
            result["queries"] = [question]
            result["warnings"].append("查询扩展未成功，已保留原始问题；可手动修改关键词。")
    result["elapsed_ms"] = round((time.perf_counter() - started) * 1000)
    return result
