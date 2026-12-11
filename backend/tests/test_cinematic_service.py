import asyncio
import os
import unittest
import unittest.mock
import pytest
from fastapi.testclient import TestClient
import json
import numpy as np


from app.deps import cinematic_service, store, tts_service
from app.main import app
from app.services.cinematic_service import (
    MALE_CAST_VOICES,
    FEMALE_CAST_VOICES
)
from app.models import Chapter, BookMetadata

books_db = store.books


@pytest.mark.usefixtures("signed_in", "client")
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
        assigned = self.cinematic.assign_character_voices(characters, narrator_voice="am_michael")

        # 1. Narrator must get chosen narrator voice
        self.assertEqual(assigned["Narrator"]["voice_id"], "am_michael")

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
            "Arthur": "am_puck",
            "Beatrice": "af_nicole"
        }
        assigned = self.cinematic.assign_character_voices(
            characters,
            narrator_voice="am_michael",
            voice_overrides=overrides
        )

        self.assertEqual(assigned["Arthur"]["voice_id"], "am_puck")
        self.assertEqual(assigned["Beatrice"]["voice_id"], "af_nicole")

    def test_cinematic_deterministic_cache_key(self):
        """Verifies deterministic hash key generation for stitched multi-voice audio."""
        segments = self.mock_cast_data["segments"]
        voice_map = {
            "Narrator": "am_michael",
            "Arthur": "am_fenrir",
            "Beatrice": "af_bella",
            "Charles": "am_puck"
        }

        key1 = self.cinematic.generate_cinematic_cache_key(segments, voice_map, 1.0)
        key1_same = self.cinematic.generate_cinematic_cache_key(segments, voice_map, 1.0)

        # Changed voice for one actor
        altered_voices = dict(voice_map)
        altered_voices["Arthur"] = "am_puck"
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
            "Narrator": "am_michael",
            "Arthur": "am_fenrir",
            "Beatrice": "af_bella",
            "Charles": "am_puck"
        }

        filename, filepath = self.cinematic.get_cinematic_cache_filepath(
            self.test_book_id, self.test_chapter_id, segments, voice_map, 1.0
        )

        dummy_audio = b"ID3_FULL_CAST_DRAMA_STITCHED_BYTES" * 30
        with open(filepath, "wb") as f:
            f.write(dummy_audio)
        with open(filepath + ".words.json", "w") as f:  # cached audio has its word timings
            f.write('{"v": 1, "words": []}')

        try:
            res = self.client.post(
                f"/api/books/{self.test_book_id}/chapters/{self.test_chapter_id}/cinematic-synthesize",
                json={
                    "narrator_voice": "am_michael",
                    "speed": 1.0,
                    "voice_overrides": {
                        "Arthur": "am_fenrir",
                        "Beatrice": "af_bella",
                        "Charles": "am_puck"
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
            f"/api/books/{self.test_book_id}/chapters/{self.test_chapter_id}/cast-assignment?narrator_voice=am_michael"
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
        narrator_voice = "am_michael"
        fallback_segments = [{"speaker": "Narrator", "gender": "neutral", "text": "The fog drifted through the trees with an eerie quiet."}]
        voice_map = {"Narrator": narrator_voice, "narrator": narrator_voice}
        filename, filepath = self.cinematic.get_cinematic_cache_filepath(
            self.test_book_id, empty_cast_chapter_id, fallback_segments, voice_map, 1.0
        )

        dummy_audio = b"ID3_NARRATOR_ONLY_FALLBACK_BYTES" * 15
        with open(filepath, "wb") as f:
            f.write(dummy_audio)
        with open(filepath + ".words.json", "w") as f:  # cached audio has its word timings
            f.write('{"v": 1, "words": []}')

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


    # ------------------------------------------------------------------
    # WP4: voice validation, narrator count, full cast-assignment payload
    # ------------------------------------------------------------------
    def _cinematic_url(self, chapter_id=None):
        return f"/api/books/{self.test_book_id}/chapters/{chapter_id or self.test_chapter_id}/cinematic-synthesize"

    def test_unknown_voice_override_is_dropped(self):
        from app.routers.cinematic import _validate_overrides

        self.assertEqual(_validate_overrides({"Arthur": "xx-Bogus", "Beatrice": "af_bella",
                                              "Charles": "en-GB-RyanNeural"}), {"Beatrice": "af_bella"})

    def test_unknown_narrator_voice_maps_to_a_kokoro_voice(self):
        from app.routers.cinematic import _require_supported_voice

        self.assertEqual(_require_supported_voice("nope"), "af_heart")
        self.assertEqual(_require_supported_voice("en-US-ChristopherNeural"), "am_michael")

    def test_voice_override_limits(self):
        too_many = {f"Char{i}": "am_fenrir" for i in range(51)}
        res = self.client.post(self._cinematic_url(), json={"voice_overrides": too_many})
        self.assertEqual(res.status_code, 400)
        res = self.client.post(self._cinematic_url(), json={"voice_overrides": {"x" * 101: "am_fenrir"}})
        self.assertEqual(res.status_code, 400)

    def test_speed_out_of_range_returns_422(self):
        res = self.client.post(self._cinematic_url(), json={"speed": 3.0})
        self.assertEqual(res.status_code, 422)

    def test_characters_count_has_no_double_narrator(self):
        captured = {}

        async def fake_synth(text, voice):
            captured.setdefault("voices", []).append(voice)
            return np.full(2400, 0.1, dtype=np.float32), []

        with unittest.mock.patch.object(self.tts, "synthesize_chunk", side_effect=fake_synth):
            res = self.client.post(self._cinematic_url(), json={"narrator_voice": "af_bella"})
        try:
            self.assertEqual(res.status_code, 200, res.text)
            data = res.json()
            self.assertFalse(data["cached"])
            # Narrator, Arthur, Beatrice, Charles: the narrator/Narrator aliases count once.
            self.assertEqual(data["characters_count"], 4)
            self.assertEqual(data["character_voices"]["narrator"], "af_bella")
            self.assertEqual(data["character_voices"]["Narrator"], "af_bella")
            # Segments synthesized in order with their assigned voices.
            self.assertEqual(captured["voices"][0], "af_bella")
            self.assertEqual(len(captured["voices"]), 4)
        finally:
            path = os.path.join(self.cinematic.audio_dir, res.json().get("filename", "missing"))
            for p in (path, path + ".words.json"):
                if os.path.exists(p):
                    os.remove(p)

    def test_narrator_only_fallback_counts_one_character(self):
        chapter_id = "ch_quiet"
        books_db[self.test_book_id]["chapters"][chapter_id] = Chapter(
            id=chapter_id, index=3, title="Quiet", start_page=31, end_page=40, word_count=8,
            estimated_listening_minutes=0.1, preview_text="Nothing happened.",
            text="Nothing happened at all that night.",
        )
        books_db[self.test_book_id]["cast_cache"][chapter_id] = {"characters": [], "segments": []}

        async def fake_synth(text, voice):
            return np.full(2400, 0.1, dtype=np.float32), []

        with unittest.mock.patch.object(self.tts, "synthesize_chunk", side_effect=fake_synth):
            res = self.client.post(self._cinematic_url(chapter_id), json={})
        try:
            self.assertEqual(res.status_code, 200, res.text)
            self.assertEqual(res.json()["characters_count"], 1)
        finally:
            path = os.path.join(self.cinematic.audio_dir, res.json().get("filename", "missing"))
            for p in (path, path + ".words.json"):
                if os.path.exists(p):
                    os.remove(p)

    def test_cinematic_segments_spoken_one_at_a_time_in_order(self):
        segments = [
            {"speaker": "Narrator", "text": f"Line number {i} of the story."} for i in range(6)
        ]
        voices = {"Narrator": "am_fenrir", "narrator": "am_fenrir"}
        in_flight = {"now": 0, "max": 0}

        async def fake_synth(text, voice):
            in_flight["now"] += 1
            in_flight["max"] = max(in_flight["max"], in_flight["now"])
            idx = int(text.split()[2])
            await asyncio.sleep(0.002 * (6 - idx))
            in_flight["now"] -= 1
            return np.full(2400, 0.1, dtype=np.float32), [[0, 80, f"[{idx}]"]]

        with unittest.mock.patch.object(self.tts, "synthesize_chunk", side_effect=fake_synth):
            result = asyncio.run(self.cinematic.synthesize_cinematic_chapter(
                "wp4_book", "wp4_ch", segments, voices, 1.0
            ))
        path = os.path.join(self.cinematic.audio_dir, result["filename"])
        try:
            with open(path + ".words.json") as f:
                words = json.load(f)["words"]
            self.assertEqual([w[2] for w in words], ["[0]", "[1]", "[2]", "[3]", "[4]", "[5]"])
            # 0.1 s per turn and 0.25 s between turns (speakers).
            self.assertEqual([w[0] for w in words], [i * 350 for i in range(6)])
            self.assertEqual(in_flight["max"], 1)  # Kokoro uses every core: one turn at a time
            self.assertEqual(result["characters_count"], 1)
            leftovers = [p for p in os.listdir(self.cinematic.audio_dir) if p.endswith(".tmp")]
            self.assertEqual(leftovers, [])
        finally:
            for p in (path, path + ".words.json"):
                if os.path.exists(p):
                    os.remove(p)

    def test_cast_assignment_full_payload(self):
        res = self.client.get(
            f"/api/books/{self.test_book_id}/chapters/{self.test_chapter_id}/cast-assignment",
            params={"narrator_voice": "af_nicole"},
        )
        self.assertEqual(res.status_code, 200, res.text)
        data = res.json()
        self.assertEqual(set(data), {
            "book_id", "chapter_id", "narrator_voice", "total_segments",
            "characters", "segments", "available_voices",
        })
        self.assertEqual(data["book_id"], self.test_book_id)
        self.assertEqual(data["narrator_voice"], "af_nicole")
        self.assertEqual(len(data["segments"]), 4)
        self.assertEqual(data["segments"][1], {
            "speaker": "Arthur", "gender": "male", "text": "We cannot stay here any longer."
        })
        by_name = {c["character_name"]: c for c in data["characters"]}
        self.assertEqual(by_name["Arthur"]["line_count"], 1)
        self.assertEqual(by_name["Arthur"]["sample_line"], "We cannot stay here any longer.")
        self.assertEqual(by_name["Narrator"]["voice_id"], "af_nicole")
        for c in data["characters"]:
            self.assertEqual(
                set(c), {"character_name", "gender", "voice_id", "voice_name", "line_count", "sample_line"}
            )
        voice = data["available_voices"][0]
        self.assertEqual(set(voice), {"id", "name", "gender", "locale", "style", "description"})

    def test_cast_assignment_sample_line_truncated_and_counts(self):
        long_line = "word " * 80
        cast = books_db[self.test_book_id]["cast_cache"][self.test_chapter_id]
        cast["segments"] = cast["segments"] + [
            {"speaker": "Arthur", "gender": "male", "text": "Second line."},
            {"speaker": "Charles", "gender": None, "text": None},
            "garbage",
        ]
        cast["segments"][0] = {"speaker": "Narrator", "gender": "neutral", "text": long_line}
        res = self.client.get(
            f"/api/books/{self.test_book_id}/chapters/{self.test_chapter_id}/cast-assignment"
        )
        self.assertEqual(res.status_code, 200, res.text)
        by_name = {c["character_name"]: c for c in res.json()["characters"]}
        self.assertEqual(by_name["Arthur"]["line_count"], 2)
        self.assertEqual(by_name["Charles"]["line_count"], 2)
        self.assertLessEqual(len(by_name["Narrator"]["sample_line"]), 140)
        self.assertEqual(res.json()["total_segments"], 6)

    def test_cast_assignment_maps_unknown_narrator_voice(self):
        res = self.client.get(
            f"/api/books/{self.test_book_id}/chapters/{self.test_chapter_id}/cast-assignment",
            params={"narrator_voice": "xx-Bogus"},
        )
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.json()["narrator_voice"], "af_heart")

    def test_validate_voice(self):
        self.assertEqual(self.cinematic.validate_voice("af_bella"), "af_bella")
        with self.assertRaises(ValueError):
            self.cinematic.validate_voice("en-US-Nobody")
        with self.assertRaises(ValueError):
            self.cinematic.validate_voice(None)


if __name__ == "__main__":
    unittest.main()

