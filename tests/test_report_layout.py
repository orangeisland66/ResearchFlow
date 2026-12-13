import pymupdf

from app.utils.report_pdf import render_pdf


def test_chinese_english_tables_and_math_are_real_layout():
    markdown = "# 排版验收\n\n## 研究摘要\n**UniSpine-GS** 与中文混排。\n\n|方法|证据|\n|---|---|\n"
    markdown += "".join(f"|UniSpine-GS {i}|中文证据条目|\n" for i in range(55))
    markdown += "\n## 公式\n$E=mc^2$\n"
    result = render_pdf(
        markdown,
        {
            "title": "排版验收",
            "sources": [
                {
                    "chunk_id": "one",
                    "filename": "论文.pdf",
                    "content": "跨页证据",
                    "page": 2,
                    "page_end": 3,
                }
            ],
        },
    )
    with pymupdf.open(stream=result) as pdf:
        text = "".join(page.get_text() for page in pdf)
        assert len(pdf) > 1
        assert "UniSpine-GS" in text and "中文证据条目" in text
        assert "2–3" in text and "跨页证据" in text
        assert "**" not in text and "|---|" not in text
        assert "方法" in pdf[1].get_text()  # 跨页表头重复
