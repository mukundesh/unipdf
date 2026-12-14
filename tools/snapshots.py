"""The snapshot set: real PDFs with the text unipdf reads in them
(tests/snapshots/), so that tests/test_snapshots.py shows every change.

    uv run python tools/snapshots.py add PDF ... --why "..." [--id ID] [--pages N]
    uv run python tools/snapshots.py accept ID ... --why "..."     the new text of these (or `all`)
    uv run python tools/snapshots.py check ID PAGE ...             a person compared these pages: the text is right
    uv run python tools/snapshots.py status                        what it holds, and the signs of broken text in it
    uv run python tools/snapshots.py missing PDF|FOLDER ...        font versions there that the set has none of

Add a PDF for every bug mended, and for every font version it has not seen.
A page goes in as `not checked`: its text is what unipdf gave, right or wrong.
A page whose text changes goes back to `not checked` when it is accepted. The
PDFs are in a public repository once they are pushed: add only public ones.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import io
import logging
import os
import re
import shutil
import sys
from collections import defaultdict
from pathlib import Path

import pymupdf
import yaml
from fontTools.ttLib import TTFont

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "tests"))

from snapshotdata import (
    CHECKED,
    NOT_CHECKED,
    SNAPSHOTS,
    changes,
    manifest,
    pdf_path,
    read_pages,
    recorded,
    write_text,
)
from textsigns import signs

from unipdf.i2u.fix_tounicode import font_lookup_key

PAGES = 12
HEADER = """# The snapshot set: what each PDF is, and why it is here. Written by
# tools/snapshots.py; `fonts` are those with a glyph for each code, with the
# number of glyphs in the font, which tells one numbering from another.
"""


def save(entries: list[dict]) -> None:
    entries.sort(key=lambda e: e["id"])
    SNAPSHOTS.mkdir(exist_ok=True)
    (SNAPSHOTS / "manifest.yaml").write_text(
        HEADER + yaml.safe_dump({"pdfs": entries}, allow_unicode=True, sort_keys=False, width=100), encoding="utf-8")


def font_versions(path, pages: int = PAGES) -> list[str]:
    """'Sakal Marathi 4245': each composite font of the first pages, with its glyph count"""
    out = set()
    with pymupdf.open(path) as doc:
        for xref, name in {(f[0], f[3]) for n in range(min(pages, doc.page_count))
                           for f in doc[n].get_fonts(full=True) if f[2] == "Type0"}:
            try:
                glyphs = TTFont(io.BytesIO(doc.extract_font(xref)[3]), lazy=True)["maxp"].numGlyphs
            except Exception:  # noqa: BLE001 - not embedded, or not a TrueType font
                glyphs = "?"
            name = re.sub(r"[-,]?(Bold|Italic|Regular|Normal)+$", "", re.sub(r"^[A-Z]{6}\+", "", name))
            out.add(f"{name} {glyphs}")
    return sorted(out)


def version_key(font: str) -> tuple[str, str]:
    """DVOT-Surekh 703 and DVOTSurekh 703 are one font version"""
    name, glyphs = font.rsplit(" ", 1)
    return font_lookup_key(name), glyphs


def words(lines: dict[int, list[str]]) -> list[str]:
    return [w for page in lines.values() for line in page for w in line.split()]


def cmd_add(args) -> None:
    entries = manifest()
    if args.id and len(args.pdfs) > 1:
        sys.exit("--id names one PDF")
    for pdf in args.pdfs:
        data = Path(pdf).read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        name = args.id or Path(pdf).stem
        if any(e["id"] == name or e["sha256"] == sha for e in entries):
            print(f"{name}: in the set already")
            continue
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            pages, producer = min(args.pages, doc.page_count), (doc.metadata or {}).get("producer") or ""
        entry = {"id": name, "why": args.why, "added": str(datetime.date.today()), "producer": producer,
                 "fonts": font_versions(pdf, pages), "pages": pages, "sha256": sha}
        lines = read_pages(pdf, pages)
        pdf_path(entry).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(pdf, pdf_path(entry))
        write_text(entry, lines, {})
        entries.append(entry)
        save(entries)
        print(f"{name}: {pages} pages, {len(words(lines))} words, signs of broken text: "
              f"{dict(signs(words(lines))) or 'none'}")


def chosen(ids: list[str]) -> list[dict]:
    entries = {e["id"]: e for e in manifest()}
    if ids == ["all"]:
        return list(entries.values())
    if unknown := [i for i in ids if i not in entries]:
        sys.exit(f"not in the set: {', '.join(unknown)}")
    return [entries[i] for i in ids]


def cmd_accept(args) -> None:
    accepted = {}
    for entry in chosen(args.ids):
        old, state = recorded(entry)
        new = read_pages(pdf_path(entry), entry["pages"])
        turned = [n for n in new if new[n] != old.get(n)]
        if not turned:
            continue
        write_text(entry, new, {n: NOT_CHECKED if n in turned else state.get(n, NOT_CHECKED) for n in new})
        accepted[entry["id"]] = {"date": str(datetime.date.today()), "pages": turned, "why": args.why}
        again = [n for n in turned if state.get(n) == CHECKED]
        print(f"{entry['id']}: {sum(len(changes(old.get(n, []), new[n])) for n in turned)} changes on "
              f"{len(turned)} pages" + (f"; pages {again} were checked, and want checking again" if again else ""))
    entries = manifest()
    for e in entries:
        if e["id"] in accepted:
            e.setdefault("changed", []).append(accepted[e["id"]])
    save(entries)
    print(f"{len(accepted)} accepted")


def cmd_check(args) -> None:
    entry = chosen([args.id])[0]
    lines, state = recorded(entry)
    if read_pages(pdf_path(entry), entry["pages"]) != lines:
        sys.exit(f"{args.id} reads otherwise now: accept it first")
    for n in args.page:
        if n not in lines:
            sys.exit(f"{args.id} has no page {n}")
        state[n] = CHECKED
    write_text(entry, lines, state)
    print(f"{args.id}: {sum(s == CHECKED for s in state.values())} of {len(lines)} pages checked")


def cmd_status(args) -> None:
    pages = checked = 0
    versions, broken = defaultdict(int), []
    for entry in manifest():
        lines, state = recorded(entry)
        pages += len(lines)
        checked += sum(s == CHECKED for s in state.values())
        for f in entry["fonts"]:
            versions[f] += 1
        for n in lines:
            if s := signs(words({n: lines[n]})):
                broken.append((sum(s.values()), f"{entry['id']} page {n} ({state[n]}): {dict(s)}"))
    print(f"{len(manifest())} PDFs, {pages} pages, {checked} checked; {len(versions)} font versions")
    print(f"pages with signs of broken text: {len(broken)}")
    for _, line in sorted(broken, reverse=True):
        print("  " + line)


def cmd_missing(args) -> None:
    have = {version_key(f) for e in manifest() for f in e["fonts"]}
    seen = defaultdict(list)
    for name in args.pdfs:
        p = Path(name)
        for pdf in [p] if p.is_file() else (Path(d, f) for d, _, fs in os.walk(p, followlinks=True) for f in fs):
            if pdf.suffix.lower() != ".pdf":
                continue
            try:
                for f in font_versions(pdf):
                    if version_key(f) not in have:
                        seen[f].append(pdf)
            except Exception as e:  # noqa: BLE001 - not a PDF, or a broken one
                print(f"{pdf}: {e}", file=sys.stderr)
    for f, pdfs in sorted(seen.items(), key=lambda x: -len(x[1])):
        smallest = min(pdfs, key=lambda p: p.stat().st_size)
        print(f"{len(pdfs):6}  {f:40} {smallest}")


def main() -> None:
    logging.disable(logging.CRITICAL)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(required=True)
    p = sub.add_parser("add")
    p.add_argument("pdfs", nargs="+")
    p.add_argument("--why", required=True, help="what it is here to catch")
    p.add_argument("--id", help="default: the file's name")
    p.add_argument("--pages", type=int, default=PAGES, help=f"record the first N pages (default {PAGES})")
    p.set_defaults(run=cmd_add)
    p = sub.add_parser("accept")
    p.add_argument("ids", nargs="+")
    p.add_argument("--why", required=True, help="why the new text is right")
    p.set_defaults(run=cmd_accept)
    p = sub.add_parser("check")
    p.add_argument("id")
    p.add_argument("page", nargs="+", type=int)
    p.set_defaults(run=cmd_check)
    p = sub.add_parser("status")
    p.set_defaults(run=cmd_status)
    p = sub.add_parser("missing")
    p.add_argument("pdfs", nargs="+")
    p.set_defaults(run=cmd_missing)
    args = ap.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
