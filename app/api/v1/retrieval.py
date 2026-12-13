from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db, session_factory
from app.core.exceptions import AppError
from app.core.security import current_user
from app.repositories.document_repo import DocumentRepository
from app.schemas.chat import SearchRequest
from app.schemas.common import ok
from app.services.query_service import expand_query
from app.services.retrieval_service import retrieve
from app.services.stream_service import event_response

router = APIRouter()


@router.post("/retrieval/search", tags=["RAG"])
def retrieval(body: SearchRequest, user=Depends(current_user), db: Session = Depends(get_db)):
    result = retrieve(db, user.id, body)
    response = ok(result.sources)
    if "top_k_mode" in body.model_fields_set:
        response["diagnostics"] = result.diagnostics
    return response


def start_search(body, user_id, compare=False):
    def work(emit):
        with session_factory()() as db:
            DocumentRepository(db, user_id).validate_scope(body.document_ids)
            emit(
                "progress",
                {
                    "stage": "query_expansion",
                    "status": "running",
                    "message": "准备检索查询",
                    "elapsed_ms": 0,
                },
            )
            expansion = expand_query(body.question, user_id, body.expand_query)
            emit(
                "progress",
                {
                    "stage": "query_expansion",
                    "status": "completed",
                    "message": "检索查询已准备",
                    "elapsed_ms": expansion["elapsed_ms"],
                    "duration_ms": expansion["elapsed_ms"],
                },
            )
            if compare:
                result = {}
                for mode in ("dense", "bm25", "hybrid"):

                    def progress(data):
                        emit("progress", {**data, "mode": mode})

                    try:
                        value = retrieve(
                            db, user_id, body.model_copy(update={"mode": mode}), progress, expansion
                        )
                        result[mode] = {"sources": value.sources, "diagnostics": value.diagnostics}
                    except AppError as exc:
                        result[mode] = {
                            "sources": [],
                            "diagnostics": {
                                "mode": mode,
                                "queries": expansion["queries"],
                                "expansion": expansion,
                                "candidate_counts": {},
                                "timings": {},
                                "warnings": [],
                                "message": exc.message,
                                "error_code": exc.status,
                                "reranker_applied": False,
                            },
                        }

                emit("done", {"comparison": result})
            else:
                value = retrieve(db, user_id, body, lambda data: emit("progress", data), expansion)
                emit("sources", value.sources)
                emit("diagnostics", value.diagnostics)
                emit("done", {"sources": value.sources, "diagnostics": value.diagnostics})

    return event_response(work)


@router.post("/retrieval/search/stream", tags=["RAG"])
def retrieval_stream(
    body: SearchRequest, user=Depends(current_user), db: Session = Depends(get_db)
):
    DocumentRepository(db, user.id).validate_scope(body.document_ids)
    return start_search(body, user.id)


@router.post("/retrieval/compare/stream", tags=["RAG"])
def comparison_stream(
    body: SearchRequest, user=Depends(current_user), db: Session = Depends(get_db)
):
    DocumentRepository(db, user.id).validate_scope(body.document_ids)
    return start_search(body, user.id, True)
