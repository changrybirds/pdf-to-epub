import hashlib
import json
import re
import zipfile
from collections import Counter
from html import escape
from xml.etree import ElementTree as ET


def measure(path):
    with zipfile.ZipFile(path) as z:
        docs = [
            ET.fromstring(z.read(k))
            for k in z.namelist()
            if k.endswith(".xhtml") and k != "nav.xhtml"
        ]
        tags = Counter(e.tag.split("}")[-1] for d in docs for e in d.iter())
        text = " ".join("".join(e.itertext()) for d in docs for e in d.find("{*}body"))
        paras = [
            "".join(p.itertext()).strip()
            for doc in docs
            for p in doc.findall('.//{*}p[@class="body"]')
        ]
        splits = sum(
            bool(re.search(r"[a-z,]$", a) and re.match(r"[a-z]", b))
            for a, b in zip(paras, paras[1:])
        )
        return dict(
            body_paragraphs=len(paras),
            suspected_splits=splits,
            text_sha256=hashlib.sha256("".join(text.split()).encode()).hexdigest(),
            words=len(text.split()),
            headings=tags["h1"],
            sections=tags["h2"],
            paragraphs=tags["p"],
            images=tags["img"],
            links=tags["a"],
            replacement_chars=text.count("�"),
            bytes=path.stat().st_size,
        )


def validate_links(files):
    trees = {
        k: ET.fromstring(data) for k, data in files.items() if k.endswith(".xhtml")
    }
    ids = {}
    for key, root in trees.items():
        found = [e.get("id") for e in root.iter() if e.get("id")]
        if len(found) != len(set(found)):
            raise ValueError(f"Duplicate ID in {key}")
        ids[key] = set(found)
    for key, root in trees.items():
        for node in root.iter():
            for attr in ("href", "src"):
                if attr not in node.attrib:
                    continue
                target, _, uid = node.get(attr).partition("#")
                target = target or key
                if target not in files or (uid and uid not in ids.get(target, set())):
                    raise ValueError(f"Broken link in {key}: {node.get(attr)}")


def coverage(files, spine, source):
    def letters(t):
        return Counter(re.findall(r"[^\W\d_]", t.casefold()))

    dest = letters(
        "".join(
            "".join(ET.fromstring(files[k]).find("{*}body").itertext()) for k in spine
        )
    )
    expected = letters(source)
    return {
        "missing_letters": sum((expected - dest).values()),
        "extra_letters": sum((dest - expected).values()),
        "source_letters": sum(expected.values()),
    }


def report(info):
    out = [
        '<!doctype html><meta charset="utf-8"><title>Conversion review</title><style>body{font:17px/1.55 system-ui;max-width:55rem;margin:3em auto;padding:0 2em}pre{white-space:pre-wrap;overflow-wrap:anywhere}td,th{padding:.45em;text-align:left;border-bottom:1px solid #999}</style>',
        f"<h1>{escape(info['metadata']['title'])}</h1>",
        "<p>PDF page numbers below are physical positions. Letter counts compare totals after filtering and corrections. Ruled grids and comparisons count toward letter totals. Reconstructed grids and line transcriptions have independent token checks. They cannot verify reading order or transcription accuracy.</p>",
    ]
    if info.get("previous"):
        out.append(
            "<h2>Before and after</h2><table><tr><th>Measure</th><th>Previous</th><th>Current</th></tr>"
        )
        for key in (
            "body_paragraphs",
            "suspected_splits",
            "images",
            "links",
            "replacement_chars",
            "words",
        ):
            out.append(
                f"<tr><td>{key.replace('_', ' ').title()}</td><td>{info['previous'][key]:,}</td><td>{info['metrics'][key]:,}</td></tr>"
            )
        out.append(
            "</table><p>Suspected splits count body paragraph pairs ending in a lowercase letter or comma and starting in lowercase. A lower count alone cannot rule out merged paragraphs. Inline tables can add words and links. Verify inferred columns against the images.</p>"
        )
    for key in (
        "diagnostics",
        "expanded_outline",
        "contents_section_links",
        "inline_comparisons",
        "table_assessments",
        "searchable_tables",
        "table_note_links",
        "regions",
        "graphic_text_lines",
        "recovered_markers",
        "dotted_entries",
        "same_text_ignoring_whitespace",
        "metadata",
        "page_mapping",
        "line_breaks",
        "metrics",
        "previous",
        "page_links",
        "letter_balance",
        "layout",
        "checks",
        "epubcheck",
        "note_links",
        "unmatched_note_candidates",
        "omitted_pages",
        "dehyphenated",
        "removed_lines",
        "merged_headings",
        "cache_hit",
    ):
        if key in info:
            out.append(
                f"<h2>{key.replace('_', ' ').title()}</h2><pre>{escape(json.dumps(info[key], indent=2, ensure_ascii=False))}</pre>"
            )
    out.append(
        "<h2>Review candidates</h2><table><tr><th>PDF page</th><th>Reason</th><th>Excerpt</th></tr>"
    )
    for n, why, t in info["review"]:
        out.append(f"<tr><td>{n}</td><td>{escape(why)}</td><td>{escape(t)}</td></tr>")
    out.append("</table><h2>Navigation</h2>")
    for item in info["subheadings"]:
        out.append(
            f"<p>{item['page']} · {escape(item['parent'])} → {escape(item['title'])}</p>"
        )
    return "\n".join(out)
