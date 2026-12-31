"""Local PDF to EPUB 3, version 0.2.0."""

import argparse, hashlib, json, re, unicodedata, zipfile
from datetime import datetime, timezone
from html import escape as esc
from pathlib import Path
from xml.etree import ElementTree as ET
import pymupdf as pdf
from navigation import detect, nested_links, printed_sections, plain


def load_profile(digest):
    if not re.fullmatch("[a-f0-9]{64}", digest):
        return {}
    path = Path(__file__).resolve().parent / "local_profiles" / f"{digest}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


CSS = """body{line-height:1.42;margin:4%}p{margin:0;text-indent:1.1em}
h1,h2{text-align:center;margin:1.4em 0 .8em;font-weight:normal}
h1{font-size:1.55em}h2{font-size:1.14em}
h1+p,h2+p,.line{text-indent:0}.line{margin:.35em 0}
.entry{padding-left:1em;text-indent:-1em;margin:.25em 0}
.quote{margin:.5em 5%;font-size:.93em}
img{display:block;max-width:100%;height:auto;margin:1em auto}"""


def clean(t, profile):
    if profile and profile.get("repair_ligatures"):
        t = re.sub(r"\bT (?=[a-z])", "Th", t)
        t = re.sub(r"([ﬀ-ﬄ]) ", r"\1", t)
    return re.sub("[ﬀ-ﬄ]", lambda m: unicodedata.normalize("NFKC", m[0]), t)


def inspect(doc, path):
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    texts = [p.get_text() for p in doc]
    sparse = [i for i, t in enumerate(texts, 1) if len(t.strip()) < 40]
    route = "pymupdf" if len(sparse) < len(doc) * 0.5 else "review"
    return dict(
        sha256=digest,
        pages=len(doc),
        route=route,
        sparse_pages=sparse,
        profile=load_profile(digest).get("name", "generic"),
        characters=sum(map(len, texts)),
        replacement_chars=sum(t.count("�") for t in texts),
    )


def events(page, profile, files):
    n = page.number + 1
    rows = []
    for b in page.get_text(
        "dict", flags=pdf.TEXTFLAGS_DICT & ~pdf.TEXT_PRESERVE_IMAGES
    )["blocks"]:
        for l in b.get("lines", []):
            x, y, _, _ = l["bbox"]
            spans = l["spans"]
            size = max(s["size"] for s in spans)
            html = ""
            for s in spans:
                t = esc(clean(s["text"], profile))
                if s["flags"] & 2:
                    t = "<em>" + t + "</em>"
                if s["flags"] & 16:
                    t = "<strong>" + t + "</strong>"
                html += t
            plain = re.sub("<[^>]+>", "", html).strip()
            if not plain:
                continue
            if profile and (
                y < profile["header"]
                or (y > profile["footer"] and re.fullmatch("[0-9ivx]+", plain))
            ):
                continue
            if profile and n == profile["index"] and plain == "Index":
                continue
            rows.append((y, x, size, html.strip()))
    for j, im in enumerate(page.get_image_info()):
        rect = pdf.Rect(im["bbox"]) & page.rect
        if rect.is_empty:
            continue
        name = f"fig{n}-{j}.png"
        files[name] = page.get_pixmap(matrix=pdf.Matrix(3, 3), clip=rect).tobytes("png")
        rows.append(
            (
                rect.y0,
                rect.x0,
                0,
                f'<img src="{name}" alt="Illustration on PDF page {n}, image {j+1}"/>',
            )
        )
    if profile and n >= profile["index"]:
        return sorted(rows, key=lambda r: (r[1] > profile["columns"], r[0], r[1]))
    if profile and profile["contents_pages"][0] <= n <= profile["list_end"]:
        merged = []
        for y, x, size, t in sorted(rows, key=lambda r: (round(r[0]), r[1])):
            if merged and abs(y - merged[-1][0]) < 1:
                a, b, c, previous = merged.pop()
                t = previous + (" · " if x > profile["number_x"] else " ") + t
                x = b
            merged.append((y, x, size, t))
        return merged
    return sorted(rows)


