"""Scrambled pieces of a page are read again from the page picture, at their own place.

A page whose font has a broken letter map is mostly fine: only the pieces set
in that font (often a bullet list) come out scrambled. Reading the whole page
with OCR loses the good text, the columns and the fonts, and misreads lines.
So only each scrambled piece is read again: its box is cut from a sharp render
of the page, split into lines, and each line is recognised.
"""
import numpy as np
from docling_core.types.doc import BoundingBox, CoordOrigin, DocItemLabel, DoclingDocument, ProvenanceItem, Size

from app.services.ocr_patch import line_strips, patch_scrambled

SCRAMBLED = "Ȋȱ�\x9dȱ\x90\x92\x9f\x8e\x9cȱ¢\x98\x9e\x9bȱ\x99\x8a\x9b\x9d\x97\x8e\x9b"


def _doc(*items):
    """items: (text, page, (left, top, right, bottom)) in bottom-left coordinates, optionally a label."""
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


class Reader:
    """Stands in for the OCR: answers by page and box, and records what it was asked."""

    def __init__(self, answers):
        self.answers = answers
        self.asked = []

    def __call__(self, page, box):
        self.asked.append((page, box))
        return self.answers.get((page, box), "")


def test_scrambled_piece_is_read_again_at_its_own_place():
    doc = _doc(
        ("Sharing your letters is important for the following reasons:", 132, (58, 120, 400, 108)),
        (SCRAMBLED, 132, (58, 100, 330, 88)),
    )
    reader = Reader({(132, (58, 100, 330, 88)): "It gives your partner an opportunity to support you."})
    assert patch_scrambled(doc, reader) == 1
    assert _texts(doc) == [
        "Sharing your letters is important for the following reasons:",
        "It gives your partner an opportunity to support you.",
    ]
    assert reader.asked == [(132, (58, 100, 330, 88))]  # good pieces are never read again


def test_bullet_read_by_ocr_is_dropped_from_list_items():
    """The reader draws its own bullet; OCR also reads the printed one."""
    doc = _doc((SCRAMBLED, 133, (58, 780, 429, 769), DocItemLabel.LIST_ITEM))
    patch_scrambled(doc, Reader({(133, (58, 780, 429, 769)): "• It gives your partner necessary feedback."}))
    assert _texts(doc) == ["It gives your partner necessary feedback."]


def test_nothing_read_keeps_the_piece():
    doc = _doc((SCRAMBLED, 133, (58, 200, 500, 160)))
    assert patch_scrambled(doc, Reader({})) == 0
    assert _texts(doc) == [SCRAMBLED]


def test_reader_failure_keeps_the_piece():
    def broken(page, box):
        raise RuntimeError("OCR engine missing")

    doc = _doc((SCRAMBLED, 133, (58, 200, 500, 160)))
    assert patch_scrambled(doc, broken) == 0
    assert _texts(doc) == [SCRAMBLED]


def test_piece_with_one_stray_scrambled_letter_is_read_again():
    doc = _doc(("Practicing the Love Letter Techni\x9eue is a safe way", 143, (58, 300, 540, 280)))
    patch_scrambled(doc, Reader({(143, (58, 300, 540, 280)): "Practicing the Love Letter Technique is a safe way"}))
    assert _texts(doc) == ["Practicing the Love Letter Technique is a safe way"]


# --- splitting a cut-out into text lines ------------------------------------


def _image(rows_with_ink, height=40, width=60):
    img = np.full((height, width, 3), 255, dtype=np.uint8)
    for start, end in rows_with_ink:
        img[start:end, 5:55] = 0
    return img


def test_line_strips_split_at_blank_rows():
    strips = line_strips(_image([(3, 12), (20, 30)]))
    assert [(s.start, s.stop) for s in strips] == [(1, 14), (18, 32)]


def test_line_strips_ignore_specks():
    """A row or two of ink (dust, an underline fragment) is not a line of text."""
    assert [(s.start, s.stop) for s in line_strips(_image([(3, 12), (35, 36)]))] == [(1, 14)]


def test_blank_cut_out_has_no_lines():
    assert line_strips(_image([])) == []
