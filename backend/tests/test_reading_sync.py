"""Reading marks saved on the account: merge rules, sync, privacy."""
import hashlib

import pytest

from app import deps
from app.routers import audio as audio_router
from app.routers import books as books_router
from app.services.reading_merge import MAX_BYTES, MAX_TOMBSTONES, clean, merge
from app.store import BookStore


def _spot(ch="c1", para=3, at=100.0, percent=10.0, **extra):
    return {"chapter_id": ch, "para": para, "snippet": "Once upon a time", "percent": percent, "at": at, **extra}


def test_marks_union_newest_wins():
    a = {"marks": [_spot(para=1, at=10), _spot(para=2, at=20)], "best": 5}
    b = {"marks": [_spot(para=2, at=30, percent=12), _spot(para=4, at=40)], "best": 9}
    m = merge(a, b)
    assert [(s["para"], s["at"]) for s in m["marks"]] == [(1, 10), (2, 30), (4, 40)]
    assert "best" not in m


def test_tombstone_beats_older_mark():
    device_a = {"marks": [], "removed": [{"chapter_id": "c1", "para": 3, "at": 200}], "best": 0}
    device_b = {"marks": [_spot(para=3, at=100)], "best": 0}
    assert merge(device_a, device_b)["marks"] == []
    assert merge(device_b, device_a)["marks"] == []


def test_mark_placed_again_after_removal_stays():
    removed = {"marks": [], "removed": [{"chapter_id": "c1", "para": 3, "at": 200}]}
    again = {"marks": [_spot(para=3, at=300)]}
    assert [s["at"] for s in merge(removed, again)["marks"]] == [300]


def test_here_spot_kept_and_newer_wins():
    a = {"here": _spot(para=5, at=50, percent=30)}
    b = {"here": _spot(ch="c2", para=1, at=90, percent=12)}
    m = merge(a, b)
    assert m["here"]["chapter_id"] == "c2" and m["here"]["percent"] == 12
    assert merge(b, a)["here"]["chapter_id"] == "c2"
    assert "here" not in clean({"here": {"chapter_id": 3}})
    assert "here" not in clean({})


def test_newer_audio_and_last_chapter_win():
    a = {"audio": _spot(at=50, audio_s=12), "last_chapter": {"chapter_id": "c1", "n": 1, "m": 9, "title": "One", "at": 50}}
    b = {"audio": _spot(ch="c2", at=80, audio_s=3), "last_chapter": {"chapter_id": "c2", "n": 2, "m": 9, "title": "Two", "at": 40}}
    m = merge(a, b)
    assert m["audio"]["chapter_id"] == "c2" and m["audio"]["audio_s"] == 3
    assert m["last_chapter"]["chapter_id"] == "c1"


def test_clean_drops_bad_data_and_caps():
    data = clean({"marks": [_spot(), {"para": "x"}, "junk"], "best": 250, "audio": {"nope": 1},
                  "removed": [{"chapter_id": "c", "para": i, "at": i} for i in range(MAX_TOMBSTONES + 50)]})
    assert len(data["marks"]) == 1 and "best" not in data and "audio" not in data
    assert len(data["removed"]) == MAX_TOMBSTONES and data["removed"][-1]["at"] == MAX_TOMBSTONES + 49
    big = clean({"marks": [_spot(para=i, at=i) | {"snippet": "x" * 40} for i in range(5000)]})
    import json
    assert len(json.dumps(big)) <= MAX_BYTES and big["marks"][-1]["para"] == 4999


@pytest.fixture
def shelf(tmp_path, monkeypatch):
    upload_dir, audio_dir = tmp_path / "uploads", tmp_path / "audio"
    upload_dir.mkdir()
    audio_dir.mkdir()
    store = BookStore(deps.pdf_service, deps.docling_service, str(upload_dir))
    monkeypatch.setattr(deps, "store", store)
    monkeypatch.setattr(books_router, "store", store)
    monkeypatch.setattr(books_router, "UPLOAD_DIR", str(upload_dir))
    monkeypatch.setattr(books_router, "AUDIO_DIR", str(audio_dir))
    monkeypatch.setattr(audio_router, "AUDIO_DIR", str(audio_dir))
    return store


def _upload(c, pdf_path):
    data = open(pdf_path, "rb").read()
    res = c.post("/api/upload", files={"file": ("b.pdf", data, "application/pdf")})
    assert res.status_code == 200, res.text
    return res.json()["book"]["book_id"], hashlib.sha256(data).hexdigest()


def test_sync_and_put_round_trip(shelf, user_client, sample_pdf):
    c = user_client("a@example.com")
    book_id, _ = _upload(c, sample_pdf)
    res = c.post("/api/reading/sync", json={"books": {book_id: {"marks": [_spot(at=10)], "best": 4}}})
    assert res.status_code == 200 and res.json()["books"][book_id]["marks"][0]["at"] == 10
    put = c.put(f"/api/reading/{book_id}", json={"marks": [], "removed": [{"chapter_id": "c1", "para": 3, "at": 20}],
                                                  "audio": _spot(at=30, audio_s=7), "best": 6})
    assert put.status_code == 200
    again = c.post("/api/reading/sync", json={"books": {}}).json()["books"][book_id]
    assert again["marks"] == [] and again["audio"]["audio_s"] == 7 and "best" not in again


