import pymupdf

from app.utils.paper_chunker import chunk_paper
from app.utils.pdf_parser import Page, TextLine, parse_pdf
from app.utils.text_splitter import iter_windows


def make_page(number, lines):
    blocks = [
        [TextLine(45, y, 400, y + 10, i, text, size, bold)]
        for i, (y, text, size, bold) in enumerate(lines)
    ]
    return Page(
        number, "\n\n".join(line[0].text for line in blocks), blocks=blocks, bounds=(0, 800)
    )


def test_same_page_sections_and_cross_page_provenance():
    first = make_page(
        1,
        [
            (20, "Proceedings running header", 8, 0),
            (110, "A Study of Structured Evidence", 20, 1),
            (210, "1. Methods", 13, 1),
            (235, "Methods in this study rely on public evidence.", 10, 0),
            (260, "1.1 Data Collection", 12, 1),
            (700, "The first paragraph is on the first page.", 10, 0),
            (770, "1", 8, 0),
        ],
    )
    second = make_page(
        2,
        [
            (20, "Proceedings running header", 8, 0),
            (120, "The same subsection continues on this page.", 10, 0),
            (185, "图 1 实验安排", 13, 1),
            (215, "二、结果", 13, 1),
            (240, "The results are described in this new section.", 10, 0),
            (770, "2", 8, 0),
        ],
    )
    chunks = chunk_paper([first, second])
    assert [c.section_path for c in chunks] == [
        ("1. Methods",),
        ("1. Methods", "1.1 Data Collection"),
        ("二、结果",),
    ]
    assert [(c.page, c.page_end) for c in chunks] == [(1, 1), (1, 2), (2, 2)]
    assert chunks[1].paper_title == "A Study of Structured Evidence"
    assert "图 1" in chunks[1].content
    assert all("running header" not in c.content for c in chunks)


def test_outline_recovers_unstyled_custom_heading(tmp_path):
    path = tmp_path / "outline.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((60, 140), "Alternative Perspective", fontsize=11)
        page.insert_text((60, 180), "This paragraph belongs under the custom heading.", fontsize=11)
        pdf.set_toc([[1, "Alternative Perspective", 1, 140]])
        pdf.save(path)
    chunks = chunk_paper(parse_pdf(str(path)))
    assert len(chunks) == 1
    assert chunks[0].section_path == ("Alternative Perspective",)
    assert chunks[0].content.startswith("This paragraph")


def test_paragraph_overlap_respects_page_and_section_boundaries():
    first = make_page(1, [(130, "Methods", 12, 1), (200, "A" * 69 + ". Tail.", 10, 0)])
    second = make_page(2, [(130, "B" * 72 + ".", 10, 0)])
    third = make_page(3, [(130, "Results", 12, 1), (180, "C" * 72 + ".", 10, 0)])
    chunks = chunk_paper([first, second, third], chunk_size=85, overlap=10)
    assert [c.content[:5] for c in chunks] == ["AAAAA", "Tail.", "CCCCC"]
    assert [(c.page, c.page_end) for c in chunks] == [(1, 1), (1, 2), (3, 3)]


def test_long_paragraph_windows_cover_every_character_with_bounded_overlap():
    for text in [
        "没有空格的中文长段落" * 80,
        "This sentence ends. Another paragraph grows. " * 30,
        "A" * 1000,
    ]:
        windows = list(iter_windows(text, 100, 15))
        assert windows[0][0] == 0 and windows[-1][1] == len(text)
        assert all(0 < end - start <= 100 for start, end in windows)
        for (a, b), (c, d) in zip(windows, windows[1:]):
            assert a < c <= b < d and b - c <= 15
        page = Page(1, text)
        chunks = chunk_paper([page], chunk_size=100, overlap=15)
        assert all(0 < len(chunk.content) <= 100 for chunk in chunks)
        assert [chunk.content for chunk in chunks] == [
            text[start:end].strip() for start, end in iter_windows(text.strip(), 100, 15)
        ]


def test_large_overlap_still_advances_window_end():
    windows = list(iter_windows("Word. " * 50, 20, 19))
    assert all(b < d for (_, b), (_, d) in zip(windows, windows[1:]))
    assert windows[-1][1] == 300


def test_cross_page_chunks_stop_before_third_or_nonadjacent_page():
    pages = [Page(n, f"Evidence from page {n}.") for n in (1, 2, 3, 5)]
    chunks = chunk_paper(pages, overlap=0)
    assert [(c.page, c.page_end) for c in chunks] == [(1, 2), (3, 3), (5, 5)]
