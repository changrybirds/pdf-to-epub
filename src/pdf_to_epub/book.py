"""EPUB generation and internal consistency checks."""

import zipfile
from datetime import datetime, timezone
from html import escape as esc
from xml.etree import ElementTree as ET

import pymupdf as pdf

from .contents import CSS as CONTENTS_CSS
from .contents import compact_outline, format_contents
from .layout import enrich, roman, toc_name
from .links import link_pages, note_links
from .model import analyze, metadata
from .navigation import nested_links, plain, printed_sections
from .quality import coverage, validate_links
from .render import events, render
from .review import audit
from .tables import inline_tables

CSS = """body{line-height:1.42;margin:4%}p{margin:0;text-indent:1.1em}
h1,h2{text-align:center;margin:1.4em 0 .8em;font-weight:normal}
h1{font-size:1.55em}h2{font-size:1.14em}
h1+p,h2+p,.line{text-indent:0}.line{margin:.35em 0}
.entry{padding-left:1em;text-indent:-1em;margin:.25em 0}
.quote{margin:.5em 5%;font-size:.93em}
.scroll{overflow-x:auto;max-width:100%}.scroll table{font-size:.85em;width:100%}.scroll tr{break-inside:avoid}.scroll th,.scroll td{vertical-align:top;overflow-wrap:break-word}caption,th{text-align:left}.table-note,.transcription{font-size:.94em} .transcription li{margin:.6em 0}table{border-collapse:collapse;max-width:100%}td,th{padding:.25em;border:1px solid currentColor}img{display:block;max-width:100%;height:auto;margin:1em auto}"""


def xhtml(title, body):
    return f'<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="en"><head><title>{esc(title)}</title><link rel="stylesheet" href="style.css"/></head><body>{body}</body></html>'


