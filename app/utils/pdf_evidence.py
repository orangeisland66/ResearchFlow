"""Extract figure regions and original table cells in PDF coordinates."""

import logging
import re
from threading import Lock

import pymupdf

REFERENCE = re.compile(
    r"(?<![A-Za-z0-9_])(?P<kind>fig(?:ure)?\.?|table|图|表)\s*"
    r"(?P<number>[A-Za-z]?\d+(?:[.\-]\d+)*[a-z]?)(?![\dA-Za-z])",
    re.IGNORECASE,
)
_TABLE_LOCK = Lock()
logger = logging.getLogger(__name__)


def reference(match):
    kind = "table" if match["kind"].lower() in {"table", "表"} else "figure"
    return kind, match["number"].lower()


def _captions(page, bounds):
    captions = []
    for block in page.get_text("blocks", flags=pymupdf.TEXTFLAGS_TEXT):
        box, text = pymupdf.Rect(block[:4]), " ".join(block[4].split())
        match = REFERENCE.match(text)
        if match and box.y0 >= bounds.y0 + 18 and box.y1 <= bounds.y1 - 18:
            captions.append((reference(match), box, text[:1000]))
    return captions


def _nearby(box, caption, kind):
    overlap = min(box.x1, caption.x1) - max(box.x0, caption.x0)
    gap = max(box.y0 - caption.y1, caption.y0 - box.y1, 0)
    if overlap <= 0 or gap > 90:
        return float("inf")
    preferred = box.y0 >= caption.y1 if kind == "table" else caption.y0 >= box.y1
    return gap + (0 if preferred else 18)


def _caption_for(box, captions, kind):
    candidates = [
        (distance, i)
        for i, ((tag, _), rect, _) in enumerate(captions)
        if tag == kind and (distance := _nearby(box, rect, kind)) < float("inf")
    ]
    return min(candidates)[1] if candidates else None


def _merge(regions):
    merged = []
    for box in regions:
        index = 0
        while index < len(merged):
            other = merged[index]
            overlap = (box & other).get_area()
            if overlap >= min(box.get_area(), other.get_area()) * 0.2:
                box |= merged.pop(index)
                index = 0
            else:
                index += 1
        merged.append(box)
    return merged


def _tables(page, paths):
    # PyMuPDF's table finder uses module-level extraction state.
    with _TABLE_LOCK:
        try:
            found = page.find_tables(paths=paths).tables if paths else []
            if not found:
                # Text strategy is confined to caption-adjacent regions below.
                return []
            return [_table_data(table) for table in found]
        except (RuntimeError, ValueError, TypeError, IndexError):
            return []


def _table_data(table):
    rows = [
        [" ".join(cell.split()) if cell is not None else None for cell in row]
        for row in table.extract()
    ]
    names = [" ".join((name or "").split()) for name in table.header.names]
    box = pymupdf.Rect(table.bbox)
    if table.header.external:
        box |= pymupdf.Rect(table.header.bbox)
        headers = [names]
    else:
        # A merged spanning cell leaves None in the columns it covers.
        count = 1
        while count < min(4, len(rows) - 1) and None in rows[count - 1]:
            count += 1
        headers, rows = rows[:count], rows[count:]
    return box, headers, rows


def _text_table(page, area):
    if area.is_empty:
        return []
    with _TABLE_LOCK:
        try:
            tables = page.find_tables(clip=area, strategy="text").tables
            results = []
            for table in tables:
                box, headers, rows = _table_data(table)
                # A text-strategy region needs a consistent populated grid and numerical data.
                if (
                    len(headers[0]) >= 2
                    and len(rows) >= 2
                    and all(sum(bool(c) for c in row) >= 2 for row in rows)
                    and sum(any(c and re.search(r"\d", c) for c in row[1:]) for row in rows) >= 2
                ):
                    results.append((box, headers, rows))
            return results
        except (RuntimeError, ValueError, TypeError, IndexError):
            return []


def _item(page, bounds, box, kind, caption=None, **metadata):
    tag, _, text = caption if caption else ((kind, None), None, "")
    box = pymupdf.Rect(box.x0 - 5, box.y0 - 5, box.x1 + 5, box.y1 + 5) & bounds
    crop_box = [round(n, 2) for n in box]
    label = {"table": "Table", "figure": "Figure"}[kind]
    number = tag[1]
    return {
        "page": page.number + 1,
        "page_end": page.number + 1,
        "evidence_type": kind,
        "evidence_number": number,
        "evidence_label": f"{label} {number}" if number else label,
        "crop_box": crop_box,
        "caption": text,
        "description_source": "caption" if text else "local",
        **metadata,
    }


def observation_text(observation):
    fields = [observation["description"]]
    for key, label in (
        ("labels", "可辨认标签"),
        ("trends", "可辨认趋势"),
        ("limitations", "不可确认"),
    ):
        if observation[key]:
            fields.append(label + "：" + "；".join(observation[key]))
    return "视觉观察：" + "\n".join(fields)


def evidence_content(item):
    text = [item["caption"] or item["evidence_label"]]
    if item.get("table_headers"):

        def line(row):
            return " | ".join(cell or "" for cell in row)

        text.extend(line(row) for row in item["table_headers"])
        text.extend(line(row) for row in item["table_rows"])
    elif item["evidence_type"] == "table":
        text.append("表格单元格提取受限，数值和单位需查阅原图。")
    if item.get("visual_observation"):
        text.append(observation_text(item["visual_observation"]))
    elif item["evidence_type"] == "figure":
        text.append("曲线、图例及数值仅在图注明确记载时可由文字证据确认。")
    return "\n".join(text)


