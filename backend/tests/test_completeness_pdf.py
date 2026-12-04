"""The completeness guard on real PDF pages: page words, picture regions, and every chapter extraction."""
import json
import os

import pytest

from app.services import page_words
from app.services.docling_service import DoclingService

fitz = pytest.importorskip("pymupdf")

LOST = ("Let us suppose that we have a coin on a table. This coin, like all coins, has two sides "
        "which are completely identical except for the letters printed on them.")
KEPT = ("The state vector of the quantum coin exists in a two-dimensional space whose two axes "
        "correspond to the states of the coin.")


def _pdf(path, pages):
    doc = fitz.open()
    for lines in pages:
        page = doc.new_page()
        y = 72
        for line in lines:
            page.insert_textbox(fitz.Rect(50, y, 545, y + 60), line, fontsize=11)
            y += 70
    doc.save(str(path))
    doc.close()
    return str(path)


def test_page_lines_read_every_word(tmp_path):
    pdf = _pdf(tmp_path / "a.pdf", [["Chapter 1 Elements", LOST]])
    (page, lines), = page_words.page_lines(pdf, 1, 1)
    words = " ".join(lines).split()
    assert page == 1 and "Elements" in words and "coin," in words


def test_words_inside_a_picture_region_are_not_source(tmp_path):
    pdf = _pdf(tmp_path / "a.pdf", [["Chapter 1 Elements", LOST]])
    # The picture region covers the second text box (y 142..202 from the top), not the heading.
    (_, lines), = page_words.page_lines(pdf, 1, 1, regions=[(1, (40.0, 135.0, 560.0, 210.0))])
    text = " ".join(lines)
    assert "Elements" in text and "coin" not in text


def test_book_running_lines(tmp_path):
    pdf = _pdf(tmp_path / "a.pdf", [[f"Quantum Computing {n}", f"Body {n} text goes here."] for n in range(1, 7)])
    assert "quantum computing" in page_words.book_running_lines(pdf)


def _service(tmp_path, monkeypatch, markdown):
    svc = DoclingService(storage_dir=str(tmp_path / "s"))
    monkeypatch.setattr(svc, "_docling_markdown", lambda *a, **k: (markdown, markdown))
    return svc


def test_enhance_chapter_puts_back_a_lost_page(tmp_path, monkeypatch):
    pdf = _pdf(tmp_path / "b.pdf", [["Chapter 1 Elements", LOST], [KEPT]])
    svc = _service(tmp_path, monkeypatch, "## Chapter 1 Elements\n\n" + KEPT)  # Docling lost page 1's text
    res = svc.enhance_chapter("bk", "bk_ch_1", pdf, 1, 2, title="Chapter 1: Elements",
                              start_marker="Chapter 1 Elements")
    text = res["enhanced_layout_text"]
    assert "Let us suppose that we have a coin" in text
    assert text.index("Let us suppose") < text.index("The state vector")
    with open(svc._cache_path("bk", "bk_ch_1"), encoding="utf-8") as f:
        assert f.read() == text
    record = json.loads(open(svc._cache_path("bk", "bk_ch_1").replace(".md", ".complete.json")).read())
    assert record["gaps_repaired"] == 1 and record["coverage"] == 1.0


def test_guard_failure_keeps_text(tmp_path, monkeypatch):
    import app.services.completeness as completeness
    pdf = _pdf(tmp_path / "c.pdf", [["Chapter 1 Elements", LOST]])
    svc = _service(tmp_path, monkeypatch, "## Chapter 1 Elements\n\n" + LOST)

    def boom(*a, **k):
        raise RuntimeError("guard broke")

    monkeypatch.setattr(completeness, "guard", boom)
    res = svc.enhance_chapter("bk", "bk_ch_1", pdf, 1, 1, title="Chapter 1: Elements")
    assert "Let us suppose" in res["enhanced_layout_text"]
    record = json.loads(open(svc._cache_path("bk", "bk_ch_1").replace(".md", ".complete.json")).read())
    assert "guard broke" in record["error"]


