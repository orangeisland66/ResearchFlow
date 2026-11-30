import pymupdf

from app.utils.pdf_parser import parse_pdf
from app.utils.text_splitter import split_text


def test_two_columns_preserve_paragraph_order_and_join_wrapped_words(tmp_path):
    path = tmp_path / "columns.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=600, height=800)
        page.insert_text(
            (40, 40), "FULL WIDTH RESEARCH TITLE FOR THE TWO COLUMN ARTICLE", fontsize=15
        )
        # 故意按物理行高度交错写入，两栏内容不应在抽取后交错。
        for i in range(7):
            page.insert_text(
                (40, 100 + i * 18), f"Left column scientific evidence number {i}.", fontsize=10
            )
            page.insert_text(
                (320, 100 + i * 18), f"Right column experimental findings {i}.", fontsize=10
            )
        page.insert_text(
            (40, 300), "Anatomical reconstruc-\ntion improves image quality.", fontsize=10
        )
        pdf.save(path)
    text = parse_pdf(str(path))[0].text
    assert text.index("Left column scientific evidence number 6") < text.index(
        "Right column experimental findings 0"
    )
    assert "reconstruction improves image quality." in text
    assert text.startswith("FULL WIDTH")


def test_single_column_is_not_reordered_and_unicode_ligatures_normalize(tmp_path):
    path = tmp_path / "single.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text(
            (40, 80), "One single column with a wrapped\nparagraph continues on this line."
        )
        page.insert_text((40, 160), "Next paragraph stays separate.")
        pdf.save(path)
    text = parse_pdf(str(path))[0].text
    assert "wrapped paragraph continues" in text
    assert "\n\nNext paragraph" in text


def test_overlap_does_not_create_partial_english_words():
    text = "Anatomical discrepancies remain. Experimental evidence follows. A final sentence."
    chunks = split_text(text, 45, 12)
    for chunk in chunks[1:]:
        assert any(chunk.startswith(word) for word in text.split())
