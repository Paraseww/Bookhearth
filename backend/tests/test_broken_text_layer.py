"""Pages whose stored text is scrambled (a font with a broken letter map) are read with OCR.

Seen in a real book: the page looks fine, but the text stored behind it turns
spaces into ``ȱ``, full stops into ``ǯ``, commas into ``ǰ``, and some letters
into control codes. Only those pages are read again from the picture.
"""
from app.services.quality_check import find_issues
from app.services.text_layer import is_scrambled_text, ocr_runs

# What pypdfium2 returns for "it. I feel good" on such a page (from the real book).
SCRAMBLED = "ȊȱȈ\x0bȇȱ\x9dȱ\x90\x8e\x9d\x9d\x92\x90ȱ\x99\x8aǯȈ"


def test_scrambled_text_is_detected():
    assert is_scrambled_text("Normal words here. " * 20 + SCRAMBLED)


def test_normal_text_is_not_scrambled():
    assert not is_scrambled_text("The man walked to the store. \"Hello,\" she said? Yes! Café, naïve, Ærø.")


def test_languages_with_these_letters_are_not_scrambled():
    # Romanian, Azerbaijani, Pinyin and Croatian use letters from the same Unicode blocks.
    assert not is_scrambled_text("Știință și țară. Əli gəldi. Nǚ hǎo. Ǆep ǈudi ǋ.")


def test_one_stray_character_is_not_enough():
    assert not is_scrambled_text("Men are from Mars and Venus Ȯbefore the war.")


def test_ocr_runs_split_the_range_around_broken_pages():
    assert ocr_runs(24, 30, [28, 29]) == [(24, 27, False), (28, 29, True), (30, 30, False)]


def test_ocr_runs_without_broken_pages_is_one_run():
    assert ocr_runs(1, 9, []) == [(1, 9, False)]


def test_ocr_runs_ignore_pages_outside_the_range():
    assert ocr_runs(5, 6, [1, 5, 9]) == [(5, 5, True), (6, 6, False)]


def test_leftover_scrambled_letters_are_marked():
    text = "She said she was glad she could talk about itǯ Then she leftǰ smiling."
    codes = [i["code"] for i in find_issues(text)]
    assert codes == ["garbled", "garbled"]


def test_letters_real_languages_use_are_not_marked():
    assert find_issues("Știință și țară, spuse Əli.") == []


def test_broken_pages_are_read_normally_and_patched_from_ocr(tmp_path, monkeypatch):
    """The whole range is read once as usual; no page is OCR'd whole, scrambled pieces are read again."""
    from docling_core.types.doc import DoclingDocument

    from app.services import docling_service as ds

    svc = ds.DoclingService(storage_dir=str(tmp_path))
    calls = []

    class Conv:
        def __init__(self, name):
            self.name = name

        def convert(self, path, page_range):
            calls.append((self.name, page_range))
            doc = DoclingDocument(name="t")
            doc.add_text(label="text", text=f"page {page_range[0]}")
            return type("R", (), {"document": doc})()

    monkeypatch.setattr(svc, "_get_converter", lambda ocr=False, full_page=False:
                        Conv("full" if full_page else "ocr" if ocr else "fast"))
    monkeypatch.setattr(ds, "pages_needing_ocr", lambda path, first_page=1, last_page=None: [])
    monkeypatch.setattr(ds, "pages_with_broken_text", lambda path, first_page=1, last_page=None:
                        [p for p in (28, 29) if first_page <= p <= last_page])

    readers = []

    class FakeReader:
        def __init__(self, path):
            readers.append(self)
            self.closed = False

        def __call__(self, page, box):
            return "read again"

        def close(self):
            self.closed = True

    monkeypatch.setattr(ds, "PieceReader", FakeReader)

    raw, _ = svc._docling_markdown("book.pdf", 24, 30)

    assert calls == [("fast", (24, 30))]
    assert "page 24" in raw
    assert len(readers) == 1 and readers[0].closed
