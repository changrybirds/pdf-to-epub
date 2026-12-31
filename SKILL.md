---
name: pdf-to-epub
description: Inspect text-based PDFs, create reflowable English EPUB 3 books locally, and verify hierarchical navigation and EPUBCheck results.
---

Use the pdf-to-epub launcher in the project root. If installed separately, use the configured checkout or locate the launcher on PATH. Follow README.md for environment setup.

1. Run `./pdf-to-epub inspect INPUT.pdf`. Review sparse pages, text encoding, column order and chapter titles. Explain when OCR is needed. Work locally and preserve the original.
2. Run `./pdf-to-epub convert INPUT.pdf -o NEW.epub` with a fresh output basename. Compare the report's subheadings with the printed contents. Keep edition settings in ignored local_profiles files.
3. Run `./pdf-to-epub validate NEW.epub`. Check nested navigation links, mid-page headings, page markers, figures and sample paragraphs against the source. Report unresolved layout risks and link both outputs. Keep books, reports and personal paths out of the repository.
