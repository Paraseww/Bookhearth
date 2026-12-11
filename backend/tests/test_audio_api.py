"""HTTP-level tests for the audio router: Range streaming and synthesize validation."""
import os

import numpy as np
import pytest

from app.config import AUDIO_DIR
from app.models import BookMetadata, Chapter
from app.routers.audio import parse_range_header

_SOUND = np.full(2400, 0.1, dtype=np.float32)  # 0.1 s

PAYLOAD = bytes(range(256)) * 4  # 1024 bytes, every offset distinguishable
SIZE = len(PAYLOAD)


@pytest.fixture
def audio_file():
    os.makedirs(AUDIO_DIR, exist_ok=True)
    name = "wp4_range_test.mp3"
    path = os.path.join(AUDIO_DIR, name)
    with open(path, "wb") as f:
        f.write(PAYLOAD)
    yield name
    if os.path.exists(path):
        os.remove(path)


@pytest.fixture
def book(books_db):
    books_db["wp4_book"] = {
        "metadata": BookMetadata(
            book_id="wp4_book", filename="x.pdf", title="X", total_pages=1, total_chapters=1
        ),
        "chapters": {
            "ch_1": Chapter(
                id="ch_1", index=1, title="One", start_page=1, end_page=1, word_count=3,
                estimated_listening_minutes=0.1, preview_text="Raw words here.",
                text="Raw words here.", clean_script="Clean words here.",
            )
        },
        "cast_cache": {},
        "file_path": None,
    }
    return "wp4_book"


@pytest.mark.parametrize(
    "header, start, end",
    [
        ("bytes=-100", SIZE - 100, SIZE - 1),
        ("bytes=-5000", 0, SIZE - 1),
        ("bytes=1000-", 1000, SIZE - 1),
        ("bytes=10-19", 10, 19),
        ("bytes=1000-5000", 1000, SIZE - 1),
    ],
)
def test_satisfiable_ranges_return_206(client, audio_file, header, start, end):
    res = client.get(f"/api/audio/{audio_file}", headers={"Range": header})
    assert res.status_code == 206
    assert res.headers["content-range"] == f"bytes {start}-{end}/{SIZE}"
    assert res.headers["content-length"] == str(end - start + 1)
    assert res.content == PAYLOAD[start:end + 1]


@pytest.mark.parametrize(
    "header",
    ["bytes=-0", "bytes=-", "bytes=abc", "items=0-10", "bytes=5-2", "bytes=2000-", "bytes=0-1,5-6"],
)
def test_bad_ranges_return_416(client, audio_file, header):
    res = client.get(f"/api/audio/{audio_file}", headers={"Range": header})
    assert res.status_code == 416
    assert res.headers["content-range"] == f"bytes */{SIZE}"


def test_full_file_without_range(client, audio_file):
    res = client.get(f"/api/audio/{audio_file}")
    assert res.status_code == 200
    assert res.headers["accept-ranges"] == "bytes"
    assert res.content == PAYLOAD


@pytest.mark.parametrize("path", ["/api/audio/../../etc/passwd", "/api/audio/..%2F..%2Fconftest.py"])
def test_traversal_returns_404(client, path):
    assert client.get(path).status_code == 404


def test_parse_range_header_empty_file():
    assert parse_range_header("bytes=0-", 0) is None


@pytest.mark.parametrize("asked, used", [("xx-Bogus", "af_heart"), ("en-US-GuyNeural", "am_michael")])
def test_synthesize_maps_unknown_and_old_voices(client, book, monkeypatch, asked, used):
    from app.deps import tts_service

    voices = []

    async def fake_synth(text, voice):
        voices.append(voice)
        return _SOUND, []

    monkeypatch.setattr(tts_service, "synthesize_chunk", fake_synth)
    res = client.post(f"/api/books/{book}/chapters/ch_1/synthesize", json={"voice": asked})
    try:
        assert res.status_code == 200, res.text
        assert voices == [used] and res.json()["voice"] == used
    finally:
        path = os.path.join(AUDIO_DIR, res.json().get("filename", "missing"))
        for p in (path, path + ".words.json"):
            if os.path.exists(p):
                os.remove(p)


@pytest.mark.parametrize("speed", [0.1, 2.5])
def test_synthesize_rejects_out_of_range_speed(client, book, speed):
    res = client.post(f"/api/books/{book}/chapters/ch_1/synthesize", json={"speed": speed})
    assert res.status_code == 422


def test_synthesize_uses_raw_text_when_clean_script_disabled(client, book, monkeypatch):
    from app.deps import tts_service

    spoken = []

    async def fake_synth(text, voice):
        spoken.append(text)
        return _SOUND, []

    monkeypatch.setattr(tts_service, "synthesize_chunk", fake_synth)
    res = client.post(
        f"/api/books/{book}/chapters/ch_1/synthesize",
        json={"voice": "am_fenrir", "speed": 1.0, "use_clean_script": False},
    )
    try:
        assert res.status_code == 200, res.text
        data = res.json()
        assert spoken == ["Raw words here."]
        assert data["audio_url"] == f"/api/audio/{data['filename']}"
        assert data["cached"] is False

        stream = client.get(data["audio_url"])
        assert stream.status_code == 200
        assert stream.content[:3] == b"ID3" or stream.content[0] == 0xFF  # an MP3
    finally:
        path = os.path.join(AUDIO_DIR, res.json().get("filename", "missing"))
        for p in (path, path + ".words.json"):
            if os.path.exists(p):
                os.remove(p)


async def _words_engine(text, voice):
    words = text.split()
    return np.full(2400 * len(words), 0.1, dtype=np.float32), [[i * 100, i * 100 + 80, w] for i, w in enumerate(words)]


def test_words_route_serves_timings_to_the_owner_only(client, book, monkeypatch):
    from app.deps import tts_service

    monkeypatch.setattr(tts_service, "synthesize_chunk", _words_engine)
    res = client.post(f"/api/books/{book}/chapters/ch_1/synthesize", json={"voice": "am_fenrir"})
    assert res.status_code == 200, res.text
    words = client.get(res.json()["words_url"])
    assert words.status_code == 200
    assert words.json()["words"][0][2]
    try:
        assert client.get("/api/audio/audio_wp4_book_missing.mp3/words").status_code == 404
    finally:
        path = os.path.join(AUDIO_DIR, res.json()["filename"])
        for p in (path, path + ".words.json"):
            if os.path.exists(p):
                os.remove(p)
