"""Fonts are listed once for each /Resources (indic2unicode's page_fonts):
the lists must be exactly what PyMuPDF gives for each page."""

import pymupdf

from unipdf.i2u.fix_tounicode import page_fonts, resources_key


def shared_resources_pdf(pages=5):
    doc = pymupdf.open()
    for _ in range(pages):
        page = doc.new_page()
        page.insert_text((72, 72), "text", fontname="helv")
    # every page reads the first page's /Resources, as some producers write it
    first = doc.xref_get_key(doc[0].xref, "Resources")
    if first[0] == "dict":
        res = doc.get_new_xref()
        doc.update_object(res, first[1])
    else:
        res = int(first[1].split()[0])
    for page in doc:
        doc.xref_set_key(page.xref, "Resources", f"{res} 0 R")
    return doc, res


def test_one_listing_for_shared_resources():
    doc, res = shared_resources_pdf()
    assert {resources_key(doc, doc.page_xref(p)) for p in range(doc.page_count)} == {res}
    listed = list(page_fonts(doc))
    assert [p for p, _ in listed] == list(range(doc.page_count))
    assert len({id(fonts) for _, fonts in listed}) == 1
    for pno, fonts in listed:
        assert fonts == doc[pno].get_fonts(full=True)
        assert fonts


def test_pages_asked_for():
    doc, _ = shared_resources_pdf()
    assert [p for p, _ in page_fonts(doc, [3, 1])] == [3, 1]


def test_inherited_resources():
    doc, res = shared_resources_pdf(3)
    for page in doc:
        doc.xref_set_key(page.xref, "Resources", "null")
    root = doc.pdf_catalog()
    pages = int(doc.xref_get_key(root, "Pages")[1].split()[0])
    doc.xref_set_key(pages, "Resources", f"{res} 0 R")
    for pno, fonts in page_fonts(doc):
        assert resources_key(doc, doc.page_xref(pno)) == res
        assert fonts == doc[pno].get_fonts(full=True)
        assert fonts