def test_reading_is_private(shelf, user_client, sample_pdf):
    a, b = user_client("a@example.com"), user_client("b@example.com")
    book_id, _ = _upload(a, sample_pdf)
    assert b.put(f"/api/reading/{book_id}", json={"here": _spot()}).status_code == 404
    synced = b.post("/api/reading/sync", json={"books": {book_id: {"here": _spot()}}}).json()["books"]
    assert book_id not in synced
    assert "here" not in a.post("/api/reading/sync", json={"books": {}}).json()["books"].get(book_id, {})


def test_deleting_a_book_deletes_its_marks(shelf, user_client, sample_pdf):
    c = user_client("a@example.com")
    book_id, _ = _upload(c, sample_pdf)
    c.put(f"/api/reading/{book_id}", json={"marks": [_spot()], "best": 3})
    assert c.delete(f"/api/books/{book_id}").status_code == 204
    me = c.get("/api/auth/me").json()["id"]
    assert book_id not in deps.accounts.get_reading(me)


def test_signed_out_cannot_sync():
    from fastapi.testclient import TestClient

    from app.main import app
    with TestClient(app) as anon:
        assert anon.post("/api/reading/sync", json={"books": {}}).status_code == 401


def test_absurd_data_is_cleaned_quickly_not_a_crash():
    import time
    huge = {"marks": [_spot(para=10 ** 400, at=1)] + [_spot(para=i, at=i) for i in range(50_000)],
            "removed": [{"chapter_id": "c", "para": i, "at": i} for i in range(50_000)], "best": 10 ** 400}
    started = time.time()
    data = clean(huge)
    assert time.time() - started < 2
    assert "best" not in data and len(data["removed"]) <= MAX_TOMBSTONES


def _hl(id="hl-one-1", at=100.0, **extra):
    return {"id": id, "chapter_id": "c1", "from": {"para": 2, "off": 4}, "to": {"para": 3, "off": 10},
            "text": "they think, feel", "color": "yellow", "at": at, **extra}


def test_highlights_union_newest_wins():
    a = {"highlights": [_hl("hl-one-1", 10), _hl("hl-two-2", 20, note="old")]}
    b = {"highlights": [_hl("hl-two-2", 30, note="new", color="blue"), _hl("hl-three3", 40)]}
    m = merge(a, b)
    assert [(h["id"], h["at"]) for h in m["highlights"]] == [("hl-one-1", 10), ("hl-two-2", 30), ("hl-three3", 40)]
    h2 = m["highlights"][1]
    assert h2["note"] == "new" and h2["color"] == "blue"


def test_highlight_removal_beats_older_edit_and_loses_to_newer():
    removed = {"hl_removed": [{"id": "hl-one-1", "at": 200}]}
    older = {"highlights": [_hl("hl-one-1", 100)]}
    newer = {"highlights": [_hl("hl-one-1", 300, note="kept")]}
    assert merge(removed, older)["highlights"] == []
    assert merge(older, removed)["highlights"] == []
    assert [h["note"] for h in merge(removed, newer)["highlights"]] == ["kept"]
    assert merge(removed, older)["hl_removed"] == [{"id": "hl-one-1", "at": 200.0}]


def test_chapter_notes_newest_wins():
    a = {"notes": {"c1": {"text": "first", "at": 10}, "c2": {"text": "two", "at": 50}}}
    b = {"notes": {"c1": {"text": "second", "at": 20}}}
    m = merge(a, b)
    assert m["notes"] == {"c1": {"text": "second", "at": 20.0}, "c2": {"text": "two", "at": 50.0}}
    assert merge(b, a)["notes"]["c1"]["text"] == "second"


def test_bad_highlight_fields_dropped():
    bad = [
        _hl(id="BAD ID!"), _hl(id="x"), _hl(color="purple"), {**_hl(), "from": {"para": -1, "off": 0}},
        {**_hl(), "to": "nope"}, {**_hl(), "at": "soon"}, {**_hl(), "chapter_id": ""}, "junk",
    ]
    c = clean({"highlights": bad + [_hl("good-one-1")], "hl_removed": [{"id": "?"}, {"id": "ok-12345", "at": 5}],
               "notes": {"c1": {"text": 3, "at": 1}, "c2": {"text": "fine", "at": 2}, "": {"text": "x", "at": 1}}})
    assert [h["id"] for h in c["highlights"]] == ["good-one-1"]
    assert c["hl_removed"] == [{"id": "ok-12345", "at": 5.0}]
    assert c["notes"] == {"c2": {"text": "fine", "at": 2.0}}
    assert "highlights" in clean({}) and clean({})["highlights"] == [] and clean({})["notes"] == {}