def render(doc, start, end, profile, files, labels, children, bookmarks, parent):
    out = []
    para = ""
    prev = None
    kind = ""

    def flush():
        nonlocal para
        if para:
            out.append(f'<p class="{kind}">{para}</p>')
            para = ""

    for n in range(start, end):
        rows = events(doc[n - 1], profile, files)
        if not rows:
            continue
        prelim = profile.get("preliminary", [])
        label = prelim[n - 1] if n <= len(prelim) else str(n - len(prelim))
        labels.append((start, n, label))
        anchor = f'<span epub:type="pagebreak" role="doc-pagebreak" id="p{n}" aria-label="{label}"/>'
        if profile and n == profile["index"]:
            flush()
            out.append("<h1>Index</h1>")
        left = profile["margins"][n % 2] if profile else min(r[1] for r in rows)
        depths = detect(rows, n, doc[n - 1].rect.width, profile, bookmarks, parent)
        for i, (y, x, size, t) in enumerate(rows):
            entry = profile and n >= profile["references"]
            line = profile and n < profile["preface"]
            heading = (
                (
                    size >= profile["heading_size"]
                    or (
                        t.startswith("<strong>")
                        and t.endswith("</strong>")
                        and profile["preface"] <= n < profile["references"]
                    )
                )
                if profile
                else size >= 15
            )
            depth = depths.get(i)
            heading = heading or depth
            newkind = (
                "entry"
                if entry
                else (
                    "line"
                    if line
                    else "quote" if profile and size < profile["quote_size"] else "body"
                )
            )
            indent = x - left
            if (
                entry
                and n >= profile["index"]
                and indent > profile["column_width"] - 20
            ):
                indent -= profile["column_width"]
            new = entry and indent < 5 or not entry and 7 < indent < 15
            if prev and prev[0] == n and y - prev[1] > size * 1.6:
                new = True
            if new or line or heading or not size or newkind != kind:
                flush()
            kind = newkind
            if not size or heading:
                tag = "h1" if size >= 14 else "h2"
                attr = ""
                if depth:
                    if depth == 3 and not children:
                        depth = 2
                    tag = f"h{depth}"
                    uid = f"sec-{n}-{i}"
                    attr = f' id="{uid}"'
                    children.append(dict(page=n, title=plain(t), id=uid, level=depth))
                out.append(anchor + (f"<{tag}{attr}>{t}</{tag}>" if size else t))
            else:
                sep = " " if para and not para.endswith("-") else ""
                para += sep + anchor + t
            anchor = ""
            prev = n, y
    flush()
    return "\n".join(out)


def xhtml(title, body):
    return f'<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="en"><head><title>{esc(title)}</title><link rel="stylesheet" href="style.css"/></head><body>{body}</body></html>'


