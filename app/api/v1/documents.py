import uuid
from pathlib import Path
from xml.etree.ElementTree import ParseError

import httpx
import pymupdf
from defusedxml.common import DefusedXmlException
from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.exceptions import AppError
from app.core.security import (
    current_user,
)
from app.repositories.chunk_repo import ChunkRepository
from app.repositories.document_repo import DocumentRepository
from app.schemas.common import ok
from app.schemas.document import DocumentOut
from app.services.document_service import DocumentService
from app.services.paper_import import PaperReference
from app.services.paper_tools import PaperSearchArguments, import_document, search_papers
from app.utils.pdf_evidence import render_crop

router = APIRouter()


@router.post("/documents/upload", tags=["Documents"])
def upload(file: UploadFile = File(...), user=Depends(current_user), db: Session = Depends(get_db)):
    # 同步路由由 FastAPI 线程池执行；数据库与 PDF 处理位于同一线程。
    try:
        content = file.file.read(get_settings().max_file_size + 1)
        document = DocumentService(db, user.id).upload(file.filename or "", content)
        return ok(DocumentOut.model_validate(document).model_dump())
    finally:
        file.file.close()


@router.get("/documents", tags=["Documents"])
def documents(
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    return ok(
        [
            DocumentOut.model_validate(d).model_dump()
            for d in DocumentRepository(db, user.id).list(offset, limit)
        ]
    )


@router.get("/documents/{document_id}", tags=["Documents"])
def document(document_id: uuid.UUID, user=Depends(current_user), db: Session = Depends(get_db)):
    return ok(
        DocumentOut.model_validate(DocumentRepository(db, user.id).get(document_id)).model_dump()
    )


@router.get("/documents/{document_id}/chunks", tags=["Documents"])
def chunks(
    document_id: uuid.UUID,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    DocumentRepository(db, user.id).get(document_id)
    return ok(
        [
            {
                "id": str(c.id),
                "chunk_index": c.chunk_index,
                "content": c.content,
                "metadata": c.metadata_json,
            }
            for c, _ in ChunkRepository(db, user.id).page(document_id, offset, limit)
        ]
    )


@router.get("/documents/{document_id}/file", tags=["Documents"])
def download(document_id: uuid.UUID, user=Depends(current_user), db: Session = Depends(get_db)):
    d = DocumentRepository(db, user.id).get(document_id)
    if not Path(d.file_path).is_file():
        raise AppError(404, "文件不存在")
    return FileResponse(d.file_path, filename=d.filename, media_type="application/pdf")


@router.get("/documents/{document_id}/chunks/{chunk_id}/crop", tags=["Documents"])
def evidence_crop(
    document_id: uuid.UUID,
    chunk_id: uuid.UUID,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    document = DocumentRepository(db, user.id).get(document_id)
    chunk, _ = ChunkRepository(db, user.id).context(document_id, chunk_id, 0)[0]
    if not chunk.metadata_json.get("crop_box"):
        raise AppError(404, "证据没有裁剪图")
    try:
        png = render_crop(document.file_path, chunk.metadata_json)
    except (pymupdf.FileDataError, OSError, RuntimeError, ValueError, IndexError) as exc:
        raise AppError(404, "证据裁剪不可用") from exc
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, no-store"})


@router.get("/documents/{document_id}/chunks/{chunk_id}/context", tags=["Documents"])
def chunk_context(
    document_id: uuid.UUID,
    chunk_id: uuid.UUID,
    radius: int = Query(1, ge=0, le=2),
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    document = DocumentRepository(db, user.id).get(document_id)
    rows = ChunkRepository(db, user.id).context(document_id, chunk_id, radius)
    return ok(
        {
            "document_id": str(document.id),
            "filename": document.filename,
            "anchor_id": str(chunk_id),
            "chunks": [
                {
                    "id": str(c.id),
                    "chunk_index": c.chunk_index,
                    "content": c.content,
                    "page": c.metadata_json.get("page"),
                    "page_end": c.metadata_json.get("page_end"),
                    "section_path": c.metadata_json.get("section_path"),
                    "is_match": c.id == chunk_id,
                }
                for c, _ in rows
            ],
        }
    )


@router.delete("/documents/{document_id}", tags=["Documents"])
def delete_document(
    document_id: uuid.UUID, user=Depends(current_user), db: Session = Depends(get_db)
):
    DocumentService(db, user.id).delete(document_id)
    return ok()


@router.post("/documents/{document_id}/reindex", tags=["Documents"])
def reindex(document_id: uuid.UUID, user=Depends(current_user), db: Session = Depends(get_db)):
    return ok(
        DocumentOut.model_validate(DocumentService(db, user.id).reindex(document_id)).model_dump()
    )


@router.post("/documents/import", tags=["Documents"])
def online_import(body: PaperReference, user=Depends(current_user), db: Session = Depends(get_db)):
    return ok(import_document(db, user.id, body))


@router.post("/papers/search", tags=["Documents"])
def online_search(body: PaperSearchArguments, user=Depends(current_user)):
    try:
        return ok(search_papers(body))
    except (httpx.HTTPError, ParseError, DefusedXmlException) as exc:
        raise AppError(502, "arXiv 论文搜索暂不可用") from exc
