import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_chunk2_gateway import TestUniversalAIGateway
from test_chunk3_tts import TestChunk3VoiceSynthesis
from test_chunk5_cinematic import TestChunk5CinematicMultiVoice


def run_all_tests():
    print("=" * 75)
    print("RUNNING MASTER TEST SUITE: CHUNKS 2, 3 & 5 (GATEWAY, TTS & CINEMATIC DRAMA)")
    print("=" * 75)

    loader = unittest.TestLoader()
    suite = unittest.TestSuite()

    # Load Chunk 2, Chunk 3 & Chunk 5 Test Suites
    suite.addTests(loader.loadTestsFromTestCase(TestUniversalAIGateway))
    suite.addTests(loader.loadTestsFromTestCase(TestChunk3VoiceSynthesis))
    suite.addTests(loader.loadTestsFromTestCase(TestChunk5CinematicMultiVoice))

    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)

    print("\n" + "=" * 75)
    if result.wasSuccessful():
        print(f"[SUCCESS] ALL {result.testsRun} TESTS PASSED ACROSS CHUNK 2, CHUNK 3 & CHUNK 5!")
        print("Chunk 2: Universal AI Gateway & 4 Cognitive Pillars verified.")
        print("Chunk 3: Neural Voice Synthesis, Edge-TTS Caching & Streaming verified.")
        print("Chunk 5: Cinematic Multi-Voice Drama, Casting Director & Audio Stitching verified.")
        print("=" * 75)
        return 0
    else:
        print(f"[FAILED] {len(result.failures)} failures, {len(result.errors)} errors encountered.")
        print("=" * 75)
        return 1


if __name__ == "__main__":
    sys.exit(run_all_tests())
