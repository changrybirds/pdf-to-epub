import zipfile
from xml.etree import ElementTree as ET

import pymupdf as pdf
import pytest

from pdf_to_epub.cli import output
from pdf_to_epub.model import Line, Page
from pdf_to_epub.tables import check_tokens, symbol_links, transcription


def line(x, y, text, width=45):
    return Line([x, y, x + width, y + 10], [[text, 10, 0, "Serif"]])


def test_unicode_headers_and_values():
    lines = [
        line(100, 10, "Year"),
        line(10, 21, "Region"),
        line(100, 21, "2024"),
        line(10, 38, "東京"),
        line(100, 39, "1,234"),
        line(10, 54, "A & B"),
        line(100, 54, "<5"),
    ]
    mode, markup = transcription(lines)
    assert mode == "grid"
    check_tokens(lines, markup)
    rows = ET.fromstring(markup).findall(".//tr")
    assert [[c.text for c in row] for row in rows] == [
        ["Region", "Year 2024"],
        ["東京", "1,234"],
        ["A & B", "<5"],
    ]
    with pytest.raises(ValueError):
        check_tokens(lines, markup.replace("1,234", "1,243"))


def test_overlapping_bands_fall_back():
    lines = [line(10, y, "left · side", 110) for y in (20, 40, 60)] + [
        line(90, y, "right") for y in (20, 40, 60)
    ]
    mode, markup = transcription(lines)
    assert mode == "lines" and markup.count("<li>") == 3
    check_tokens(lines, markup)


def test_symbol_reuse():
    body = '<span id="p1"/><p class="note">* Local</p><span epub:type="pagebreak" id="p2"/><p class="note">* Other</p>'
    assert symbol_links(body, "A* B*", 1, "s1.xhtml", "table-1.xhtml") == (
        body,
        "A* B*",
        0,
    )
    updated, markup, count = symbol_links(body, "A*", 1, "s1.xhtml", "table-1.xhtml")
    assert count == 1 and "note-table-1-0" in markup and "ref-table-1-0" in updated
    assert '<p class="note">* Other' in updated


def test_searchable_spine_and_return(tmp_path):
    with pdf.open() as doc:
        page = doc.new_page()
        page.insert_text((60, 65), "Table 2. Measured outcomes")
        for i, row in enumerate(
            [
                ["Site", "Category", "Total"],
                ["One", "Local", "17"],
                ["Two", "Remote", "12"],
                ["Three", "Local", "8"],
            ]
        ):
            for j, value in enumerate(row):
                page.insert_text((60 + j * 120, 100 + i * 19), value)
        dest = tmp_path / "example.epub"
        info = {"sha256": "synthetic"}
        output(doc, [Page.extract(page)], {}, info, dest, validate=False)
        with zipfile.ZipFile(dest) as z:
            chapter = z.read("s1.xhtml")
            assert b"<td>Remote</td>" in chapter
            assert b"fig1-region.png" not in chapter
            assert b'href="source-1.xhtml"' in chapter
            assert b"table-1.xhtml" not in z.read("nav.xhtml")
            detail = z.read("source-1.xhtml")
            assert b'href="s1.xhtml#inline-table-1"' in detail
            assert b"fig1-region.png" in detail
        assert "Searchable grid" in dest.with_suffix(".review.html").read_text()


def test_independent_tables_same_page(tmp_path):
    """Repeated labels, two columns, uncertain rows and following prose."""
    with pdf.open() as doc:
        page = doc.new_page()
        for i in range(2):
            y = 60 + i * 180
            page.insert_text(
                (50, y), "Table IV. Items" if not i else "Table IV (continued). Items"
            )
            for row, (name, value) in enumerate(
                [("Area", "Count"), ("West", "123"), ("East", "456"), ("North", "789")]
            ):
                page.insert_text((50, y + 30 + row * 20), name)
                page.insert_text(
                    (230, y + 30 + row * 20), "" if i and row == 2 else value
                )
            page.insert_text((50, y + 120), "Ordinary text after this table.")
        dest = tmp_path / "sample.epub"
        info = {"sha256": "synthetic"}
        output(doc, [Page.extract(page)], {}, info, dest, validate=False)
        assert [t["mode"] for t in info["searchable_tables"]] == ["grid", "lines"]
        with zipfile.ZipFile(dest) as z:
            data = z.read("s1.xhtml").decode()
            assert data.count("Ordinary text after this table.") == 2
            assert data.count("789") == 2
            assert [a["outcome"] for a in info["table_assessments"]] == [
                "inline grid",
                "inline transcription",
            ]
            assert (
                data.index("</table>")
                < data.index("Ordinary text")
                < data.index('class="transcription"')
            )
            assert 'src="fig1-2-region.png"' in data
            assert not any(n.startswith("table-") for n in z.namelist())
        assert "Searchable lines" in dest.with_suffix(".review.html").read_text()


def test_uncaptioned_ruled_table_and_prose():
    from pdf_to_epub.graphics import regions

    with pdf.open() as doc:
        page = doc.new_page()
        page.insert_text((50, 50), "Table 3 shows the trend.")
        for x in (50, 150, 250):
            page.draw_line((x, 100), (x, 190))
        for y in (100, 130, 160, 190):
            page.draw_line((50, y), (250, y))
        for i, value in enumerate(("Group", "Total", "Red", "15", "Blue", "90")):
            page.insert_text((60 + 100 * (i % 2), 120 + 30 * (i // 2)), value)
        info = {"review": []}
        result = regions(page, Page.extract(page), info, {}, conservative=True)
        assert len(result) == 1 and "<td>90</td>" in result[0][1]
        assert info["regions"][0]["caption"] == ""


def test_unresolved_caption_reported():
    from pdf_to_epub.graphics import regions

    with pdf.open() as doc:
        page = doc.new_page()
        page.insert_text((60, 60), "Table A2: Unknown layout")
        info = {"review": []}
        assert not regions(page, Page.extract(page), info, {})
        assert info["review"][0][1] == "Unresolved table candidate"
