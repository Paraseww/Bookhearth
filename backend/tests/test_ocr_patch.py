"""Scrambled pieces of a page get the OCR text found at the same place.

A page whose font has a broken letter map is mostly fine: only the pieces set
in that font (often a bullet list) come out scrambled. Reading the whole page
with OCR loses the good text, the columns and the fonts, so only those pieces
are replaced, by position, from an OCR read of the same page.
"""
from docling_core.types.doc import BoundingBox, CoordOrigin, DocItemLabel, DoclingDocument, ProvenanceItem, Size

from app.services.ocr_patch import patch_scrambled

SCRAMBLED = "Ȋȱ�\x9dȱ\x90\x92\x9f\x8e\x9cȱ¢\x98\x9e\x9bȱ\x99\x8a\x9b\x9d\x97\x8e\x9b"


def _doc(*items):
    """items: (text, page, (l, t, r, b)) in bottom-left coordinates, or with a label."""
    doc = DoclingDocument(name="t")
    for page in {i[1] for i in items}:
        doc.add_page(page_no=page, size=Size(width=595, height=842))
    for item in items:
        text, page, (left, top, right, bottom) = item[:3]
        label = item[3] if len(item) > 3 else DocItemLabel.TEXT
        box = BoundingBox(l=left, t=top, r=right, b=bottom, coord_origin=CoordOrigin.BOTTOMLEFT)
        prov = ProvenanceItem(page_no=page, bbox=box, charspan=(0, len(text)))
        if label == DocItemLabel.LIST_ITEM:
            doc.add_list_item(text, prov=prov)
        else:
            doc.add_text(label=label, text=text, prov=prov)
    return doc


def _texts(doc):
    return [t.text for t in doc.texts]


def test_scrambled_item_gets_ocr_text_from_same_place():
    doc = _doc(
        ("Sharing your letters is important for the following reasons:", 132, (58, 120, 400, 108)),
        (SCRAMBLED, 132, (58, 100, 330, 88), DocItemLabel.LIST_ITEM),
    )
    ocr = _doc(
        ("Sharing your letters is lmportant for the followlng reasons:", 132, (57, 121, 401, 107)),
        ("It gives your partner an opportunity to support you.", 132, (60, 101, 329, 87)),
    )
    assert patch_scrambled(doc, [ocr]) == 1
    assert _texts(doc) == [
        "Sharing your letters is important for the following reasons:",  # good stored text kept
        "It gives your partner an opportunity to support you.",
    ]


def test_ocr_pieces_overlapping_one_item_are_joined_top_to_bottom():
    doc = _doc((SCRAMBLED, 133, (58, 200, 500, 160)))
    ocr = _doc(
        ("second line.", 133, (58, 178, 300, 162)),
        ("First line and", 133, (58, 199, 500, 181)),
    )
    patch_scrambled(doc, [ocr])
    assert _texts(doc) == ["First line and second line."]


def test_no_ocr_text_at_that_place_keeps_the_item():
    doc = _doc((SCRAMBLED, 133, (58, 200, 500, 160)))
    ocr = _doc(("Somewhere else entirely.", 133, (58, 700, 500, 680)))
    assert patch_scrambled(doc, [ocr]) == 0
    assert _texts(doc) == [SCRAMBLED]


def test_ocr_text_from_another_page_is_not_used():
    doc = _doc((SCRAMBLED, 133, (58, 200, 500, 160)))
    ocr = _doc(("Same place, wrong page.", 134, (58, 200, 500, 160)))
    assert patch_scrambled(doc, [ocr]) == 0


def test_item_with_one_stray_scrambled_letter_is_replaced():
    doc = _doc(("Practicing the Love Letter Techni\x9eue is a safe way", 143, (58, 300, 540, 280)))
    ocr = _doc(("Practicing the Love Letter Technique is a safe way", 143, (58, 300, 540, 280)))
    assert patch_scrambled(doc, [ocr]) == 1
    assert _texts(doc) == ["Practicing the Love Letter Technique is a safe way"]
