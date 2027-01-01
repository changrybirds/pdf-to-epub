from pymupdf import Rect

from pdf_to_epub.comparison import comparison
from pdf_to_epub.contents import candidate, compact_outline, format_contents
from pdf_to_epub.model import Line


def test_shared_row_and_parallel_lists():
    def line(x, y, text):
        return Line([x, y, x + 20, y + 8], [[text, 10, 0, "Font"]])

    lines = [
        line(60, 0, "A"),
        line(110, 0, "B"),
        line(5, 25, "Both"),
        line(60, 25, "• A & B"),
        line(60, 38, "o detail"),
        line(5, 65, "Each"),
        line(60, 65, "• left"),
        line(110, 65, "• right"),
    ]
    rules = [Rect(0, y, 150, y + 1) for y in [20, 60, 100]]
    rules.extend(Rect(x, 20, x + 1, 100) for x in [0, 50, 150])
    assert comparison(lines, rules, "Title") is None
    rules.append(Rect(100, 60, 101, 100))
    html = comparison(lines, rules, "Title")
    assert '<td colspan="2"><ul><li>A &amp; B<ul><li>detail' in html
    assert "left</li></ul></td><td><ul><li>right" in html
    lines[-2].box[2] = 107
    assert comparison(lines, rules, "Title") is None


def test_short_outline():
    assert compact_outline({1: "Contents", 2: "Chapter 1. First"}, 50)
    assert not compact_outline({i: f"Chapter {i}" for i in range(1, 10)}, 100)
    for text, ok in [
        ("<strong>New topic</strong>", True),
        ("2.1 New topic", True),
        ("1998 Survey", False),
        ("<strong>Figure 2. Chart</strong>", False),
    ]:
        assert candidate([(40, 20, 12, text), (60, 20, 12, "Body")], 0, 12, 18) == ok


def test_visible_contents():
    info = {"expanded_outline": True}
    files = {
        "s1.xhtml": '<p class="line">Chapter 1 — First · <a href="s2.xhtml#p2">1</a></p>\n<p class="line">Topic · <a href="s2.xhtml#p3">2</a></p>'
    }
    sections = [
        dict(page=3, title="Topic", level=2, id="a"),
        dict(page=4, title="Detail", level=3, id="b"),
    ]
    format_contents(
        files,
        {1: "Contents", 2: "Chapter 1"},
        [(2, 2, "1"), (2, 3, "2"), (2, 4, "3")],
        sections,
        info,
    )
    html = files["s1.xhtml"]
    assert "Chapter 1. First" in html and " · " not in html
    assert html.count("Topic") == 1 and info["contents_section_links"] == 1
    assert 'href="s2.xhtml#b"' in html and '<span class="folio">3</span>' in html
