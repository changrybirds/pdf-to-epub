"""Preserve captioned diagrams and tables as coherent units."""

import re
from html import escape

import pymupdf as pdf

from .comparison import comparison
from .tables import aligned, bands, inside

CAPTION = re.compile(
    r"^(figure|fig\.?|table)\s+(?:[A-Z]?\d+(?:\.\d+)*|[IVXLCDM]+(?:\.\d+)*)(?:\s*\(continued\))?(?:\.(?!\d)|[:–—-]|$|\s+(?-i:[A-Z]))",
    re.I,
)
END = re.compile(r"^(?:sources?|notes?)\s*:", re.I)


def grid_html(grid):
    if len(grid) < 2 or len(grid[0]) < 2:
        return None
    rows = []
    for i, row in enumerate(grid):
        if (
            len(row) != len(grid[0])
            or any(cell is None for cell in row)
            or not any(row)
        ):
            return None
        tag = "th" if i == 0 else "td"
        rows.append(
            "<tr>" + "".join(f"<{tag}>{escape(cell)}</{tag}>" for cell in row) + "</tr>"
        )
    return "<table><tbody>" + "".join(rows) + "</tbody></table>"


def regions(page, p, info, files, conservative=False):
    lines = sorted(
        (l for l in p.lines if l.text and l.box[1] < p.height * 0.91),
        key=lambda l: l.box[1],
    )
    caps = [l for l in lines if CAPTION.match(l.text)]
    if caps:
        info.setdefault("caption_pages", []).append(p.number)
    # Only probe uncaptioned pages with evidence of vector rules.
    if not caps and not page.get_cdrawings():
        return []
    drawings = [r for r in page.cluster_drawings() if r.width > 20 and r.height > 12]
    boxes = [pdf.Rect(b) for b in p.images] + drawings
    grids = page.find_tables().tables if drawings else []
    result = []

    def assess(cap, bottom, index):
        uid = str(p.number) if index == 1 else f"{p.number}-{index}"
        table = cap.text.lower().startswith("table")
        candidates = [
            g for g in grids if g.bbox[1] >= cap.box[3] - 3 and g.bbox[3] <= bottom + 2
        ]
        if conservative and not table:
            found = []
        else:
            found = _region(
                page,
                p,
                info,
                files,
                lines,
                cap,
                boxes,
                candidates,
                bottom,
                uid,
                result,
                conservative,
            )
        if found:
            result.extend(found)
        elif table:
            info["review"].append(
                [p.number, "Unresolved table candidate", cap.text[:150]]
            )

    for i, cap in enumerate(caps):
        bottom = caps[i + 1].box[1] if i + 1 < len(caps) else p.height * 0.91
        assess(cap, bottom, i + 1)
    # An isolated ruled grid can be recognized even without a caption.
    for i, g in enumerate(grids, len(caps) + 1):
        rect = pdf.Rect(g.bbox)
        if any(rect.intersects(r) for r, _ in result):
            continue
        cells = g.extract()
        if len(cells) < 2 or len(cells[0]) < 2:
            continue
        html = _ruled(page, rect, cells)
        if not html or any(not c for c in cells[0]) or rect.y1 > p.height * 0.94:
            info["review"].append([p.number, "Unresolved ruled grid", str(rect)])
            continue
        uid = f"{p.number}-{i}"
        info.setdefault("regions", []).append(
            dict(page=p.number, uid=uid, kind="html table", caption="", box=list(rect))
        )
        result.append((rect, html))
    return result


def _ruled(page, rect, cells):
    source = "".join(page.get_textbox(rect).split())
    extracted = "".join("".join((cell or "").split()) for row in cells for cell in row)
    return grid_html(cells) if source and source == extracted else None


def _region(
    page, p, info, files, lines, cap, boxes, grids, limit, uid, previous, conservative
):
    table = cap.text.lower().startswith("table")
    top = cap.box[3] + 1
    bottom = min(
        (l.box[1] for l in lines if top < l.box[1] < limit and END.match(l.text)),
        default=limit,
    )
    markup = None
    if table:
        if len(grids) > 1:
            return []
        if grids and grids[0].bbox[3] <= bottom + 2:
            grid = grids[0]
            rect = pdf.Rect(grid.bbox)
            markup = _ruled(page, rect, grid.extract())
            if conservative and not markup:
                return []
        else:
            content = [l for l in lines if top <= l.box[1] < bottom]
            rows = bands(content)
            images = [
                pdf.Rect(b)
                for b in p.images
                if top <= b[1] and b[3] <= bottom and b[2] - b[0] > 60
            ]
            if len(images) == 1 and not any(inside(images[0], l) for l in content):
                info["review"].append(
                    [p.number, "Possible image-only table", cap.text[:150]]
                )
                return []
            while (
                rows
                and len(rows[-1]) == 1
                and not rows[-1][0].text.startswith(("-", "•", "o "))
            ):
                rows.pop()
            if (
                sum(len(row) >= 2 for row in rows) < 3
                or len(rows[0]) == 1
                and len(rows[0][0].text) > 75
            ):
                return []
            if conservative and (
                not aligned(rows) or any(len(r) != len(rows[0]) for r in rows)
            ):
                return []
            rect = pdf.Rect(0, top, p.width, max(l.box[3] for row in rows for l in row))
            # Keep list continuations in a bounded, ruled comparison.
            rect.y1 = max(
                [rect.y1]
                + [
                    b.y1
                    for b in boxes
                    if b.y0 >= top - 4 and b.y0 < rect.y1 and b.y1 <= bottom
                ]
            )
    elif boxes:
        # Include text labels outside the drawing paths, but exclude surrounding prose.
        group = [b for b in boxes if b.y1 <= cap.box[1] + 3]
        if group and cap.box[1] - max(b.y1 for b in group) < 65:
            bottom = cap.box[1] - 1
            top = min(b.y0 for b in group)
            top = min(
                [top]
                + [
                    l.box[1]
                    for l in lines
                    if top - 35 <= l.box[1] < top and len(l.text) < 40
                ]
            )
        else:
            group = [b for b in boxes if b.y0 >= top - 4 and b.y0 < bottom]
            if not group:
                return []
            bottom = min(bottom, max(b.y1 for b in group) + 6)
        rect = pdf.Rect(0, top, p.width, bottom)
    else:
        return []
    rect = (rect + (-2, -2, 2, 2)) & page.rect
    if rect.is_empty or rect.height < 20:
        return []
    if rect.y0 >= cap.box[1]:
        rect.y0 = max(rect.y0, cap.box[3])
    else:
        rect.y1 = min(rect.y1, cap.box[1])
    if rect.height < 20 or any(rect.intersects(r) for r, _ in previous):
        return []
    kind = "html table" if markup else "table image" if table else "figure image"
    if not markup:
        name = f"fig{uid}-region.png"
        files[name] = page.get_pixmap(matrix=pdf.Matrix(3, 3), clip=rect).tobytes("png")
        markup = f'<img src="{name}" alt="{escape(cap.text)}"/>'
    if kind == "table image":
        lines = [l for l in p.lines if l.text and inside(rect, l)]
        rules = [
            path["rect"]
            for path in page.get_drawings()
            if rect.intersects(path["rect"])
        ]
        native = comparison(lines, rules, cap.text)
        if native:
            kind = "comparison table"
            markup = f'<div id="comparison-{uid}">{native}</div>'
    info.setdefault("regions", []).append(
        dict(page=p.number, uid=uid, kind=kind, caption=cap.text, box=list(rect))
    )
    return [(rect, markup)]
