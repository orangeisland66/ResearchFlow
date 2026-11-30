"""只整理模型的结构偏差，不补写事实，也不为排版再调用模型。"""

import json

from app.core.exceptions import AppError
from app.schemas.research import ReportAnalysis

MISSING_COMPARISON = "本次模型分析未提供方法与实验对比；不能据此判断方法优劣，需结合论文原文补充。"


def parse_analysis(raw: str) -> tuple[ReportAnalysis, list[str]]:
    if len(raw) > 128000:
        raise AppError(502, "分析结果超过可处理长度，请缩小问题后重试")
    value = raw.strip()
    notes = []
    # 部分兼容模型会给完整 JSON 加代码围栏；不从混杂正文中猜测 JSON 边界。
    if value.startswith("```json\n") and value.endswith("```"):
        value = value[len("```json\n") : -3].strip()
        notes.append("已移除分析 JSON 的代码围栏。")
    try:
        data = json.loads(value)
    except json.JSONDecodeError as exc:
        raise AppError(502, "分析节点未返回有效 JSON，已保留检索检查点，可重试分析") from exc
    if isinstance(data, dict):
        findings = data.get("findings")
        if (
            isinstance(findings, list)
            and len(findings) > 8
            and all(isinstance(item, str) and item.strip() for item in findings)
        ):
            # 保留所有内容与引用；仅合并展示条目，禁止静默丢弃第 9 条以后的结论。
            data["findings"] = [*findings[:7], "； ".join(findings[7:])]
            notes.append(
                f"模型返回 {len(findings)} 条发现，超出 8 条展示上限；末尾条目已合并，全部内容与引用保留。"
            )
        comparison = data.get("comparison")
        if comparison is None or (isinstance(comparison, str) and not comparison.strip()):
            data["comparison"] = MISSING_COMPARISON
            notes.append("模型未提供方法与实验对比，已明确标注缺失，未补造结论。")
    return ReportAnalysis.model_validate(data), notes
