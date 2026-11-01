import os
import sys
import unittest
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient

# Ensure backend directory is in path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.main import app, AUDIO_DIR, books_db, tts_service
from app.services.tts_service import TTSService, SUPPORTED_VOICES, DEFAULT_VOICE
from app.models import Chapter, BookMetadata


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

        # PRD Section 5.3 mandatory voices
        self.assertIn("en-US-ChristopherNeural", voice_ids)
        self.assertIn("en-US-JennyNeural", voice_ids)
        self.assertIn("en-US-GuyNeural", voice_ids)
        self.assertIn("en-GB-RyanNeural", voice_ids)
        self.assertIn("en-GB-SoniaNeural", voice_ids)

        self.assertEqual(DEFAULT_VOICE, "en-US-ChristopherNeural")

        for v in voices:
            self.assertTrue(v["name"])
            self.assertIn(v["gender"], ["Male", "Female", "Neutral"])
            self.assertTrue(v["locale"])
            self.assertTrue(v["description"])

    def test_speed_to_rate_str(self):
        """Verifies speed-to-rate conversions and boundary clamping."""
        self.assertEqual(self.tts.speed_to_rate_str(1.0), "+0%")
        self.assertEqual(self.tts.speed_to_rate_str(1.25), "+25%")
        self.assertEqual(self.tts.speed_to_rate_str(1.5), "+50%")
        self.assertEqual(self.tts.speed_to_rate_str(2.0), "+100%")
        self.assertEqual(self.tts.speed_to_rate_str(0.75), "-25%")

        # Boundary clamping tests
        self.assertEqual(self.tts.speed_to_rate_str(0.1), "-50%")  # clamped to 0.5
        self.assertEqual(self.tts.speed_to_rate_str(4.0), "+150%") # clamped to 2.5

    def test_deterministic_cache_key_generation(self):
        """Verifies hash key consistency and variance on input changes."""
        text1 = "This is a chapter about astrophysics and black holes."
        text1_extra_spaces = "  This is a   chapter about astrophysics   and black holes.  "
        text2 = "A completely different chapter on marine biology."

        key1 = self.tts.generate_cache_key(text1, "en-US-ChristopherNeural", 1.0)
        key1_variant = self.tts.generate_cache_key(text1_extra_spaces, "en-US-ChristopherNeural", 1.0)
        key1_diff_voice = self.tts.generate_cache_key(text1, "en-US-JennyNeural", 1.0)
        key1_diff_speed = self.tts.generate_cache_key(text1, "en-US-ChristopherNeural", 1.25)
        key2 = self.tts.generate_cache_key(text2, "en-US-ChristopherNeural", 1.0)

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
        self.assertEqual(data["default_voice"], "en-US-ChristopherNeural")
        self.assertGreaterEqual(len(data["voices"]), 5)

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
        voice = "en-US-ChristopherNeural"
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
        
        # 1. Clean script present: cache filename should match clean script
        clean_filename, clean_filepath = self.tts.get_cache_filepath(
            self.test_book_id, self.test_chapter_id, self.test_clean_script, "en-US-JennyNeural", 1.0
        )
        with open(clean_filepath, "wb") as f:
            f.write(b"CLEAN_SCRIPT_AUDIO_BYTES")

        try:
            res_clean = self.client.post(
                f"/api/books/{self.test_book_id}/chapters/{self.test_chapter_id}/synthesize",
                json={"voice": "en-US-JennyNeural", "use_clean_script": True}
            )
            self.assertEqual(res_clean.status_code, 200)
            self.assertTrue(res_clean.json()["cached"])
            self.assertEqual(res_clean.json()["filename"], clean_filename)
        finally:
            if os.path.exists(clean_filepath):
                os.remove(clean_filepath)

        # 2. When use_clean_script=False: cache filename should match raw text
        raw_filename, raw_filepath = self.tts.get_cache_filepath(
            self.test_book_id, self.test_chapter_id, self.test_raw_text, "en-US-JennyNeural", 1.0
        )
        with open(raw_filepath, "wb") as f:
            f.write(b"RAW_TEXT_AUDIO_BYTES")

        try:
            res_raw = self.client.post(
                f"/api/books/{self.test_book_id}/chapters/{self.test_chapter_id}/synthesize",
                json={"voice": "en-US-JennyNeural", "use_clean_script": False}
            )
            self.assertEqual(res_raw.status_code, 200)
            self.assertTrue(res_raw.json()["cached"])
            self.assertEqual(res_raw.json()["filename"], raw_filename)
        finally:
            if os.path.exists(raw_filepath):
                os.remove(raw_filepath)


if __name__ == "__main__":
    unittest.main()

