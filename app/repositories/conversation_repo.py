import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.models import Conversation, Message


class ConversationRepository:
    def __init__(self, db: Session, user_id: uuid.UUID):
        self.db, self.user_id = db, user_id

    def get(self, conversation_id: uuid.UUID):
        conversation = self.db.scalar(
            select(Conversation).where(
                Conversation.id == conversation_id, Conversation.user_id == self.user_id
            )
        )
        if conversation is None:
            raise AppError(404, "会话不存在")
        return conversation

    def list(self, offset=0, limit=50):
        return self.db.scalars(
            select(Conversation)
            .where(Conversation.user_id == self.user_id)
            .order_by(Conversation.created_at.desc(), Conversation.id)
            .offset(offset)
            .limit(limit)
        ).all()

    def messages(self, conversation_id: uuid.UUID, limit=100, offset=0):
        self.get(conversation_id)
        return self.db.scalars(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at, Message.id)
            .offset(offset)
            .limit(limit)
        ).all()

    def recent(self, conversation_id: uuid.UUID, limit=12):
        self.get(conversation_id)
        rows = self.db.scalars(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(limit)
        ).all()
        return list(reversed(rows))
