"""How much space the saved voices take, and clearing them."""
import numpy as np
import pytest

from app import config
from app.services.listening.units import UnitStore


@pytest.fixture
def audio(tmp_path, monkeypatch):
    folder = tmp_path / "audio"
    (folder / "units").mkdir(parents=True)
    (folder / "sessions" / "s1").mkdir(parents=True)
    monkeypatch.setattr(config, "AUDIO_DIR", str(folder))
    monkeypatch.setattr(config, "UNITS_DIR", str(folder / "units"))
    return folder


def test_nothing_saved_yet(client, audio):
    assert client.get("/api/storage/voices").json() == {"bytes": 0}


def test_no_voice_folder_yet(client, audio):
    (audio / "units").rmdir()
    assert client.delete("/api/storage/voices").json() == {"bytes": 0}


def test_only_saved_voices_are_counted_and_cleared(client, audio):
    voices = [audio / "units" / "k.flac", audio / "units" / "k.words.json",
              audio / "audio_b_c_summary.mp3", audio / "audio_b_c_summary.mp3.words.json"]
    others = [audio / "sessions" / "s1" / "part-0.mp3", audio / "units" / ".k.1.tmp", audio / "notes.txt"]
    for path in voices + others:
        path.write_bytes(b"x" * 100)
    assert client.get("/api/storage/voices").json() == {"bytes": 400}
    assert client.delete("/api/storage/voices").json() == {"bytes": 0}
    assert [p.exists() for p in voices] == [False] * 4
    assert all(p.exists() for p in others)


def test_a_voice_in_use_stays_and_is_still_counted(client, audio, monkeypatch):
    from app.routers import storage
    for name in ("a.flac", "b.flac"):
        (audio / "units" / name).write_bytes(b"x" * 10)
    remove = storage.os.remove

    def busy(path):
        if path.endswith("a.flac"):
            raise PermissionError(path)
        remove(path)

    monkeypatch.setattr(storage.os, "remove", busy)
    assert client.delete("/api/storage/voices").json() == {"bytes": 10}


def test_a_cleared_voice_is_made_and_saved_again(client, audio):
    store = UnitStore(str(audio / "units"))
    store.put("k", np.zeros(240, dtype=np.float32), [])
    client.delete("/api/storage/voices")
    assert store.get("k") is None and not store.has("k")
    store.put("k", np.zeros(240, dtype=np.float32), [])
    assert store.has("k")
