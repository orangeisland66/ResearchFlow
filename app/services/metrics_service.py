from sqlalchemy import select

from app.core.config import get_settings
from app.models import AgentRun, ModelCall


def load_metrics(db, user_id):
    calls = db.scalars(
        select(ModelCall)
        .where(ModelCall.user_id == user_id)
        .order_by(ModelCall.created_at.desc())
        .limit(1000)
    ).all()
    statuses = db.scalars(
        select(AgentRun.status)
        .where(AgentRun.user_id == user_id)
        .order_by(AgentRun.created_at.desc())
        .limit(1000)
    ).all()
    completed = statuses.count("completed")
    failed = statuses.count("failed")
    return {
        "window": "最近1000次调用",
        "calls": len(calls),
        "input_tokens": sum(c.input_tokens for c in calls),
        "output_tokens": sum(c.output_tokens for c in calls),
        "latency_ms": sum(c.latency_ms for c in calls),
        "failures": sum(c.status != "completed" for c in calls),
        "provider": get_settings().llm_provider,
        # 这是执行成功率，不是研究结论正确率；等待和运行中的任务不计入分母。
        "task_execution": {
            "window": "最近1000个任务",
            "completed": completed,
            "failed": failed,
            "success_rate": completed / (completed + failed) if completed + failed else None,
        },
    }
