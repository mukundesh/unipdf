Single pages kept for focused tests.

| file | from | why |
|---|---|---|
| `word_shifted_actualtext.pdf` | mahagri2024 `202506241857097601.pdf`, page 18 | Word export in SakalMarathi-Normal (713 glyphs): its ToUnicode maps the conjuncts to U+FFFD, its `/ActualText` is U+FFFD over them and shifted by a character elsewhere, and the two `rawdict` extractions split the page into different lines (D-20) |
| `sakal4245_reph.pdf` | mahfin `201501121537158305.pdf`, page 1 | Word 2013, Sakal Marathi of 4245 glyphs: the map hands the reph (glyph 506) one stray letter |
| `dvotsurekh_no_mr.pdf` | mahind2026 `202611041441244052.pdf`, page 1 | Word 2013, DVOT-Surekh (not -SurekhMR) of 688 and 703 glyphs |
| `word2021_codes_by_use.pdf` | mahrev2026 `202611061755323948.pdf`, page 1 | Word 2021: `/DescendantFonts` is an object of its own and a glyph has a code for each use; the map is right as it stands |
