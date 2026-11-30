from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.models import Document


class DocumentRepository:
    def __init__(self, db: Session, user_id: uuid.UUID):
        self.db, self.user_id = db, user_id

    def get(self, document_id: uuid.UUID) -> Document:
        document = self.db.scalar(
            select(Document).where(Document.id == document_id, Document.user_id == self.user_id)
        )
        if document is None:
            raise AppError(404, "文档不存在")
        return document

    def by_hash(self, file_hash: str):
        return self.db.scalar(
            select(Document).where(
                Document.user_id == self.user_id, Document.file_hash == file_hash
            )
        )

    def list(self, offset=0, limit=50):
        return self.db.scalars(
            select(Document)
            .where(Document.user_id == self.user_id)
            .order_by(Document.created_at.desc(), Document.id)
            .offset(offset)
            .limit(limit)
        ).all()

    def validate_scope(self, ids: list[uuid.UUID] | None):
        # None 表示全部文档；空列表表示空范围，不能用 if ids 混淆。
        if ids is not None:
            for document_id in set(ids):
                self.get(document_id)
