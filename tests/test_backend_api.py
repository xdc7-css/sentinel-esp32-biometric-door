import io
import sys
import time
import unittest
from pathlib import Path
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from fastapi.testclient import TestClient
from backend.app.main import app, app_state
from backend.app.services.audio_service import AudioService
from src.audio.recorder import AudioRecorder

class TestBackendAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app_state.serial_manager.connect("MOCK")
        cls.client = TestClient(app)

    def test_01_system_stats_and_settings(self):
        resp = self.client.get("/api/system/stats")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn("total_users", data)
        self.assertIn("door_state", data)
        self.assertIn("hardware_connected", data)

        resp2 = self.client.get("/api/system/settings")
        self.assertEqual(resp2.status_code, 200)
        settings = resp2.json()
        self.assertEqual(settings["baud_rate"], 115200)

    def test_02_hardware_endpoints(self):
        resp = self.client.get("/api/hardware/status")
        self.assertEqual(resp.status_code, 200)
        st = resp.json()
        self.assertIn("door_state", st)

        # Ping
        resp_ping = self.client.post("/api/hardware/command", json={"command": "PING"})
        self.assertEqual(resp_ping.status_code, 200)

        # Open and Close
        resp_open = self.client.post("/api/hardware/command", json={"command": "OPEN"})
        self.assertEqual(resp_open.status_code, 200)
        self.assertEqual(resp_open.json()["door_state"], "UNLOCKED")

        resp_close = self.client.post("/api/hardware/command", json={"command": "CLOSE"})
        self.assertEqual(resp_close.status_code, 200)
        self.assertEqual(resp_close.json()["door_state"], "LOCKED")

    def test_03_audio_service_decode_and_validate(self):
        # Generate simulated 2.5s speech audio
        rec = AudioRecorder()
        audio = rec._generate_simulated_speech(2.5)
        wav_bytes = AudioService.float_to_wav_bytes(audio, 16000)

        decoded, sr = AudioService.decode_audio_bytes(wav_bytes)
        self.assertEqual(sr, 16000)
        self.assertAlmostEqual(len(decoded) / 16000, 2.5, places=1)

        valid, msg, metrics = AudioService.validate_audio_sample(decoded)
        self.assertTrue(valid)
        self.assertEqual(metrics["reason"], "VALID_SPEECH")

    def test_04_enrollment_lifecycle_and_playback(self):
        student_id = "TEST_API_U999"
        # 1. Start enrollment
        start_resp = self.client.post("/api/enrollment/start", json={
            "full_name": "Web Test User",
            "student_id": student_id
        })
        self.assertEqual(start_resp.status_code, 200)
        sess = start_resp.json()
        session_id = sess["session_id"]
        self.assertEqual(sess["collected_count"], 0)
        self.assertEqual(len(sess["samples"]), 5)

        # 2. Upload sample for slot 1
        rec = AudioRecorder()
        audio1 = rec._generate_simulated_speech(2.5)
        wav1 = AudioService.float_to_wav_bytes(audio1, 16000)

        up1 = self.client.post(
            f"/api/enrollment/{session_id}/sample/1",
            files={"audio_file": ("sample1.wav", wav1, "audio/wav")}
        )
        self.assertEqual(up1.status_code, 200)
        res1 = up1.json()
        self.assertTrue(res1["success"])
        self.assertEqual(res1["valid_count"], 1)

        # 3. Stream sample 1 audio for playback
        play_resp = self.client.get(f"/api/enrollment/{session_id}/sample/1/audio")
        self.assertEqual(play_resp.status_code, 200)
        self.assertEqual(play_resp.headers["content-type"], "audio/wav")
        self.assertGreater(len(play_resp.content), 1000)

        # 4. Re-record / replace slot 1
        audio1_re = rec._generate_simulated_speech(2.2)
        wav1_re = AudioService.float_to_wav_bytes(audio1_re, 16000)
        up1_re = self.client.post(
            f"/api/enrollment/{session_id}/sample/1",
            files={"audio_file": ("sample1_re.wav", wav1_re, "audio/wav")}
        )
        self.assertEqual(up1_re.status_code, 200)
        self.assertEqual(up1_re.json()["valid_count"], 1)

        # 5. Fill remaining slots 2..5
        for slot in range(2, 6):
            aud = rec._generate_simulated_speech(2.0 + slot * 0.1)
            w = AudioService.float_to_wav_bytes(aud, 16000)
            up = self.client.post(
                f"/api/enrollment/{session_id}/sample/{slot}",
                files={"audio_file": (f"sample{slot}.wav", w, "audio/wav")}
            )
            self.assertEqual(up.status_code, 200)

        # 6. Check session ready
        sess_resp = self.client.get(f"/api/enrollment/{session_id}")
        self.assertEqual(sess_resp.status_code, 200)
        self.assertTrue(sess_resp.json()["is_ready_to_finalize"])
        self.assertEqual(sess_resp.json()["collected_count"], 5)

        # 7. Finalize registration
        fin_resp = self.client.post(f"/api/enrollment/{session_id}/finalize")
        self.assertEqual(fin_resp.status_code, 200)
        fin_data = fin_resp.json()
        self.assertTrue(fin_data["success"])
        user = fin_data["user"]
        self.assertEqual(user["student_id"], student_id)
        user_id = user["user_id"]

        # 8. Verify user appears in directory
        users_resp = self.client.get("/api/users?search=Web Test")
        self.assertEqual(users_resp.status_code, 200)
        matching = [u for u in users_resp.json() if u["user_id"] == user_id]
        self.assertEqual(len(matching), 1)

        # 9. Clean up test user
        del_resp = self.client.delete(f"/api/users/{user_id}")
        self.assertEqual(del_resp.status_code, 200)

    def test_05_failed_voice_verification_records_failure(self):
        """Test single failed voice verification increments lockout failure counter."""
        app_state.lockout_manager.manual_reset_lockout()
        self.assertEqual(app_state.lockout_manager.failed_attempts, 0)

        # Upload unrecognized/impostor audio sample
        rec = AudioRecorder()
        audio = rec._generate_simulated_speech(2.5)
        wav_bytes = AudioService.float_to_wav_bytes(audio, 16000)

        resp = self.client.post(
            "/api/auth/verify-voice",
            files={"audio_file": ("unauth_sample.wav", wav_bytes, "audio/wav")}
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertFalse(data["access_granted"])
        self.assertEqual(data["decision"], "DENIED")
        self.assertEqual(data["door_state"], "LOCKED")

        # Verify failed attempt recorded properly in SecurityLockoutManager
        self.assertEqual(app_state.lockout_manager.failed_attempts, 1)

        st_resp = self.client.get("/api/auth/lockout-status")
        self.assertEqual(st_resp.status_code, 200)
        st_data = st_resp.json()
        self.assertEqual(st_data["failed_attempts"], 1)
        self.assertFalse(st_data["lockout_active"])

    def test_06_five_failures_trigger_security_lockout(self):
        """Test 5 consecutive failures activate 30s security lockout."""
        app_state.lockout_manager.manual_reset_lockout()
        rec = AudioRecorder()
        audio = rec._generate_simulated_speech(2.5)
        wav_bytes = AudioService.float_to_wav_bytes(audio, 16000)

        # 4 consecutive failures
        for i in range(1, 5):
            resp = self.client.post(
                "/api/auth/verify-voice",
                files={"audio_file": (f"fail_{i}.wav", wav_bytes, "audio/wav")}
            )
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertFalse(data["access_granted"])
            self.assertEqual(data["decision"], "DENIED")
            self.assertFalse(app_state.lockout_manager.is_locked)
            self.assertEqual(app_state.lockout_manager.failed_attempts, i)

        # 5th failure: MUST trigger 30s lockout immediately
        resp5 = self.client.post(
            "/api/auth/verify-voice",
            files={"audio_file": ("fail_5.wav", wav_bytes, "audio/wav")}
        )
        self.assertEqual(resp5.status_code, 200)
        data5 = resp5.json()
        self.assertFalse(data5["access_granted"])
        self.assertEqual(data5["decision"], "LOCKED_OUT")
        self.assertTrue(app_state.lockout_manager.is_locked)
        self.assertIsNotNone(data5["lockout_remaining_seconds"])
        self.assertGreater(data5["lockout_remaining_seconds"], 20.0)

        # Verify lockout status API
        st = self.client.get("/api/auth/lockout-status").json()
        self.assertTrue(st["lockout_active"])
        self.assertEqual(st["failed_attempts"], 5)
        self.assertGreater(st["remaining_seconds"], 20.0)

    def test_07_attempt_during_lockout_is_rejected_without_actuation(self):
        """Test that any attempt while locked out is rejected immediately without hardware actuation."""
        if not app_state.lockout_manager.is_locked:
            for _ in range(5):
                app_state.lockout_manager.record_auth_failure("Ensure lockout for test_07")
        self.assertTrue(app_state.lockout_manager.is_locked)

        rec = AudioRecorder()
        audio = rec._generate_simulated_speech(2.5)
        wav_bytes = AudioService.float_to_wav_bytes(audio, 16000)

        resp = self.client.post(
            "/api/auth/verify-voice",
            files={"audio_file": ("during_lockout.wav", wav_bytes, "audio/wav")}
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertFalse(data["access_granted"])
        self.assertEqual(data["decision"], "LOCKED_OUT")
        self.assertIn("locked", data["message"].lower())
        self.assertEqual(data["door_state"], "LOCKED")

        # Hardware manual open is also blocked during lockout
        hw_resp = self.client.post("/api/hardware/command", json={"command": "OPEN"})
        self.assertEqual(hw_resp.status_code, 500)

    def test_08_lockout_expiration_allows_retry(self):
        """Test lockout expiration restores ready state and allows new attempts."""
        if not app_state.lockout_manager.is_locked:
            for _ in range(5):
                app_state.lockout_manager.record_auth_failure("Ensure lockout for test_08")
        self.assertTrue(app_state.lockout_manager.is_locked)

        # Force timestamps into the past
        app_state.lockout_manager.locked_until_epoch = time.time() - 1.0
        app_state.lockout_manager._monotonic_expiry = time.monotonic() - 1.0

        # Check lockout-status endpoint automatically clears lockout upon check
        st = self.client.get("/api/auth/lockout-status").json()
        self.assertFalse(st["lockout_active"])
        self.assertEqual(st["failed_attempts"], 0)
        self.assertEqual(st["remaining_seconds"], 0.0)

        # System now allows new attempts without being blocked by lockout
        rec = AudioRecorder()
        audio = rec._generate_simulated_speech(2.5)
        wav_bytes = AudioService.float_to_wav_bytes(audio, 16000)

        resp = self.client.post(
            "/api/auth/verify-voice",
            files={"audio_file": ("retry_after_expiry.wav", wav_bytes, "audio/wav")}
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["decision"], "DENIED")  # Normal deny, NOT locked out
        self.assertEqual(app_state.lockout_manager.failed_attempts, 1)

    def test_09_successful_voice_verification_resets_failures_and_opens_door(self):
        """Test successful verification resets failure counter and actuates door."""
        app_state.lockout_manager.manual_reset_lockout()
        app_state.lockout_manager.record_auth_failure("Prior failure test")
        self.assertEqual(app_state.lockout_manager.failed_attempts, 1)

        door_svc = app_state.door_service
        orig_speech_rec = door_svc.speech_rec
        orig_verifier = door_svc.verifier

        class MockASR:
            def recognize(self, audio, confidence_threshold=0.60):
                return "OPEN", 0.95, {"raw_text": "OPEN"}

        class MockVerifier:
            def extract_embedding(self, audio, sample_rate=16000):
                return np.zeros(192, dtype=np.float32)

            def calculate_cosine_similarity(self, emb1, emb2):
                return 0.88  # High similarity > 0.70 threshold

        try:
            door_svc.speech_rec = MockASR()
            door_svc.verifier = MockVerifier()

            rec = AudioRecorder()
            speech_audio = rec._generate_simulated_speech(2.5)
            wav_bytes = AudioService.float_to_wav_bytes(speech_audio, 16000)

            resp = self.client.post(
                "/api/auth/verify-voice",
                files={"audio_file": ("test_open.wav", wav_bytes, "audio/wav")}
            )
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertTrue(data["access_granted"])
            self.assertEqual(data["decision"], "GRANTED")
            self.assertEqual(data["recognized_command"], "OPEN")
            self.assertGreaterEqual(data["similarity_score"], 0.70)
            self.assertEqual(data["door_state"], "UNLOCKED")

            # Verify lockout manager counter was reset to 0
            self.assertEqual(app_state.lockout_manager.failed_attempts, 0)
            self.assertFalse(app_state.lockout_manager.is_locked)

            # Check lockout status endpoint
            st_resp = self.client.get("/api/auth/lockout-status")
            self.assertEqual(st_resp.status_code, 200)
            st_data = st_resp.json()
            self.assertEqual(st_data["failed_attempts"], 0)
            self.assertFalse(st_data["lockout_active"])
        finally:
            door_svc.speech_rec = orig_speech_rec
            door_svc.verifier = orig_verifier
            door_svc.manual_close()
            app_state.lockout_manager.manual_reset_lockout()

if __name__ == "__main__":
    unittest.main()
