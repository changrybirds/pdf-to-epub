# PDF to EPUB

Turn a text-based English PDF into a reflowable EPUB 3 book on your own computer. The converter uses PyMuPDF for text and image extraction. No cloud service or API key is required.

## Quick start

Use Python 3.9 or newer in a virtual environment. Tested on Apple Silicon with Python 3.9. The launcher requires a POSIX shell. The validation dependencies require a compatible jdk4py wheel.

```sh
git clone https://github.com/changrybirds/pdf-to-epub.git
cd pdf-to-epub
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
./pdf-to-epub inspect "/path/to/book.pdf"
./pdf-to-epub convert "/path/to/book.pdf" -o book.epub
./pdf-to-epub validate book.epub
```

If the Java wheel is unavailable, install PyMuPDF alone using the version in requirements.txt and use a standalone EPUBCheck installation for validation.

## What to expect

- **Inspect** reports text volume, sparse pages and the extraction route. Conversion stops for review if at least half of the pages have fewer than 40 non-edge-whitespace characters each.
- **Convert** groups text into paragraphs, embeds raster images and adds a page list. A top-level PDF outline supplies chapter boundaries. Matching nested bookmarks and likely section headings become links within chapters. Without chapter bookmarks the book uses one spine document.
- **Review** the sibling `book.report.json` for detected subheadings and structural checks. Existing output files are protected. Choose a new basename for each revision.
- **Validate** runs EPUBCheck. Also compare a few pages with the original, especially diagrams, hyphenation and reading order. A valid EPUB can still contain transcription errors.

Best suited to single-column prose. Scans need OCR elsewhere. Multi-column text, repeated headers, wrapped headings, footnotes and vector graphics can require manual correction. Generic page labels follow PDF positions. English is the default document language.

## Development

Run `.venv/bin/python -m unittest -v` from the project root. Tests generate small PDFs in temporary directories. For bug reports, include a minimal synthetic example and the expected reading order. Keep private books and conversion reports out of issues and commits.

Optional edition settings live in the ignored `local_profiles/` directory. The converter looks up a JSON filename by the source PDF's SHA-256 digest. The internal profile format is experimental. A fresh clone runs without profiles.

## License

GNU Affero General Public License v3.0 only (AGPL-3.0-only). See [LICENSE](LICENSE). Dependencies retain their respective licenses.
