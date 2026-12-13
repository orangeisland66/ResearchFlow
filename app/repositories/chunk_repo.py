import uuid

from pgvector.sqlalchemy import Vector
from sqlalchemy import cast, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.models import Document, DocumentChunk


class ChunkRepository:
    """所有检索都从同一个带归属过滤的查询开始，防止检索绕过权限。"""

    def __init__(self, db: Session, user_id: uuid.UUID, document_ids=None):
        self.db = db
        self.statement = (
            select(DocumentChunk, Document.filename)
            .join(Document)
            .where(Document.user_id == user_id, Document.status == "completed")
        )
        if document_ids is not None:
            self.statement = self.statement.where(Document.id.in_(document_ids))

    def corpus(self, limit: int):
        return self.db.execute(
            self.statement.order_by(DocumentChunk.document_id, DocumentChunk.chunk_index).limit(
                limit
            )
        ).all()

    def visual_candidates(self):
        return self.db.execute(
            self.statement.where(
                DocumentChunk.metadata_json["evidence_type"].as_string().in_(("table", "figure"))
            ).order_by(DocumentChunk.document_id, DocumentChunk.chunk_index)
        ).all()

    def model_identities(self):
        statement = self.statement.with_only_columns(
            Document.embedding_model, maintain_column_froms=True
        ).distinct()
        return self.db.scalars(statement).all()

    def dense(self, vector: list[float], model: str, limit: int):
        # SQLite 使用 JSON 保存向量；显式 cast 让 PG 查询取得 Vector 比较器。
        distance = cast(DocumentChunk.embedding, Vector(1024)).cosine_distance(vector)
        return self.db.execute(
            self.statement.where(Document.embedding_model == model).order_by(distance).limit(limit)
        ).all()

    def page(self, document_id: uuid.UUID, offset: int, limit: int):
        return self.db.execute(
            self.statement.where(DocumentChunk.document_id == document_id)
            .order_by(DocumentChunk.chunk_index)
            .offset(offset)
            .limit(limit)
        ).all()

    def context(self, document_id: uuid.UUID, chunk_id: uuid.UUID, radius: int):
        anchor = self.db.execute(
            self.statement.where(
                DocumentChunk.document_id == document_id, DocumentChunk.id == chunk_id
            )
        ).first()
        if anchor is None:
            raise AppError(404, "证据片段不存在，可能已重建索引，请重新检索")
        index = anchor[0].chunk_index
        return self.db.execute(
            self.statement.where(
                DocumentChunk.document_id == document_id,
                DocumentChunk.chunk_index.between(max(0, index - radius), index + radius),
            ).order_by(DocumentChunk.chunk_index)
        ).all()