def test_front_contents_not_guarded(tmp_path, monkeypatch):
    import app.services.docling_service as ds
    pdf = _pdf(tmp_path / "d.pdf", [["My Book", "Contents", "Chapter 1 ..... 5", "Chapter 2 ..... 9"]])
    svc = _service(tmp_path, monkeypatch, "## Contents\n\n- Chapter 1 {{page:5}}")
    monkeypatch.setattr(ds, "contents_only", lambda md: md)
    res = svc.enhance_chapter("bk", "bk_ch_1", pdf, 1, 1, title="Contents", kind="front")
    assert "My Book" not in res["enhanced_layout_text"]
    record = json.loads(open(svc._cache_path("bk", "bk_ch_1").replace(".md", ".complete.json")).read())
    assert "contents page only" in record["notes"]


def test_guard_files_are_purged_with_the_book(tmp_path, monkeypatch):
    pdf = _pdf(tmp_path / "e.pdf", [["Chapter 1 Elements", LOST]])
    svc = _service(tmp_path, monkeypatch, "## Chapter 1 Elements\n\n" + LOST)
    svc.enhance_chapter("bk", "bk_ch_1", pdf, 1, 1, title="Chapter 1: Elements")
    svc.purge_book("bk")
    assert not [n for n in os.listdir(svc.cache_dir) if n.startswith("bk_")]


def test_a_region_edge_never_splits_a_word(tmp_path):
    pdf = _pdf(tmp_path / "f.pdf", [["Chapter 1 Elements", LOST]])
    (_, full), = page_words.page_lines(pdf, 1, 1)
    # A box ending in the middle of the second text box's first line: words are kept or dropped whole.
    (_, cut), = page_words.page_lines(pdf, 1, 1, regions=[(1, (40.0, 135.0, 200.0, 160.0))])
    kept = " ".join(cut).split()
    assert all(w in " ".join(full).split() for w in kept)


SCANNED = ("The old letter was found in a drawer of the desk that stood by the window "
           "and nobody had opened it for many long years.")


def _scanned_service(tmp_path, monkeypatch, markdown, words):
    import app.services.docling_service as ds
    svc = _service(tmp_path, monkeypatch, markdown)
    monkeypatch.setattr(ds, "pages_needing_ocr", lambda *a, **k: [1])
    monkeypatch.setattr(page_words, "_tesseract_words", lambda pdf, page: words)
    return svc


def test_scanned_page_source_from_tesseract(tmp_path, monkeypatch):
    pdf = _pdf(tmp_path / "s.pdf", [[" "]])  # a page with no stored text, like a scan
    lines = [[(w, (50.0 + 10 * i, 100.0, 58.0 + 10 * i, 110.0)) for i, w in enumerate(SCANNED.split()[:12])],
             [(w, (50.0 + 10 * i, 120.0, 58.0 + 10 * i, 130.0)) for i, w in enumerate(SCANNED.split()[12:])],
             [(w, (50.0 + 10 * i, 140.0, 58.0 + 10 * i, 150.0)) for i, w in enumerate(LOST.split())]]
    svc = _scanned_service(tmp_path, monkeypatch, "# Chapter 1\n\n" + LOST, lines)
    res = svc.enhance_chapter("bk", "bk_ch_1", pdf, 1, 1, title="Chapter 1")
    assert SCANNED in res["enhanced_layout_text"]
    record = json.loads(open(svc._cache_path("bk", "bk_ch_1").replace(".md", ".complete.json")).read())
    assert record["gaps_repaired"] == 1
    assert os.path.exists(os.path.join(svc.cache_dir, "bk_p1.tess.json"))


def test_tesseract_missing_skips_page_with_note(tmp_path, monkeypatch):
    pdf = _pdf(tmp_path / "s.pdf", [[" "]])
    svc = _scanned_service(tmp_path, monkeypatch, "# Chapter 1\n\n" + LOST, None)
    res = svc.enhance_chapter("bk", "bk_ch_1", pdf, 1, 1, title="Chapter 1")
    assert res["enhanced_layout_text"] == "# Chapter 1\n\n" + LOST
    record = json.loads(open(svc._cache_path("bk", "bk_ch_1").replace(".md", ".complete.json")).read())
    assert any("not checked" in n for n in record["notes"])


