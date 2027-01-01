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
            assert b"table-1.xhtml" in z.read("nav.xhtml")
            assert b'idref="table-1.xhtml"' in z.read("book.opf")
            assert b'href="table-1.xhtml"' in z.read("s1.xhtml")
            detail = z.read("table-1.xhtml")
            assert (
                b"<td>Remote</td>" in detail
                and b'href="s1.xhtml#original-table-1"' in detail
            )
            assert b"fig1-region.png" in z.read("s1.xhtml")
        assert "Searchable grid" in dest.with_suffix(".review.html").read_text()
