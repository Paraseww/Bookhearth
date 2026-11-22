"""The jumbled-page safety net: Tesseract's mocked reading against the chapter text."""
import random

from app.services.finding import chapter as fc
from app.services.finding import second_reader
from app.services.finding.second_reader import tsv_lines
from tests.test_finding_second_reader import _tsv

VOCAB = (
    "river stone morning window garden silver bridge candle winter harbor meadow lantern "
    "orchard pebble thunder velvet compass whisper copper canyon marble sunrise feather "
    "anchor ribbon saddle tunnel violet breeze cobble ember falcon glacier hollow island "
    "juniper kettle lagoon mantle nectar oasis prairie quartz rapids summit tundra upland "
    "valley willow yarrow zephyr amber basalt cedar dune"
).split()


def _page_text(n_words=56):
    return " ".join(VOCAB[:n_words])


def _lines(words, per_line=8):
    """Tesseract lines (one block) for ``words`` plus a header and a footer line (page edges)."""
    rows = [(1, 1, 1, [("Header", 96.0)])]
    chunks = [words[i:i + per_line] for i in range(0, len(words), per_line)]
    for k, chunk in enumerate(chunks, start=2):
        rows.append((2, 1, k, [(w, 96.0) for w in chunk]))
    rows.append((3, 1, 99, [("Footer", 96.0)]))
    return tsv_lines(_tsv(*rows), page=1)


def _run(monkeypatch, text, lines, spots=(), pages=(1,)):
    monkeypatch.setattr(fc, "find_all", lambda t, c, names=None: [dict(s) for s in spots])
    monkeypatch.setattr(second_reader, "read_lines", lambda context: lines)
    return fc.find_chapter(text, "x.pdf", list(pages))


def _page(words, page):
    return tsv_lines(_tsv(*_rows(words)), page=page)


def _rows(words, per_line=8):
    rows = [(1, 1, 1, [("Header", 96.0)])]
    for k, i in enumerate(range(0, len(words), per_line), start=2):
        rows.append((2, 1, k, [(w, 96.0) for w in words[i:i + per_line]]))
    rows.append((3, 1, 99, [("Footer", 96.0)]))
    return rows


def _two_page_words():
    first = VOCAB[:56]
    second = [w + "x" for w in VOCAB[:56]]
    return first, second


def test_clean_page_not_jumbled(monkeypatch):
    words = _page_text().split()
    words[10] = "valiey"  # one misread word
    out = _run(monkeypatch, _page_text(), _lines(words))
    assert out["spots"] == []
    page = out["pages"][0]
    assert page["page"] == 1 and page["jumbled"] is False and page["start"] == 0


def test_jumbled_page_becomes_one_page_spot(monkeypatch):
    words = _page_text().split()
    random.Random(7).shuffle(words)
    inner = {"start": 4, "end": 9, "kind": "word", "detector": "second_reader", "reason": "x"}
    out = _run(monkeypatch, _page_text(), _lines(words), spots=[inner])
    page = out["pages"][0]
    assert page["jumbled"] is True and "not in the text" in page["reason"]
    assert len(out["spots"]) == 1
    spot = out["spots"][0]
    assert spot["kind"] == "layout" and spot["page"] == 1 and spot["reason"].startswith("page:")
    assert (spot["start"], spot["end"]) == (page["start"], page["end"])
    assert [p["reason"] for p in spot["parts"]] == ["x"]


def test_many_spots_make_a_page_jumbled(monkeypatch):
    spots = [{"start": 5 * i, "end": 5 * i + 3, "kind": "word", "detector": "d", "reason": f"r{i}"} for i in range(8)]
    out = _run(monkeypatch, _page_text(), _lines(_page_text().split()), spots=spots)
    assert out["pages"][0]["jumbled"] is True and "8 spots" in out["pages"][0]["reason"]
    assert len(out["spots"]) == 1 and len(out["spots"][0]["parts"]) == 8


def test_seven_spots_stay_single(monkeypatch):
    spots = [{"start": 5 * i, "end": 5 * i + 3, "kind": "word", "detector": "d", "reason": f"r{i}"} for i in range(7)]
    out = _run(monkeypatch, _page_text(), _lines(_page_text().split()), spots=spots)
    assert out["pages"][0]["jumbled"] is False and len(out["spots"]) == 7


def test_chapter_starting_mid_page_is_not_jumbled(monkeypatch):
    # The page begins with 20 words of the previous chapter; the chapter text starts after them.
    words = VOCAB[:56]
    text = " ".join(words[20:])
    out = _run(monkeypatch, text, _lines(words))
    assert out["pages"][0]["jumbled"] is False


def test_no_tesseract_reading_means_no_pages(monkeypatch):
    out = _run(monkeypatch, _page_text(), [])
    assert out == {"spots": [], "pages": []}


def _spot(start, end=None):
    return {"start": start, "end": start + 3 if end is None else end, "kind": "word", "detector": "d", "reason": f"at{start}"}


def test_spot_inside_clean_neighbour_is_not_absorbed(monkeypatch):
    first, second = _two_page_words()
    shuffled = list(second)
    random.Random(3).shuffle(shuffled)
    text = " ".join(first + second)
    lines = _page(first, 1) + _page(shuffled, 2)
    end1 = len(" ".join(first))
    out = _run(monkeypatch, text, lines, spots=[_spot(end1 - 8), _spot(end1 + 3)], pages=(1, 2))
    assert [e["jumbled"] for e in out["pages"]] == [False, True]
    page = next(s for s in out["spots"] if "page" in s)
    assert page["start"] == end1
    assert [p["reason"] for p in page["parts"]] == [f"at{end1 + 3}"]
    assert any(s["reason"] == f"at{end1 - 8}" for s in out["spots"])


def test_adjacent_jumbled_pages_do_not_overlap(monkeypatch):
    first, second = _two_page_words()
    a, b = list(first), list(second)
    random.Random(5).shuffle(a)
    random.Random(6).shuffle(b)
    text = " ".join(first + second)
    out = _run(monkeypatch, text, _page(a, 1) + _page(b, 2), pages=(1, 2))
    assert [e["jumbled"] for e in out["pages"]] == [True, True]
    one, two = sorted((s for s in out["spots"]), key=lambda s: s["page"])
    assert one["start"] == 0 and two["end"] == len(text)
    assert one["end"] == two["start"]