def _extract_page(page):
    items = []
    # Extraction APIs report unrotated coordinates.
    bounds = page.rect * page.derotation_matrix
    captions = _captions(page, bounds)
    images = [pymupdf.Rect(info["bbox"]) & bounds for info in page.get_image_info()]
    paths = page.get_drawings()
    drawings = [
        box & bounds
        for box in page.cluster_drawings(drawings=paths, x_tolerance=12, y_tolerance=12)
    ]
    tables, used = [], set()
    for box, headers, rows in _tables(page, paths):
        i = _caption_for(box, captions, "table")
        reliable = any(row and sum(bool(cell) for cell in row) >= min(2, len(row)) for row in rows)
        if i is not None:
            used.add(i)
            tables.append((box, headers, rows) if reliable else (box, [], []))
        elif reliable and _caption_for(box, captions, "figure") is None:
            tables.append((box, headers, rows))
    for i, ((kind, _), caption_box, _) in enumerate(captions):
        if kind == "table" and i not in used:
            below = min(
                (
                    rect.y0
                    for _, rect, _ in captions
                    if rect.y0 > caption_box.y1
                    and rect.x0 < caption_box.x1
                    and rect.x1 > caption_box.x0
                ),
                default=bounds.y1 - 24,
            )
            # A short caption may sit above a wide table. Stay within its column.
            left, right = bounds.x0 + 20, bounds.x1 - 20
            middle = (left + right) / 2
            if caption_box.x0 > middle:
                left = middle
            area = pymupdf.Rect(left, caption_box.y1, right, min(below, caption_box.y1 + 210))
            inferred = _text_table(page, area)
            if inferred:
                tables.extend(inferred)
            else:
                nearby = [
                    box for box in images + drawings if _nearby(box, caption_box, "table") < 55
                ]
                box = min(
                    nearby,
                    key=lambda box: _nearby(box, caption_box, "table"),
                    default=area | caption_box,
                )
                tables.append((box, [], []))
    for box, headers, rows in tables:
        i = _caption_for(box, captions, "table")
        caption = captions[i] if i is not None else None
        if not (headers and rows) and not caption:
            continue
        # Group rows by both row count and width, preserving every original cell.
        group_size = max(1, min(8, 80 // max(1, len(headers[0])))) if headers else 1
        for start in range(0, max(1, len(rows)), group_size):
            group = rows[start : start + group_size]
            items.append(
                _item(
                    page,
                    bounds,
                    box,
                    "table",
                    caption,
                    table_headers=headers,
                    table_rows=group,
                    table_row_start=start,
                    extraction_limited=not bool(headers and rows),
                    description_source="table_cells" if headers and rows else "caption",
                )
            )
    regions = [
        box
        for box in images + drawings
        if box.width >= 32
        and box.height >= 24
        and box.y0 >= bounds.y0 + 18
        and box.y1 <= bounds.y1 - 18
        and not any((box & table[0]).get_area() > box.get_area() * 0.6 for table in tables)
    ]
    # A full-page scan remains useful even when it lacks an extractable caption.
    if not page.get_text().strip():
        regions.extend(box for box in images if box.get_area() >= bounds.get_area() * 0.35)
    groups, unmatched = {}, []
    for box in _merge(regions):
        i = _caption_for(box, captions, "figure")
        if i is None:
            unmatched.append(box)
        elif i in groups:
            groups[i] |= box
        else:
            groups[i] = box
    standalone = []
    for box in unmatched:
        # In a compound figure the caption may be shorter than the left panel.
        adjacent = [
            (max(box.x0 - region.x1, region.x0 - box.x1, 0), i)
            for i, region in groups.items()
            if abs(region.y0 - box.y0) <= 22 and abs(region.y1 - box.y1) <= 22
        ]
        distance, group = min(adjacent, default=(float("inf"), None))
        if distance <= 35:
            groups[group] |= box
        elif box.width >= 80 and box.height >= 55:
            standalone.append(box)
    lines = [
        pymupdf.Rect(line["bbox"])
        for block in page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)["blocks"]
        for line in block.get("lines", [])
    ]
    for i, box in [*groups.items(), *((None, box) for box in standalone)]:
        # Include nearby ticks and legends without widening into a neighboring column.
        margin = pymupdf.Rect(box.x0 - 25, box.y0 - 24, box.x1 + 28, box.y1 + 42)
        for line in lines:
            if (
                margin.contains(line)
                and line.width < box.width * 0.7
                and not any(rect.contains(line) for _, rect, _ in captions)
            ):
                box |= line
        items.append(_item(page, bounds, box, "figure", captions[i] if i is not None else None))
    return items


def extract_evidence(path, max_pages):
    items = []
    with pymupdf.open(path) as document:
        for page in document:
            if page.number >= max_pages:
                break
            try:
                items.extend(_extract_page(page))
            except (RuntimeError, ValueError, TypeError) as exc:
                logger.warning(
                    "PDF evidence extraction on page %d failed: %s",
                    page.number + 1,
                    type(exc).__name__,
                )
    return items


def render_crop(path, metadata):
    with pymupdf.open(path) as document:
        page = document[metadata["page"] - 1]
        box = pymupdf.Rect(metadata["crop_box"]) * page.rotation_matrix & page.rect
        if box.is_empty or box.is_infinite:
            raise ValueError("Invalid crop")
        scale = min(2.5, 1600 / max(box.width, box.height))
        return page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), clip=box, alpha=False).tobytes(
            "png"
        )
