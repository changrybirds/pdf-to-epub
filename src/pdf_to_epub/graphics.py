"""Preserve captioned diagrams and tables as coherent units."""

import re
from html import escape

import pymupdf as pdf

CAPTION = re.compile(
    r"^(figure|fig\.?|table)\s+\d+(?:\.\d+)*(?:\s*\(continued\))?[.:–—]", re.I
)
END = re.compile(r"^(?:sources?|notes?)\s*:", re.I)


def grid_html(grid):
    if len(grid) < 2 or not 2 <= len(grid[0]) <= 6:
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


def regions(page, p, info, files):
    lines = sorted(
        (l for l in p.lines if l.text and l.box[1] < p.height * 0.91),
        key=lambda l: l.box[1],
    )
    caps = [l for l in lines if CAPTION.match(l.text)]
    if not caps:
        return []
    info.setdefault("caption_pages", []).append(p.number)
    if len(caps) > 1:
        info["review"].append(
            [p.number, "Multiple captions", "Check graphics individually"]
        )
        return []
    cap = caps[0]
    table = cap.text.lower().startswith("table")
    # A caption alone is not evidence of a graphic.
    boxes = [pdf.Rect(b) for b in p.images]
    drawings = [r for r in page.cluster_drawings() if r.width > 20 and r.height > 12]
    boxes += drawings
    top = cap.box[3] + 1
    bottom = min(
        (l.box[1] for l in lines if l.box[1] > top and END.match(l.text)),
        default=p.height * 0.91,
    )
    markup = None
    if table:
        grids = page.find_tables().tables if drawings else []
        if len(grids) == 1 and grids[0].bbox[1] >= top - 4:
            grid = grids[0]
            rect = pdf.Rect(grid.bbox)
            cells = grid.extract()
            # A grid parser may drop text even when dimensions look plausible.
            if "".join(page.get_textbox(rect).split()) == "".join(
                "".join(c or "" for c in row) for row in cells
            ).replace(" ", "").replace("\n", ""):
                markup = grid_html(cells)
        else:
            content = [l for l in lines if top <= l.box[1] < bottom]
            if len(content) < 8 or len({round(l.box[0]) for l in content}) < 3:
                return []
            rect = pdf.Rect(0, top, p.width, max(l.box[3] for l in content))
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
    if rect.height < 20:
        return []
    kind = "html table" if markup else "table image" if table else "figure image"
    if not markup:
        name = f"fig{p.number}-region.png"
        files[name] = page.get_pixmap(matrix=pdf.Matrix(3, 3), clip=rect).tobytes("png")
        markup = f'<img src="{name}" alt="{escape(cap.text)}"/>'
    info.setdefault("regions", []).append(
        dict(page=p.number, kind=kind, caption=cap.text, box=list(rect))
    )
    return [(rect, markup)]
