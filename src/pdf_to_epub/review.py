"""Bounded, self-contained visual evidence from the source and the generated EPUB."""

import base64
import re
import zipfile
from html import escape
from xml.etree import ElementTree as ET

import pymupdf as pdf

from .navigation import plain


def audit(files, spine, info, allrows):
    recovered = info.get("recovered_markers", [])
    for page, num in recovered:
        info["review"].append([page, "Recovered callout", num])
    mapped = {s["page"] for s in info.get("regions", [])}
    for page in set(info.get("caption_pages", [])) - mapped:
        info["review"].append([page, "Caption without grouped region", "Check artwork"])
    styles = set(info["layout"]["heading_sizes"])
    linked = {(s["page"], s["title"]) for s in info["subheadings"]}
    candidates = {
        (n, plain(t))
        for n, rows in allrows.items()
        for y, x, size, t in rows
        if n > 1
        and round(size, 1) in styles
        and 2 < len(plain(t)) < 150
        and not plain(t).isdigit()
    }
    for n, title in sorted(candidates - linked)[:10]:
        info["review"].append([n, "Recurring type style outside navigation", title])
    numeric = []
    weak = []
    for key in spine:
        page = int(key[1:-6])
        previous = ""
        for line in files[key].splitlines():
            hit = re.search(r'id="p(\d+)"', line)
            if hit:
                page = int(hit[1])
            text = plain(line)
            if '<p class="body">' in line:
                if (
                    previous
                    and re.search("[a-z,]$", previous)
                    and re.match("[a-z]", text)
                ):
                    weak.append((page, previous[-42:] + " | " + text[:42]))
                previous = text
            else:
                previous = ""
            if '<p class="note">' in line or '<p class="endnote">' in line:
                info["review"].append([page, "Unpaired note candidate", text[:90]])
            for m in re.finditer('Back to reference (\\d+)"', line):
                numeric.append(int(m[1]))
    missing = sorted(set(range(1, max(numeric, default=0))) - set(numeric))
    info["diagnostics"] = dict(
        adjacent_split_signals=len(weak),
        recurring_heading_candidates=len(candidates),
        recurring_headings_linked=len(candidates & linked),
        bibliography_entries=sum(
            files[key].count('class="entry"')
            for key in spine
            if key == f"s{info.get('bibliography_page')}.xhtml"
        ),
        roman_markers_inferred=info["layout"]["roman_folios"],
        numbered_note_gaps=missing,
        grouped_regions=len(info.get("regions", [])),
        caption_pages=len(info.get("caption_pages", [])),
        heading_links=len(info["subheadings"]),
        numeric_note_pairs=len(numeric),
    )
    for page, detail in weak[:12]:
        info["review"].append([page, "Possible split paragraph", detail])
    if missing:
        info["review"].append([0, "Check note numbering", str(missing)])
    if info["metadata"]["title"] == info.get("fallback_title"):
        info["review"].append([1, "Missing title", "Filename used"])


def uri(data, mime="png"):
    return f"data:image/{mime};base64," + base64.b64encode(data).decode()


def sample_pages(info):
    selected = {}
    for s in info["subheadings"]:
        if len(s["title"]) > 6 and s["page"] > 1:
            selected.setdefault("Section", s["page"])
            break
    for region in info.get("regions", []):
        selected.setdefault(region["kind"].capitalize(), region["page"])
    for n in info.get("recovered_markers", []):
        selected.setdefault("Marker", n[0])
    for page, _, _ in info["review"]:
        if page > 1:
            selected.setdefault("Review", page)
    if info.get("bibliography_page"):
        selected["Bibliography"] = info["bibliography_page"]
    selected.setdefault("Middle", max(1, info["pages"] // 2))
    return list(dict.fromkeys(selected.values()))[:6]


def visual(doc, path, info):
    # Only use escaped text and raster images from the freshly generated book.
    pages = sample_pages(info)
    output = [
        """<style>section{display:grid;grid-template-columns:1fr 1fr;gap:14px}article{max-height:630px;overflow:auto;border:1px solid #bbc7cb;padding:12px}article img{width:100%}article p{font:16px/1.42 Georgia;border-left:2px solid #aaa;padding-left:6px}summary{cursor:pointer;font-weight:bold;margin:1em 0}@media(max-width:680px){section{display:block}}</style><h2>Page comparisons</h2><p>PDF on the left, generated text blocks and images on the right. Paragraphs can continue across page boundaries. This preview does not simulate a particular reader.</p>"""
    ]
    with zipfile.ZipFile(path) as z:
        content = "\n".join(
            z.read(k).decode().split("<body>")[1].split("</body>")[0]
            for k in z.namelist()
            if re.fullmatch(r"s\d+\.xhtml", k)
        )
        blocks = re.split(
            r'<span epub:type="pagebreak"[^>]+id="p(\d+)"[^>]*/>', content
        )
        by_page = dict(zip(map(int, blocks[1::2]), blocks[2::2]))
        for n in pages:
            if n not in by_page:
                continue
            page = doc[n - 1]
            src = uri(
                page.get_pixmap(matrix=pdf.Matrix(1.2, 1.2)).tobytes(
                    "jpeg", jpg_quality=80
                ),
                "jpeg",
            )
            output.append(
                f'<details open><summary>PDF page {n}</summary><section><article><img alt="PDF {n}" src="{src}"></article><article>'
            )
            for part in re.split(r"(<img [^>]+/>)|</(?:p|h[123]|tr)>", by_page[n]):
                if not part:
                    continue
                match = re.fullmatch(
                    r'<img (?:id="[^"]+" )?src="(fig[0-9]+-[a-z0-9]+\.png)"[^>]+/>',
                    part,
                )
                if match:
                    image = pdf.Pixmap(z.read(match[1]))
                    while image.width > 1100:
                        image.shrink(1)
                    output.append(
                        f'<img alt="EPUB illustration" src="{uri(image.tobytes())}">'
                    )
                elif plain(part):
                    output.append(
                        "<p>" + escape(plain(part.replace("</td>", " | "))) + "</p>"
                    )
            output.append("</article></section></details>")
        for item in info.get("searchable_tables", []):
            n = item["page"]
            root = ET.fromstring(z.read(item["document"]))
            uid = item["uid"]
            root = root.find(f".//*[@id='inline-table-{uid}']")
            image = pdf.Pixmap(z.read(f"fig{uid}-region.png"))
            while image.width > 1200:
                image.shrink(1)
            output.append(
                f'<details><summary>Searchable {item["mode"]} · PDF page {n}</summary><section><article><img alt="Original table" src="{uri(image.tobytes())}"></article><article>'
            )
            if item["mode"] == "grid":
                output.append("<table>")
                for row in root.findall(".//{*}tr"):
                    output.append("<tr>")
                    for cell in row:
                        tag = "th" if cell.tag.endswith("}th") else "td"
                        span = int(cell.get("colspan", 1))
                        output.append(
                            f'<{tag} colspan="{span}">{escape("".join(cell.itertext()))}</{tag}>'
                        )
                    output.append("</tr>")
                output.append("</table>")
            else:
                for li in root.findall(".//{*}li"):
                    output.append("<p>" + escape("".join(li.itertext())) + "</p>")
            output.append("</article></section></details>")
    return "".join(output)
