"""基于文本坐标恢复论文阅读顺序，不把 PDF 字形猜写成 LaTeX。"""

import re
import unicodedata
from dataclasses import dataclass, field
from typing import NamedTuple

import pymupdf

from app.core.exceptions import AppError

PARSER_VERSION = "columns-v3"


class TextLine(NamedTuple):
    x0: float
    y0: float
    x1: float
    y1: float
    block_id: int
    text: str
    font_size: float
    bold_ratio: float


@dataclass(frozen=True)
class OutlineEntry:
    level: int
    title: str
    y: float | None


@dataclass
class Page:
    number: int
    text: str
    warnings: list[str] = field(default_factory=list)
    blocks: list[list[TextLine]] = field(default_factory=list)
    bounds: tuple[float, float] | None = None
    outline: list[OutlineEntry] = field(default_factory=list)


def _join_lines(lines: list[str]) -> str:
    """合并 PDF 排版换行；段落边界由文本块保留。"""
    result = ""
    for line in lines:
        line = unicodedata.normalize("NFKC", line).replace("\u00ad", "").strip()
        if not line:
            continue
        if not result:
            result = line
        elif re.search(r"[a-zA-Z]{3,}-$", result) and re.match(r"^[a-z]", line):
            result = result[:-1] + line
        elif re.search(r"[\u4e00-\u9fff]$", result) and re.match(r"^[\u4e00-\u9fff]", line):
            result += line
        else:
            result += " " + line
    return result


def _read_region(lines):
    """同一栏内按位置读取，同一 PDF 文本块的连续行合并。"""
    blocks = []
    for line in sorted(lines, key=lambda item: (round(item.y0, 1), item.x0)):
        if not blocks or line.block_id != blocks[-1][-1].block_id:
            blocks.append([])
        blocks[-1].append(line)
    return blocks


def block_text(block):
    return _join_lines([line.text for line in block])


def extract_blocks(page) -> list[list[TextLine]]:
    # 用 line bbox 而非 block bbox：有些 PDF 的一个 block 横跨左右两栏。
    lines = []
    for block_id, block in enumerate(page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)["blocks"]):
        for line in block.get("lines", []):
            spans = [span for span in line["spans"] if span["text"].strip()]
            text = "".join(span["text"] for span in line["spans"]).strip()
            if text:
                total = sum(len(span["text"].strip()) for span in spans)
                bold = sum(
                    len(span["text"].strip())
                    for span in spans
                    if span["flags"] & pymupdf.TEXT_FONT_BOLD
                )
                size = sum(span["size"] * len(span["text"].strip()) for span in spans) / total
                lines.append(TextLine(*line["bbox"], block_id, text, size, bold / total))
    if not lines:
        return []
    width = page.rect.width
    candidates = []
    for fraction in (0.4, 0.45, 0.475, 0.5, 0.525, 0.55, 0.6):
        split = page.rect.x0 + width * fraction
        left = [line for line in lines if line[2] <= split]
        right = [line for line in lines if line[0] >= split]
        spanning = [line for line in lines if line[0] < split < line[2]]
        # 两边都须有足够的正文行，避免把缩进、页码或短表格当成双栏。
        body_left = [line for line in left if line[2] - line[0] > width * 0.2]
        body_right = [line for line in right if line[2] - line[0] > width * 0.2]
        if min(len(body_left), len(body_right)) >= 5 and len(spanning) < len(lines) * 0.5:
            candidates.append((len(spanning) + abs(fraction - 0.5), left, right, spanning))
    if not candidates:
        return _read_region(lines)
    _, left, right, spanning = min(candidates, key=lambda candidate: candidate[0])
    # 跨栏标题/图注作为分隔，分别读取其上方的左栏和右栏，之后继续下一段。
    pieces = []
    for barrier in sorted(spanning, key=lambda line: (line[1], line[0])):
        for column in (left, right):
            before = [line for line in column if (line[1] + line[3]) / 2 < barrier[1]]
            if before:
                pieces.extend(_read_region(before))
                column[:] = [line for line in column if line not in before]
        pieces.append([barrier])
    for column in (left, right):
        pieces.extend(_read_region(column))
    return pieces


def extract_page(page) -> str:
    return "\n\n".join(filter(None, map(block_text, extract_blocks(page))))


def parse_pdf(path: str, max_pages=500, *, allow_empty=False) -> list[Page]:
    """按页保留来源；扫描件需要 OCR，复杂公式仍以原 PDF 为准。"""
    try:
        with pymupdf.open(path) as document:
            if not document.is_pdf or document.needs_pass:
                raise AppError(422, "只支持未加密的 PDF")
            if len(document) > max_pages:
                raise AppError(422, f"PDF 超过 {max_pages} 页限制")
            outline = {}
            try:
                for level, title, number, destination in document.get_toc(simple=False):
                    point = destination.get("to")
                    if number > 0 and title.strip():
                        outline.setdefault(number, []).append(
                            OutlineEntry(level, title, point.y if point is not None else None)
                        )
            except (RuntimeError, ValueError):
                # 损坏的目录不影响正文解析。
                outline.clear()
            pages = []
            for index, page in enumerate(document):
                blocks = extract_blocks(page)
                text = "\n\n".join(filter(None, map(block_text, blocks)))
                warnings = []
                if any(unicodedata.category(char) == "Co" or char == "\ufffd" for char in text):
                    warnings.append("部分 PDF 字形缺少可靠字符映射，数学符号请结合原文核验")
                if text:
                    pages.append(
                        Page(
                            index + 1,
                            text,
                            warnings,
                            blocks,
                            (page.rect.y0, page.rect.y1),
                            outline.get(index + 1, []),
                        )
                    )
    except (pymupdf.FileDataError, RuntimeError, ValueError) as exc:
        raise AppError(422, "PDF 内容损坏或无法解析") from exc
    if not pages and not allow_empty:
        raise AppError(422, "PDF 无可提取文本，扫描件需要先进行 OCR")
    return pages