def build(doc, pages, profile, info, path):
    info["pages"] = len(pages)
    layout, words = analyze(pages, profile)
    info.update(
        layout=layout, review=[], removed_lines=0, merged_headings=0, dehyphenated=0
    )
    info["line_break_rules"] = profile.get("line_breaks", {})
    meta = metadata(doc, pages, profile)
    enrich(meta, pages, layout)
    if not meta.get("title"):
        info["fallback_title"] = path.stem
    meta["title"] = meta.get("title", "").strip() or path.stem
    info["metadata"] = meta
    edition = profile if "contents" in profile else {}
    title = meta.get("title", "").strip() or path.stem
    author = meta.get("author", "").strip()
    toc = {int(k): v for k, v in edition["contents"].items()} if edition else {1: title}
    if not edition:
        toc.update(
            {p: t for level, t, p in doc.get_toc() if level == 1 and 1 <= p <= len(doc)}
        )
    offset = layout["print_offset"]
    if not edition and not any(p.label for p in pages) and offset is not None:
        for p in pages:
            p.label = (
                str(p.number - offset)
                if p.number > offset
                else roman(p.number)
                if layout["roman_folios"]
                else f"front-{p.number}"
            )
    info["page_mapping"] = (
        "profile"
        if edition
        else "embedded or inferred"
        if any(p.label for p in pages)
        else "PDF positions"
    )
    files = {"style.css": CSS + CONTENTS_CSS}
    source = []
    allrows = {
        p.number: events(doc, p, edition, files, layout, info, source) for p in pages
    }
    if not edition and not doc.get_toc():
        for n, rows in allrows.items():
            titles = [
                plain(t)
                for y, x, size, t in rows
                if size >= layout["body_size"] * 1.45 and y < pages[n - 1].height * 0.45
            ]
            if titles and n > 1 and len(titles) <= 4:
                toc[n] = toc_name(rows, " ".join(titles), layout["body_size"])
    if not edition and layout["document_type"] == "thesis" and not doc.get_toc():
        for n, rows in allrows.items():
            if rows and plain(rows[0][3]).casefold() in (
                "abstract",
                "acknowledgments",
                "acknowledgements",
                "bibliography",
                "references",
                "contents",
            ):
                toc[n] = plain(rows[0][3])
    if any(not rows for rows in allrows.values()):
        info["omitted_pages"] = [n for n, rows in allrows.items() if not rows]
    for n in layout["sparse_pages"]:
        info["review"].append(
            [n, "Sparse page", "Check illustration or intentional blank"]
        )
    for page in pages:
        if len(page.images) > 0 and not page.lines:
            info["review"].append(
                [page.number, "Image-only page", "Verify reading order"]
            )
    if pages[0].images and any(
        abs(pdf.Rect(box)) > 0.72 * pages[0].width * pages[0].height
        for box in pages[0].images
    ):
        files["cover.png"] = doc[0].get_pixmap(matrix=pdf.Matrix(2, 2)).tobytes("png")
        info["cover"] = "source image"
    elif not edition and layout["document_type"] == "thesis":
        files["cover.png"] = doc[0].get_pixmap(matrix=pdf.Matrix(2, 2)).tobytes("png")
        info["cover"] = "rendered title page"
    elif edition and len(doc) >= 3:
        files["cover.png"] = doc[2].get_pixmap(matrix=pdf.Matrix(2, 2)).tobytes("png")
        info["cover"] = "rendered title page"
    else:
        info["cover"] = "none"
    labels = []
    spine = []
    bookmarks = {
        (p, " ".join(t.casefold().split())): level
        for level, t, p in doc.get_toc()
        if level > 1
    }
    sections = []
    links = ""
    info["expanded_outline"] = (
        compact_outline(toc, len(doc)) and not layout["noisy_styles"]
    )
    starts = sorted(toc) + [len(doc) + 1]
    for a, b in zip(starts, starts[1:]):
        children = []
        body = render(
            pages,
            allrows,
            a,
            b,
            edition,
            labels,
            children,
            bookmarks,
            toc[a],
            layout,
            words,
            info,
        )
        for item in children:
            item["parent"] = toc[a]
            sections.append(item)
        if not body:
            continue
        key = f"s{a}.xhtml"
        files[key] = xhtml(toc[a], body)
        spine.append(key)
        links += (
            f'<li><a href="{key}">{esc(toc[a])}</a>{nested_links(key, children)}</li>'
        )
    if edition:
        expected = printed_sections(
            ((n, allrows[n]) for n in edition["contents_pages"]),
            len(edition["preliminary"]),
            edition["section_count"],
        )
        actual = [(item["page"], item["title"]) for item in sections]
        if actual != expected:
            raise ValueError(
                f"Printed contents mismatch: {set(actual) ^ set(expected)}"
            )
        info["printed_contents_verified"] = True
    info.update(version="0.6.0", subheadings=sections)
    rules = info.pop("line_break_rules")
    if len(info.get("line_breaks", [])) != len(rules):
        raise ValueError("A line break correction was missing or ambiguous")
    if not spine:
        raise ValueError("No readable pages")
    link_pages(
        files,
        spine,
        labels if info["page_mapping"] != "PDF positions" else [],
        toc,
        info,
    )
    # Keep independently checked table tokens and navigation out of the chapter text balance.
    info["letter_balance"] = coverage(files, spine, " ".join(source))
    inline_tables(files, labels, pages, info)
    note_links(files, spine, info)
    if layout["line_spacing"] > 1.55 * layout["body_size"] and not edition:
        from .links import continue_across_notes

        for key in spine:
            files[key] = continue_across_notes(files[key])
    audit(files, spine, info, allrows)
    format_contents(files, toc, labels, sections, info)
    originals = []
    for region in info.get("regions", []):
        if region["kind"] not in ("comparison table", "inline grid"):
            continue
        n = region["page"]
        chapter = next(start for start, page, _ in labels if page == n)
        uid = region["uid"]
        filename = f"source-{uid}.xhtml"
        key = f"s{chapter}.xhtml"
        anchor = (
            f"inline-table-{uid}"
            if region["kind"] == "inline grid"
            else f"comparison-{uid}"
        )
        marker = f'<div id="{anchor}"'
        offset = files[key].index("</div>", files[key].index(marker)) + len("</div>")
        link = f'<p class="line"><a href="{filename}">View original table image</a></p>'
        files[key] = files[key][:offset] + link + files[key][offset:]
        caption = esc(region["caption"])
        files[filename] = xhtml(
            region["caption"],
            f'<h1>{caption}</h1><p class="line"><a href="s{chapter}.xhtml#{anchor}">Return to reading view</a></p><img src="fig{uid}-region.png" alt="{caption}"/>',
        )
        originals.append(filename)
    info["inline_grids"] = sum(
        item["mode"] == "grid" for item in info["searchable_tables"]
    )
    info["inline_comparisons"] = len(originals) - info["inline_grids"]
    spine.extend(originals)
    pages = "".join(
        f'<li><a href="s{a}.xhtml#p{n}">{esc(l)}</a></li>' for a, n, l in labels
    )
    files["nav.xhtml"] = xhtml(
        title,
        f'<nav epub:type="toc"><h1>Contents</h1><ol>{links}</ol></nav><nav epub:type="page-list" hidden="hidden"><ol>{pages}</ol></nav>',
    )
    types = {"css": "text/css", "png": "image/png", "xhtml": "application/xhtml+xml"}
    manifest = ""
    for key in files:
        prop = ' properties="nav"' if key == "nav.xhtml" else ""
        if key == "cover.png":
            prop = ' properties="cover-image"'
        mime = types[key.split(".")[-1]]
        manifest += f'<item id="{key}" href="{key}" media-type="{mime}"{prop}/>'
    reading = "".join(f'<itemref idref="{key}"/>' for key in spine)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    creator = f"<dc:creator>{esc(author)}</dc:creator>" if author else ""
    extra = "".join(
        f"<dc:{tag}>{esc(str(meta[k]))}</dc:{tag}>"
        for k, tag in [("publisher", "publisher"), ("year", "date")]
        if k in meta
    )
    if layout["document_type"] == "thesis":
        extra += "<dc:type>Thesis</dc:type>"
        for k in ("institution", "department", "degree", "adviser"):
            if meta.get(k):
                extra += (
                    f"<dc:description>{k.title()} – {esc(meta[k])}</dc:description>"
                )
    if "isbn" in meta:
        extra += f"<dc:identifier>urn:isbn:{esc(meta['isbn'])}</dc:identifier>"
    lang = esc(meta.get("language", "en"))
    for key in spine + ["nav.xhtml"]:
        files[key] = files[key].replace('xml:lang="en"', f'xml:lang="{lang}"', 1)
    files[
        "book.opf"
    ] = f"""<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid">
<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="uid">sha256:{info["sha256"]}</dc:identifier>
<dc:title>{esc(title)}</dc:title>{creator}{extra}<dc:language>{lang}</dc:language><meta property="dcterms:modified">{now}</meta></metadata>
<manifest>{manifest}</manifest><spine>{reading}</spine></package>"""
    files["META-INF/container.xml"] = (
        '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="book.opf" media-type="application/oebps-package+xml"/></rootfiles></container>'
    )
    for key, data in files.items():
        if key.endswith((".xml", ".opf", ".xhtml")):
            ET.fromstring(data)
    validate_links(files)
    for a, n, label in labels:
        if files[f"s{a}.xhtml"].count(f'id="p{n}"') != 1:
            raise ValueError(f"Invalid page target {n}")
    if edition and {n for _, n, _ in labels} != set(range(1, len(doc) + 1)) - set(
        edition["blank"]
    ):
        raise ValueError("Unexpected page coverage")
    with zipfile.ZipFile(path, "x") as z:
        z.writestr("mimetype", "application/epub+zip")
        for k, v in files.items():
            z.writestr(k, v, zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(path) as z:
        if z.testzip():
            raise ValueError("Archive corruption")
    info.update(
        sections=len(spine) - len(originals),
        table_companions=0,
        images=sum(k.startswith("fig") for k in files),
        page_markers=len(labels),
        checks=["XML parsing", "ZIP integrity", "page targets", "all internal targets"],
    )
