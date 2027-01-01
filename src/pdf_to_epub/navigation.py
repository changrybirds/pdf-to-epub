"""Section detection and EPUB navigation."""

import re
from collections import Counter
from html import escape, unescape


def plain(text):
    return " ".join(unescape(re.sub("<[^>]+>", "", text)).split())


def printed_sections(contents, offset, count):
    """Read indented entries with printed page numbers."""
    result = []
    for page, rows in contents:
        margin = min(row[1] for row in rows)
        wrapped = False
        for _, x, size, text in rows:
            if size > 14:
                continue
            name, sep, number = plain(text).rpartition(" · ")
            if not sep:
                wrapped = True
                continue
            if not wrapped and x > margin + 10 and number.isdecimal():
                result.append((int(number) + offset, name))
            wrapped = False
    if len(result) != count:
        raise ValueError("Unexpected section count on printed contents pages")
    return result


def detect(rows, page, width, profile, bookmarks, parent):
    """Return line index to heading depth. Use only high-confidence single lines."""
    weights = Counter()
    for _, _, size, text in rows:
        if size:
            weights[round(size, 1)] += len(plain(text))
    if not weights:
        return {}
    body = weights.most_common(1)[0][0]
    found = {}
    for i, (y, x, size, text) in enumerate(rows):
        name = plain(text)
        if (
            not size
            or not name
            or len(name) > 130
            or name.casefold() == parent.casefold()
        ):
            continue
        bold = text.startswith("<strong>") and text.endswith("</strong>")
        if profile:
            if (
                profile["chapter_range"][0] <= page < profile["chapter_range"][1]
                and bold
                and abs(size - profile["section_size"]) < 0.1
            ):
                found[i] = 2
            continue
        depth = bookmarks.get((page, name.casefold()))
        if depth:
            found[i] = min(depth, 3)
            continue
        if name.isdigit() or (y < width * 0.13 and not bold and size < 1.25 * body):
            continue
        gap = i == 0 or y - rows[i - 1][0] > body * 1.6
        inset = x > width * 0.22
        if gap and size >= body * 1.04 and (bold or inset or size >= body * 1.22):
            found[i] = 2
    return found


def nested_links(key, entries):
    roots = []
    for item in entries:
        if item["level"] == 3 and roots:
            roots[-1][1].append(item)
        else:
            item["level"] = 2
            roots.append((item, []))

    def link(item, children=""):
        return f'<li><a href="{key}#{item["id"]}">{escape(item["title"])}</a>{children}</li>'

    def ordered(items):
        return "<ol>" + "".join(items) + "</ol>" if items else ""

    return ordered(
        [link(item, ordered([link(c) for c in children])) for item, children in roots]
    )
