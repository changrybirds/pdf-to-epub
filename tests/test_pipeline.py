import json
import zipfile
from collections import Counter
from xml.etree import ElementTree as ET

import pymupdf as pdf
import pytest

from pdf_to_epub.cli import main, output
from pdf_to_epub.links import link_pages, note_links
from pdf_to_epub.model import Line, Page, analyze, apply_corrections, clean, load_pages
from pdf_to_epub.navigation import detect, printed_sections
from pdf_to_epub.quality import validate_links
from pdf_to_epub.render import join_text, merge_titles


def test_generic(tmp_path):
    with pdf.open() as doc:
        p = doc.new_page()
        p.insert_text(
            (50, 100), "This example has a T cell & a literal <tag> in English."
        )
        pages, _ = load_pages(doc, "abc", tmp_path)
        rules = [dict(page=1, original="example", replacement="test")]
        apply_corrections(pages, rules)
        with pytest.raises(ValueError):
            apply_corrections(pages, rules)
        again, hit = load_pages(doc, "abc", tmp_path)
        assert hit and "example" in again[0].lines[0].text
        dest = tmp_path / "test.epub"
        info = {"sha256": "abc"}
        output(doc, pages, {}, info, dest, validate=False)
        with zipfile.ZipFile(dest) as z:
            assert b"test has a T cell &amp; a literal &lt;tag&gt;" in z.read(
                "s1.xhtml"
            )
        assert (
            json.loads(dest.with_suffix(".report.json").read_text())["letter_balance"][
                "missing_letters"
            ]
            == 0
        )
        assert dest.with_suffix(".review.html").exists()
        with pytest.raises(FileExistsError):
            output(doc, pages, {}, info, dest, validate=False)


def test_nested(tmp_path):
    with pdf.open() as doc:
        page = doc.new_page()
        for i, text in enumerate(
            [
                "Chapter",
                "Section & detail",
                "Subsection",
                "A longer body paragraph with ordinary words and punctuation.",
            ]
        ):
            page.insert_text((60, 60 + i * 36), text, fontsize=11)
        doc.set_toc(
            [[1, "Chapter", 1], [2, "Section & detail", 1], [3, "Subsection", 1]]
        )
        path = tmp_path / "new.epub"
        output(doc, [Page.extract(page)], {}, dict(sha256="abc"), path, validate=False)
        with zipfile.ZipFile(path) as z:
            nav = ET.fromstring(z.read("nav.xhtml"))
            body = ET.fromstring(z.read("s1.xhtml"))
            parents = nav.find(".//{*}nav/{*}ol/{*}li")
            for level in (2, 3):
                parents = parents.find("{*}ol/{*}li")
                link = parents.find("{*}a")
                heading = body.find(".//{*}h" + str(level))
                assert link.text == heading.text
                assert link.get("href") == "s1.xhtml#" + heading.get("id")


def test_headings():
    rows = [
        (50, 30, 11, "A body line of normal text in this sample book."),
        (90, 100, 13, "<strong>A heading</strong>"),
        (110, 30, 11, "More body text"),
    ]
    assert detect(rows, 1, 420, False, {}, "Book") == {1: 2}
    assert (
        merge_titles(
            [(10, 60, 14, "1"), (40, 60, 22, "The"), (60, 60, 22, "Beginning")],
            11,
            Counter(),
        )[0][-1]
        == "1 The Beginning"
    )
    with pytest.raises(ValueError):
        printed_sections([(5, [(50, 50, 11, "Introduction · 1")])], 0, 1)


def test_cleanup():
    assert (
        clean("T e ﬁ nance oﬀ  duty", {"repair_ligatures": True})
        == "The finance off duty"
    )
    assert clean("T cell", {}) == "T cell"
    info = dict(review=[], dehyphenated=0)
    words = Counter({"accumulation": 3, "world-economy": 2})
    assert join_text("accumu-", "lation", 2, words, info) == "accumu"
    assert join_text("world-", "economy", 2, words, info) == "world-"
    assert join_text("inter-", "state", 2, words, info) == "inter-" and info["review"]


@pytest.mark.parametrize("kind", ["note", "endnote"])
def test_note_pair(kind):
    src = "<p>Example<sup>2</sup></p>"
    dest = f'<p class="{kind}">2. A citation.</p>'
    files = {"a": src + dest} if kind == "note" else {"a": src, "b": dest}
    info = {}
    note_links(files, list(files), info)
    assert (
        info["note_links"] == 1
        and "noteref" in files["a"]
        and "a#ref1" in "".join(files.values())
    )
    files = {"a": src + src + dest}
    note_links(files, list(files), info)
    assert info["note_links"] == 0


def test_offset_and_headers():
    pages = [
        Page(
            i,
            400,
            600,
            "",
            [
                Line([40, 20, 200, 30], [["Title", 11, 0, "A"]]),
                Line([30, 570, 40, 590], [[str(i - 2), 9, 0, "A"]]),
            ],
            [],
        )
        for i in range(3, 12)
    ]
    layout, _ = analyze(pages, {})
    assert layout["print_offset"] == 2 and "top:title" in layout["repeated_edges"]


def test_links():
    files = {
        "s1.xhtml": '<p class="line">Chapter · 4</p>',
        "s8.xhtml": '<p class="entry">Example, 4, 5–8</p>',
    }
    info = {}
    link_pages(
        files,
        list(files),
        [(1, 6, "4"), (1, 7, "5")],
        {1: "Contents", 8: "Index"},
        info,
    )
    assert info["page_links"] == {"index": 2, "contents": 1, "figures": 0}
    with pytest.raises(ValueError):
        validate_links(files)


def test_sparse_route(tmp_path, monkeypatch):
    src = tmp_path / "blank.pdf"
    with pdf.open() as doc:
        doc.new_page()
        doc.save(src)
    monkeypatch.setattr("sys.argv", ["pdf-to-epub", "convert", str(src), "--no-cache"])
    with pytest.raises(SystemExit):
        main()
    assert not src.with_suffix(".epub").exists()


def test_reviewed_breaks():
    info = {"dehyphenated": 0}
    assert join_text("over-", "flow", 4, {}, info, {"4:over-flow": "join"}) == "over"
    assert join_text("long-", "or", 4, {}, info, {"4:long-or": "space"}) == "long- "


def test_asterisk():
    files = {"a": '<h1>Title<sup>*</sup></h1><p class="note">* Credit.</p>'}
    info = {}
    note_links(files, ["a"], info)
    assert info["note_links"] == 1 and "footnote" in files["a"]
