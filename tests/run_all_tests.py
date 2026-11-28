#!/usr/bin/env python3
"""
Comprehensive Automated Test Suite Runner.
Executes all unit and integration tests across:
- Serial communication & protocol
- Door controller state machine & auto-locking
- Biometric speaker verification & calibration
- End-to-end authorization engine
- SQLite database & audit logging
"""

import os
import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

def run_tests():
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()

    test_modules = [
        "tests.test_serial_protocol",
        "tests.test_door_controller",
        "tests.test_speaker_verification",
        "tests.test_authorization",
        "tests.test_database",
        "tests.test_advanced_features",
        "tests.test_backend_api",
        "tests.test_multimodal_auth"
    ]

    for mod in test_modules:
        try:
            m = __import__(mod, fromlist=["*"])
            suite.addTests(loader.loadTestsFromModule(m))
        except Exception as e:
            print(f"Error loading {mod}: {e}")

    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)

    print("\n=======================================================")
    print(f"TEST EXECUTION SUMMARY:")
    print(f"  Tests run:      {result.testsRun}")
    print(f"  Passed:         {result.testsRun - len(result.failures) - len(result.errors)}")
    print(f"  Failures:       {len(result.failures)}")
    print(f"  Errors:         {len(result.errors)}")
    print("=======================================================\n")

    return 0 if result.wasSuccessful() else 1

if __name__ == "__main__":
    sys.exit(run_tests())
