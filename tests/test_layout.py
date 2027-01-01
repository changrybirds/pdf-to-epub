import zipfile

import pymupdf as pdf

from pdf_to_epub.cli import output
from pdf_to_epub.graphics import grid_html
from pdf_to_epub.layout import classify, enrich, numbered_depth, recover_marker, roman
from pdf_to_epub.links import continue_across_notes
from pdf_to_epub.model import Line, Page, analyze


def line(text, y, size=11, x=40):
    return Line([x, y, x + 220, y + size], [[text, size, 0, "Serif"]])


def test_spacing_and_folios():
    pages = []
    for n in range(1, 12):
        lines = [line("Short descriptive heading", 85, 13)]
        lines.extend(
            line(
                "An example of long, double spaced prose in a study.",
                110 + 24 * i,
                x=73 if i == 0 else 40,
            )
            for i in range(5)
        )
        lines.append(line(roman(n) if n < 4 else str(n - 3), 570, 11))
        pages.append(Page(n, 400, 600, "", lines, []))
    layout, _ = analyze(pages, {})
    assert layout["line_spacing"] == 24 and layout["indent"] == 33
    assert layout["roman_folios"] and layout["print_offset"] == 3
    assert layout["heading_sizes"] == [13]
    assert numbered_depth("3.2 Fieldwork") == 3
    assert numbered_depth("3. Fieldwork") == 2


def test_extract_thesis():
    page = Page(
        1,
        400,
        600,
        "",
        [
            line("Water and the City", 100, 19),
            line("A thesis submitted to Example University", 200),
            line("Adviser: Robin Doe", 250),
            line("June 2018", 270),
        ],
        [],
    )
    meta = {}
    enrich(meta, [page], dict(body_size=11, document_type=classify([page])))
    assert meta["institution"] == "Example University"
    assert meta["title"] == "Water and the City" and meta["year"] == "2018"
    assert meta["adviser"] == "Robin Doe"


def test_recover_marker():
    for txt, expected in [
        ("An argument.8 More evidence.", True),
        ("The ratio was 3.8", False),
        ("One.8 Two.8", False),
    ]:
        rows = [(30, 10, 12, txt), (480, 12, 10, "8 Details.")]
        recover_marker(rows, 1, {"layout": {"body_size": 12}}, 600)
        assert ("<sup>8</sup>" in rows[0][3]) == expected


def test_note_continuation():
    body = '<p class="body">Intervening</p>\n<aside id="a">A</aside>\n<p class="body"><span id="p2"/>notes.</p>'
    assert continue_across_notes(body).startswith(
        '<p class="body">Intervening <span id="p2"/>notes.</p>'
    )


def test_grid_markup():
    assert grid_html([["Column A", "Value"], ["A & B", "0"]]).count("&amp;") == 1
    assert grid_html([["A", "B"], ["Data", None]]) is None


def test_vector_capture(tmp_path):
    with pdf.open() as doc:
        p = doc.new_page()
        p.insert_text((70, 100), "Figure 1. A small plot")
        p.draw_rect((70, 125, 320, 270))
        p.draw_line((80, 232), (310, 140))
        p.insert_text((90, 166), "Inside the plot")
        p.insert_text((70, 310), "Source: A synthetic dataset.")
        info = {"sha256": "test"}
        dest = tmp_path / "plot.epub"
        output(doc, [Page.extract(p)], {}, info, dest, validate=False)
        with zipfile.ZipFile(dest) as z:
            body = z.read("s1.xhtml")
            assert b"Inside the plot" not in body and b"Source:" in body
            assert b"fig1-region.png" in body
        review = dest.with_suffix(".review.html").read_text()
        assert "data:image/jpeg" in review and "data:image/png" in review


def test_hanging_and_contents(tmp_path):
    with pdf.open() as doc:
        p = doc.new_page()
        p.insert_text((70, 90), "Contents", fontsize=18)
        p.insert_text((70, 145), "Bibliography .......... 2")
        p = doc.new_page()
        p.insert_text((70, 90), "Bibliography", fontsize=18)
        for j, x in enumerate([70, 94, 70]):
            p.insert_text(
                (x, 150 + j * 14),
                [
                    "Alpha. First work with a very long title",
                    "continued here with additional context.",
                    "Beta. Second source also has a long name.",
                ][j],
            )
        doc.set_toc([[1, "Contents", 1], [1, "Bibliography", 2]])
        doc.set_page_labels([dict(startpage=0, style="D", firstpagenum=1)])
        info = {"sha256": "test"}
        dest = tmp_path / "book.epub"
        output(doc, [Page.extract(q) for q in doc], {}, info, dest, validate=False)
        with zipfile.ZipFile(dest) as z:
            assert b"s2.xhtml#p2" in z.read("s1.xhtml")
            assert z.read("s2.xhtml").count(b'class="entry"') == 2


def test_ruled_table_extraction():
    from pdf_to_epub.graphics import regions

    with pdf.open() as doc:
        page = doc.new_page()
        page.insert_text((72, 72), "Table 1. Grid")
        for x in [72, 180, 288]:
            page.draw_line((x, 95), (x, 155))
        for y in [95, 125, 155]:
            page.draw_line((72, y), (288, y))
        for i, text in enumerate(["Kind", "Value", "Item", "14"]):
            page.insert_text((82 + 108 * (i % 2), 115 + 30 * (i // 2)), text)
        shape = regions(page, Page.extract(page), {"review": []}, {})
        assert len(shape) == 1 and "<th>Value</th>" in shape[0][1]


def test_noisy_font_guard():
    pages = []
    for n in range(1, 8):
        lines = [
            line(
                "Longer text for establishing the dominant body size and margin across all the pages.",
                100 + 13 * i,
            )
            for i in range(10)
        ]
        lines.extend(
            line("Small variation", 300 + 18 * i, 12 + i * 0.1) for i in range(8)
        )
        pages.append(Page(n, 400, 600, "", lines, []))
    layout, _ = analyze(pages, {})
    assert layout["noisy_styles"] and not layout["heading_sizes"]