def test_ocr_words_inside_a_picture_are_left_out(tmp_path, monkeypatch):
    words = [[(w, (50.0 + 10 * i, 100.0, 58.0 + 10 * i, 110.0)) for i, w in enumerate(SCANNED.split())]]
    monkeypatch.setattr(page_words, "_tesseract_words", lambda pdf, page: words)
    lines, notes = page_words.ocr_page_lines("x.pdf", [1], regions=[(1, (0.0, 90.0, 600.0, 120.0))])
    assert lines == [(1, [""])] or all(not "".join(ln).strip() for _, ln in lines)


def _picture_pdf(path, draw=None, image=True):
    """One page: a paragraph, a picture (or a drawn chart) under it, then another paragraph."""
    from PIL import Image
    doc = fitz.open()
    page = doc.new_page()
    page.insert_textbox(fitz.Rect(50, 72, 545, 130), LOST, fontsize=11)
    if image:
        png = tmp = str(path) + ".png"
        Image.new("RGB", (200, 120), (200, 30, 30)).save(tmp)
        page.insert_image(fitz.Rect(150, 150, 450, 330), filename=png)
    if draw:
        draw(page)
    page.insert_textbox(fitz.Rect(50, 360, 545, 420), KEPT, fontsize=11)
    doc.save(str(path))
    doc.close()
    return str(path)


def test_unshown_image_is_cut_and_inserted(tmp_path, monkeypatch):
    pdf = _picture_pdf(tmp_path / "p.pdf")
    svc = _service(tmp_path, monkeypatch, "# Chapter 1\n\n" + LOST + "\n\n" + KEPT)  # Docling missed the picture
    text = svc.enhance_chapter("bk", "bk_ch_1", pdf, 1, 1, title="Chapter 1")["enhanced_layout_text"]
    blocks = text.split("\n\n")
    assert blocks[2].startswith("<!-- echo:figure bk_figure_") and blocks[2].endswith(" picture -->")
    assert blocks[1] == LOST and blocks[3] == KEPT
    name = blocks[2].split()[2]
    assert os.path.exists(os.path.join(svc.cache_dir, name))
    record = json.loads(open(svc._cache_path("bk", "bk_ch_1").replace(".md", ".complete.json")).read())
    assert record["pictures_added"] == 1


def test_drawn_chart_is_cut_and_inserted(tmp_path, monkeypatch):
    def chart(page):
        for k in range(8):  # bars of a chart drawn with lines
            page.draw_rect(fitz.Rect(160 + 35 * k, 320 - 20 * k, 185 + 35 * k, 330), color=(0, 0, 1), fill=(0, 0, 1))
        page.draw_line((150, 330), (450, 330))
        page.draw_line((150, 150), (150, 330))
    pdf = _picture_pdf(tmp_path / "c.pdf", draw=chart, image=False)
    svc = _service(tmp_path, monkeypatch, "# Chapter 1\n\n" + LOST + "\n\n" + KEPT)
    text = svc.enhance_chapter("bk", "bk_ch_1", pdf, 1, 1, title="Chapter 1")["enhanced_layout_text"]
    assert text.split("\n\n")[2].startswith("<!-- echo:figure bk_figure_")


def test_shown_picture_not_added_twice(tmp_path, monkeypatch):
    pdf = _picture_pdf(tmp_path / "q.pdf")
    marker = "<!-- echo:figure bk_figure_0123456789abcdef.png picture -->"
    svc = _service(tmp_path, monkeypatch, "# Chapter 1\n\n" + LOST + "\n\n" + marker + "\n\n" + KEPT)
    monkeypatch.setattr(svc, "_last_regions", [])

    def docling(*a, **k):
        svc._last_regions = [(1, (150.0, 150.0, 450.0, 330.0), marker)]
        md = "# Chapter 1\n\n" + LOST + "\n\n" + marker + "\n\n" + KEPT
        return md, md
    monkeypatch.setattr(svc, "_docling_markdown", docling)
    text = svc.enhance_chapter("bk", "bk_ch_1", pdf, 1, 1, title="Chapter 1")["enhanced_layout_text"]
    assert text.count("echo:figure") == 1


