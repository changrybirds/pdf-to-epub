"""Inline text for complex tables. Never invent missing values."""

import re
from collections import Counter
from html import escape
from statistics import median
from xml.etree import ElementTree as ET

import pymupdf as pdf


def inside(rect, line):
    return rect.contains(pdf.Rect(line.box).tl + (1, line.size * 0.45))


def bands(lines):
    """Use line centres to tolerate small baseline differences between scripts."""

    def center(line):
        return (line.box[1] + line.box[3]) / 2

    result = []
    for line in sorted(lines, key=center):
        if not result or center(line) - center(result[-1][0]) > max(
            1.5, 0.35 * line.size
        ):
            result.append([])
        result[-1].append(line)
    return [sorted(row, key=lambda l: l.box[0]) for row in result]


def aligned(rows):
    """Require non-overlapping column bands and several complete data rows."""
    if not rows:
        return None
    width, count = Counter(map(len, rows)).most_common(1)[0]
    if width < 2 or count < max(3, len(rows) * 0.7):
        return None
    complete = [r for r in rows if len(r) == width]
    columns = list(zip(*complete))
    left = [min(l.box[0] for l in col) for col in columns]
    right = [max(l.box[2] for l in col) for col in columns]
    if any(end > start + 1 for end, start in zip(right, left[1:])):
        return None
    head = rows.index(complete[0])
    if head > 3:
        return None
    headers = [[l.text] for l in complete[0]]
    for row in reversed(rows[:head]):
        used = set()
        for line in row:
            mid = (line.box[0] + line.box[2]) / 2
            matches = [j for j in range(width) if left[j] - 3 <= mid <= right[j] + 3]
            if len(matches) != 1 or matches[0] in used:
                return None
            used.add(matches[0])
            headers[matches[0]].insert(0, line.text)
    body = []
    for i, row in enumerate(rows[head + 1 :], head + 1):
        if len(row) == width:
            body.append([l.text for l in row])
        elif (
            len(row) == 1
            and i + 1 < len(rows)
            and len(rows[i + 1]) == width
            and row[0].box[0] + 3 < median(l.box[0] for l in columns[0])
        ):
            body.append([row[0].text])
        else:
            return None
    return [" ".join(h) for h in headers], body


def transcription(lines):
    rows = bands(lines)
    grid = aligned(rows)
    if not grid:
        return (
            "lines",
            '<ol class="transcription">'
            + "\n".join(
                "<li>" + " · ".join(escape(l.text) for l in row) + "</li>"
                for row in rows
            )
            + "</ol>",
        )
    headers, data = grid
    html = ["<table><thead><tr>"]
    html.extend(f'<th scope="col">{escape(t)}</th>' for t in headers)
    html.append("</tr></thead><tbody>")
    for row in data:
        if len(row) == 1:
            html.append(f'<tr><th colspan="{len(headers)}">{escape(row[0])}</th></tr>')
        else:
            html.append(
                '<tr><th scope="row">'
                + escape(row[0])
                + "</th>"
                + "".join(f" <td>{escape(t)}</td>" for t in row[1:])
                + "</tr>"
            )
    html.append("</tbody></table>")
    return "grid", "\n".join(html)


def check_tokens(lines, markup):
    """Catch dropped or duplicated source tokens, including numerals and symbols."""
    expected = Counter(word for line in lines for word in line.text.split())
    actual = Counter(
        word for t in ET.fromstring(markup).itertext() for word in t.split()
    )
    # Separators between text fragments in the fallback are layout, not data.
    if markup.startswith("<ol"):
        actual["·"] -= len(lines) - markup.count("<li>")
    if actual - expected or expected - actual:
        raise ValueError("Table transcription failed token check")


def symbol_links(body, markup, n, source, filename):
    """Link only a unique marker and unique note on this physical page."""
    start = body.index(f'id="p{n}"')
    boundary = body.find('epub:type="pagebreak"', start)
    if boundary < 0:
        boundary = len(body)
    segment = body[start:boundary]
    count = 0
    for i, symbol in enumerate("*†‡"):
        marker = f'<p class="note">{symbol} '
        if segment.count(marker) != 1 or markup.count(symbol) != 1:
            continue
        if not re.search(r"(?<=\w)" + re.escape(symbol) + r"(?=<|\s|$)", markup):
            continue
        uid = f"table-{n}-{i}"
        markup = markup.replace(
            symbol,
            f'<a epub:type="noteref" id="ref-{uid}" href="{source}#note-{uid}"><sup>{symbol}</sup></a>',
            1,
        )
        segment = segment.replace(
            marker,
            f'<p class="table-note" id="note-{uid}"><a href="{filename}#ref-{uid}" aria-label="Return to table marker">{symbol}</a> ',
            1,
        )
        count += 1
    return body[:start] + segment + body[boundary:], markup, count


def inline_tables(files, labels, pages, info):
    destinations = {n: f"s{start}.xhtml" for start, n, _ in labels}

    details = []
    for region in info.get("regions", []):
        if region["kind"] != "table image":
            continue
        n = region["page"]
        rect = pdf.Rect(region["box"])
        lines = [l for l in pages[n - 1].lines if l.text and inside(rect, l)]
        if not lines:
            info["review"].append(
                [n, "Image-only table", "No text layer. OCR required."]
            )
            continue
        key = destinations[n]
        uid = region["uid"]
        mode, markup = transcription(lines)
        check_tokens(lines, markup)
        inline = mode == "grid"
        # A symbol repeated across tables cannot be assigned by page alone.
        if (
            sum(r["page"] == n and r["kind"] != "figure image" for r in info["regions"])
            == 1
        ):
            body, markup, count = symbol_links(files[key], markup, n, key, key)
        else:
            body, count = files[key], 0
        image = f'<img src="fig{uid}-region.png"'
        if body.count(image) != 1:
            raise ValueError("Missing table image")
        start = body.index(image)
        end = body.index("/>", start) + 2
        caption = region["caption"]
        if inline:
            region["kind"] = "inline grid"
            markup = markup.replace(
                "<table>", f'<table aria-label="{escape(caption)}">', 1
            )
            files[key] = (
                body[:start]
                + f'<div id="inline-table-{uid}" class="scroll">{markup}</div>'
                + body[end:]
            )
        else:
            region["kind"] = "inline transcription"
            tip = (
                "Transcription by line. Check column alignment against the image above."
            )
            files[key] = (
                body[:end]
                + f'<div id="inline-table-{uid}"><p class="line">{tip}</p>{markup}</div>'
                + body[end:]
            )
            info["review"].append([n, "Table transcription", caption])
        details.append(
            dict(
                page=n,
                mode=mode,
                uid=uid,
                document=key,
                source_lines=len(lines),
                note_pairs=count,
                tokens_verified=True,
            )
        )
    info["searchable_tables"] = details
    info["table_assessments"] = [
        dict(
            page=r["page"],
            uid=r["uid"],
            caption=r["caption"],
            outcome=r["kind"],
            document=destinations[r["page"]],
        )
        for r in info.get("regions", [])
        if r["kind"] != "figure image"
    ] + [
        dict(page=n, caption=text, outcome=reason)
        for n, reason, text in info["review"]
        if reason in ("Unresolved table candidate", "Unresolved ruled grid")
    ]
    info["table_note_links"] = sum(item["note_pairs"] for item in details)
