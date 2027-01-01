"""Conservative cross references. Leave ambiguous markers alone."""

import re
from collections import defaultdict
from html import escape


def note_links(files, spine, info):
    refs = defaultdict(list)
    notes = defaultdict(list)
    for key in spine:
        body = files[key]
        # Exclude note labels themselves from the callout search.
        note_starts = {
            m.end()
            for m in re.finditer(
                r'<p class="(?:note|endnote)">(?:<span [^>]+/>)?', body
            )
        }
        for m in re.finditer(r"<sup>\s*(\d{1,3}|[*†‡])\s*</sup>", body):
            if m.start() in note_starts:
                continue
            refs[m[1]].append((key, m))
        for m in re.finditer(
            r'<p class="(note|endnote)">((?:<span [^>]+/>)?)(?:<sup>)?(\d{1,3}|[*†‡])(?:</sup>)?([.)]?)\s+(.+?)</p>',
            body,
        ):
            notes[m[3]].append((key, m))
    edits = defaultdict(list)
    count = 0
    used = set()
    for number, items in notes.items():
        for key, m in items:
            matches = refs[number]
            if m[1] == "note":
                matches = [r for r in matches if r[0] == key]
            if (
                len(matches) != 1
                or len([k for k, _ in items if k == key or m[1] == "endnote"]) != 1
            ):
                continue
            source, ref = matches[0]
            if (source, ref.start()) in used or "<sup>" in m[5]:
                continue
            used.add((source, ref.start()))
            count += 1
            tag = "footnote" if m[1] == "note" else "endnote"
            edits[source].append(
                (
                    ref.start(),
                    ref.end(),
                    f'<a id="ref{count}" epub:type="noteref" href="{key}#note{count}">{ref[0]}</a>',
                )
            )
            edits[key].append(
                (
                    m.start(),
                    m.end(),
                    f'{m[2]}<aside epub:type="{tag}" id="note{count}"><p><a href="{source}#ref{count}" aria-label="Back to reference {number}">{number}</a>{m[4]} {m[5]}</p></aside>',
                )
            )
    for key, changes in edits.items():
        for a, b, value in sorted(changes, reverse=True):
            files[key] = files[key][:a] + value + files[key][b:]
    info.update(
        note_links=count,
        unmatched_note_candidates=sum(map(len, notes.values())) - count,
    )


def link_pages(files, spine, labels, toc, info):
    targets = {label: f"s{start}.xhtml#p{page}" for start, page, label in labels}
    repeated = set()
    seen = set()
    for _, _, label in labels:
        if label in seen:
            repeated.add(label)
        seen.add(label)
    counts = {"index": 0, "contents": 0, "figures": 0}

    def link(m):
        label = m[1]
        if label in repeated or label not in targets:
            return m[0]
        counts[part] += 1
        return f'<a href="{escape(targets[label])}">{label}</a>' + m[2]

    def entry(m):
        t = m[2]
        if "<a " in t:
            return m[0]
        if part == "index":
            # Link only locator lists following a comma, never years in the headword.
            t = re.sub(r"(?<=, )(\d{1,4})(f?(?:[–-]\d+)?)(?=,|;|$|\s*</em>)", link, t)
        else:
            t = re.sub(r"(?<= · )(\d+|[ivxlcdm]+)()$", link, t)
        return m[1] + t + "</p>"

    for key in spine:
        name = toc[int(key[1:-6])].strip().casefold()
        part = {
            "contents": "contents",
            "table of contents": "contents",
            "index": "index",
            "list of figures": "figures",
        }.get(name)
        if part:
            files[key] = re.sub(r'(<p class="\w+">)(.*?)</p>', entry, files[key])
    info["page_links"] = counts


def continue_across_notes(body):
    """Keep a sentence together when linked notes interrupt a PDF page turn."""
    rows = body.splitlines()
    out = []
    for row in rows:
        if re.match(r'<p class="body"><span [^>]+/>[a-z]', row):
            i = len(out) - 1
            while i >= 0 and out[i].startswith("<aside "):
                i -= 1
            if (
                i >= 0
                and i < len(out) - 1
                and out[i].startswith('<p class="body">')
                and re.search(r"[a-z,–-]</p>$", out[i])
            ):
                sep = "" if out[i].endswith("-</p>") else " "
                out[i] = out[i][:-4] + sep + row[len('<p class="body">') :]
                continue
        out.append(row)
    return "\n".join(out)
