"""只接受确定的 arXiv 编号，下载地址由服务端生成。"""

import re
import time

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.schemas.document import DocumentOut
from app.services.document_service import DocumentService
from app.services.progress import ProgressReporter

ARXIV_ID = r"[0-9]{2}(?:0[1-9]|1[0-2])\.[0-9]{4,5}(?:v[1-9][0-9]*)?"


class PaperReference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    arxiv_id: str = Field(pattern=f"^{ARXIV_ID}$", max_length=32)


def reference_from_text(text: str) -> PaperReference:
    ids = set(re.findall(rf"(?<![a-zA-Z0-9.])({ARXIV_ID})(?![a-zA-Z0-9])", text))
    if len(ids) != 1:
        raise AppError(422, "请提供一篇论文的 arXiv 编号或链接，例如 1706.03762v7")
    return PaperReference(arxiv_id=ids.pop())


def download_pdf(arxiv_id: str) -> bytes:
    limit = get_settings().max_file_size
    deadline = time.monotonic() + 90
    try:
        with httpx.stream(
            "GET",
            f"https://arxiv.org/pdf/{arxiv_id}",
            timeout=20,
            follow_redirects=False,
        ) as response:
            if response.status_code == 404:
                raise AppError(404, "arXiv 未找到该论文，请检查编号和版本")
            if response.status_code != 200:
                raise AppError(502, f"arXiv 暂时无法提供 PDF（HTTP {response.status_code}）")
            content = bytearray()
            for chunk in response.iter_bytes(65536):
                if len(content) + len(chunk) > limit:
                    raise AppError(413, "远程 PDF 超过文献大小上限")
                if time.monotonic() > deadline:
                    raise AppError(504, "论文下载超时，请重试")
                content.extend(chunk)
            return bytes(content)
    except httpx.HTTPError as exc:
        raise AppError(502, "连接 arXiv 失败，请稍后重试") from exc


def import_paper(db, user_id, paper: PaperReference, progress=None):
    db.close()  # 网络下载期间归还认证查询使用的连接。
    reporter = ProgressReporter(progress)
    with reporter.stage("paper_download", "从 arXiv 下载论文"):
        content = download_pdf(paper.arxiv_id)
    with reporter.stage("paper_index", "解析并索引论文"):
        doc = DocumentService(db, user_id).upload(f"arXiv-{paper.arxiv_id}.pdf", content)
        if doc.status != "completed":
            raise AppError(409, "文献库已有相同文件，请在文献库查看处理状态或重新索引")
        return {
            "document": DocumentOut.model_validate(doc).model_dump(mode="json"),
            "source_url": f"https://arxiv.org/abs/{paper.arxiv_id}",
        }
