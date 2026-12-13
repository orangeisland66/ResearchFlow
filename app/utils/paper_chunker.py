"""恢复文档章节，再按段落和字符预算构建带页码的证据片段。"""

import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from app.utils.pdf_parser import Page, TextLine, block_text
from app.utils.text_splitter import iter_windows

CHUNKER_VERSION = "sections-v1"

_NUMBER = re.compile(
    r"^(?:(?P<hierarchy>[0-9]+(?:\.[0-9]+)*)(?:[.、)]\s*|\s+(?![0-9]))"
    r"|[IVXLCDM]+[.、)]\s*|[一二三四五六七八九十]+[、.．]\s*"
    r"|第[一二三四五六七八九十0-9]+[章节]\s*)"
)
_HEADING = re.compile(
    r"abstract|introduction|background|related works?|literature review|"
    r"(?:materials and )?methods?|methodology|approach|"
    r"experiments?|experimental (?:setup|results)|evaluation|results?(?: and discussion)?|"
    r"discussion|limitations|conclusions?(?: and future work)?|acknowledg(?:e)?ments?|"
    r"references|bibliography|appendix(?: [a-z])?|supplementary material|"
    r"摘要|引言|绪论|背景|相关工作|文献综述|材料与方法|方法|研究方法|方法学|实验|实验设置|"
    r"实验结果|结果|结果与讨论|讨论|局限性|结论|致谢|参考文献|附录(?:\s*[a-z一二三])?",
    re.IGNORECASE,
)
_CAPTION = re.compile(r"^(?:fig(?:ure)?\.?|table|algorithm|图|表)\s*[A-Z]?\d", re.I)
_PAGE_NUMBER = re.compile(r"^(?:page\s+)?\d+(?:\s*(?:of|/)\s*\d+)?$", re.I)
_RUN_IN = re.compile(r"^(abstract|摘要)\s*[—–:：]\s*(.+)$", re.I)
_ARXIV_STAMP = re.compile(r"^arxiv:", re.I)
_SENTENCE_END = re.compile(r"[。！？!?]|\.(?=\s|$)")


@dataclass(frozen=True)
class PaperChunk:
    content: str
    section_path: tuple[str, ...]
    page: int
    page_end: int
    paper_title: str | None


@dataclass
class Section:
    path: tuple[str, ...]
    paragraphs: list[tuple[int, str]] = field(default_factory=list)


def normalized(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).split())


def heading_key(text: str) -> str:
    return _NUMBER.sub("", normalized(text), count=1).strip(" :：").casefold()


def margin_key(page: Page, line: TextLine):
    if page.bounds is None:
        return None
    top, bottom = page.bounds
    margin = (bottom - top) * 0.10
    if line.y1 <= top + margin:
        return "top", re.sub(r"\d+", "#", normalized(line.text).casefold())
    if line.y0 >= bottom - margin:
        return "bottom", re.sub(r"\d+", "#", normalized(line.text).casefold())
    return None


def repeated_margins(pages):
    occurrences = Counter(
        key
        for page in pages
        for key in {margin_key(page, line) for block in page.blocks for line in block}
        if key is not None
    )
    return {key for key, count in occurrences.items() if count >= 2}


def outline_matches(page, indexed_lines, paper_title):
    """一个目录项最多定位一个实际正文行，同名标题按 PDF 目的地消歧。"""
    by_name = defaultdict(list)
    for index, line in indexed_lines:
        by_name[heading_key(line.text)].append((index, line))
    matches = {}
    for entry in page.outline:
        key = heading_key(entry.title)
        if not key or key == heading_key(paper_title or ""):
            continue
        candidates = [(i, line) for i, line in by_name[key] if i not in matches]
        if entry.y is not None:
            candidates = [(i, line) for i, line in candidates if abs(line.y0 - entry.y) <= 48]
            candidates.sort(key=lambda item: abs(item[1].y0 - entry.y))
        if candidates and (entry.y is not None or len(candidates) == 1):
            matches[candidates[0][0]] = (entry.level, normalized(candidates[0][1].text))
    return matches


def heading(line, body_size, isolated, front_matter):
    label = normalized(line.text)
    prefix = _NUMBER.match(label)
    name = heading_key(label)
    if (
        len(name) < 3
        and not _HEADING.fullmatch(name)
        or len(label) > 110
        or len(label.split()) > 14
        or _CAPTION.match(label)
        or _ARXIV_STAMP.match(label)
        or re.fullmatch(r"[0-9.]+", label)
    ):
        return None
    styled = line.font_size >= body_size + 0.8 or line.bold_ratio >= 0.7
    if _HEADING.fullmatch(name) and (isolated or styled):
        level = len(prefix["hierarchy"].split(".")) if prefix and prefix["hierarchy"] else 1
        return level, label
    if front_matter or not styled or label.endswith((".", "。", "!", "！", "?", "？", ";", "；")):
        return None
    if prefix:
        level = len(prefix["hierarchy"].split(".")) if prefix["hierarchy"] else 1
        return level, label
    if isolated and len(name) >= 5 and line.font_size >= body_size + 1.5:
        return 1, label
    return None


