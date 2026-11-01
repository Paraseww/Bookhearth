import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_chunk2_gateway import TestUniversalAIGateway
from test_chunk3_tts import TestChunk3VoiceSynthesis


def run_all_tests():
    print("=" * 70)
    print("RUNNING MASTER TEST SUITE: CHUNK 2 (AI GATEWAY) & CHUNK 3 (TTS SYNTHESIS)")
    print("=" * 70)

    loader = unittest.TestLoader()
    suite = unittest.TestSuite()

    # Load Chunk 2 & Chunk 3 Suites
    suite.addTests(loader.loadTestsFromTestCase(TestUniversalAIGateway))
    suite.addTests(loader.loadTestsFromTestCase(TestChunk3VoiceSynthesis))

    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)

    print("\n" + "=" * 70)
    if result.wasSuccessful():
        print(f"[SUCCESS] ALL {result.testsRun} TESTS PASSED ACROSS CHUNK 2 & CHUNK 3!")
        print("Chunk 2: Universal AI Gateway & 4 Cognitive Pillars verified.")
        print("Chunk 3: Neural Voice Synthesis, Edge-TTS Caching & Streaming verified.")
        print("=" * 70)
        return 0
    else:
        print(f"[FAILED] {len(result.failures)} failures, {len(result.errors)} errors encountered.")
        print("=" * 70)
        return 1


if __name__ == "__main__":
    sys.exit(run_all_tests())
