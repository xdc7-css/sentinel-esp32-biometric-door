import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
import numpy as np

from src.audio.vad import VoiceActivityDetector
from src.authentication.authorization import AuthorizationEngine, SystemState
from src.database.access_logs import AccessLogRepository
from src.database.database import DatabaseManager
from src.database.user_repository import UserRepository
from src.hardware.arduino_controller import ArduinoDoorController
from src.hardware.serial_manager import SerialManager
from src.recognition.speaker_verification import SpeakerVerificationEngine
from src.security.lockout_manager import SecurityLockoutManager
from src.users.profile_image_manager import ProfileImageManager

class MockSpeechRecognizer:
    def __init__(self, forced_command: str = "OPEN", forced_conf: float = 0.95):
        self.forced_command = forced_command
        self.forced_conf = forced_conf

    def recognize(self, audio, confidence_threshold=0.60):
        return self.forced_command, self.forced_conf, {"raw_text": self.forced_command}

class TestAdvancedFeatures(unittest.TestCase):
    """
    Automated Test Suite for Advanced Features:
    - Personal Photograph Management & Identity Exposure Prevention
    - Live Identity Recognition
    - Interactive Door Actuator & Controller State
    - 5-Fail Consecutive Security Lockout & Persistence across Reboots
    - Concurrency & Error Resilience
    """

    def setUp(self):
        f = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.temp_db_name = f.name
        f.close()
        self.temp_assets = tempfile.TemporaryDirectory()

        self.db_mgr = DatabaseManager(self.temp_db_name)
        self.user_repo = UserRepository(self.db_mgr)
        self.log_repo = AccessLogRepository(self.db_mgr)
        self.img_mgr = ProfileImageManager(self.temp_assets.name)
        self.lockout_mgr = SecurityLockoutManager(self.db_mgr, lockout_duration=30.0)

        self.serial_mgr = SerialManager(port="MOCK", allow_mock_fallback=True)
        self.arduino = ArduinoDoorController(self.serial_mgr)
        self.serial_mgr.connect("MOCK")

        self.vad = VoiceActivityDetector(energy_threshold=0.005)
        self.verifier = SpeakerVerificationEngine()
        self.mock_asr = MockSpeechRecognizer()

        # Generate mock test image
        self.dummy_photo = Path(self.temp_assets.name) / "test_source.jpg"
        from PIL import Image
        img = Image.new("RGB", (100, 100), color="blue")
        img.save(self.dummy_photo, "JPEG")

        # Enroll authorized user Hussein with personal photograph
        self.t = np.linspace(0, 1.5, int(1.5 * 16000), endpoint=False)
        self.hussein_audio = (0.5 * np.sin(2 * np.pi * 200 * self.t)).astype(np.float32)
        self.hussein_emb = self.verifier.extract_embedding(self.hussein_audio)

        # Save assets
        _, saved_photo = self.img_mgr.save_user_assets(
            user_id="user_hussein_001",
            full_name="Hussein Ali",
            student_id="28",
            embedding=self.hussein_emb,
            source_photo_path=str(self.dummy_photo)
        )

        self.user_hussein = self.user_repo.add_user(
            full_name="Hussein Ali",
            student_id="28",
            embedding=self.hussein_emb,
            sample_count=5,
            photo_path=saved_photo,
            user_id="user_hussein_001"
        )

        # Impostor audio (1800 Hz)
        self.impostor_audio = (0.5 * np.sin(2 * np.pi * 1800 * self.t)).astype(np.float32)

        self.auth_engine = AuthorizationEngine(
            user_repo=self.user_repo,
            log_repo=self.log_repo,
            arduino_controller=self.arduino,
            vad_detector=self.vad,
            speech_recognizer=self.mock_asr,
            verification_engine=self.verifier,
            lockout_manager=self.lockout_mgr,
            similarity_threshold=0.70
        )

    def tearDown(self):
        self.serial_mgr.disconnect()
        self.temp_assets.cleanup()
        try:
            if os.path.exists(self.temp_db_name):
                os.unlink(self.temp_db_name)
        except Exception:
            pass

    # TEST 1: Registered user with uploaded photograph says OPEN
    def test_01_registered_user_with_photo_says_open(self):
        self.mock_asr.forced_command = "OPEN"
        success, res = self.auth_engine.process_voice_access_request(self.hussein_audio)

        self.assertTrue(success)
        self.assertEqual(res["decision"], "GRANTED")
        self.assertEqual(res["speaker"], "Hussein Ali")
        self.assertIsNotNone(res["photo_path"])
        self.assertTrue(Path(res["photo_path"]).exists())
        self.assertEqual(self.arduino.door_state, "UNLOCKED")

    # TEST 2: Registered user says CLOSE
    def test_02_registered_user_says_close(self):
        self.arduino.open_door()
        self.assertEqual(self.arduino.door_state, "UNLOCKED")

        self.mock_asr.forced_command = "CLOSE"
        success, res = self.auth_engine.process_voice_access_request(self.hussein_audio)

        self.assertTrue(success)
        self.assertEqual(res["decision"], "GRANTED")
        self.assertEqual(res["command"], "CLOSE")
        self.assertEqual(self.arduino.door_state, "LOCKED")

    # TEST 3: Unknown speaker says OPEN (Prohibition, NO photograph exposed)
    def test_03_unknown_speaker_denies_without_photo(self):
        self.mock_asr.forced_command = "OPEN"
        self.arduino.close_door()

        success, res = self.auth_engine.process_voice_access_request(self.impostor_audio)

        self.assertFalse(success)
        self.assertEqual(res["decision"], "DENIED")
        self.assertEqual(res["speaker"], "UNKNOWN USER")
        # STRICT SECURITY: photo_path must be None
        self.assertIsNone(res["photo_path"])
        self.assertEqual(self.arduino.door_state, "LOCKED")

    # TEST 4: Five consecutive failed authentication attempts trigger lockout immediately
    def test_04_five_consecutive_failures_trigger_lockout(self):
        self.mock_asr.forced_command = "OPEN"
        self.assertEqual(self.lockout_mgr.failed_attempts, 0)

        # 4 consecutive failures
        for i in range(1, 5):
            ok, res = self.auth_engine.process_voice_access_request(self.impostor_audio)
            self.assertFalse(ok)
            self.assertEqual(res["decision"], "DENIED")
            self.assertFalse(self.lockout_mgr.is_locked)

        # 5th failure: MUST trigger 30s lockout immediately
        ok, res = self.auth_engine.process_voice_access_request(self.impostor_audio)
        self.assertFalse(ok)
        self.assertEqual(res["decision"], "SECURITY_LOCKOUT")
        self.assertTrue(self.lockout_mgr.is_locked)
        self.assertGreater(res["remaining_lockout_seconds"], 25.0)
        self.assertEqual(self.arduino.door_state, "LOCKED")

    # TEST 5: User attempts OPEN during lockout
    def test_05_attempt_during_lockout_is_rejected(self):
        # Force lockout
        for _ in range(5):
            self.auth_engine.process_voice_access_request(self.impostor_audio)

        self.assertTrue(self.lockout_mgr.is_locked)

        # Even authorized user speaking OPEN must be rejected during lockout
        self.mock_asr.forced_command = "OPEN"
        ok, res = self.auth_engine.process_voice_access_request(self.hussein_audio)

        self.assertFalse(ok)
        self.assertEqual(res["decision"], "SECURITY_LOCKOUT")
        self.assertEqual(self.arduino.door_state, "LOCKED")

    # TEST 6: Application restarts during lockout (restores remaining seconds from SQLite)
    def test_06_application_restart_preserves_lockout(self):
        # Trigger lockout
        for _ in range(5):
            self.auth_engine.process_voice_access_request(self.impostor_audio)

        self.assertTrue(self.lockout_mgr.is_locked)

        # Create new lockout manager from same database (simulating restart)
        restarted_lockout = SecurityLockoutManager(self.db_mgr, lockout_duration=30.0)
        is_locked, rem_sec = restarted_lockout.check_lockout_status()

        self.assertTrue(is_locked)
        self.assertGreater(rem_sec, 25.0)

    # TEST 7: Lockout expires and system returns to READY
    def test_07_lockout_expiration_restores_ready_state(self):
        # Trigger lockout
        for _ in range(5):
            self.auth_engine.process_voice_access_request(self.impostor_audio)
        self.assertTrue(self.lockout_mgr.is_locked)

        # Simulate expiration by modifying locked_until_epoch in DB & memory
        self.lockout_mgr.locked_until_epoch = time.time() - 1.0
        self.lockout_mgr._monotonic_expiry = time.monotonic() - 1.0

        is_locked, rem = self.lockout_mgr.check_lockout_status()
        self.assertFalse(is_locked)
        self.assertEqual(rem, 0.0)
        self.assertEqual(self.lockout_mgr.failed_attempts, 0)

        # Now authorized user can open normally
        self.mock_asr.forced_command = "OPEN"
        ok, res = self.auth_engine.process_voice_access_request(self.hussein_audio)
        self.assertTrue(ok)
        self.assertEqual(res["decision"], "GRANTED")

    # TEST 8: Registered user is disabled (photo must NOT be displayed as authenticated user)
    def test_08_disabled_user_access_denied_without_auth_photo(self):
        self.user_repo.set_user_status(self.user_hussein.user_id, "DISABLED")

        self.mock_asr.forced_command = "OPEN"
        ok, res = self.auth_engine.process_voice_access_request(self.hussein_audio)

        self.assertFalse(ok)
        self.assertEqual(res["decision"], "DENIED")
        # Security: photo_path must be None to prevent exposing image on rejected entry
        self.assertIsNone(res["photo_path"])
        self.assertEqual(self.arduino.door_state, "LOCKED")

    # TEST 9: Arduino disconnects during door opening
    def test_09_arduino_disconnect_handling(self):
        self.mock_asr.forced_command = "OPEN"
        # Disconnect serial
        self.serial_mgr.disconnect()

        ok, res = self.auth_engine.process_voice_access_request(self.hussein_audio)
        self.assertFalse(ok)
        self.assertIn("FAILED", res["decision"])
        self.assertEqual(self.auth_engine.state, SystemState.ERROR)

    # TEST 10: Two audio events arrive close together (concurrency / race condition test)
    def test_10_concurrent_audio_requests(self):
        results = []

        def worker():
            ok, res = self.auth_engine.process_voice_access_request(self.hussein_audio)
            results.append(ok)

        t1 = threading.Thread(target=worker)
        t2 = threading.Thread(target=worker)

        t1.start()
        t2.start()
        t1.join()
        t2.join()

        self.assertEqual(len(results), 2)
        # At least one succeeds cleanly without crashing
        self.assertTrue(any(results))

if __name__ == "__main__":
    unittest.main()
