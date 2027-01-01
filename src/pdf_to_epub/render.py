import re

import pymupdf as pdf

from .contents import candidate
from .graphics import regions
from .layout import BIB, CHAPTER, LEADER, numbered_depth, recover_marker
from .model import formatted, margin_key
from .navigation import detect, plain
from .tables import inside


def events(doc, p, profile, files, layout, info, source):
    n = p.number
    rows = []
    graphic = regions(
        doc[n - 1], p, info, files, conservative=bool(profile or layout["noisy_styles"])
    )
    for rect, markup in graphic:
        rows.append((rect.y0, rect.x0, 0, markup))
    for line in p.lines:
        region = next((html for rect, html in graphic if inside(rect, line)), None)
        if region is not None:
            if region.startswith("<table>"):
                source.append(line.text)
            elif region.startswith('<div id="comparison-'):
                source.append(re.sub(r"^o(?:\s+|$)", "", line.text))
            if line.text:
                info["graphic_text_lines"] = info.get("graphic_text_lines", 0) + 1
            continue
        x, y, _, _ = line.box
        html = formatted(line, profile)
        text = plain(html)
        if not text:
            continue
        if profile:
            remove = (
                y < profile["header"]
                or (y > profile["footer"] and re.fullmatch("[0-9ivx]+", text))
                or (n == profile["index"] and text == "Index")
            )
        else:
            remove = margin_key(p, line) in layout["repeated_edges"] or (
                y > 0.9 * p.height and text in (str(n), p.label)
            )
        if remove:
            info["removed_lines"] += 1
            continue
        if "�" in text or re.search(r"[-]", text):
            info["review"].append([n, "Suspicious character", text[:150]])
        rows.append((y, x, line.size, html))
        source.append(text)
    for j, box in enumerate(p.images):
        page = doc[n - 1]
        rect = pdf.Rect(box) & page.rect
        if rect.is_empty or any(abs(r & rect) > 0.95 * abs(rect) for r, _ in graphic):
            continue
        name = f"fig{n}-{j}.png"
        files[name] = page.get_pixmap(matrix=pdf.Matrix(3, 3), clip=rect).tobytes("png")
        rows.append(
            (
                rect.y0,
                rect.x0,
                0,
                f'<img src="{name}" alt="Illustration on PDF page {n}, image {j + 1}"/>',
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


def join_text(para, t, n, words, info, rules=None):
    if not para:
        return ""
    if para.endswith("­"):
        return para[:-1]
    if not para.endswith("-"):
        return para + " "
    a = re.search(r"([^\W\d_]+)-$", plain(para))
    b = re.match(r"([^\W\d_]+)", plain(t))
    if a and b:
        left, right = a[1].casefold(), b[1].casefold()
        token = a[1] + "-" + b[1]
        decision = (rules or {}).get(f"{n}:{token}")
        if decision:
            if decision not in ("join", "keep", "space"):
                raise ValueError("Unknown line break rule")
            info.setdefault("line_breaks", []).append([n, token, decision])
            if decision == "join":
                info["dehyphenated"] += 1
                return para[:-1]
            return para + " " if decision == "space" else para
        if (
            words[left + right] >= 2
            and not words[left + "-" + right]
            and not (words[left] and words[right])
        ):
            info["dehyphenated"] += 1
            return para[:-1]
        if not words[left + "-" + right]:
            info["review"].append([n, "Check line-end hyphen", a[1] + "-" + b[1]])
    return para


def merge_titles(rows, body, info):
    result = []
    for y, x, size, t in rows:
        if result and size >= 1.3 * body:
            a, b, c, old = result[-1]
            if (
                c >= 1.2 * body
                and 0 < y - a <= 2.1 * max(size, c)
                and (
                    abs(size - c) < 1
                    or plain(old).isdigit()
                    or CHAPTER.match(plain(old))
                )
            ):
                result[-1] = (y, x, max(c, size), old + " " + t)
                info["merged_headings"] += 1
                continue
        result.append((y, x, size, t))
    return result


def render(
    pages,
    allrows,
    start,
    end,
    profile,
    labels,
    children,
    bookmarks,
    parent,
    layout,
    words,
    info,
):
    body = layout["body_size"]
    listing = parent.strip().casefold() in (
        "table of contents",
        "contents",
        "list of figures",
    )
    bibliography = bool(BIB.fullmatch(parent.strip()))
    if bibliography:
        info["bibliography_page"] = start
    index = parent.strip().casefold() == "index"
    notes = parent.strip().casefold() in ("notes", "endnotes", "end notes")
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
        page = pages[n - 1]
        rows = merge_titles(allrows[n], body, info)
        if not rows:
            continue
        prelim = profile.get("preliminary", [])
        label = (
            (prelim[n - 1] if n <= len(prelim) else str(n - len(prelim)))
            if profile
            else (page.label or str(n))
        )
        labels.append((start, n, label))
        from html import escape

        anchor = f'<span epub:type="pagebreak" role="doc-pagebreak" id="p{n}" aria-label="{escape(label)}"/>'
        if profile and n == profile["index"]:
            flush()
            out.append("<h1>Index</h1>")
        left = (
            profile["margins"][n % 2]
            if profile
            else layout["margins"][n % 2] or min(r[1] for r in rows)
        )
        if not profile:
            recover_marker(rows, n, info, page.height)
        if listing and not profile:
            joined = []
            for y, x, size, t in rows:
                if (
                    joined
                    and abs(joined[-1][0] - y) < 2
                    and re.fullmatch(r"(?:[0-9]+|[ivxlcdm]+)", plain(t))
                ):
                    joined[-1][3] += " · " + t
                else:
                    if LEADER.search(plain(t)):
                        t = re.sub(r"(?:[.·]\s*){3,}|…+\s*", "· ", plain(t))
                        from html import escape

                        t = escape(t)
                        info["dotted_entries"] = info.get("dotted_entries", 0) + 1
                    joined.append([y, x, size, t])
            rows = joined
        depths = detect(rows, n, page.width, profile, bookmarks, parent)
        for i, (y, x, size, t) in enumerate(rows):
            entry = bibliography or index or (profile and n >= profile["references"])
            line = listing or (profile and n < profile["preface"])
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
                else size >= body * 1.28
            )
            if heading:
                t = re.sub(
                    r"(?<=[a-zA-Z])([*†‡])(?=(?:</(?:em|strong)>)*$)",
                    r"<sup>\1</sup>",
                    t,
                )
            depth = depths.get(i)
            if (
                not profile
                and size <= body
                and "<sup>" in t
                and (n, plain(t).casefold()) not in bookmarks
            ):
                depth = None
            if (
                not profile
                and n > 1
                and not line
                and not entry
                and not (n == start and plain(t).casefold() == parent.casefold())
            ):
                if (
                    not depth
                    and info.get("expanded_outline")
                    and n > 1
                    and candidate(rows, i, body, layout["line_spacing"])
                ):
                    depth = numbered_depth(plain(t))
                if (
                    round(size, 1) in layout["heading_sizes"]
                    and len(plain(t)) < 150
                    and len(plain(t).split()) < 24
                    and y > page.height * 0.08
                    and not (
                        len(plain(t).split()) > 5
                        and sum(len(w) == 1 for w in plain(t).split())
                        > len(plain(t).split()) * 0.45
                    )
                    and not plain(t).isdigit()
                ):
                    depth = numbered_depth(plain(t))
            if not profile and n == start and plain(t).casefold() == parent.casefold():
                depth = None
                heading = heading or size > body * 1.1
            if not profile and n == 1 and layout["document_type"] == "thesis":
                depth = None
                line = True
            heading = heading or depth
            newkind = (
                "entry"
                if entry
                else (
                    "line"
                    if line
                    else "quote"
                    if profile and size < profile["quote_size"]
                    else "body"
                )
            )
            marker = re.match(r"^(?:<sup>)?(?:\d{1,3}|[*†‡])(?:</sup>)?[.)]?\s+", t)
            if (
                not entry
                and not line
                and marker
                and (notes or (size < body * 0.94 and y > page.height * 0.55))
            ):
                newkind = "endnote" if notes else "note"
            elif (
                kind in ("note", "endnote")
                and prev
                and prev[0] == n
                and (notes or size < body * 0.94)
                and not heading
                and not marker
            ):
                newkind = kind
            indent = x - left
            if (
                entry
                and profile
                and n >= profile["index"]
                and indent > profile["column_width"] - 20
            ):
                indent -= profile["column_width"]
            new = (
                entry
                and indent < 5
                or not entry
                and newkind != "quote"
                and abs(indent - layout["indent"]) < 3
                or (marker and newkind in ("note", "endnote"))
            )
            if newkind == "quote" and indent > layout["indent"] + 6:
                new = True
            threshold = size * 1.6
            if not profile and abs(size - body) < 0.5:
                threshold = max(threshold, 1.35 * layout["line_spacing"])
            if prev and prev[0] == n and y - prev[1] > threshold:
                new = True
            if (
                newkind in ("note", "endnote")
                and kind == newkind
                and not marker
                and prev
                and prev[0] == n
            ):
                new = False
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
                para = (
                    join_text(para, t, n, words, info, info.get("line_break_rules"))
                    + anchor
                    + t
                )
            anchor = ""
            prev = n, y
    flush()
    return "\n".join(out)
