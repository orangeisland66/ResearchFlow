import uuid
from datetime import datetime, timezone

from langgraph.types import Command
from sqlalchemy import func, select, update

from app.agents.graph import build_graph, checkpointer
from app.core.database import session_factory
from app.core.exceptions import AppError
from app.models import AgentRun, TaskEvent


def owned_run(db, user_id, run_id):
    run = db.scalar(select(AgentRun).where(AgentRun.id == run_id, AgentRun.user_id == user_id))
    if run is None:
        raise AppError(404, "任务不存在")
    return run


def event(db, run_id, kind, data):
    sequence = (
        db.scalar(select(func.max(TaskEvent.sequence)).where(TaskEvent.run_id == run_id)) or 0
    ) + 1
    db.add(TaskEvent(run_id=run_id, sequence=sequence, kind=kind, data=data))
    db.commit()


def execute_task(run_id, resume=False):
    run_id = uuid.UUID(str(run_id))
    with session_factory()() as db:
        # CAS 保证队列重复投递不会并发执行同一任务。
        claimed = db.execute(
            update(AgentRun)
            .where(AgentRun.id == run_id, AgentRun.status == "pending")
            .values(
                status="running",
                started_at=datetime.now(timezone.utc),
                attempts=AgentRun.attempts + 1,
            )
        )
        db.commit()
        if not claimed.rowcount:
            return
        run = db.get(AgentRun, run_id)
        try:
            with checkpointer() as saver:

                def emit_progress(data):
                    with session_factory()() as event_db:
                        event(event_db, run_id, "progress", data)

                graph = build_graph(db, run, saver, emit_progress)
                config = {"configurable": {"thread_id": str(run_id)}, "recursion_limit": 30}
                snapshot = graph.get_state(config)
                payload = (
                    Command(resume=True)
                    if resume and snapshot.tasks and any(t.interrupts for t in snapshot.tasks)
                    else (None if snapshot.values else {"question": run.input["question"]})
                )
                for update_value in graph.stream(payload, config, stream_mode="updates"):
                    for node, data in update_value.items():
                        event(
                            db,
                            run_id,
                            node,
                            {"detail": "等待确认" if node == "__interrupt__" else "节点执行完成"},
                        )
                snapshot = graph.get_state(config)
                run.state = {
                    key: value
                    for key, value in snapshot.values.items()
                    if key not in {"evidence_pool", "vision_cache"}
                }
                run.status = "interrupted" if snapshot.next else "completed"
                run.error = None
                if run.status == "completed":
                    run.result = {
                        "report": run.state.get("report", ""),
                        "report_version": 2,
                        "sources": run.state.get("sources", []),
                        "evidence_selection": run.state.get("evidence_selection"),
                        "vision_review": run.state.get("vision_review"),
                        "verification": run.state.get("verification", {}),
                        "analysis_notes": run.state.get("analysis_notes", []),
                    }
                    run.finished_at = datetime.now(timezone.utc)
                db.commit()
                event(db, run_id, run.status, {"status": run.status})
        except Exception as exc:
            import logging

            logging.getLogger("researchflow").exception("Research task failed: %s", run_id)
            db.rollback()
            run = db.get(AgentRun, run_id)
            run.status = "failed"
            run.error = (
                exc.message
                if isinstance(exc, AppError)
                else "研究执行失败，可从检查点重试；详情请查看服务日志"
            )
            db.commit()
            event(db, run_id, "failed", {"message": run.error})
