"""Geometry-preserving intermediate representation. No PDF text is sent off-device."""

import hashlib
import json
import os
import re
import tempfile
import unicodedata
from collections import Counter
from dataclasses import asdict, dataclass
from html import escape

import pymupdf as pdf


@dataclass
class Line:
    box: list
    spans: list

    @property
    def text(self):
        return "".join(s[0] for s in self.spans).strip()

    @property
    def size(self):
        return max((s[1] for s in self.spans if s[0].strip()), default=0)


@dataclass
class Page:
    number: int
    width: float
    height: float
    label: str
    lines: list
    images: list

    @classmethod
    def extract(cls, p):
        lines = []
        for b in p.get_text(
            "dict", flags=pdf.TEXTFLAGS_DICT & ~pdf.TEXT_PRESERVE_IMAGES
        )["blocks"]:
            for line in b.get("lines", []):
                spans = [
                    [
                        re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "�", s["text"]),
                        round(s["size"], 2),
                        s["flags"],
                        s["font"],
                    ]
                    for s in line["spans"]
                ]
                if spans:
                    lines.append(Line(list(line["bbox"]), spans))
        return cls(
            p.number + 1,
            p.rect.width,
            p.rect.height,
            p.get_label(),
            lines,
            [list(i["bbox"]) for i in p.get_image_info()],
        )


def load_pages(doc, digest, cache):
    if not cache:
        return [Page.extract(p) for p in doc], False
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = cache / f"lines-v1-{pdf.VersionBind}-{digest}.json"
    if path.exists():
        data = json.loads(path.read_text(encoding="utf8"))
        for p in data:
            p["lines"] = [Line(**line) for line in p["lines"]]
        return [Page(**p) for p in data], True
    pages = [Page.extract(p) for p in doc]
    with tempfile.NamedTemporaryFile(
        mode="w", dir=cache, delete=False, encoding="utf8"
    ) as f:
        json.dump([asdict(p) for p in pages], f, ensure_ascii=False)
    os.replace(f.name, path)
    return pages, False


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1048576), b""):
            h.update(block)
    return h.hexdigest()


def clean(t, profile):
    if profile and profile.get("repair_ligatures"):
        t = re.sub(r"\bT (?=[a-z])", "Th", t)
        t = re.sub(r"([ﬀ-ﬄ]) ", r"\1", t)
    return re.sub("[ﬀ-ﬄ]", lambda m: unicodedata.normalize("NFKC", m[0]), t)


def margin_key(p, line):
    if not line.text:
        return ""
    y = line.box[1] / p.height
    if 0.09 < y < 0.9 or len(line.text) > 95:
        return ""
    return ("top:" if y < 0.5 else "bottom:") + re.sub(
        r"\d+", "#", line.text.casefold()
    )


def mode(weights, default):
    return weights.most_common(1)[0][0] if weights else default


def analyze(pages, profile):
    fonts = Counter()
    sizes = Counter()
    edges = Counter()
    left = [Counter(), Counter()]
    sparse = []
    words = Counter()
    for p in pages:
        edges.update(set(filter(None, (margin_key(p, l) for l in p.lines))))
        text = " ".join(clean(l.text, profile) for l in p.lines)
        if len(text.strip()) < 40:
            sparse.append(p.number)
        words.update(re.findall(r"\b[^\W\d_]+(?:-[^\W\d_]+)*\b", text.casefold()))
        for l in p.lines:
            if len(l.text) > 35:
                left[p.number % 2][round(l.box[0])] += 1
            for t, size, _, font in l.spans:
                fonts[font] += len(t)
                sizes[round(size, 1)] += len(t)
    body = mode(sizes, 11)
    margins = [mode(c, 0) for c in left]
    indents = Counter(
        round(l.box[0]) - margins[p.number % 2]
        for p in pages
        for l in p.lines
        if len(l.text) > 25 and 0.5 * body < l.box[0] - margins[p.number % 2] < 2 * body
    )
    layout = dict(
        print_offset=printed_offset(pages),
        body_size=body,
        font=mode(fonts, ""),
        margins=margins,
        indent=mode(indents, body),
        repeated_edges=sorted(
            k for k, v in edges.items() if v >= max(3, len(pages) * 0.12)
        ),
        sparse_pages=sparse,
    )
    from .layout import infer

    infer(pages, layout)
    return layout, words


def apply_corrections(pages, rules):
    for rule in rules:
        n = rule["page"]
        if not 1 <= n <= len(pages) or not rule["original"]:
            raise ValueError("Invalid correction")
        matches = [
            s
            for line in pages[n - 1].lines
            for s in line.spans
            if rule["original"] in s[0]
        ]
        if len(matches) != 1 or matches[0][0].count(rule["original"]) != 1:
            raise ValueError(f"Correction must match exactly once on PDF page {n}")
        matches[0][0] = matches[0][0].replace(rule["original"], rule["replacement"])


def formatted(line, profile):
    parts = []
    for t, _, flags, _ in line.spans:
        t = escape(clean(t, profile))
        for flag, tag in [(1, "sup"), (2, "em"), (16, "strong")]:
            if flags & flag and t.strip():
                t = f"<{tag}>{t}</{tag}>"
        parts.append(t)
    return "".join(parts).strip()


def metadata(doc, pages, profile):
    m = dict(doc.metadata)
    text = "\n".join(clean(l.text, profile) for p in pages[:6] for l in p.lines)
    isbn = re.search(r"ISBN(?:-1[03])?[: ]+([\dX -]{10,20})", text, re.IGNORECASE)
    if isbn:
        code = re.sub("[ -]", "", isbn[1])
        if len(code) in (10, 13):
            m["isbn"] = code
    pub = re.search(r"(?im)^This edition published by (.+?) (\d{4})$", text)
    if pub:
        m.update(publisher=pub[1], year=pub[2])
    for k in ["title", "author", "publisher", "year", "isbn", "language"]:
        if profile.get(k):
            m[k] = profile[k]
    return {
        k: m[k]
        for k in ("title", "author", "publisher", "year", "isbn", "language")
        if m.get(k)
    }


def printed_offset(pages):
    """Require consistent numeric folios over a substantial share of the book."""
    offsets = Counter()
    for p in pages:
        candidates = set()
        for line in p.lines:
            folio = line.text.replace(" ", "")
            if margin_key(p, line) and re.fullmatch("[0-9]{1,4}", folio):
                value = int(folio)
                if 0 < value <= p.number:
                    candidates.add(p.number - value)
        offsets.update(candidates)
    if not offsets:
        return None
    offset, count = offsets.most_common(1)[0]
    if count >= max(4, len(pages) * 0.45) and count >= 0.85 * sum(offsets.values()):
        return offset
    return None
