import time

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db, session_factory
from app.core.security import current_user
from app.repositories.conversation_repo import ConversationRepository
from app.schemas.chat import ChatRequest
from app.schemas.common import ok
from app.services import chat_import, chat_service
from app.services.llm_service import LLMService
from app.services.stream_service import event_response

router = APIRouter()


@router.post("/chat", tags=["RAG"])
def chat(body: ChatRequest, user=Depends(current_user), db: Session = Depends(get_db)):
    return ok(chat_service.answer(db, user.id, body))


@router.post("/chat/stream", tags=["RAG"])
def stream_chat(body: ChatRequest, user=Depends(current_user), db: Session = Depends(get_db)):
    ConversationRepository(db, user.id).get(body.conversation_id)
    user_id = user.id
    db.close()

    def work(emit):
        with session_factory()() as session:

            def progress(data):
                emit("progress", data)

            intent = chat_import.classify(session, user_id, body, progress)
            if intent.action != "analyze":
                result = chat_service.paper_tool_turn(session, user_id, body, intent, progress)
                if intent.action != "search_papers":
                    emit("paper_imported", result["diagnostics"])
                emit("token", {"text": result["answer"]})
                emit("done", result)
                return
            prompts, sources, diagnostics = chat_service.prepare_result(
                session, user_id, body, lambda data: emit("progress", data)
            )
            emit("sources", sources)
            emit("diagnostics", diagnostics)
            emit(
                "progress",
                {
                    "stage": "generating",
                    "status": "running",
                    "message": "正在根据证据生成回答",
                    "elapsed_ms": 0,
                },
            )
            generation_started = time.perf_counter()
            tokens = (
                LLMService(user_id).stream(prompts)
                if sources
                else iter([diagnostics.get("message", "当前策略未召回证据。")])
            )
            answer = ""
            try:
                for token in tokens:
                    answer += token
                    emit("token", {"text": token})
            finally:
                if hasattr(tokens, "close"):
                    tokens.close()
            chat_service.save_turn(session, body, answer, sources, diagnostics)
            emit(
                "progress",
                {
                    "stage": "generating",
                    "status": "completed",
                    "message": "回答已保存",
                    "duration_ms": round((time.perf_counter() - generation_started) * 1000),
                    "elapsed_ms": 0,
                },
            )
            emit("done", {"answer": answer, "diagnostics": diagnostics})

    return event_response(work)
