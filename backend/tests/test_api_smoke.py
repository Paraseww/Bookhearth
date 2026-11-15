"""Freezes current HTTP contracts so the WP1 main.py split can be verified."""
import os


def test_llm_status(client):
    res = client.get("/api/llm/status")
    assert res.status_code == 200
    assert "active_provider" in res.json()


def test_voices(client):
    res = client.get("/api/voices")
    assert res.status_code == 200
    data = res.json()
    assert "voices" in data
    assert "default_voice" in data


def test_unknown_book_returns_404(client, books_db):
    assert client.get("/api/books/x").status_code == 404
    assert client.get("/api/books/x/status").status_code == 404
    assert client.post("/api/books/x/chapters/ch_1/summary").status_code == 404


def test_audio_range_request(client):
    from app.config import AUDIO_DIR

    filename = "smoke_range_sample.mp3"
    path = os.path.join(AUDIO_DIR, filename)
    payload = bytes(range(256)) * 4
    with open(path, "wb") as f:
        f.write(payload)
    try:
        full = client.get(f"/api/audio/{filename}")
        assert full.status_code == 200
        assert full.content == payload

        part = client.get(f"/api/audio/{filename}", headers={"Range": "bytes=10-19"})
        assert part.status_code == 206
        assert part.headers["content-range"] == f"bytes 10-19/{len(payload)}"
        assert part.content == payload[10:20]

        bad = client.get(f"/api/audio/{filename}", headers={"Range": "bytes=99999-100000"})
        assert bad.status_code == 416
    finally:
        os.remove(path)


def test_root(client):
    assert client.get("/").status_code == 200


def test_storage_is_isolated():
    from app import config

    real_storage = os.path.normcase(os.path.abspath(os.path.join(config.BASE_DIR, "storage")))
    assert os.path.normcase(os.path.abspath(config.STORAGE_DIR)) != real_storage
    assert os.environ["ECHO_STORAGE_DIR"] == config.STORAGE_DIR