def build(doc, info, path):
    profile = load_profile(info["sha256"])
    meta = profile if profile else doc.metadata
    title = meta.get("title", "").strip() or path.stem
    author = meta.get("author", "").strip()
    toc = {int(k): v for k, v in profile["contents"].items()} if profile else {1: title}
    if not profile:
        toc.update(
            {p: t for level, t, p in doc.get_toc() if level == 1 and 1 <= p <= len(doc)}
        )
    files = {"style.css": CSS}
    labels = []
    spine = []
    bookmarks = {
        (p, " ".join(t.casefold().split())): level
        for level, t, p in doc.get_toc()
        if level > 1
    }
    sections = []
    links = ""
    starts = sorted(toc) + [len(doc) + 1]
    for a, b in zip(starts, starts[1:]):
        children = []
        body = render(doc, a, b, profile, files, labels, children, bookmarks, toc[a])
        for item in children:
            item["parent"] = toc[a]
            sections.append(item)
        if not body:
            continue
        key = f"s{a}.xhtml"
        files[key] = xhtml(toc[a], body)
        spine.append(key)
        links += (
            f'<li><a href="{key}">{esc(toc[a])}</a>{nested_links(key,children)}</li>'
        )
    if profile:
        expected = printed_sections(
            ((n, events(doc[n - 1], profile, {})) for n in profile["contents_pages"]),
            len(profile["preliminary"]),
            profile["section_count"],
        )
        actual = [(item["page"], item["title"]) for item in sections]
        if actual != expected:
            raise ValueError(f"Printed contents mismatch: {set(actual)^set(expected)}")
        info["printed_contents_verified"] = True
    info.update(version="0.2.0", subheadings=sections)
    pages = "".join(f'<li><a href="s{a}.xhtml#p{n}">{l}</a></li>' for a, n, l in labels)
    files["nav.xhtml"] = xhtml(
        title,
        f'<nav epub:type="toc"><h1>Contents</h1><ol>{links}</ol></nav><nav epub:type="page-list" hidden="hidden"><ol>{pages}</ol></nav>',
    )
    types = {"css": "text/css", "png": "image/png", "xhtml": "application/xhtml+xml"}
    manifest = ""
    for key in files:
        prop = ' properties="nav"' if key == "nav.xhtml" else ""
        mime = types[key.split(".")[-1]]
        manifest += f'<item id="{key}" href="{key}" media-type="{mime}"{prop}/>'
    reading = "".join(f'<itemref idref="{key}"/>' for key in spine)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    creator = f"<dc:creator>{esc(author)}</dc:creator>" if author else ""
    files[
        "book.opf"
    ] = f"""<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid">
<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="uid">sha256:{info['sha256']}</dc:identifier>
<dc:title>{esc(title)}</dc:title>{creator}<dc:language>en</dc:language><meta property="dcterms:modified">{now}</meta></metadata>
<manifest>{manifest}</manifest><spine>{reading}</spine></package>"""
    files["META-INF/container.xml"] = (
        '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="book.opf" media-type="application/oebps-package+xml"/></rootfiles></container>'
    )
    for key, data in files.items():
        if key.endswith((".xml", ".opf", ".xhtml")):
            ET.fromstring(data)
    for link in ET.fromstring(files["nav.xhtml"]).iter(
        "{http://www.w3.org/1999/xhtml}a"
    ):
        key, sep, uid = link.attrib["href"].partition("#")
        if key not in files or (sep and files[key].count(f'id="{uid}"') != 1):
            raise ValueError(f"Invalid navigation target {key}#{uid}")
    for a, n, label in labels:
        if files[f"s{a}.xhtml"].count(f'id="p{n}"') != 1:
            raise ValueError(f"Invalid page target {n}")
    if profile and {n for _, n, _ in labels} != set(range(1, len(doc) + 1)) - set(
        profile["blank"]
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
        sections=len(spine),
        images=sum(k.endswith(".png") for k in files),
        page_markers=len(labels),
        checks=["XML parsing", "ZIP integrity", "page targets", "navigation targets"],
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["inspect", "convert"])
    parser.add_argument("source", type=Path)
    parser.add_argument("-o", type=Path)
    args = parser.parse_args()
    with pdf.open(args.source) as doc:
        info = inspect(doc, args.source)
        if args.command == "convert":
            if info["route"] == "review":
                parser.error(
                    "Too little text for automatic conversion. Inspect manually."
                )
            path = args.o or args.source.with_suffix(".epub")
            if path.suffix.lower() != ".epub":
                parser.error("Output must end in .epub")
            report = path.with_suffix(".report.json")
            if path.exists():
                parser.error("Output exists. Choose a fresh output name.")
            if report.exists():
                parser.error("Report exists. Choose a fresh output name.")
            build(doc, info, path)
            with report.open("x") as f:
                json.dump(info, f, indent=2)
        print(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()