def test_picture_cut_but_lost_with_its_text_comes_back(tmp_path, monkeypatch):
    pdf = _picture_pdf(tmp_path / "r.pdf")
    marker = "<!-- echo:figure bk_figure_0123456789abcdef.png picture -->"
    svc = _service(tmp_path, monkeypatch, "")

    def docling(*a, **k):
        svc._last_regions = [(1, (150.0, 150.0, 450.0, 330.0), marker)]
        md = "# Chapter 1\n\n" + KEPT  # the paragraph and the picture's marker were lost
        return md, md
    monkeypatch.setattr(svc, "_docling_markdown", docling)
    text = svc.enhance_chapter("bk", "bk_ch_1", pdf, 1, 1, title="Chapter 1")["enhanced_layout_text"]
    assert text.split("\n\n") == ["# Chapter 1", LOST, marker, KEPT]


def test_frame_around_text_is_not_a_picture(tmp_path, monkeypatch):
    doc = fitz.open()
    page = doc.new_page()
    page.draw_rect(fitz.Rect(45, 60, 550, 440), color=(0, 0, 0))  # a box drawn around the text
    page.insert_textbox(fitz.Rect(50, 72, 545, 200), (LOST + " ") * 2, fontsize=11)
    page.insert_textbox(fitz.Rect(50, 220, 545, 420), (KEPT + " ") * 2, fontsize=11)
    doc.save(str(tmp_path / "f.pdf"))
    doc.close()
    assert page_words.unshown_pictures(str(tmp_path / "f.pdf"), 1, []) == []


def test_invisible_box_behind_text_is_not_a_picture(tmp_path):
    doc = fitz.open()
    page = doc.new_page()
    page.draw_rect(fitz.Rect(50, 150, 545, 400), color=None, fill=(1, 1, 1))  # a white box, nothing to see
    page.insert_textbox(fitz.Rect(50, 72, 545, 130), LOST, fontsize=11)
    page.insert_textbox(fitz.Rect(60, 160, 535, 200), "You should write one function for each letter.", fontsize=11)
    doc.save(str(tmp_path / "w.pdf"))
    doc.close()
    assert page_words.unshown_pictures(str(tmp_path / "w.pdf"), 1, []) == []


DEFINITION = "Definition: Two quantum systems are entangled when their joint state is no tensor product."


def test_shaded_text_box_already_in_the_text_is_not_added(tmp_path, monkeypatch):
    def box(page):
        page.draw_rect(fitz.Rect(50, 150, 545, 220), color=(0, 0, 0), fill=(0.6, 0.8, 1.0), width=2)
        page.insert_textbox(fitz.Rect(58, 158, 537, 215), DEFINITION, fontsize=11)
    pdf = _picture_pdf(tmp_path / "d.pdf", draw=box, image=False)
    svc = _service(tmp_path, monkeypatch, "# Chapter 1\n\n" + LOST + "\n\n" + DEFINITION + "\n\n" + KEPT)
    text = svc.enhance_chapter("bk", "bk_ch_1", pdf, 1, 1, title="Chapter 1")["enhanced_layout_text"]
    assert "echo:figure" not in text


