import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import (
    current_user,
)
from app.models import Conversation
from app.repositories.conversation_repo import ConversationRepository
from app.schemas.chat import ConversationCreate
from app.schemas.common import ok

router = APIRouter()


@router.post("/conversations", tags=["Conversations"])
def create_conversation(
    body: ConversationCreate, user=Depends(current_user), db: Session = Depends(get_db)
):
    c = Conversation(user_id=user.id, title=body.title)
    db.add(c)
    db.commit()
    return ok({"id": str(c.id), "title": c.title})


@router.get("/conversations", tags=["Conversations"])
def conversations(user=Depends(current_user), db: Session = Depends(get_db)):
    return ok(
        [{"id": str(c.id), "title": c.title} for c in ConversationRepository(db, user.id).list()]
    )


@router.get("/conversations/{conversation_id}/messages", tags=["Conversations"])
def messages(conversation_id: uuid.UUID, user=Depends(current_user), db: Session = Depends(get_db)):
    return ok(
        [
            {"id": str(m.id), "role": m.role, "content": m.content, "metadata": m.metadata_json}
            for m in ConversationRepository(db, user.id).messages(conversation_id)
        ]
    )
