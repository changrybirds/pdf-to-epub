"""Local CLI. Write outputs only after successful validation."""

import argparse
import json
import os
import subprocess
import tempfile
from pathlib import Path

import pymupdf as pdf

from .book import build
from .model import analyze, apply_corrections, digest, load_pages
from .quality import measure, report
from .review import visual


def check(path):
    try:
        import epubcheck
        import jdk4py
    except ImportError:
        return "unavailable"
    result = subprocess.run(
        [
            str(jdk4py.JAVA),
            "-jar",
            str(Path(epubcheck.__file__).with_name("epubcheck.jar")),
            str(path),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise ValueError(result.stdout + result.stderr)
    return (result.stdout + result.stderr).strip()


def output(doc, pages, profile, info, path, previous=None, validate=True):
    targets = [path, path.with_suffix(".report.json"), path.with_suffix(".review.html")]
    for dest in targets:
        if dest.exists():
            raise FileExistsError(dest)
    with tempfile.TemporaryDirectory(dir=path.parent) as temp:
        local = [Path(temp) / p.name for p in targets]
        build(doc, pages, profile, info, local[0])
        info["metrics"] = measure(local[0])
        if previous:
            info["previous"] = measure(previous)
            info["same_text_ignoring_whitespace"] = (
                info["previous"]["text_sha256"] == info["metrics"]["text_sha256"]
            )
        info["epubcheck"] = check(local[0]) if validate else "skipped"
        local[1].write_text(
            json.dumps(info, indent=2, ensure_ascii=False), encoding="utf8"
        )
        local[2].write_text(report(info) + visual(doc, local[0], info), encoding="utf8")
        written = []
        try:
            for src, dst in zip(local, targets):
                # Reserve each destination without overwriting an existing book.
                with dst.open("xb"):
                    pass
                written.append(dst)
                os.replace(src, dst)
        except OSError:
            for dest in written:
                dest.unlink()
            raise


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "command", choices=["inspect", "analyze", "convert", "validate", "compare"]
    )
    parser.add_argument("source", type=Path)
    parser.add_argument("-o", type=Path)
    parser.add_argument("--compare", type=Path)
    parser.add_argument("--profile", type=Path)
    parser.add_argument("--corrections", type=Path)
    parser.add_argument("--no-cache", action="store_true")
    parser.add_argument("--skip-validation", action="store_true")
    parser.add_argument(
        "--local-only", action="store_true", help="Skip macOS cloud placeholders"
    )
    args = parser.parse_args()
    if args.local_only and any(
        getattr(file.stat(), "st_flags", 0) & 0x40000000
        for file in (args.source, args.compare)
        if file
    ):
        parser.error("Cloud placeholder skipped")
    if args.command == "validate":
        result = check(args.source)
        if result == "unavailable":
            parser.error("Install the validate extra")
        print(result)
        return
    if args.command == "compare":
        if not args.compare:
            parser.error("Specify --compare OLD.epub")
        print(
            json.dumps(
                dict(current=measure(args.source), previous=measure(args.compare)),
                indent=2,
            )
        )
        return
    base = Path(os.environ.get("PDF_TO_EPUB_HOME", Path.home() / ".pdf-to-epub"))
    sha = digest(args.source)
    profiles = Path(os.environ.get("PDF_TO_EPUB_PROFILES", base / "profiles"))
    checkout = Path(__file__).resolve().parents[2] / "local_profiles"
    if (
        "PDF_TO_EPUB_PROFILES" not in os.environ
        and (checkout / f"{sha}.json").is_file()
        and (checkout.parent / "pyproject.toml").exists()
    ):
        profiles = checkout
    location = args.profile or profiles / f"{sha}.json"
    profile = (
        json.loads(location.read_text(encoding="utf8"))
        if args.profile or location.exists()
        else {}
    )
    if profile.get("sha256", sha) != sha:
        parser.error("Profile fingerprint mismatch")
    if "contents" in profile and profile.get("sha256") != sha:
        parser.error("Edition layout requires a matching sha256")
    with pdf.open(args.source) as doc:
        if doc.needs_pass:
            parser.error("Encrypted PDF requires an unlocked copy")
        pages, hit = load_pages(doc, sha, None if args.no_cache else base / "cache")
        rules = (
            json.loads(args.corrections.read_text(encoding="utf8"))
            if args.corrections
            else profile.get("corrections", [])
        )
        apply_corrections(pages, rules)
        layout, _ = analyze(pages, profile)
        info = dict(
            sha256=sha,
            pages=len(doc),
            layout=layout,
            profile=profile.get("name", "generic"),
            cache_hit=hit,
            corrections=len(rules),
            route="review"
            if len(layout["sparse_pages"]) * 2 >= len(doc)
            else "pymupdf",
        )
        if args.command == "convert":
            if info["route"] == "review":
                parser.error("Too little text. Review for OCR.")
            path = args.o or args.source.with_suffix(".epub")
            if path.suffix.lower() != ".epub":
                parser.error("Expected .epub output")
            output(
                doc, pages, profile, info, path, args.compare, not args.skip_validation
            )
            print(
                json.dumps(
                    {
                        k: info[k]
                        for k in (
                            "metrics",
                            "page_links",
                            "note_links",
                            "letter_balance",
                            "epubcheck",
                        )
                    },
                    indent=2,
                )
            )
        else:
            print(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()