def detect_title(pages, body_size, repeated):
    page = pages[0]
    if page.number != 1 or page.bounds is None:
        return None, set()
    top, bottom = page.bounds
    for index, block in enumerate(page.blocks):
        first = block[0]
        text = block_text(block)
        if (
            12 <= len(text) <= 250
            and len(block) <= 3
            and first.y0 <= top + (bottom - top) * 0.25
            and margin_key(page, first) not in repeated
            and not _HEADING.fullmatch(heading_key(text))
            and not _NUMBER.match(normalized(text))
            and not _CAPTION.match(text)
            and all(line.font_size >= max(body_size + 2, body_size * 1.2) for line in block)
        ):
            lines = list(block)
            for following in page.blocks[index + 1 : index + 3]:
                last, next_line = lines[-1], following[0]
                if (
                    len(lines) + len(following) > 3
                    or not 0 <= next_line.y0 - last.y0 <= first.font_size * 1.8
                    or not all(abs(line.font_size - first.font_size) < 0.5 for line in following)
                    or _HEADING.fullmatch(heading_key(block_text(following)))
                ):
                    break
                lines.extend(following)
            return block_text(lines), set(lines)
    return None, set()


def section_paragraphs(pages):
    repeated = repeated_margins(pages)
    sizes = Counter()
    for page in pages:
        for block in page.blocks:
            for line in block:
                if margin_key(page, line) not in repeated and len(line.text) >= 25:
                    sizes[round(line.font_size, 1)] += len(line.text)
    body_size = sizes.most_common(1)[0][0] if sizes else 10
    title, title_lines = detect_title(pages, body_size, repeated)
    sections = [Section(())]
    stack = []
    for page in pages:
        if not page.blocks:
            sections[-1].paragraphs.extend(
                (page.number, part) for part in page.text.split("\n\n") if part.strip()
            )
            continue
        blocks = [
            [
                line
                for line in block
                if (page.number != 1 or line not in title_lines)
                and margin_key(page, line) not in repeated
                and not (_PAGE_NUMBER.fullmatch(normalized(line.text)) and margin_key(page, line))
            ]
            for block in page.blocks
        ]
        indexed = list(enumerate(line for block in blocks for line in block))
        toc = outline_matches(page, indexed, title)
        index = 0
        for block in blocks:
            paragraph = []
            for line in block:
                front_matter = page.number == 1 and not stack
                run_in = _RUN_IN.match(normalized(line.text)) if front_matter else None
                found = toc.get(index) or heading(line, body_size, len(block) == 1, front_matter)
                if run_in:
                    found = 1, run_in[1]
                index += 1
                if not found:
                    paragraph.append(line)
                    continue
                if paragraph:
                    sections[-1].paragraphs.append((page.number, block_text(paragraph)))
                    paragraph = []
                level, label = found
                while stack and stack[-1][0] >= level:
                    stack.pop()
                stack.append((level, label))
                sections.append(Section(tuple(name for _, name in stack)))
                if run_in:
                    paragraph.append(line._replace(text=run_in[2]))
            if paragraph:
                sections[-1].paragraphs.append((page.number, block_text(paragraph)))
    return title, sections


def _tail(parts, budget):
    """把可容纳的完整句子保留在原来的页上。"""
    suffix = []
    for page, text in reversed(parts):
        if not _SENTENCE_END.fullmatch(text[-1:]):
            break
        boundaries = [0] + [m.end() for m in _SENTENCE_END.finditer(text) if m.end() < len(text)]
        piece = next(
            (text[start:].strip() for start in boundaries if len(text[start:].strip()) <= budget),
            "",
        )
        if not piece:
            break
        suffix.insert(0, (page, piece))
        if piece != text:
            break
        budget -= len(piece) + 2
    return suffix


def chunk_paper(pages: list[Page], chunk_size: int = 800, overlap: int = 120) -> list[PaperChunk]:
    if not 0 <= overlap < chunk_size:
        raise ValueError("需要 chunk_size > overlap >= 0")
    if not pages:
        return []
    title, sections = section_paragraphs(pages)
    chunks = []
    for section in sections:
        parts = []
        size = 0

        def emit():
            chunks.append(
                PaperChunk(
                    "\n\n".join(text for _, text in parts),
                    section.path,
                    parts[0][0],
                    parts[-1][0],
                    title,
                )
            )

        for page, text in section.paragraphs:
            if not (text := text.strip()):
                continue
            if parts and (size + 2 + len(text) > chunk_size or page - parts[0][0] > 1):
                emit()
                budget = min(overlap, chunk_size - len(text) - 2)
                parts = _tail(parts, budget) if budget > 0 else []
                parts = [(p, text) for p, text in parts if page - p <= 1]
                size = sum(len(text) + 2 for _, text in parts) - 2 if parts else 0
            if len(text) > chunk_size:
                for start, end in iter_windows(text, chunk_size, overlap):
                    parts = [(page, text[start:end].strip())]
                    if end < len(text):
                        emit()
                size = len(parts[0][1])
            else:
                size += len(text) + (2 if parts else 0)
                parts.append((page, text))
        if parts:
            emit()

    # 极短 PDF 可能只有一行标题或被识别为页眉，保留可抽取文本。
    if not chunks:
        for page in pages:
            text = page.text.strip()
            for start, end in iter_windows(text, chunk_size, overlap):
                chunks.append(
                    PaperChunk(text[start:end].strip(), (), page.number, page.number, title)
                )
    return chunks
