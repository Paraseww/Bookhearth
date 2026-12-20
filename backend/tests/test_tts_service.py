import os
import numpy as np
import json
import unittest
import pytest
from fastapi.testclient import TestClient


from app.config import AUDIO_DIR
from app.deps import store
from app.main import app
from app.services.tts_service import TTSService, DEFAULT_VOICE
from app.models import Chapter, BookMetadata

books_db = store.books


@pytest.mark.usefixtures("signed_in", "client")
class TestChunk3VoiceSynthesis(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.tts = TTSService(audio_dir=AUDIO_DIR)
        
        # Test book & chapter fixture
        self.test_book_id = "test_book_123"
        self.test_chapter_id = "ch_01"
        self.test_chapter_title = "Chapter 1: The Quantum Horizon"
        self.test_raw_text = "In the beginning, quantum electrodynamics revolutionized theoretical physics. Scientists observed particles behaving like waves."
        self.test_clean_script = "In the beginning, quantum electrodynamics changed physics forever. Scientists discovered particles moving just like waves."

        books_db[self.test_book_id] = {
            "metadata": BookMetadata(
                book_id=self.test_book_id,
                filename="quantum_physics.pdf",
                title="The Quantum Horizon",
                author="Dr. Richard Feynman",
                genre="Science",
                description="A foundational journey through modern physics.",
                total_pages=150,
                total_chapters=10
            ),
            "chapters": {
                self.test_chapter_id: Chapter(
                    id=self.test_chapter_id,
                    index=1,
                    title=self.test_chapter_title,
                    start_page=1,
                    end_page=15,
                    word_count=len(self.test_raw_text.split()),
                    estimated_listening_minutes=1.5,
                    preview_text=self.test_raw_text[:100],
                    text=self.test_raw_text,
                    clean_script=self.test_clean_script
                )
            },
            "file_path": None
        }

    def tearDown(self):
        # Clean up books_db fixture
        if self.test_book_id in books_db:
            del books_db[self.test_book_id]

    def test_supported_neural_voices(self):
        """Verifies curated list of PRD-specified neural voices and metadata."""
        voices = self.tts.get_supported_voices()
        voice_ids = [v["id"] for v in voices]

        # Readers choose the narrator as Female or Male (2026-12-11).
        self.assertEqual(voice_ids, ["af_heart", "am_michael"])
        self.assertEqual(DEFAULT_VOICE, "af_heart")

        for v in voices:
            self.assertTrue(v["name"])
            self.assertIn(v["gender"], ["Male", "Female", "Neutral"])
            self.assertTrue(v["locale"])
            self.assertTrue(v["description"])

    def test_deterministic_cache_key_generation(self):
        """Verifies hash key consistency and variance on input changes."""
        text1 = "This is a chapter about astrophysics and black holes."
        text1_extra_spaces = "  This is a   chapter about astrophysics   and black holes.  "
        text2 = "A completely different chapter on marine biology."

        key1 = self.tts.generate_cache_key(text1, "am_michael", 1.0)
        key1_variant = self.tts.generate_cache_key(text1_extra_spaces, "am_michael", 1.0)
        key1_diff_voice = self.tts.generate_cache_key(text1, "af_bella", 1.0)
        key1_diff_speed = self.tts.generate_cache_key(text1, "am_michael", 1.25)
        key2 = self.tts.generate_cache_key(text2, "am_michael", 1.0)

        # Whitespace normalization yields same key
        self.assertEqual(key1, key1_variant)

        # Variations in voice, speed, or text must produce distinct keys
        self.assertNotEqual(key1, key1_diff_voice)
        self.assertNotEqual(key1, key1_diff_speed)
        self.assertNotEqual(key1, key2)

    def test_smart_sentence_chunking_long_text(self):
        """Verifies that large chapters are split on sentence/paragraph boundaries safely."""
        short_text = "This is a single short sentence."
        chunks_short = self.tts.split_text_into_chunks(short_text, max_chunk_chars=100)
        self.assertEqual(len(chunks_short), 1)

        empty_chunks = self.tts.split_text_into_chunks("", max_chunk_chars=100)
        self.assertEqual(len(empty_chunks), 0)

        # Create multi-paragraph long text (~6000 chars)
        sentences = [
            f"Sentence {i}: Exploration of exoplanets reveals complex atmospheric signatures."
            for i in range(80)
        ]
        long_text = "\n\n".join([" ".join(sentences[i:i+10]) for i in range(0, 80, 10)])
        self.assertGreater(len(long_text), 4000)

        chunks = self.tts.split_text_into_chunks(long_text, max_chunk_chars=1500)
        self.assertGreater(len(chunks), 2)

        for chunk in chunks:
            self.assertLessEqual(len(chunk), 1800)
            # Must not end mid-word
            self.assertTrue(chunk[-1] in ".?!\"'")

    def test_api_voices_endpoint(self):
        """Verifies GET /api/voices returns the supported neural voices."""
        response = self.client.get("/api/voices")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("voices", data)
        self.assertIn("default_voice", data)
        self.assertEqual(data["default_voice"], "af_heart")
        self.assertEqual(len(data["voices"]), 2)

    def test_http_range_audio_streaming(self):
        """
        Comprehensive test of HTTP Range partial-content streaming:
        - Full file retrieval (200 OK)
        - Partial byte range (206 Partial Content)
        - Open-ended byte range (206 Partial Content)
        - Out-of-bounds byte range (416 Range Not Satisfiable)
        - Non-existent audio file (404 Not Found)
        - Path traversal prevention (sanitization)
        """
        # Create a test audio dummy file in AUDIO_DIR
        test_filename = "test_stream_sample.mp3"
        test_filepath = os.path.join(AUDIO_DIR, test_filename)
        test_payload = b"MP3_HEADER_DUMMY_DATA" * 50  # 1050 bytes
        
        with open(test_filepath, "wb") as f:
            f.write(test_payload)
        
        with open(test_filepath + ".words.json", "w") as f:  # cached audio has its word timings
        
            f.write('{"v": 1, "words": []}')
            
        file_size = len(test_payload)

        try:
            # 1. Full file request without Range header (200 OK)
            res_full = self.client.get(f"/api/audio/{test_filename}")
            self.assertEqual(res_full.status_code, 200)
            self.assertEqual(res_full.headers.get("accept-ranges"), "bytes")
            self.assertEqual(res_full.headers.get("content-length"), str(file_size))
            self.assertEqual(res_full.headers.get("content-type"), "audio/mpeg")
            self.assertEqual(res_full.content, test_payload)

            # 2. Byte range request: bytes=0-99 (206 Partial Content)
            res_range1 = self.client.get(
                f"/api/audio/{test_filename}",
                headers={"Range": "bytes=0-99"}
            )
            self.assertEqual(res_range1.status_code, 206)
            self.assertEqual(res_range1.headers.get("content-range"), f"bytes 0-99/{file_size}")
            self.assertEqual(res_range1.headers.get("content-length"), "100")
            self.assertEqual(res_range1.content, test_payload[0:100])

            # 3. Open-ended byte range: bytes=500- (206 Partial Content)
            res_range2 = self.client.get(
                f"/api/audio/{test_filename}",
                headers={"Range": "bytes=500-"}
            )
            self.assertEqual(res_range2.status_code, 206)
            self.assertEqual(res_range2.headers.get("content-range"), f"bytes 500-{file_size - 1}/{file_size}")
            self.assertEqual(res_range2.headers.get("content-length"), str(file_size - 500))
            self.assertEqual(res_range2.content, test_payload[500:])

            # 4. Out of bounds range: bytes=5000-6000 (416 Range Not Satisfiable)
            res_invalid_range = self.client.get(
                f"/api/audio/{test_filename}",
                headers={"Range": "bytes=5000-6000"}
            )
            self.assertEqual(res_invalid_range.status_code, 416)
            self.assertIn(f"bytes */{file_size}", res_invalid_range.headers.get("content-range"))

            # 5. Non-existent file (404)
            res_404 = self.client.get("/api/audio/non_existent_audio_file_99999.mp3")
            self.assertEqual(res_404.status_code, 404)

            # 6. Path traversal attempt (sanitization to basename)
            res_traversal = self.client.get("/api/audio/../../etc/passwd")
            self.assertEqual(res_traversal.status_code, 404)

        finally:
            if os.path.exists(test_filepath):
                os.remove(test_filepath)

    def test_deterministic_audio_caching_instant_hit(self):
        """Verifies that pre-cached audio files return immediately with cached=True."""
        voice = "am_michael"
        speed = 1.0
        text = self.test_clean_script

        filename, filepath = self.tts.get_cache_filepath(
            self.test_book_id,
            self.test_chapter_id,
            text,
            voice,
            speed
        )

        # Write dummy pre-synthesized audio cache
        dummy_audio = b"ID3_MOCK_MP3_STREAM_CONTENT" * 20
        with open(filepath, "wb") as f:
            f.write(dummy_audio)
        with open(filepath + ".words.json", "w") as f:  # cached audio has its word timings
            f.write('{"v": 1, "words": []}')

        try:
            # Send synthesize request to API
            res = self.client.post(
                f"/api/books/{self.test_book_id}/chapters/{self.test_chapter_id}/synthesize",
                json={
                    "voice": voice,
                    "speed": speed,
                    "use_clean_script": True
                }
            )

            self.assertEqual(res.status_code, 200)
            data = res.json()
            self.assertTrue(data["success"])
            self.assertTrue(data["cached"], "Pre-existing audio must register as a cache hit")
            self.assertEqual(data["filename"], filename)
            self.assertEqual(data["audio_url"], f"/api/audio/{filename}")
            self.assertEqual(data["file_size_bytes"], len(dummy_audio))
            self.assertEqual(data["voice"], voice)
            self.assertEqual(data["speed"], speed)
        finally:
            if os.path.exists(filepath):
                os.remove(filepath)

    def test_clean_script_vs_raw_text_prioritization(self):
        """Verifies that synthesize prioritizes AI clean script over raw text when use_clean_script is True."""
        chapter = books_db[self.test_book_id]["chapters"][self.test_chapter_id]
        self.assertEqual(chapter.clean_script, self.test_clean_script)
        
        # 1. Clean script present: cache filename should match clean script
        clean_filename, clean_filepath = self.tts.get_cache_filepath(
            self.test_book_id, self.test_chapter_id, self.test_clean_script, "af_bella", 1.0
        )
        with open(clean_filepath, "wb") as f:
            f.write(b"CLEAN_SCRIPT_AUDIO_BYTES")
        with open(clean_filepath + ".words.json", "w") as f:  # cached audio has its word timings
            f.write('{"v": 1, "words": []}')

        try:
            res_clean = self.client.post(
                f"/api/books/{self.test_book_id}/chapters/{self.test_chapter_id}/synthesize",
                json={"voice": "af_bella", "use_clean_script": True}
            )
            self.assertEqual(res_clean.status_code, 200)
            self.assertTrue(res_clean.json()["cached"])
            self.assertEqual(res_clean.json()["filename"], clean_filename)
        finally:
            if os.path.exists(clean_filepath):
                os.remove(clean_filepath)

        # 2. When use_clean_script=False: cache filename should match raw text
        raw_filename, raw_filepath = self.tts.get_cache_filepath(
            self.test_book_id, self.test_chapter_id, self.test_raw_text, "af_bella", 1.0
        )
        with open(raw_filepath, "wb") as f:
            f.write(b"RAW_TEXT_AUDIO_BYTES")
        with open(raw_filepath + ".words.json", "w") as f:  # cached audio has its word timings
            f.write('{"v": 1, "words": []}')

        try:
            res_raw = self.client.post(
                f"/api/books/{self.test_book_id}/chapters/{self.test_chapter_id}/synthesize",
                json={"voice": "af_bella", "use_clean_script": False}
            )
            self.assertEqual(res_raw.status_code, 200)
            self.assertTrue(res_raw.json()["cached"])
            self.assertEqual(res_raw.json()["filename"], raw_filename)
        finally:
            if os.path.exists(raw_filepath):
                os.remove(raw_filepath)


if __name__ == "__main__":
    unittest.main()



# ---------------------------------------------------------------------------
# WP4: race-free cache, concurrent chunk synthesis, markdown stripping
# ---------------------------------------------------------------------------
import asyncio  # noqa: E402
from unittest.mock import AsyncMock, Mock  # noqa: E402

import pytest  # noqa: E402


def _long_text(paragraphs: int = 6) -> str:
    para = " ".join(
        f"Paragraph {{p}} sentence {i} describes the slow drift of distant galaxies." for i in range(30)
    )
    return "\n\n".join(para.replace("{p}", str(p)) for p in range(paragraphs))


def _fake_engine(delay_for=None):
    """AsyncMock standing in for Kokoro: 0.1 s of sound, one word = the chunk's text."""
    async def _fake(text, voice):
        await asyncio.sleep(delay_for(text) if delay_for else 0.01)
        return np.full(2400, 0.1, dtype=np.float32), [[0, 80, text]]
    return AsyncMock(side_effect=_fake)


def test_concurrent_requests_synthesize_each_chunk_once(tmp_path, monkeypatch):
    tts = TTSService(audio_dir=str(tmp_path), concurrency=3)
    engine = _fake_engine()
    monkeypatch.setattr(tts, "synthesize_chunk", engine)
    text = _long_text()
    n_chunks = len(tts.split_text_into_chunks(text, max_chunk_chars=2500))
    assert n_chunks > 1

    async def _both():
        return await asyncio.gather(
            tts.synthesize_chapter("b1", "c1", text, voice=DEFAULT_VOICE),
            tts.synthesize_chapter("b1", "c1", text, voice=DEFAULT_VOICE),
        )

    first, second = asyncio.run(_both())
    assert engine.await_count == n_chunks
    assert first["filename"] == second["filename"]
    assert sorted([first["cached"], second["cached"]]) == [False, True]
    assert first["file_size_bytes"] == second["file_size_bytes"] > 0
    assert not [p for p in os.listdir(tmp_path) if p.endswith(".tmp")]


def test_chunk_order_preserved_under_concurrency(tmp_path, monkeypatch):
    tts = TTSService(audio_dir=str(tmp_path), concurrency=8)
    text = _long_text(8)
    chunks = tts.split_text_into_chunks(text, max_chunk_chars=2500)
    assert len(chunks) > 2
    # Later chunks finish first.
    order = {c: i for i, c in enumerate(chunks)}
    monkeypatch.setattr(
        tts, "synthesize_chunk", _fake_engine(lambda t: 0.005 * (len(chunks) - order.get(t, 0)))
    )

    result = asyncio.run(tts.synthesize_chapter("b1", "c1", text))
    with open(os.path.join(tmp_path, result["filename"] + ".words.json")) as f:
        data = json.load(f)
    assert [w[2] for w in data["words"]] == chunks
    assert sorted(os.listdir(tmp_path)) == sorted([result["filename"], result["filename"] + ".words.json"])


def test_failed_synthesis_leaves_no_files(tmp_path, monkeypatch):
    tts = TTSService(audio_dir=str(tmp_path), concurrency=2)
    calls = {"n": 0}

    async def _flaky(text, voice):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("voice down")
        await asyncio.sleep(0.01)
        return np.full(2400, 0.1, dtype=np.float32), []

    monkeypatch.setattr(tts, "synthesize_chunk", _flaky)
    with pytest.raises(RuntimeError, match="voice down"):
        asyncio.run(tts.synthesize_chapter("b1", "c1", _long_text()))
    assert os.listdir(tmp_path) == []


def test_text_is_prepared_once_per_synthesis(tmp_path, monkeypatch):
    tts = TTSService(audio_dir=str(tmp_path))
    monkeypatch.setattr(tts, "synthesize_chunk", _fake_engine())
    real_prepare = tts.prepare_text_for_speech
    prepare = Mock(side_effect=real_prepare)
    monkeypatch.setattr(tts, "prepare_text_for_speech", prepare)

    asyncio.run(tts.synthesize_chapter("b1", "c1", _long_text()))
    assert prepare.call_count == 1


def test_split_prepared_flag_skips_preparation(tmp_path):
    tts = TTSService(audio_dir=str(tmp_path))
    raw = "## The Long Night\n\nSome **bold** text."
    assert tts.split_text_into_chunks(raw, prepared=True) == [raw]
    assert tts.split_text_into_chunks(raw) == ["The Long Night\n\nSome bold text."]


def test_unsupported_voice_falls_back_in_service(tmp_path, monkeypatch):
    tts = TTSService(audio_dir=str(tmp_path))
    monkeypatch.setattr(tts, "synthesize_chunk", _fake_engine())
    result = asyncio.run(tts.synthesize_chapter("b1", "c1", "Hello there.", voice="xx-Bogus"))
    assert result["voice"] == DEFAULT_VOICE


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("<!-- image -->\n\nThe sea was calm.", "The sea was calm."),
        ("![Figure 1](fig1.png)\n\nThe sea was calm.", "The sea was calm."),
        ("# Chapter One\n\nThe sea was calm.", "Chapter One\n\nThe sea was calm."),
        ("### A Quiet Harbour\n\nText follows here.", "A Quiet Harbour\n\nText follows here."),
        ("The **sea** was __very__ calm.", "The sea was very calm."),
        ("See [the map](https://example.com/map) for details.", "See the map for details."),
        ("Keep snake_case__names and 2 * 3 * 4 alone.", "Keep snake_case__names and 2 * 3 * 4 alone."),
    ],
)
def test_prepare_text_strips_docling_markdown(tmp_path, raw, expected):
    tts = TTSService(audio_dir=str(tmp_path))
    assert tts.prepare_text_for_speech(raw) == expected


