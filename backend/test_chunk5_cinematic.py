import os
import sys
import unittest
from fastapi.testclient import TestClient

# Ensure backend directory is in path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.main import app, AUDIO_DIR, books_db, tts_service, cinematic_service
from app.services.cinematic_service import (
    CinematicService,
    MALE_CAST_VOICES,
    FEMALE_CAST_VOICES,
    NEUTRAL_CAST_VOICES
)
from app.models import Chapter, BookMetadata


class TestChunk5CinematicMultiVoice(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.tts = tts_service
        self.cinematic = cinematic_service

        self.test_book_id = "test_novel_456"
        self.test_chapter_id = "ch_story_01"
        self.test_chapter_title = "Chapter 1: The Midnight Encounter"
        self.test_raw_text = (
            "The rain tapped relentlessly on the window pane.\n"
            '"We cannot stay here any longer," Arthur whispered urgently.\n'
            '"Where would we go in this weather?" Beatrice countered, glancing at the darkened street.'
        )

        # Mock Cast Dialogue Data
        self.mock_cast_data = {
            "characters": [
                {"name": "Narrator", "gender": "neutral"},
                {"name": "Arthur", "gender": "male"},
                {"name": "Beatrice", "gender": "female"},
                {"name": "Charles", "gender": "male"}
            ],
            "segments": [
                {"speaker": "Narrator", "gender": "neutral", "text": "The rain tapped relentlessly on the window pane."},
                {"speaker": "Arthur", "gender": "male", "text": "We cannot stay here any longer."},
                {"speaker": "Beatrice", "gender": "female", "text": "Where would we go in this weather?"},
                {"speaker": "Charles", "gender": "male", "text": "I have secured the carriage at the corner."}
            ]
        }

        books_db[self.test_book_id] = {
            "metadata": BookMetadata(
                book_id=self.test_book_id,
                filename="midnight_mystery.pdf",
                title="The Midnight Encounter",
                author="A. C. Doyle",
                genre="Mystery Fiction",
                description="A gripping noir mystery.",
                total_pages=210,
                total_chapters=12
            ),
            "chapters": {
                self.test_chapter_id: Chapter(
                    id=self.test_chapter_id,
                    index=1,
                    title=self.test_chapter_title,
                    start_page=1,
                    end_page=18,
                    word_count=len(self.test_raw_text.split()),
                    estimated_listening_minutes=2.0,
                    preview_text=self.test_raw_text[:80],
                    text=self.test_raw_text
                )
            },
            "cast_cache": {
                self.test_chapter_id: self.mock_cast_data
            },
            "file_path": None
        }

    def tearDown(self):
        if self.test_book_id in books_db:
            del books_db[self.test_book_id]

    def test_voice_casting_director_assignment(self):
        """Verifies automatic gender-based neural voice assignment with distinct voice rotations."""
        characters = self.mock_cast_data["characters"]
        assigned = self.cinematic.assign_character_voices(characters, narrator_voice="en-US-ChristopherNeural")

        # 1. Narrator must get chosen narrator voice
        self.assertEqual(assigned["Narrator"]["voice_id"], "en-US-ChristopherNeural")

        # 2. Distinct male characters must receive different male voices from the pool
        arthur_voice = assigned["Arthur"]["voice_id"]
        charles_voice = assigned["Charles"]["voice_id"]
        self.assertNotEqual(arthur_voice, charles_voice, "Distinct male characters must be assigned distinct voices")
        
        male_pool_ids = [v["id"] for v in MALE_CAST_VOICES]
        self.assertIn(arthur_voice, male_pool_ids)
        self.assertIn(charles_voice, male_pool_ids)

        # 3. Female character must receive a voice from female pool
        beatrice_voice = assigned["Beatrice"]["voice_id"]
        female_pool_ids = [v["id"] for v in FEMALE_CAST_VOICES]
        self.assertIn(beatrice_voice, female_pool_ids)

    def test_voice_casting_director_custom_overrides(self):
        """Verifies user manual voice actor re-assignment overrides automated assignment."""
        characters = self.mock_cast_data["characters"]
        overrides = {
            "Arthur": "en-GB-RyanNeural",
            "Beatrice": "en-GB-SoniaNeural"
        }
        assigned = self.cinematic.assign_character_voices(
            characters,
            narrator_voice="en-US-ChristopherNeural",
            voice_overrides=overrides
        )

        self.assertEqual(assigned["Arthur"]["voice_id"], "en-GB-RyanNeural")
        self.assertEqual(assigned["Beatrice"]["voice_id"], "en-GB-SoniaNeural")

    def test_cinematic_deterministic_cache_key(self):
        """Verifies deterministic hash key generation for stitched multi-voice audio."""
        segments = self.mock_cast_data["segments"]
        voice_map = {
            "Narrator": "en-US-ChristopherNeural",
            "Arthur": "en-US-GuyNeural",
            "Beatrice": "en-US-JennyNeural",
            "Charles": "en-GB-RyanNeural"
        }

        key1 = self.cinematic.generate_cinematic_cache_key(segments, voice_map, 1.0)
        key1_same = self.cinematic.generate_cinematic_cache_key(segments, voice_map, 1.0)

        # Changed voice for one actor
        altered_voices = dict(voice_map)
        altered_voices["Arthur"] = "en-GB-RyanNeural"
        key_altered_voice = self.cinematic.generate_cinematic_cache_key(segments, altered_voices, 1.0)

        # Changed speed
        key_altered_speed = self.cinematic.generate_cinematic_cache_key(segments, voice_map, 1.25)

        self.assertEqual(key1, key1_same, "Identical inputs must yield identical cache keys")
        self.assertNotEqual(key1, key_altered_voice, "Changing voice actor must change cache key")
        self.assertNotEqual(key1, key_altered_speed, "Changing speed must change cache key")

    def test_cinematic_synthesis_instant_cache_hit(self):
        """Verifies pre-cached full-cast audio returns immediately with cached=True."""
        segments = self.mock_cast_data["segments"]
        voice_map = {
            "Narrator": "en-US-ChristopherNeural",
            "Arthur": "en-US-GuyNeural",
            "Beatrice": "en-US-JennyNeural",
            "Charles": "en-GB-RyanNeural"
        }

        filename, filepath = self.cinematic.get_cinematic_cache_filepath(
            self.test_book_id, self.test_chapter_id, segments, voice_map, 1.0
        )

        dummy_audio = b"ID3_FULL_CAST_DRAMA_STITCHED_BYTES" * 30
        with open(filepath, "wb") as f:
            f.write(dummy_audio)

        try:
            res = self.client.post(
                f"/api/books/{self.test_book_id}/chapters/{self.test_chapter_id}/cinematic-synthesize",
                json={
                    "narrator_voice": "en-US-ChristopherNeural",
                    "speed": 1.0,
                    "voice_overrides": {
                        "Arthur": "en-US-GuyNeural",
                        "Beatrice": "en-US-JennyNeural",
                        "Charles": "en-GB-RyanNeural"
                    }
                }
            )

            self.assertEqual(res.status_code, 200)
            data = res.json()
            self.assertTrue(data["success"])
            self.assertTrue(data["cached"], "Pre-existing stitched file must register as a cache hit")
            self.assertEqual(data["mode"], "cinematic")
            self.assertEqual(data["filename"], filename)
            self.assertEqual(data["audio_url"], f"/api/audio/{filename}")
            self.assertEqual(data["total_dialogue_turns"], 4)
            self.assertEqual(data["file_size_bytes"], len(dummy_audio))
        finally:
            if os.path.exists(filepath):
                os.remove(filepath)

    def test_api_cast_assignment_endpoint(self):
        """Verifies GET /api/books/{id}/chapters/{id}/cast-assignment returns candidate voices and assigned cast."""
        res = self.client.get(
            f"/api/books/{self.test_book_id}/chapters/{self.test_chapter_id}/cast-assignment?narrator_voice=en-US-ChristopherNeural"
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["chapter_id"], self.test_chapter_id)
        self.assertIn("characters", data)
        self.assertEqual(len(data["characters"]), 4)
        self.assertEqual(data["total_segments"], 4)
        self.assertIn("available_voices", data)
        self.assertGreaterEqual(len(data["available_voices"]), 5)

    def test_cinematic_fallback_narrative_chapter(self):
        """Verifies that chapters with no detected dialogue gracefully fall back to narrator track."""
        empty_cast_chapter_id = "ch_narrative_only"
        books_db[self.test_book_id]["chapters"][empty_cast_chapter_id] = Chapter(
            id=empty_cast_chapter_id,
            index=2,
            title="Chapter 2: The Silent Woods",
            start_page=19,
            end_page=30,
            word_count=50,
            estimated_listening_minutes=0.5,
            preview_text="The fog drifted through the trees.",
            text="The fog drifted through the trees with an eerie quiet."
        )
        # Empty cast cache
        books_db[self.test_book_id]["cast_cache"][empty_cast_chapter_id] = {
            "characters": [],
            "segments": []
        }

        # Mock fallback cache
        narrator_voice = "en-US-ChristopherNeural"
        fallback_segments = [{"speaker": "Narrator", "gender": "neutral", "text": "The fog drifted through the trees with an eerie quiet."}]
        voice_map = {"Narrator": narrator_voice, "narrator": narrator_voice}
        filename, filepath = self.cinematic.get_cinematic_cache_filepath(
            self.test_book_id, empty_cast_chapter_id, fallback_segments, voice_map, 1.0
        )

        dummy_audio = b"ID3_NARRATOR_ONLY_FALLBACK_BYTES" * 15
        with open(filepath, "wb") as f:
            f.write(dummy_audio)

        try:
            res = self.client.post(
                f"/api/books/{self.test_book_id}/chapters/{empty_cast_chapter_id}/cinematic-synthesize",
                json={"narrator_voice": narrator_voice, "speed": 1.0}
            )
            self.assertEqual(res.status_code, 200)
            data = res.json()
            self.assertTrue(data["success"])
            self.assertTrue(data["cached"])
            self.assertEqual(data["total_dialogue_turns"], 1)
        finally:
            if os.path.exists(filepath):
                os.remove(filepath)


if __name__ == "__main__":
    unittest.main()

