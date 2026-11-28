import os
import tempfile
import unittest
import numpy as np

from src.audio.vad import VoiceActivityDetector
from src.authentication.authorization import AuthorizationEngine, SystemState
from src.database.access_logs import AccessLogRepository
from src.database.database import DatabaseManager
from src.database.user_repository import UserRepository
from src.hardware.arduino_controller import ArduinoDoorController
from src.hardware.serial_manager import SerialManager
from src.recognition.speaker_verification import SpeakerVerificationEngine
from src.recognition.speech_recognition import OfflineSpeechRecognizer

class MockSpeechRecognizer:
    def __init__(self, forced_command: str = "OPEN", forced_conf: float = 0.95):
        self.forced_command = forced_command
        self.forced_conf = forced_conf

    def recognize(self, audio, confidence_threshold=0.60):
        return self.forced_command, self.forced_conf, {"raw_text": self.forced_command}

class MockVerificationEngine(SpeakerVerificationEngine):
    def __init__(self):
        super().__init__()
        self.profile_map = {}

    def register_simulated_voice(self, name: str, embedding: np.ndarray):
        self.profile_map[name] = embedding

    def extract_embedding(self, audio, sample_rate=16000):
        # Extract from audio or return mapped
        return super().extract_embedding(audio, sample_rate)

class TestAuthorizationPipeline(unittest.TestCase):
    """
    End-to-end multi-factor authentication tests:
    Biometric Speaker Identity + Spoken Command Verification + Hardware Actuation.
    """

    def setUp(self):
        f = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.temp_db_name = f.name
        f.close()
        self.db_manager = DatabaseManager(self.temp_db_name)
        self.user_repo = UserRepository(self.db_manager)
        self.log_repo = AccessLogRepository(self.db_manager)

        self.serial_mgr = SerialManager(port="MOCK", allow_mock_fallback=True)
        self.arduino = ArduinoDoorController(self.serial_mgr)
        self.serial_mgr.connect("MOCK")

        self.vad = VoiceActivityDetector(energy_threshold=0.005)
        self.verifier = SpeakerVerificationEngine()
        self.mock_asr = MockSpeechRecognizer()

        # Enroll authorized test user: Hussein
        self.t = np.linspace(0, 1.5, int(1.5 * 16000), endpoint=False)
        self.hussein_audio = (0.5 * np.sin(2 * np.pi * 200 * self.t)).astype(np.float32)
        self.hussein_emb = self.verifier.extract_embedding(self.hussein_audio)
        self.user_hussein = self.user_repo.add_user("Hussein", "U2021001", self.hussein_emb, 5)

        # Enroll second authorized user: Sajjad (distinct frequency)
        self.sajjad_audio = (0.5 * np.sin(2 * np.pi * 600 * self.t)).astype(np.float32)
        self.sajjad_emb = self.verifier.extract_embedding(self.sajjad_audio)
        self.user_sajjad = self.user_repo.add_user("Sajjad", "U2021002", self.sajjad_emb, 5)

        self.auth_engine = AuthorizationEngine(
            user_repo=self.user_repo,
            log_repo=self.log_repo,
            arduino_controller=self.arduino,
            vad_detector=self.vad,
            speech_recognizer=self.mock_asr,
            verification_engine=self.verifier,
            similarity_threshold=0.70
        )

    def tearDown(self):
        self.serial_mgr.disconnect()
        try:
            if os.path.exists(self.temp_db_name):
                os.unlink(self.temp_db_name)
        except Exception:
            pass

    def test_authorized_hussein_says_open(self):
        self.mock_asr.forced_command = "OPEN"
        success, res = self.auth_engine.process_voice_access_request(self.hussein_audio)

        self.assertTrue(success)
        self.assertEqual(res["decision"], "GRANTED")
        self.assertEqual(res["speaker"], "Hussein")
        self.assertEqual(self.arduino.door_state, "UNLOCKED")

        # Verify audit log recorded
        logs = self.log_repo.get_recent_logs(5)
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0].decision, "GRANTED")
        self.assertEqual(logs[0].speaker_name, "Hussein")

    def test_authorized_sajjad_says_open(self):
        self.mock_asr.forced_command = "OPEN"
        success, res = self.auth_engine.process_voice_access_request(self.sajjad_audio)

        self.assertTrue(success)
        self.assertEqual(res["decision"], "GRANTED")
        self.assertEqual(res["speaker"], "Sajjad")
        self.assertEqual(self.arduino.door_state, "UNLOCKED")

    def test_unauthorized_impostor_says_open_denies_access(self):
        self.mock_asr.forced_command = "OPEN"
        # Impostor voice with distinct acoustic characteristics (1800 Hz)
        impostor_audio = (0.5 * np.sin(2 * np.pi * 1800 * self.t)).astype(np.float32)

        # Pre-condition: door is locked
        self.arduino.close_door()
        self.assertEqual(self.arduino.door_state, "LOCKED")

        success, res = self.auth_engine.process_voice_access_request(impostor_audio)

        self.assertFalse(success)
        self.assertEqual(res["decision"], "DENIED")
        self.assertEqual(res["speaker"], "UNKNOWN USER")
        # Ensure door remains LOCKED
        self.assertEqual(self.arduino.door_state, "LOCKED")

    def test_authorized_speaker_invalid_command_denies_servo(self):
        self.mock_asr.forced_command = "INVALID_COMMAND"
        self.arduino.close_door()

        success, res = self.auth_engine.process_voice_access_request(self.hussein_audio)

        self.assertFalse(success)
        self.assertEqual(res["decision"], "DENIED")
        self.assertEqual(self.arduino.door_state, "LOCKED")

    def test_authorized_speaker_says_close(self):
        # First unlock the door
        self.arduino.open_door()
        self.assertEqual(self.arduino.door_state, "UNLOCKED")

        self.mock_asr.forced_command = "CLOSE"
        success, res = self.auth_engine.process_voice_access_request(self.hussein_audio)

        self.assertTrue(success)
        self.assertEqual(res["decision"], "GRANTED")
        self.assertEqual(self.arduino.door_state, "LOCKED")

    def test_disabled_speaker_attempts_access(self):
        # Administrator disables Hussein
        self.user_repo.set_user_status(self.user_hussein.user_id, "DISABLED")

        self.mock_asr.forced_command = "OPEN"
        self.arduino.close_door()

        success, res = self.auth_engine.process_voice_access_request(self.hussein_audio)

        self.assertFalse(success)
        self.assertEqual(res["decision"], "DENIED")
        self.assertIn("DISABLED", res["reason"])
        self.assertEqual(self.arduino.door_state, "LOCKED")

    def test_silent_audio_rejection(self):
        silent_audio = np.zeros(16000 * 2, dtype=np.float32)
        success, res = self.auth_engine.process_voice_access_request(silent_audio)

        self.assertFalse(success)
        self.assertEqual(res["decision"], "DENIED")
        self.assertIn("No valid speech", res["reason"])

if __name__ == "__main__":
    unittest.main()
