"""Signs that Devanagari text came out of a PDF wrongly, for tests and tools.

`signs(words)` counts them; a page that has none may still be wrong, and one
that has some may say what its PDF says. They are the checks docflow runs on
the Maharashtra GRs (tasks/devanagari.py and tasks/reph.py there):

    lost_reph           a common word with its र् gone and a stray consonant
                        in its place: निणणय, सवव (signs/reph_mr.json)
    impossible          a spelling written Devanagari never has: a vowel sign
                        first, two together or after a halant, a Latin letter
                        inside a word
    unknown_character   U+FFFD, a private use or a control character

`known_share(words)` is the share of the Devanagari words that are in
signs/known_words_mr.txt: words of five or more of 6,737 GRs which unipdf
v0.2.3 and its successor read alike (December 14, 2026). Names and rare words
are not in it, so the share says something only beside another reading of the
same page.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).parent / "signs"
DEVA = re.compile(r"[ऀ-ॿ]")
_VOWEL = "ऺऻा-ौॎॏॕ-ॗॢॣ"
_SIGN = "ऀ-ःऺ-ॏ॑-ॗॢॣ"
IMPOSSIBLE = re.compile(
    rf"^[^\wऀ-ॿ]*[{_SIGN}]|[{_VOWEL}][{_VOWEL}]|्[{_VOWEL}्]"
    r"|[A-Za-z][ऀ-हा-्]|[ऀ-्][A-Za-z]")
UNKNOWN = re.compile("[�-\x00-\x08\x0b-\x1f]")
_WORD = re.compile("[ऀ-ॣ]+")
_EDGE = re.compile("^[^\\wऀ-ॿ]+|[^\\wऀ-ॿ]+$")
REPH = "र्"


@lru_cache(maxsize=1)
def _reph():
    data = json.loads((DATA / "reph_mr.json").read_text(encoding="utf-8"))
    patterns = []
    for word in data["reph"]:
        at = word.index(REPH)
        rest = word[at + 2:]
        m = re.match("[क-ह](?:्[क-ह])*[ा-ौ]?", rest)
        if m:  # र्X... -> X + one stray consonant + ...
            patterns.append(re.compile(f"^{re.escape(word[:at] + m.group())}[क-ह]"
                                       f"{re.escape(rest[m.end():])}"))
    return set(data["reph"]), patterns, set(data["exclude"])


@lru_cache(maxsize=200_000)
def lost_reph(word: str) -> bool:
    whole, patterns, exclude = _reph()
    for w in _WORD.findall(word):
        if w in whole or w in exclude or \
                any(w.startswith(k) for k in whole if len(k) >= 4 and len(w) - len(k) <= 4):
            continue
        for rx in patterns:
            m = rx.match(w)
            if m and len(w) - m.end() <= 4:
                return True
    return False


def signs(words) -> Counter:
    out = Counter()
    for w in words:
        if UNKNOWN.search(w):
            out["unknown_character"] += 1
        if DEVA.search(w):
            out["impossible"] += bool(IMPOSSIBLE.search(w))
            out["lost_reph"] += lost_reph(w)
    return +out


@lru_cache(maxsize=1)
def known_words() -> frozenset[str]:
    return frozenset((DATA / "known_words_mr.txt").read_text(encoding="utf-8").split())


def bare(word: str) -> str:
    """the word without the punctuation around it"""
    return _EDGE.sub("", word)


def is_known(word: str) -> bool:
    return bare(word) in known_words()


def known_share(words) -> tuple[int, int]:
    """(known words, Devanagari words)"""
    deva = [w for w in words if DEVA.search(w)]
    return sum(is_known(w) for w in deva), len(deva)
