"""The fonts of Word's exports that repair must read right or leave alone.
Each fixture is one page of a Maharashtra GR (tests/fixtures/README.md)."""

from pathlib import Path

import pymupdf
import pytest

import unipdf
from unipdf.i2u.fix_tounicode import (
    SAKAL_MARATHI,
    SAKAL_MARATHI_4245,
    ToUnicodeFixer,
    get_glyph_fixes,
)
from unipdf.pdf.repair import repair

FIXTURES = Path(__file__).parent / "fixtures"


def words(pdf):
    return [w.text for w in unipdf.open(pdf).iter_words()]


def test_sakal_reph_of_4245_glyphs():
    # the map hands the reph (glyph 506) one stray letter, here ण
    got = words(FIXTURES / "sakal4245_reph.pdf")
    assert {"वर्षाकरीता", "मार्ग,", "संदर्भ"} <= set(got)
    assert not {"वषाकरीता", "मागण,", "संदभण"} & set(got)


def test_dvotsurekh_without_mr():
    got = words(FIXTURES / "dvotsurekh_no_mr.pdf")
    assert {"जिल्हयात", "स्थापित"} <= set(got)
    assert not {"जजल्हयात", "स्थाजति"} & set(got)


def test_dvotyogesh_without_mr_keeps_latin_digits():
    # its digit keys draw 0-9, those of DVOT-YogeshMR ०-९
    pdf = FIXTURES.parent / "snapshots" / "pdfs" / "mahfin-202507101618093405.pdf"
    got = {w.text for w in unipdf.open(pdf).pages[7].words}
    assert {"FORM-2", "14.15.17", "Tier-1"} <= got
    assert not {"FORM-२", "१४.१५.१७", "Tier-१"} & got


def test_a_table_for_each_numbering():
    tables = get_glyph_fixes("SakalMarathi")
    assert sorted(tables) == [713, 4245]
    assert SAKAL_MARATHI[171] == SAKAL_MARATHI_4245[506] == "र्"
    # the quotes and the letters before the first conjunct are not 335 up
    assert min(SAKAL_MARATHI_4245) >= 504
    assert sorted(get_glyph_fixes("DVOT-Surekh")) == [688, 703]


def test_codes_by_use_are_left_alone():
    # Word 2021: one glyph has several codes, each with its own right text
    pdf = FIXTURES / "word2021_codes_by_use.pdf"
    result = repair(pymupdf.open(pdf))
    assert result.error is None
    assert result.sound
    got = words(pdf)
    assert {"तहसिलदार", "महाराष्ट्र", "शासन", "मंत्रालय,"} <= set(got)
    assert "˝" not in "".join(got)


# SolidDocuments writes this map: code for code, the surrogates included
UNREADABLE = b"""/CIDInit /ProcSet findresource begin
12 dict begin
begincmap
1 begincodespacerange
<0000> <FFFF>
endcodespacerange
1 beginbfrange
<0000> <FFFF> <0000>
endbfrange
endcmap
end
end
"""


def add_font(doc, cmap=UNREADABLE, gids=bytes(range(64)), name="Calibri"):
    """a Type0 font with a /CIDToGIDMap stream and this map, on page 1"""
    def stream(data):
        xref = doc.get_new_xref()
        doc.update_object(xref, "<<>>")
        doc.update_stream(xref, data, new=True)
        return xref

    child, font = doc.get_new_xref(), doc.get_new_xref()
    doc.update_object(child, f"<</Type/Font/Subtype/CIDFontType2/BaseFont/{name}"
                             "/CIDSystemInfo<</Registry(Adobe)/Ordering(Identity)/Supplement 0>>"
                             f"/CIDToGIDMap {stream(gids)} 0 R>>")
    doc.update_object(font, f"<</Type/Font/Subtype/Type0/BaseFont/{name}/Encoding/Identity-H"
                            f"/DescendantFonts[{child} 0 R]/ToUnicode {stream(cmap)} 0 R>>")
    kind, res = doc.xref_get_key(doc[0].xref, "Resources")
    owner = int(res.split()[0]) if kind == "xref" else None
    kind, fonts = doc.xref_get_key(owner, "Font") if owner else \
        doc.xref_get_key(doc[0].xref, "Resources/Font")
    if kind == "xref":
        doc.xref_set_key(int(fonts.split()[0]), "FBad", f"{font} 0 R")
    elif owner:
        doc.xref_set_key(owner, "Font/FBad", f"{font} 0 R")
    else:
        doc.xref_set_key(doc[0].xref, "Resources/Font/FBad", f"{font} 0 R")
    return font


def test_an_unreadable_map_does_not_stop_the_repair():
    pdf = FIXTURES / "sakal4245_reph.pdf"
    doc = pymupdf.open(pdf)
    font = add_font(doc)
    assert font in {f[0] for f in doc[0].get_fonts(full=True)}
    fixer = ToUnicodeFixer()
    with pytest.raises(UnicodeDecodeError):
        fixer.parse_cmap(doc, fixer.get_cmap_xref(doc, font))

    result = repair(doc)
    assert result.error is None
    assert result.repaired == repair(pymupdf.open(pdf)).repaired
    assert "Sakal Marathi" in result.repaired


def test_a_map_of_its_own_code_numbers_is_not_sound():
    # mahsanit 20120229113139239001: the map hands code 1 U+0001, code 2
    # U+0002 and so on. Two codes of one glyph differ in it, as in a map of
    # Word 365, but nothing it says is text
    def cmap(*texts):
        body = "\n".join(f"<{i:04X}> <{ord(t):04X}>" for i, t in enumerate(texts, 1))
        return f"{len(texts)} beginbfchar\n{body}\nendbfchar\n".encode()

    gids = bytes([0, 0, 0, 7, 0, 7, 0, 8])  # codes 1 and 2 are one glyph
    for texts, sound in [(("\u0930", "\u0937", "\u0915"), True), (("\x01", "\x02", "\x03"), False)]:
        doc = pymupdf.open(FIXTURES / "sakal4245_reph.pdf")
        add_font(doc, cmap(*texts), gids, "DVOT-SurekhMR")
        result = repair(doc)
        assert result.error is None
        assert ("DVOT-SurekhMR" in result.sound) is sound