def test_many_drawn_shapes_do_not_hang(tmp_path):
    import time
    doc = fitz.open()
    page = doc.new_page()
    for i in range(3000):  # a detailed map or chart: thousands of tiny strokes
        x, y = 50 + (i % 60) * 8, 100 + (i // 60) * 8
        page.draw_line((x, y), (x + 3, y + 3))
    doc.save(str(tmp_path / "m.pdf"))
    doc.close()
    started = time.time()
    page_words.unshown_pictures(str(tmp_path / "m.pdf"), 1, [])
    assert time.time() - started < 10


def test_alternating_headers_on_left_and_right_pages_are_running():
    pages = []
    for p in range(1, 21):
        top = "Echo and the Long Book Title" if p % 2 == 0 else "Chapter Three On Odd Pages Here"
        pages.append((p, [top, f"Body text of page {p} goes here."]))
    from app.services.completeness import running_lines
    found = running_lines(pages)
    assert "echo and the long book title" in found and "chapter three on odd pages here" in found


def _two_page_picture_pdf(path, picture_top_of_page2=True):
    from PIL import Image
    doc = fitz.open()
    p1 = doc.new_page()
    p1.insert_textbox(fitz.Rect(50, 72, 545, 130), LOST, fontsize=11)
    p2 = doc.new_page()
    p2.insert_textbox(fitz.Rect(50, 30, 545, 50), "Running Header Of This Long Book", fontsize=9)
    png = str(path) + ".png"
    Image.new("RGB", (200, 120), (200, 30, 30)).save(png)
    p2.insert_image(fitz.Rect(150, 60, 450, 240), filename=png)
    p2.insert_textbox(fitz.Rect(50, 260, 545, 320), KEPT, fontsize=11)
    doc.save(str(path))
    doc.close()
    return str(path)


def test_picture_at_the_top_of_a_later_page_follows_the_previous_page(tmp_path, monkeypatch):
    pdf = _two_page_picture_pdf(tmp_path / "t.pdf")
    md = "# Chapter 1\n\n" + LOST + "\n\n" + KEPT
    svc = _service(tmp_path, monkeypatch, md)

    def docling(*a, **k):  # Docling labels the page header, as it does on real pages
        svc._last_furniture = ["Running Header Of This Long Book"]
        return md, md
    monkeypatch.setattr(svc, "_docling_markdown", docling)
    text = svc.enhance_chapter("bk", "bk_ch_1", pdf, 1, 2, title="Chapter 1")["enhanced_layout_text"]
    blocks = text.split("\n\n")
    assert blocks[1] == LOST and blocks[2].startswith("<!-- echo:figure") and blocks[3] == KEPT


def test_picture_after_the_end_marker_belongs_to_the_next_chapter(tmp_path, monkeypatch):
    from PIL import Image
    doc = fitz.open()
    page = doc.new_page()
    page.insert_textbox(fitz.Rect(50, 72, 545, 130), LOST, fontsize=11)
    page.insert_textbox(fitz.Rect(50, 140, 545, 175), "Chapter 2 The Next One", fontsize=12)
    png = str(tmp_path / "x.png")
    Image.new("RGB", (200, 120), (200, 30, 30)).save(png)
    page.insert_image(fitz.Rect(150, 180, 450, 360), filename=png)
    doc.save(str(tmp_path / "e.pdf"))
    doc.close()
    svc = _service(tmp_path, monkeypatch, "# Chapter 1\n\n" + LOST)
    text = svc.enhance_chapter("bk", "bk_ch_1", str(tmp_path / "e.pdf"), 1, 1, title="Chapter 1",
                               end_marker="Chapter 2 The Next One")["enhanced_layout_text"]
    assert "echo:figure" not in text


def test_grouping_many_shapes_is_fast_and_right():
    import time
    iso = [(x * 20.0, y * 20.0, x * 20 + 2.0, y * 20 + 2.0) for x in range(40) for y in range(40)]
    pairs = [(2000.0 + i * 20, 0.0, 2002.0 + i * 20, 2.0) for i in range(300)] + \
            [(2001.0 + i * 20, 1.0, 2003.0 + i * 20, 3.0) for i in range(300)]
    started = time.time()
    groups = page_words._clusters(iso + pairs)
    assert time.time() - started < 3
    assert len(groups) == 1900  # the 1600 lone shapes stay apart, the 300 pairs join


def test_grouping_joins_chains_that_grow_into_each_other():
    boxes = [(0.0, 0.0, 10.0, 10.0), (100.0, 0.0, 110.0, 10.0), (15.0, 0.0, 95.0, 10.0)]
    assert page_words._clusters(boxes) == [(0.0, 0.0, 110.0, 10.0)]
