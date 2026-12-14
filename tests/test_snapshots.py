"""No word of the snapshot set changes unseen (tests/snapshots/).

A failure says that unipdf reads a page otherwise than when it was recorded,
for better or worse, and lists the words, old -> new. Look at them; then mend
the code, or take the new text with the reason:

    uv run python tools/snapshots.py accept ID ... --why "..."
"""

import hashlib
import logging

import pytest
from snapshotdata import CHECKED, NOT_CHECKED, changes, manifest, pdf_path, read_pages, recorded
from textsigns import signs

ENTRIES = manifest()
SHOWN = 25  # changes of a page in the message, and as many words of each


@pytest.fixture(autouse=True)
def quiet():
    logging.disable(logging.CRITICAL)
    yield
    logging.disable(logging.NOTSET)


def short(text):
    cut = text.split()
    return " ".join(cut[:SHOWN]) + (f" ... {len(cut) - SHOWN} more words" if len(cut) > SHOWN else "") or "(nothing)"


def words(pages):
    return [w for lines in pages.values() for line in lines for w in line.split()]


@pytest.mark.parametrize("entry", ENTRIES, ids=[e["id"] for e in ENTRIES])
def test_text_is_as_recorded(entry):
    old, state = recorded(entry)
    new = read_pages(pdf_path(entry), entry["pages"])
    if new == old:
        return
    out = [f"{entry['id']} reads otherwise than recorded."]
    for n in sorted(old.keys() | new.keys()):
        diff = changes(old.get(n, []), new.get(n, []))
        if not diff:
            continue
        out.append(f"page {n} ({state.get(n, 'new')}), {len(diff)} changes:")
        out += [f"    {short(a)}  ->  {short(b)}" for a, b in diff[:SHOWN]]
        if len(diff) > SHOWN:
            out.append(f"    ... {len(diff) - SHOWN} more")
    before, after = signs(words(old)), signs(words(new))
    out.append(f"signs of broken text: {dict(before) or 'none'} -> {dict(after) or 'none'}")
    out.append(f'if it is right: uv run python tools/snapshots.py accept {entry["id"]} --why "..."')
    pytest.fail("\n".join(out), pytrace=False)


@pytest.mark.parametrize("entry", ENTRIES, ids=[e["id"] for e in ENTRIES])
def test_set_is_whole(entry):
    assert hashlib.sha256(pdf_path(entry).read_bytes()).hexdigest() == entry["sha256"]
    lines, state = recorded(entry)
    assert len(lines) == entry["pages"]
    assert set(state.values()) <= {CHECKED, NOT_CHECKED}
    assert entry["why"]


def test_no_file_without_an_entry():
    folder = pdf_path({"id": "x"}).parent
    assert {p.stem for p in folder.glob("*.pdf")} == {e["id"] for e in ENTRIES}
