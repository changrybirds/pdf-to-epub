"""Recover a shared row and parallel lists from ruled comparison tables."""

import re
from html import escape

from .tables import bands


def _items(lines):
    """Keep bullet continuations in their own column. Reject unmarked prose."""
    items = []
    for row in bands(lines):
        text = " ".join(l.text for l in row)
        match = re.fullmatch(r"([-–•○o])\s+(.+)", text)
        if match:
            if match[1] in ("o", "○") and items:
                items[-1][1].append(match[2])
            else:
                items.append([match[2], []])
        elif not items:
            return None
        elif items[-1][1]:
            items[-1][1][-1] += " " + text
        else:
            items[-1][0] += " " + text
    if not items:
        return None
    html = "<ul>"
    for title, children in items:
        html += "<li>" + escape(title)
        if children:
            html += (
                "<ul>"
                + "".join("<li>" + escape(child) + "</li>" for child in children)
                + "</ul>"
            )
        html += "</li>"
    return html + "</ul>"


def _clusters(values):
    groups = []
    for value in sorted(values):
        if not groups or value - groups[-1][-1] > 2:
            groups.append([])
        groups[-1].append(value)
    return [sum(g) / len(g) for g in groups]


def comparison(lines, rules, caption):
    """Only accept a complete three-column outline with a missing internal rule."""
    vertical = [r for r in rules if r.width <= 2 and r.height > 8]
    xs = _clusters([(r.x0 + r.x1) / 2 for r in vertical])
    ys = _clusters([(r.y0 + r.y1) / 2 for r in rules if r.height <= 2 and r.width > 12])
    if len(xs) != 4 or len(ys) < 3:
        return None
    first, divider = xs[1:3]
    header = [l for l in lines if l.box[1] < ys[0]]
    if len(header) != 2:
        return None
    header.sort(key=lambda l: l.box[0])
    if not (first < header[0].box[0] < divider < header[1].box[0]):
        return None
    output = [
        '<table class="compare" aria-label="'
        + escape(caption)
        + '"><thead><tr><td></td>'
    ]
    output.extend(f'<th scope="col">{escape(l.text)}</th>' for l in header)
    output.append("</tr></thead><tbody>")
    widths = set()
    used = len(header)
    for top, bottom in zip(ys, ys[1:]):
        group = [l for l in lines if top <= l.box[1] < bottom]
        used += len(group)
        labels = [l for l in group if l.box[0] < first]
        if len(labels) != 1 or labels[0].box[2] > first + 1:
            return None
        output.append('<tr><th scope="row">' + escape(labels[0].text) + "</th>")
        cells = [l for l in group if l.box[0] >= first]
        split = any(
            abs(r.x0 - divider) < 2 and r.y0 < bottom - 2 and r.y1 > top + 2
            for r in vertical
        )
        if split and any(l.box[0] < divider < l.box[2] - 1 for l in cells):
            return None
        columns = (
            [
                [l for l in cells if l.box[0] < divider],
                [l for l in cells if l.box[0] >= divider],
            ]
            if split
            else [cells]
        )
        widths.add(len(columns))
        for column in columns:
            content = _items(column)
            if not content:
                return None
            output.append(("<td>" if split else '<td colspan="2">') + content + "</td>")
        output.append("</tr>")
    if used != len(lines) or widths != {1, 2}:
        return None
    return "".join(output) + "</tbody></table>"
