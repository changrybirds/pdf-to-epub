"""Document-wide layout evidence independent of any particular edition."""

import re
from collections import Counter, defaultdict

from .navigation import plain

CHAPTER = re.compile(
    r"^(?:chapter|part|book)\s+(?:\d+|[ivxlcdm]+|one|two|three|four|five|six|seven|eight|nine|ten)\b",
    re.I,
)
BIB = re.compile(
    r"^(?:references|bibliography|works cited|literature cited|selected bibliography)$",
    re.I,
)
LEADER = re.compile(r"(?:[.·]\s*){3,}|…+")


def roman(n):
    result = ""
    for value, token in [
        (1000, "m"),
        (900, "cm"),
        (500, "d"),
        (400, "cd"),
        (100, "c"),
        (90, "xc"),
        (50, "l"),
        (40, "xl"),
        (10, "x"),
        (9, "ix"),
        (5, "v"),
        (4, "iv"),
        (1, "i"),
    ]:
        count, n = divmod(n, value)
        result += token * count
    return result


def classify(pages):
    text = " ".join(l.text for p in pages[:2] for l in p.lines if l.text).casefold()
    if re.search(r"\b(dissertation|thesis)\b", text) and re.search(
        r"\b(degree|university|doctor|master|submitted)\b", text
    ):
        return "thesis"
    if re.search(r"\b(?:journal of|doi[:.]|doi.org/)", text) and len(pages) < 80:
        return "article"
    if "edited by" in text:
        return "edited volume"
    if "textbook" in text:
        return "textbook"
    return "book" if len(pages) > 50 else "document"


def enrich(meta, pages, layout):
    lines = [l for l in pages[0].lines if l.text]
    if not lines:
        return
    if not meta.get("title"):
        candidates = [
            l
            for l in lines
            if l.box[1] < pages[0].height * 0.65
            and l.size >= 1.28 * layout["body_size"]
        ]
        if candidates:
            first = max(candidates, key=lambda l: l.size)
            title = [first]
            for line in lines[lines.index(first) + 1 :]:
                if (
                    abs(line.size - first.size) > 0.5
                    or line.box[1] - title[-1].box[1] > first.size * 1.8
                ):
                    break
                title.append(line)
            name = " ".join(l.text for l in title)
            if 5 < len(name) < 250 and not CHAPTER.match(name):
                meta["title"] = name
    if layout["document_type"] == "thesis":
        text = " ".join(l.text for l in lines)
        for k, pat in [
            ("institution", r"(?:faculty of|submitted to) (.{2,65}? university)\b"),
            ("department", r"department of (.+?)(?= (?:advis[eo]r|supervisor|by)[: ])"),
            ("adviser", r"(?:advis[eo]r|supervisor):\s*(.+?)$"),
            ("degree", r"degree of (.+?)(?= (?:recommended|in |by |department))"),
        ]:
            if k == "adviser":
                match = next(
                    (m for l in lines if (m := re.match(pat, l.text, re.I))), None
                )
            else:
                match = re.search(pat, text, re.I)
            if match:
                meta[k] = match[1].title() if match[1].isupper() else match[1]
        years = re.findall(r"\b(?:19|20)\d\d\b", text)
        if years:
            meta.setdefault("year", years[-1])


def infer(pages, layout):
    body = layout["body_size"]
    gaps = Counter()
    indents = Counter()
    sizes = defaultdict(set)
    romans = []
    bibliography = False
    for p in pages:
        if any(BIB.fullmatch(l.text) and l.size > body * 1.1 for l in p.lines):
            bibliography = True
        left = layout["margins"][p.number % 2]
        prev = None
        for l in sorted(p.lines, key=lambda l: l.box[1]):
            if not l.text:
                continue
            x, y = l.box[:2]
            if (
                p.number <= min(layout["print_offset"] or 0, 100)
                and (y < 0.1 * p.height or y > 0.9 * p.height)
                and l.text.lower() == roman(p.number)
            ):
                romans.append(p.number)
            if (
                body * 1.08 <= l.size < body * 1.28
                and len(l.text) < 150
                and not l.text.isnumeric()
            ):
                sizes[round(l.size, 1)].add(p.number)
            if abs(l.size - body) > 0.25 or len(l.text) < 30:
                continue
            if prev is not None:
                delta = y - prev
                if body * 0.95 < delta < body * 3:
                    gaps[round(delta)] += 1
            if not bibliography and body * 0.55 < x - left <= body * 4:
                indents[round(x - left)] += 1
            prev = y
    # Scanned OCR layers often vary in size on every line. Avoid interpreting
    # a continuous spread of sizes as a hierarchy of display styles.
    recurring = [
        s for s, nums in sizes.items() if len(nums) >= max(3, len(pages) * 0.025)
    ]
    noisy = len(recurring) > 4
    spacing = gaps.most_common(1)[0][0] if gaps else 0
    if spacing >= body * 1.55 and indents:
        layout["indent"] = indents.most_common(1)[0][0]
    layout.update(
        noisy_styles=noisy,
        line_spacing=spacing,
        document_type=classify(pages),
        roman_folios=len(set(romans)) >= 2,
        heading_sizes=[]
        if noisy
        else sorted(
            s for s, nums in sizes.items() if len(nums) >= max(3, len(pages) * 0.025)
        ),
    )


def numbered_depth(text):
    return 3 if re.match(r"^\d+(?:\.\d+)+[.)]?\s+", text) else 2


def toc_name(rows, fallback, body):
    parts = []
    prev = 0
    for y, x, size, t in rows:
        if not parts:
            if not CHAPTER.fullmatch(plain(t)):
                continue
        elif size < 1.28 * body or y - prev > 2.2 * size:
            break
        parts.append(plain(t))
        prev = y
    return " ".join(parts) if len(parts) > 1 else fallback


def recover_marker(rows, n, info, height):
    """Only a unique punctuation-adjacent number preceding its own small-print note."""
    for j, (y, x, size, t) in enumerate(rows):
        if not (size < info["layout"]["body_size"] * 0.94 and y > height * 0.55):
            continue
        m = re.match(r"^(\d{1,3})[.)]?\s+", plain(t))
        if not m:
            continue
        num = m[1]
        if any(f"<sup>{num}</sup>" in v for *_, v in rows[:j]):
            continue
        pattern = re.compile(r"(?<=[.!?])" + num + r"(?=\s+[A-Z]|$)")
        hits = [
            i
            for i, (_, _, s, v) in enumerate(rows[:j])
            if s >= info["layout"]["body_size"] * 0.98 and pattern.search(v)
        ]
        if len(hits) != 1:
            continue
        i = hits[0]
        a, b, c, v = rows[i]
        if len(pattern.findall(v)) != 1 or re.search(r"\d\." + num + r"\b", v):
            continue
        rows[i] = (a, b, c, pattern.sub(f"<sup>{num}</sup>", v))
        info.setdefault("recovered_markers", []).append([n, num])
