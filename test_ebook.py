import unittest, tempfile, zipfile
from pathlib import Path
import ebook as e


class Tests(unittest.TestCase):
    def test_repairs(self):
        self.assertEqual(
            e.clean("T e ﬁ nance oﬀ  duty", {"repair_ligatures": True}),
            "The finance off duty",
        )
        self.assertEqual(e.clean("T cell", False), "T cell")

    def test_generic(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "sample.pdf"
            with e.pdf.open() as doc:
                doc.new_page()
                doc.save(p)
                self.assertEqual(e.inspect(doc, p)["route"], "review")
                doc[0].insert_text(
                    (50, 100), "This example has a T cell and a literal <tag> & text."
                )
                doc.save(p)
                info = e.inspect(doc, p)
                self.assertEqual(info["route"], "pymupdf")
                out = p.with_suffix(".epub")
                e.build(doc, info, out)
                with zipfile.ZipFile(out) as z:
                    self.assertIn(
                        b"T cell and a literal &lt;tag&gt; &amp;", z.read("s1.xhtml")
                    )
                with self.assertRaises(FileExistsError):
                    e.build(doc, info, out)


class NavigationTests(unittest.TestCase):
    def test_bookmarks_and_nested_targets(self):
        with tempfile.TemporaryDirectory() as folder, e.pdf.open() as doc:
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
            info = dict(profile="generic", sha256="abc")
            path = Path(folder) / "new.epub"
            e.build(doc, info, path)
            with zipfile.ZipFile(path) as z:
                nav = e.ET.fromstring(z.read("nav.xhtml"))
                body = e.ET.fromstring(z.read("s1.xhtml"))
                parents = nav.find(".//{*}nav/{*}ol/{*}li")
                for level in (2, 3):
                    parents = parents.find("{*}ol/{*}li")
                    link = parents.find("{*}a")
                    heading = body.find(".//{*}h" + str(level))
                    self.assertEqual(link.text, heading.text)
                    self.assertEqual(link.get("href"), "s1.xhtml#" + heading.get("id"))

    def test_visual_heading(self):
        rows = [
            (50, 30, 11, "A body line of normal text in this sample book."),
            (90, 100, 13, "<strong>A heading</strong>"),
            (110, 30, 11, "More body text"),
        ]
        self.assertEqual(e.detect(rows, 1, 420, False, {}, "Book"), {1: 2})

    def test_missing_contents(self):
        with self.assertRaises(ValueError):
            e.printed_sections([(5, [(50, 50, 11, "Introduction · 1")])], 0, 1)
