---
name: pdf-to-epub
description: Convert academic PDFs to EPUB 3 locally, review extraction and note links, save verified corrections, and compare ebook revisions.
---

Use the installed pdf-to-epub CLI. For an editable checkout see README.md. Preserve PDFs and earlier editions. Keep source material, filenames, book-specific settings and reports private. Do not upload them.

1. Run `pdf-to-epub inspect INPUT.pdf --local-only` on macOS for a local-only request or a collection. Review page labels, body type, sparse pages and chapter structure. If the route says review, assess the need for OCR. Use the source fingerprint for edition-specific profiles. For sensitive materials use --no-cache on every call.
2. Run `pdf-to-epub convert INPUT.pdf -o NEW.epub` with a fresh name. Add `--compare OLD.epub` when revising. Read both reports. Confirm EPUBCheck ran and passed. If unavailable, use the validate extra or explicitly disclose the missing check.
3. Inspect PDF and EPUB samples from opening, middle and end. Verify nested titles and actual link destinations, page offsets, note callouts and returns, figure order and any omitted pages. Look for running text misclassified as headings or headers. Examine flagged hyphenations in context. A passing validator and equal letter totals do not prove fidelity.
4. Apply high-confidence source-backed repairs to private fingerprinted profiles. Keep ambiguous wording unchanged. For a recurring extraction defect prefer a general code fix with a synthetic regression test. Rebuild under a fresh name, check differences against the original and report any unresolved risks.
5. Return the EPUB and HTML review with a short comparison, validation findings and limitations. Do not replace the reader's imported copy or publish changes without authorization.

## Blind tests and regressions

Set PDF_TO_EPUB_PROFILES to a new empty directory and pass --no-cache on both inspect and convert for a blind run. Do not provide a profile or corrections. Confirm generic, cache_hit false and corrections zero in the JSON report. Preserve the baseline, use --compare and distinguish testing on a known document from a held-out evaluation.

Read the classification, title page, dominant spacing, indentation and Roman folios against the source. Check heading candidates against the actual hierarchy, including numbered subsections. Check dotted contents destinations, reference entries with hanging indents, recovered markers and gaps in the numbered notes. Check any unlinked symbol notes manually.

Inspect the side-by-side examples and at least one chart and table when available. A grouped image preserves appearance at the expense of searchable labels. Look for clipped edges, detached notes, repeated labels or missing paths. Check any unexpectedly large changes in paragraph count, links, heading density, pagination, notes or text. Compare automation changes against the same PDFs and settings on the previous revision. Use synthetic fixtures in public tests and report any unresolved regressions. Review HTML embeds private book excerpts and must stay local.

## Searchable tables

Use the CLI's automatic table handling. Simple ruled grids can stay inline. Complex table images should have a link to a searchable HTML table or a visibly qualified line transcription in the reading order. The original image is authoritative for layout. A transcription with uncertain columns must not be presented as verified cell data. Image-only sources may need OCR.

Inspect searchable_tables, table_note_links and unmatched_note_candidates. Use the HTML review to compare headers, units, multilingual names, first and last rows, blanks and repeated symbols with the PDF. Check a term unique to a table in the packaged XHTML, verify spine membership and follow the original, return and note links. Check that chapter text and figure images survive. Token checks do not prove cell placement. Distinguish EPUB text checks from a search actually performed in a named reader. Keep visual reports private.