def test_prepare_text_keeps_bracketed_captions(tmp_path):
    tts = TTSService(audio_dir=str(tmp_path))
    out = tts.prepare_text_for_speech("[Illustration: Old Map]")
    assert "Illustration" in out and "Old Map" in out


@pytest.mark.parametrize("raw, spoken", [
    ("How dumb!—Huh, glad!—It's you.", "How dumb!—Huh, glad!—It's you."),
    ("Six weeks now--for spavins.", "Six weeks now—for spavins."),
    ("He stopped—\nthen ran.", "He stopped— then ran."),  # a dash at a line end is not a cut word
    ("From 1840–1850, a well-known vet.", "From 1840-1850, a well-known vet."),
    ("The differ-\nences remain.", "The differences remain."),
])
def test_long_dashes_stay_long(tmp_path, raw, spoken):
    assert TTSService(audio_dir=str(tmp_path)).prepare_text_for_speech(raw) == spoken


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("# Acknowledgments\n\nI thank my wife.", "Acknowledgments\n\nI thank my wife."),
        ("## Introduction\n\nA week after our daughter was born.", "Introduction\n\nA week after our daughter was born."),
        ("## Preface\n\nThe subject of this book is quantum computing", "Preface\n\nThe subject of this book is quantum computing"),
        # A numeral heading and its title line stay two paragraphs (the chapter opening reads them apart).
        ("## II\n\nTom’s Early Life\n\nLet us skip a number of years.", "II\n\nTom's Early Life\n\nLet us skip a number of years."),
    ],
)
def test_heading_never_joined_to_the_next_paragraph(tmp_path, raw, expected):
    tts = TTSService(audio_dir=str(tmp_path))
    assert tts.prepare_text_for_speech(raw) == expected


