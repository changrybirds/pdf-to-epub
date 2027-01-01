# PDF to EPUB

Convert English text PDFs into reflowable EPUB 3 books locally. The CLI works independently of Codex. No online conversion service, API key or AI model is required.

## Install

Use Python 3.9 or later with a virtual environment. Tested on Apple Silicon. The optional validation extra includes EPUBCheck and a Java runtime and requires compatible wheels.

```sh
git clone https://github.com/changrybirds/pdf-to-epub.git
cd pdf-to-epub
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[validate]'
pdf-to-epub --help
```

For conversion alone install with `python -m pip install -e .`. For an isolated command on PATH, a separate option is `pipx install '.[validate]'` from the checkout.

## Convert and review

```sh
pdf-to-epub inspect book.pdf
pdf-to-epub convert book.pdf -o reading.epub
pdf-to-epub validate reading.epub
pdf-to-epub convert book.pdf -o revised.epub --compare reading.epub
pdf-to-epub compare revised.epub --compare reading.epub
```

- **Inspect** (alias **analyze**) reports layout estimates, the source fingerprint and sparse pages. Conversion stops if half or more of the pages have fewer than 40 extracted characters. Scanned books need OCR elsewhere. Use `--local-only` to skip macOS cloud placeholders before reading the source.
- **Convert** saves an EPUB, a JSON report and a local HTML review. Use a fresh basename for each revision. Internal checks cover XML, archive integrity, page targets and cross references. If available, EPUBCheck runs before the outputs are published. Use `--skip-validation` to omit that external check.
- **Review** the HTML report for page-specific candidates. All source positions are one-based PDF pages. Confirm printed page offsets, headings, note matches and figures manually. Letter totals compare filtered input with the generated text. They cannot establish reading order. The comparison hash ignores whitespace and includes punctuation in the XHTML body text of converter-generated EPUBs.
- **Compare** is intended for two outputs of this tool. The reported link count excludes the navigation file.

## How it works

PyMuPDF extracts a page model with text spans, type styles, line coordinates and image boxes. The analysis pass estimates body type, odd/even margins, paragraph indents and repeated text near page edges. It prefers PDF labels and uses consistent numeric folios to infer missing print offsets. Only mapped pages are eligible for print links.

The renderer reconstructs paragraphs, joins multiline headings and dehyphenates when the book provides strong evidence for the joined word. It uses PDF bookmarks, layout and type to build nested navigation. Recognized contents, figure and index lists receive page links. Ranges go to their first page. Unique superscript callouts can link to numbered notes or symbol notes with backlinks. Ambiguous matches stay as text.

The converter reads PDF title and author metadata, looks for an ISBN and selected publication statements, and can render an image-based first page as the cover. Layout and metadata rules are heuristic. Expect manual work on scans with OCR errors, columns, formulas, vector graphics, tables, inconsistent page labels and repeated note numbering. Text can be omitted or merged in error. Compare against the original before citing.

## Layout analysis and review

The analyzer estimates line spacing and indentation from running text, separates hanging reference entries and identifies recurring heading styles. A noisy font-size distribution disables aggressive heading and diagram inference. Document classification distinguishes theses, journal articles, edited volumes, textbooks and general books or documents using front matter. When metadata is sparse, the converter looks for the title and thesis details on the opening page.

The renderer combines chapter labels and multiline titles, recognizes decimal subsections, parses dotted contents entries and infers Roman preliminaries from multiple matching folios. It can recover ordinary-text note callouts when punctuation, a unique marker and a small same-page note agree. Check recovered matches and numbering gaps in the review.

## Reading contents

With one to eight chapters (or long divisions when chapter labels are absent), the converter also checks for isolated bold or numbered headings near body size. Noisy typography disables this extra pass. Recognized linked Contents pages put printed folios in a separate column. Short outlines gain section links to heading anchors unless the printed contents have already been verified. The reader's navigation panel uses the EPUB navigation document independently.

## Searchable tables

The converter checks numbered captions separately, including stacked tables and continuations. It also looks for uncaptioned ruled grids. It uses text positions, vector rules and image bounds.

- Simple ruled grids with consistent extraction stay in the chapter as HTML tables.
- Three-column comparisons with clear borders, a shared row and parallel bulleted lists appear inline with a merged cell. **View original table image** opens the source crop.
- When several rows agree on distinct column bands, reconstructed grids appear in the chapter at the caption. Follow **View original table image** to check the source. Wide tables may require horizontal scrolling.
- Where cells overlap or columns are uncertain, a labeled transcription follows the image inline and warns about alignment. Use the original for comparisons and citations.

Searchable text stays at the table location. Optional source images link back to the chapter. A unique trailing symbol can link to a unique same-page note when there is a single table. Ambiguous symbols remain unchanged.

Compare the source inventory against `table_assessments` in the report, including unresolved candidates. Check chapter text and links for each table. The converter compares tokens for inferred grids and line transcriptions before linking notes. This catches lost values but cannot verify cell placement. Scans may require OCR. Captionless borderless tables, side-by-side layouts, unfamiliar captions and noisy text may require manual review. Reader search and horizontal scrolling vary.

The self-contained review HTML includes selected PDF pages and a simplified preview of the corresponding EPUB blocks. Keep it private. The diagnostics report suspected paragraph splits, note gaps, heading coverage and grouped regions. Each is a heuristic. For a profile-free test set PDF_TO_EPUB_PROFILES to an empty directory, omit --profile and --corrections, and pass --no-cache. Compare revisions using the same inputs and settings.

## Private profiles and corrections

The default state directory is `~/.pdf-to-epub`. Override with `PDF_TO_EPUB_HOME`. Cached JSON contains extracted book text. Use `--no-cache` to bypass reads and writes. To reset the cache, remove only the relevant hash-named file under the cache directory. The source digest and PyMuPDF version identify cached extraction. Corrections run after cache loading.

Pass a JSON file with `--profile example.profile.json` or save a profile under `profiles/<sha256>.json` in the state directory. An editable checkout also checks the Git-ignored `local_profiles/` directory. The launcher in this repository defaults to that directory. Set `PDF_TO_EPUB_PROFILES` for another location.

```json
{
  "name": "example",
  "title": "Example book",
  "author": "A. Writer",
  "language": "en",
  "line_breaks": {"12:inter-state": "keep"},
  "corrections": [
    {"page": 8, "original": "examp1e", "replacement": "example"}
  ]
}
```

Include a `sha256` field to enforce source identity. A plain correction must match exactly once within a span on the specified page. A line-break key uses the page starting the second fragment. Choices are `join`, `keep` or `space` after a retained hyphen. A JSON array supplied through `--corrections` replaces the span correction list for that run. Full edition layout profiles are internal and require the matching fingerprint.

## Development

```sh
python -m pip install -e '.[dev,validate]'
python -m pytest tests
ruff check --select E9,F,I src tests
```

Tests use synthetic documents. Keep books, private reports, corrections and cached text out of commits and issue reports. See [SKILL.md](SKILL.md) for optional Codex review instructions.

## License

GNU Affero General Public License v3.0 only (AGPL-3.0-only). See [LICENSE](LICENSE). Dependencies retain their respective licenses.