def test_highlight_limits():
    c = clean({"highlights": [_hl(text="x" * 1001, note="n" * 5001)], "notes": {"c1": {"text": "t" * 5001, "at": 1}}})
    assert len(c["highlights"][0]["text"]) == 1000 and len(c["highlights"][0]["note"]) == 5000
    assert len(c["notes"]["c1"]["text"]) == 5000
    many = clean({"highlights": [_hl(f"id-{i:05d}", at=i) for i in range(2001)]})
    assert len(many["highlights"]) == 2000 and many["highlights"][0]["id"] == "id-00001"
    # Over the size cap, marks go before highlights.
    big = clean({"marks": [_spot(para=i, at=i) for i in range(2000)],
                 "highlights": [_hl(f"id-{i:05d}", at=i, note="n" * 5000) for i in range(190)]})
    assert len(big["highlights"]) == 190 and len(big["marks"]) < 2000


def _cn(id="cn-note-0001", at=100.0, **extra):
    return {"id": id, "chapter_id": "c1", "text": "quite good", "made": 50.0, "at": at, **extra}


def test_chapter_note_bubbles_merge_by_id_and_removals():
    a = {"chapter_notes": [_cn("cn-note-0001", 10), _cn("cn-note-0002", 20, text="old")]}
    b = {"chapter_notes": [_cn("cn-note-0002", 30, text="edited"), _cn("cn-note-0003", 40)],
         "cn_removed": [{"id": "cn-note-0001", "at": 15}]}
    m = merge(a, b)
    assert [(n["id"], n["text"]) for n in m["chapter_notes"]] == [("cn-note-0002", "edited"), ("cn-note-0003", "quite good")]
    assert m["cn_removed"] == [{"id": "cn-note-0001", "at": 15.0}]
    # A note edited after its removal comes back (newer wins).
    assert sorted(n["id"] for n in merge(b, {"chapter_notes": [_cn("cn-note-0001", 99)]})["chapter_notes"]) == \
        ["cn-note-0001", "cn-note-0002", "cn-note-0003"]


def test_bad_chapter_note_bubbles_dropped_and_cut():
    c = clean({"chapter_notes": [_cn(id="x"), _cn(text=""), _cn(text=5), {**_cn(), "made": "a"}, "junk",
                                 _cn("cn-long-0001", text="t" * 5001)]})
    assert [n["id"] for n in c["chapter_notes"]] == ["cn-long-0001"]
    assert len(c["chapter_notes"][0]["text"]) == 5000
    assert clean({})["chapter_notes"] == [] and clean({})["cn_removed"] == []
    many = clean({"chapter_notes": [_cn(f"cn-{i:08d}", at=i) for i in range(2001)]})
    assert len(many["chapter_notes"]) == 2000


def test_listening_spot_keeps_the_spoken_words_place():
    a = {"audio": _spot(at=50, audio_s=12, word=37)}
    assert clean(a)["audio"]["word"] == 37
    assert "word" not in clean({"audio": _spot(at=50, word=-1)})["audio"]
    assert "word" not in clean({"audio": _spot(at=50, word="x")})["audio"]
    assert merge(a, {})["audio"]["word"] == 37


def test_listening_spot_keeps_done():
    assert clean({"audio": _spot(at=50, done=True)})["audio"]["done"] is True
    assert "done" not in clean({"audio": _spot(at=50, done="yes")})["audio"]


def _last(at, ch="c9"):
    return {"chapter_id": ch, "n": 9, "m": 9, "at": at}


def test_read_again_progress_before_the_restart_never_comes_back():
    before = {"marks": [], "removed": [], "best": 100.0, "audio": _spot("c9", at=50.0), "here": _spot("c9", at=60.0),
              "last_chapter": _last(70.0)}
    restarted = {"marks": [], "removed": [], "best": 3.0, "restart": 1000.0, "here": _spot("c1", at=1100.0)}
    for out in (merge(before, restarted), merge(restarted, before)):
        assert out["restart"] == 1000.0
        assert "audio" not in out
        assert out["here"]["chapter_id"] == "c1"
        assert "last_chapter" not in out
    later = merge({**restarted, "best": 40.0}, {**restarted, "best": 12.0, "audio": _spot("c3", at=1200.0)})
    assert later["audio"]["chapter_id"] == "c3"
    assert "restart" not in merge(before, {**before, "best": 20.0})


def test_restart_must_be_a_sane_time():
    assert clean({"best": 1, "restart": 1000.0})["restart"] == 1000.0
    for bad in (-5, "soon", float("nan"), True, 1e17):
        assert "restart" not in clean({"best": 1, "restart": bad})


def test_the_furthest_point_is_no_longer_kept():
    assert "best" not in clean({"best": 99.7, "here": _spot()})
    assert "best" not in merge({"best": 100.0}, {"best": 3.0, "restart": 1000.0})