def test_sentence_cut_by_a_page_break_still_joins(tmp_path):
    tts = TTSService(audio_dir=str(tmp_path))
    assert tts.prepare_text_for_speech("He walked to the\n\nold mill and sat.") == "He walked to the old mill and sat."


@pytest.mark.parametrize("raw, expected", [
    # A letter (Pride and Prejudice ch 47): each paragraph opens with a quote mark. "My dear Harriet," ends with a
    # comma, so it was glued to the next paragraph and the letter's body was read by the narrator.
    ('"My dear Harriet,\n\n"You will laugh when you know where I am gone.',
     '"My dear Harriet,\n\n"You will laugh when you know where I am gone.'),
    ('"Your affectionate friend,\n\n"Lydia Bennet."', '"Your affectionate friend,\n\n"Lydia Bennet."'),
    ("'My dear Sir,\n\n'I feel myself called upon.'", "'My dear Sir,\n\n'I feel myself called upon.'"),
])
def test_a_speech_going_on_in_the_next_paragraph_is_not_joined(tmp_path, raw, expected):
    assert TTSService(audio_dir=str(tmp_path)).prepare_text_for_speech(raw) == expected


def test_a_quote_after_a_cut_sentence_still_joins(tmp_path):
    # Only a paragraph that itself opens a speech keeps the next speech paragraph apart.
    tts = TTSService(audio_dir=str(tmp_path))
    assert tts.prepare_text_for_speech('Then he said,\n\n"Come in."') == 'Then he said, "Come in."'
