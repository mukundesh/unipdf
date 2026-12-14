"""The snapshot set (tests/snapshots/): real PDFs with the text unipdf read in
them, kept so that a change shows. The text is what unipdf gave, which is not
to say it is right: each page is `checked` (a person compared it with the
page) or `not checked`. tools/snapshots.py adds, accepts and marks."""

from __future__ import annotations

import difflib
from pathlib import Path

import yaml

import unipdf

SNAPSHOTS = Path(__file__).parent / "snapshots"
CHECKED, NOT_CHECKED = "checked", "not checked"


def manifest() -> list[dict]:
    path = SNAPSHOTS / "manifest.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))["pdfs"] if path.exists() else []


def pdf_path(entry: dict) -> Path:
    return SNAPSHOTS / "pdfs" / f"{entry['id']}.pdf"


def text_path(entry: dict) -> Path:
    return SNAPSHOTS / "text" / f"{entry['id']}.txt"


def read_pages(pdf: Path, pages: int) -> dict[int, list[str]]:
    """page number, from 1 -> its lines, for the first `pages` pages. The whole
    document is repaired whatever pages are asked for"""
    doc = unipdf.open(pdf, pages=list(range(pages)))
    return {n: page_lines(p) for n, p in enumerate(doc.pages, 1)}


def page_lines(page) -> list[str]:
    """the words of each line; `⟦8bit:N⟧` stands for text in an old 8-bit font, which unipdf leaves out (D-19)"""
    lines = [" ".join(line.text.split()) for line in page.lines]
    return [line for line in lines if line]


def recorded(entry: dict) -> tuple[dict[int, list[str]], dict[int, str]]:
    """(page -> its lines, page -> checked or not checked)"""
    lines, state = {}, {}
    for line in text_path(entry).read_text(encoding="utf-8").splitlines():
        if line.startswith("=== page "):
            number, what = line[len("=== page "):].split(": ", 1)
            page = int(number)
            lines[page], state[page] = [], what
        elif line:
            lines[page].append(line)
    return lines, state


def write_text(entry: dict, lines: dict[int, list[str]], state: dict[int, str]) -> None:
    text_path(entry).parent.mkdir(parents=True, exist_ok=True)
    text_path(entry).write_text("\n".join(
        "\n".join([f"=== page {n}: {state.get(n, NOT_CHECKED)}", *lines[n]]) + "\n" for n in sorted(lines)),
        encoding="utf-8")


def changes(old: list[str], new: list[str]) -> list[tuple[str, str]]:
    """the words that differ, old -> new; one that moved to another line alone shows as a line break"""
    a, b = " ".join(old).split(), " ".join(new).split()
    out = [(" ".join(a[i:j]), " ".join(b[k:m]))
           for tag, i, j, k, m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if tag != "equal"]
    return out or ([("(the same words)", "(in other lines)")] if old != new else [])
