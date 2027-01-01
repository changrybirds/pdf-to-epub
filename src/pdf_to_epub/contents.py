"""Format printed contents separately from the reader navigation document."""

import re
from html import escape

from .layout import BIB, CHAPTER
from .navigation import plain

CSS = """
.contents-entry{display:table;table-layout:fixed;width:100%;text-indent:0;margin:.42em 0;break-inside:avoid}
.contents-entry a{display:table-row;color:inherit;text-decoration:none}
.contents-entry span{display:table-cell;vertical-align:baseline}
.contents-entry .folio{width:3.6em;text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.major{font-weight:bold;margin-top:1.1em;break-after:avoid}
.minor,.sub{font-size:.94em}
.minor .label{padding-left:1.1em}.sub .label{padding-left:2.2em}
.compare{font-size:.9em;width:100%;table-layout:fixed;overflow-wrap:anywhere}
.compare th:first-child{width:23%}.compare td,.compare th{vertical-align:top;padding:.45em}
.compare ul{margin:0;padding-left:1.15em}.compare li{margin-bottom:.4em}
"""


def compact_outline(toc, pages):
    """Prefer named chapters. Otherwise count long main-text divisions."""
    starts = sorted(toc)
    chapters = [p for p in starts if CHAPTER.match(toc[p])]
    if not chapters:
        chapters = [
            a
            for a, b in zip(starts, starts[1:] + [pages + 1])
            if b - a >= 10 and not BIB.fullmatch(toc[a].strip())
        ]
    return 0 < len(chapters) <= 8


def candidate(rows, i, body, spacing):
    """Additional evidence for short outlines, including same-size section titles."""
    y, x, size, html = rows[i]
    title = plain(html)
    if not (0.98 * body <= size <= 1.28 * body and 3 <= len(title) < 105):
        return False
    if len(title.split()) > 13 or "<sup>" in html or title.endswith((".", ",", ";")):
        return False
    numbered = re.match(r"^(?:\d{1,2}(?:\.\d+)*[.)]?|[IVX]+\.)\s+[A-Z]", title)
    bold = html.startswith("<strong>") and html.endswith("</strong>")
    if not (numbered or bold):
        return False
    if re.match(r"^(Table|Figure|Fig\.)\s+\d+", title, re.I):
        return False
    return (
        (not i or y - rows[i - 1][0] > 1.22 * max(spacing, body))
        and i + 1 < len(rows)
        and rows[i + 1][2] <= body * 1.05
    )


def entry(target, title, label, style):
    return (
        f'<p class="contents-entry {style}"><a href="{escape(target)}">'
        f'<span class="label">{escape(title)}</span> '
        f'<span class="folio">{escape(label)}</span></a></p>'
    )


def format_contents(files, toc, labels, sections, info):
    mapping = {n: (start, label) for start, n, label in labels}
    linked = 0
    for start, name in toc.items():
        key = f"s{start}.xhtml"
        if key not in files or name.strip().casefold() not in (
            "contents",
            "table of contents",
        ):
            continue
        text = files[key]
        pattern = re.compile(
            r'<p class="line">((?:<span [^>]+/>)?)((?:(?!</p>).)*?) · <a href="(s\d+\.xhtml#p(\d+))">([0-9ivxlcdm]+)</a></p>'
        )
        printed = {}
        for match in pattern.finditer(text):
            page = int(match[4])
            if page in mapping:
                printed.setdefault(mapping[page][0], []).append(
                    (page, plain(match[2]).casefold(), match.start())
                )

        def replace(m):
            nonlocal linked
            prefix, title, target, n, label = m.groups()
            n = int(n)
            if n not in mapping:
                return m[0]
            chapter = mapping[n][0]
            title = plain(title)
            major = bool(CHAPTER.match(title)) or n == chapter
            title = re.sub(r"^(chapter\s+\w+)\s+[–—-]\s+", r"\1. ", title, flags=re.I)
            result = prefix + entry(target, title, label, "major" if major else "minor")
            if not (
                not info.get("printed_contents_verified") and info["expanded_outline"]
            ):
                return result
            entries = printed[chapter]
            existing = {title for _, title, _ in entries}
            for section in sections:
                page = section["page"]
                if (
                    mapping.get(page, (None,))[0] != chapter
                    or section["title"].casefold() in existing
                ):
                    continue
                preceding = [pos for folio, _, pos in entries if folio <= page]
                if not preceding or preceding[-1] != m.start():
                    continue
                dest = f"s{chapter}.xhtml#{section['id']}"
                result += entry(
                    dest,
                    section["title"],
                    mapping[page][1],
                    "sub" if section["level"] > 2 else "minor",
                )
                linked += 1
            return result

        files[key] = pattern.sub(replace, text)
    info["contents_section_links"] = linked
