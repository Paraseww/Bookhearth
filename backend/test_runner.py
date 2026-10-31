import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_chunk2_gateway import TestUniversalAIGateway

if __name__ == "__main__":
    print("=" * 60)
    print("RUNNING CHUNK 2: UNIVERSAL AI GATEWAY TEST SUITE")
    print("=" * 60)
    suite = unittest.TestLoader().loadTestsFromTestCase(TestUniversalAIGateway)
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    
    if not result.wasSuccessful():
        sys.exit(1)
    print("\n[SUCCESS] ALL CHUNK 2 UNIVERSAL MODEL ENGINE & COGNITIVE PILLAR TESTS PASSED!")
