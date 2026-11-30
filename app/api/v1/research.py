import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, Query
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db, session_factory
from app.core.exceptions import AppError
from app.core.security import (
    current_user,
)
from app.models import AgentRun, TaskEvent
from app.repositories.conversation_repo import ConversationRepository
from app.repositories.document_repo import DocumentRepository
from app.schemas.common import ok
from app.schemas.research import ResearchRequest
from app.services.research_service import execute_task, owned_run
from app.utils.sse import sse

router = APIRouter()


def dispatch(background, run_id, resume=False):
    if get_settings().task_backend == "celery":
        from app.worker import research_task

        try:
            research_task.delay(str(run_id), resume)
        except Exception as exc:
            raise AppError(503, "任务已保存，但队列暂不可用，可稍后恢复任务") from exc
    else:
        background.add_task(execute_task, run_id, resume)


@router.post("/research/tasks", tags=["Research"])
def create_task(
    body: ResearchRequest,
    background: BackgroundTasks,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    ConversationRepository(db, user.id).get(body.conversation_id)
    DocumentRepository(db, user.id).validate_scope(body.document_ids)
    run = AgentRun(
        user_id=user.id, conversation_id=body.conversation_id, input=body.model_dump(mode="json")
    )
    db.add(run)
    db.commit()
    dispatch(background, run.id)
    return ok({"task_id": str(run.id), "status": "pending"})


@router.get("/research/tasks", tags=["Research"])
def task_list(user=Depends(current_user), db: Session = Depends(get_db)):
    return ok(
        [
            {"id": str(r.id), "status": r.status, "question": r.input["question"]}
            for r in db.scalars(
                select(AgentRun)
                .where(AgentRun.user_id == user.id)
                .order_by(AgentRun.created_at.desc())
                .limit(50)
            )
        ]
    )


@router.get("/research/tasks/{run_id}", tags=["Research"])
def task(run_id: uuid.UUID, user=Depends(current_user), db: Session = Depends(get_db)):
    r = owned_run(db, user.id, run_id)
    return ok(
        {
            "id": str(r.id),
            "question": r.input.get("question"),
            "created_at": r.created_at,
            "started_at": r.started_at,
            "finished_at": r.finished_at,
            "attempts": r.attempts,
            "status": r.status,
            "state": r.state,
            "result": r.result,
            "error": r.error,
        }
    )


@router.post("/research/tasks/{run_id}/resume", tags=["Research"])
def resume(
    run_id: uuid.UUID,
    background: BackgroundTasks,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    r = owned_run(db, user.id, run_id)
    if r.status not in ("failed", "interrupted", "pending"):
        raise AppError(409, "仅失败、等待确认或未派发任务可以恢复")
    # 提交前再次比较状态，避免并发恢复把 worker 的 running 状态覆盖回 pending。
    changed = db.execute(
        update(AgentRun)
        .where(AgentRun.id == run_id, AgentRun.user_id == user.id, AgentRun.status == r.status)
        .values(status="pending", error=None)
    )
    db.commit()
    if not changed.rowcount:
        raise AppError(409, "任务状态已变化，请刷新后重试")
    dispatch(background, run_id, True)
    return ok({"status": "pending"})


@router.get("/research/tasks/{run_id}/events", tags=["Research"])
def events(
    run_id: uuid.UUID,
    after: int = Query(0, ge=0),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    owned_run(db, user.id, run_id)
    return ok(
        [
            {"id": e.sequence, "kind": e.kind, "data": e.data}
            for e in db.scalars(
                select(TaskEvent)
                .where(TaskEvent.run_id == run_id, TaskEvent.sequence > after)
                .order_by(TaskEvent.sequence)
                .limit(200)
            )
        ]
    )


@router.get("/research/tasks/{run_id}/events/stream", tags=["Research"])
def event_stream(
    run_id: uuid.UUID,
    after: int = Query(0, ge=0),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    owned_run(db, user.id, run_id)
    import asyncio

    async def generate():
        cursor = after
        for _ in range(600):
            with session_factory()() as session:
                rows = session.scalars(
                    select(TaskEvent)
                    .where(TaskEvent.run_id == run_id, TaskEvent.sequence > cursor)
                    .order_by(TaskEvent.sequence)
                    .limit(200)
                ).all()
                status = session.get(AgentRun, run_id).status
                for e in rows:
                    cursor = e.sequence
                    yield sse(e.kind, e.data, cursor)
            if status in ("completed", "failed", "interrupted") and len(rows) < 200:
                yield sse("done", {"status": status})
                return
            yield ": heartbeat\n\n"
            await asyncio.sleep(1)

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/research/tasks/{run_id}/report", tags=["Research"])
def report(
    run_id: uuid.UUID,
    format: str = Query("markdown", pattern="^(markdown|pdf)$"),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    run = owned_run(db, user.id, run_id)
    if run.status != "completed":
        raise AppError(409, "报告尚未完成")
    text = run.result["report"]
    if format == "markdown":
        return Response(
            text,
            media_type="text/markdown",
            headers={"Content-Disposition": f'attachment; filename="report-{run_id}.md"'},
        )
    from app.utils.report_pdf import render_pdf

    return Response(
        render_pdf(
            text,
            {
                "title": run.input["question"],
                "created_at": run.created_at.isoformat(),
                "task_id": str(run.id),
                "sources": (run.state or {}).get("sources", []),
            },
        ),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="report-{run_id}.pdf"'},
    )
