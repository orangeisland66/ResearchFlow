import hashlib
import logging
import uuid
from pathlib import Path

from sqlalchemy import delete, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.models import Document, DocumentChunk
from app.repositories.document_repo import DocumentRepository
from app.services.embedding_service import get_embedding
from app.services.vision_service import enrich_index
from app.utils.chunk_search_text import SEARCH_CONTEXT_VERSION, chunk_search_text
from app.utils.paper_chunker import CHUNKER_VERSION, chunk_paper
from app.utils.pdf_evidence import evidence_content, extract_evidence
from app.utils.pdf_parser import PARSER_VERSION, parse_pdf

logger = logging.getLogger("researchflow.documents")


class DocumentService:
    def __init__(self, db: Session, user_id: uuid.UUID):
        self.db, self.user_id = db, user_id
        self.repo = DocumentRepository(db, user_id)
        self.settings = get_settings()

    def upload(self, filename: str, content: bytes) -> Document:
        if not filename.lower().endswith(".pdf") or not content.startswith(b"%PDF-"):
            raise AppError(415, "文件扩展名和内容必须为 PDF")
        if len(content) > self.settings.max_file_size:
            raise AppError(413, "文件过大")
        file_hash = hashlib.sha256(content).hexdigest()
        existing = self.repo.by_hash(file_hash)
        if existing is not None:
            if existing.status != "failed":
                return existing
            document_id = existing.id
            claimed = self.db.execute(
                update(Document)
                .where(Document.id == document_id, Document.status == "failed")
                .values(status="processing", error=None)
            ).rowcount
            self.db.commit()
            document = self.repo.get(document_id)
            if not claimed:
                return document
            path = Path(document.file_path)
            self.db.commit()
        else:
            document_id = uuid.uuid4()
            directory = self.settings.upload_dir.resolve()
            directory.mkdir(parents=True, exist_ok=True)
            path = directory / f"{document_id}.pdf"
            # 实际存储路径使用服务端 UUID。
            filename = Path(filename.replace("\\", "/")).name[:255] or "paper.pdf"
            document = Document(
                id=document_id,
                user_id=self.user_id,
                filename=filename,
                file_path=str(path),
                file_hash=file_hash,
                status="processing",
                embedding_model="pending",
            )
            self.db.add(document)
            try:
                self.db.commit()
            except IntegrityError:
                self.db.rollback()
                existing = self.repo.by_hash(file_hash)
                if existing is None:
                    raise
                return existing
        try:
            path.write_bytes(content)
            self._index(document)
        except Exception as exc:
            self.db.rollback()
            document = self.repo.get(document_id)
            document.status = "failed"
            document.error = (
                exc.message if isinstance(exc, AppError) else "解析或向量化失败，请检查服务日志"
            )
            self.db.commit()
            path.unlink(missing_ok=True)
            if isinstance(exc, AppError):
                raise
            logger.exception("Document indexing failed: %s", document_id)
            raise AppError(502, "文档向量化失败，失败记录已保留") from exc
        return document

    def _index(self, document: Document):
        pages = parse_pdf(document.file_path, self.settings.max_pdf_pages, allow_empty=True)
        evidence = extract_evidence(document.file_path, self.settings.max_pdf_pages)
        if not (pages or evidence):
            raise AppError(422, "PDF 无可提取文本或图表，扫描件需要先进行 OCR")
        enrich_index(document.file_path, evidence, self.settings)
        embedding = get_embedding()
        warnings_by_page = {page.number: page.warnings for page in pages}
        chunks = []
        for chunk in chunk_paper(pages, self.settings.chunk_size, self.settings.chunk_overlap):
            chunks.append(
                DocumentChunk(
                    document_id=document.id,
                    chunk_index=len(chunks),
                    content=chunk.content,
                    section=chunk.section_path[-1][:100] if chunk.section_path else None,
                    metadata_json={
                        "evidence_type": "text",
                        "page": chunk.page,
                        "page_end": chunk.page_end,
                        "section_path": list(chunk.section_path),
                        "paper_title": chunk.paper_title,
                        "parser_version": PARSER_VERSION,
                        "chunker_version": CHUNKER_VERSION,
                        "search_context_version": SEARCH_CONTEXT_VERSION,
                        "extraction_warnings": list(
                            dict.fromkeys(
                                warning
                                for number in range(chunk.page, chunk.page_end + 1)
                                for warning in warnings_by_page.get(number, [])
                            )
                        ),
                    },
                )
            )
        for item in evidence:
            chunks.append(
                DocumentChunk(
                    document_id=document.id,
                    chunk_index=len(chunks),
                    content=evidence_content(item),
                    section=item["evidence_label"],
                    metadata_json=item,
                )
            )
        # 分批调用模型，避免一次性占用过多推理内存。
        for start in range(0, len(chunks), 32):
            batch = chunks[start : start + 32]
            for chunk, vector in zip(
                batch,
                embedding.encode([chunk_search_text(c.content, c.metadata_json) for c in batch]),
                strict=True,
            ):
                chunk.embedding = vector
        self.db.add_all(chunks)
        document.chunk_count = len(chunks)
        document.embedding_model = embedding.identity
        document.status, document.error = "completed", None
        self.db.commit()

    def delete(self, document_id: uuid.UUID):
        document = self.repo.get(document_id)
        path = Path(document.file_path)
        self.db.delete(document)
        self.db.commit()
        path.unlink(missing_ok=True)

    def reindex(self, document_id: uuid.UUID):
        document = self.repo.get(document_id)
        if not Path(document.file_path).is_file():
            raise AppError(409, "原文件已不存在，请删除失败记录后重新上传")
        # 旧索引与新索引在同一事务替换，失败时保留旧索引。
        self.db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document_id))
        try:
            self._index(document)
        except Exception:
            self.db.rollback()
            raise
        return document
