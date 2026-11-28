import copy
import sys
import unittest
from pathlib import Path
from typing import List
import cv2
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from fastapi.testclient import TestClient
from backend.app.main import app, app_state
from backend.app.services.audio_service import AudioService
from src.audio.recorder import AudioRecorder


def encode_jpg(bgr: np.ndarray, quality: int = 92) -> bytes:
    ok, buf = cv2.imencode(".jpg", bgr, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise RuntimeError("Failed to encode JPEG test frame")
    return buf.tobytes()


def make_live_motion_sequence(base_bgr: np.ndarray, count: int = 5) -> List[bytes]:
    """
    Creates a realistic multi-frame webcam motion sequence (slight affine shifts + gentle micro-zoom)
    so temporal pixel diff and MediaPipe 3D pose/landmark motion behave like live webcam frames.
    """
    h, w = base_bgr.shape[:2]
    frames: List[bytes] = []
    shifts = [(-14, -4, 1.00), (-4, 2, 1.01), (6, 4, 1.02), (16, -2, 1.01), (8, -6, 1.00)]
    for dx, dy, scale in shifts[:count]:
        M = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), dx * 0.12, scale)
        M[0, 2] += dx
        M[1, 2] += dy
        warped = cv2.warpAffine(base_bgr, M, (w, h), borderMode=cv2.BORDER_REPLICATE)
        frames.append(encode_jpg(warped))
    return frames


class DeterministicSpeechRec:
    def __init__(self, heard_text: str, conf: float = 0.94):
        self.heard_text = heard_text
        self.conf = conf

    def recognize(self, audio, confidence_threshold=0.60, expected_phrase="OPEN THE DOOR"):
        norm_heard = " ".join(self.heard_text.upper().split())
        norm_exp = " ".join(expected_phrase.upper().split())
        matched = norm_heard == norm_exp
        return (norm_heard if matched else "UNKNOWN"), (self.conf if matched else 0.15), {
            "raw_text": norm_heard,
            "expected_phrase": norm_exp,
            "phrase_matched": matched,
        }


class IdentityKeyedVerifier:
    """Deterministic speaker verifier encoding orthogonal identity vectors per speaker tag."""

    def __init__(self):
        self.active_tag = "ALICE"
        self.vec_alice = np.zeros(192, dtype=np.float32)
        self.vec_alice[0:64] = 1.0 / np.sqrt(64.0)
        self.vec_bob = np.zeros(192, dtype=np.float32)
        self.vec_bob[64:128] = 1.0 / np.sqrt(64.0)
        self.vec_impostor = np.zeros(192, dtype=np.float32)
        self.vec_impostor[128:192] = 1.0 / np.sqrt(64.0)

    def extract_embedding(self, audio, sample_rate=16000):
        if self.active_tag == "ALICE":
            return self.vec_alice.copy()
        if self.active_tag == "BOB":
            return self.vec_bob.copy()
        return self.vec_impostor.copy()

    def calculate_cosine_similarity(self, e1: np.ndarray, e2: np.ndarray) -> float:
        n1 = float(np.linalg.norm(e1))
        n2 = float(np.linalg.norm(e2))
        if n1 == 0 or n2 == 0:
            return 0.0
        return float(np.dot(e1, e2) / (n1 * n2))


class TestMultimodalBiometrics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.settings_path = PROJECT_ROOT / "config" / "settings.json"
        cls.orig_settings_raw = cls.settings_path.read_text(encoding="utf-8")
        cls.orig_security = copy.deepcopy(app_state.config.get("security") or {})
        cls.orig_recognition = copy.deepcopy(app_state.config.get("recognition") or {})
        cls.orig_speech_rec = app_state.door_service.speech_rec
        cls.orig_verifier = app_state.door_service.verifier

        app_state.serial_manager.connect("MOCK")
        app_state.lockout_manager.manual_reset_lockout()

        # Discover two distinct existing reference human face portraits under data/users/*
        portrait_paths = sorted(
            [
                p
                for p in (PROJECT_ROOT / "data" / "users").glob("*/profile.*")
                if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")
            ]
        )
        assert len(portrait_paths) >= 2, f"Expected >=2 reference portraits, found {portrait_paths}"
        cls.bgr_alice = cv2.imread(str(portrait_paths[0]))
        cls.bgr_bob = cv2.imread(str(portrait_paths[1]))
        assert cls.bgr_alice is not None and cls.bgr_bob is not None

        # Clean up any leftover test users from interrupted prior runs
        for sid in ("MM_ALICE_T1", "MM_BOB_T2"):
            u = app_state.user_repo.get_user_by_student_id(sid)
            if u:
                app_state.user_manager.delete_user(u.user_id)

        cls.verifier = IdentityKeyedVerifier()

        # Register isolated test user Alice (Face + Voice)
        alice_frames = make_live_motion_sequence(cls.bgr_alice, 5)
        r_a = cls.client.post(
            "/api/enrollment/face-only",
            data={"full_name": "Test Alice", "student_id": "MM_ALICE_T1", "replace_existing": "true"},
            files=[("frames", (f"a{i}.jpg", b, "image/jpeg")) for i, b in enumerate(alice_frames)],
        )
        assert r_a.status_code == 200, r_a.text
        cls.alice_id = r_a.json()["user"]["user_id"]
        app_state.user_repo.re_enroll_voice(cls.alice_id, cls.verifier.vec_alice, sample_count=5)

        # Register isolated test user Bob (Voice initially; face enrolled & removed in test_08)
        ok_b, bob_user, msg_b = app_state.user_manager.register_user(
            full_name="Test Bob",
            student_id="MM_BOB_T2",
            embedding=cls.verifier.vec_bob,
            sample_count=5,
        )
        assert ok_b and bob_user is not None, msg_b
        cls.bob_id = bob_user.user_id

    @classmethod
    def tearDownClass(cls):
        app_state.door_service.speech_rec = cls.orig_speech_rec
        app_state.door_service.verifier = cls.orig_verifier
        app_state.door_service.manual_close()
        app_state.lockout_manager.manual_reset_lockout()

        for uid in (getattr(cls, "alice_id", None), getattr(cls, "bob_id", None)):
            if uid:
                try:
                    app_state.user_manager.delete_user(uid)
                except Exception:
                    pass

        for k, v in cls.orig_security.items():
            app_state.config.set("security", k, v)
        for k, v in cls.orig_recognition.items():
            app_state.config.set("recognition", k, v)
        cls.settings_path.write_text(cls.orig_settings_raw, encoding="utf-8")
        app_state.multimodal_auth.sync_policy_from_config()

    def _set_policy(self, **overrides):
        for k, v in self.orig_security.items():
            app_state.config.set("security", k, v)
        for k, v in self.orig_recognition.items():
            app_state.config.set("recognition", k, v)
        for k, v in overrides.items():
            if k in ("face_similarity_threshold", "similarity_threshold", "confidence_threshold"):
                app_state.config.set("recognition", k, v)
            else:
                app_state.config.set("security", k, v)
        app_state.multimodal_auth.sync_policy_from_config()

    def _fresh_speech_wav(self, dur: float = 2.0) -> bytes:
        rec = AudioRecorder()
        audio = rec._generate_simulated_speech(dur)
        return AudioService.float_to_wav_bytes(audio, 16000)

    # =========================================================================
    # MODE A: FACE_ONLY
    # =========================================================================
    def test_01_face_only_authorized_unlocks_door(self):
        self._set_policy(
            auth_mode="FACE_ONLY",
            liveness_required=True,
            liveness_challenge_mode="PASSIVE_AND_MOTION",
        )
        app_state.lockout_manager.manual_reset_lockout()
        app_state.door_service.manual_close()

        alice_live = make_live_motion_sequence(self.bgr_alice, 5)
        resp = self.client.post(
            "/api/auth/verify-face",
            files=[("frames", (f"f{i}.jpg", b, "image/jpeg")) for i, b in enumerate(alice_live)],
        )
        self.assertEqual(resp.status_code, 200)
        d = resp.json()
        self.assertTrue(d["access_granted"], d)
        self.assertEqual(d["decision"], "GRANTED")
        self.assertEqual(d["user_id"], self.alice_id)
        self.assertEqual(d["door_state"], "UNLOCKED")
        self.assertTrue(d["command_sent"])
        self.assertTrue(d["hardware_acknowledged"])
        self.assertEqual(d["liveness_status"], "VERIFIED")
        self.assertIsNotNone(d["photo_url"])
        app_state.door_service.manual_close()

        # Second consecutive FACE_ONLY attempt must succeed just as cleanly
        alice_live_2 = make_live_motion_sequence(self.bgr_alice, 5)
        resp2 = self.client.post(
            "/api/auth/verify-face",
            files=[("frames", (f"f2_{i}.jpg", b, "image/jpeg")) for i, b in enumerate(alice_live_2)],
        )
        self.assertEqual(resp2.status_code, 200)
        d2 = resp2.json()
        self.assertTrue(d2["access_granted"], d2)
        self.assertEqual(d2["door_state"], "UNLOCKED")
        app_state.door_service.manual_close()

    def test_02_face_only_unknown_no_face_multiple_faces_poor_quality(self):
        self._set_policy(auth_mode="FACE_ONLY", liveness_required=True, face_similarity_threshold=0.55)
        app_state.lockout_manager.manual_reset_lockout()

        # A) Unknown person (Bob's face, not enrolled for face!) -> UNKNOWN_FACE
        bob_live = make_live_motion_sequence(self.bgr_bob, 5)
        r_unk = self.client.post(
            "/api/auth/verify-face",
            files=[("frames", (f"unk{i}.jpg", b, "image/jpeg")) for i, b in enumerate(bob_live)],
        )
        d_unk = r_unk.json()
        self.assertFalse(d_unk["access_granted"], d_unk)
        self.assertEqual(d_unk["reason_code"], "UNKNOWN_FACE")
        self.assertEqual(d_unk["door_state"], "LOCKED")
        self.assertIsNone(d_unk["photo_url"])

        # B) Blank image -> NO_FACE_DETECTED
        blank = np.zeros((320, 320, 3), dtype=np.uint8) + 80
        r_none = self.client.post(
            "/api/auth/verify-face",
            files=[("frames", ("blank.jpg", encode_jpg(blank), "image/jpeg"))],
        )
        d_none = r_none.json()
        self.assertFalse(d_none["access_granted"])
        self.assertEqual(d_none["reason_code"], "NO_FACE_DETECTED")
        self.assertIsNone(d_none["photo_url"])

        # C) Multiple faces in frame -> MULTIPLE_FACES_DETECTED
        h = min(self.bgr_alice.shape[0], self.bgr_bob.shape[0])
        a_res = cv2.resize(
            self.bgr_alice, (int(self.bgr_alice.shape[1] * h / self.bgr_alice.shape[0]), h)
        )
        b_res = cv2.resize(
            self.bgr_bob, (int(self.bgr_bob.shape[1] * h / self.bgr_bob.shape[0]), h)
        )
        both = np.hstack([a_res, b_res])
        r_multi = self.client.post(
            "/api/auth/verify-face",
            files=[("frames", ("multi.jpg", encode_jpg(both), "image/jpeg"))],
        )
        d_multi = r_multi.json()
        self.assertFalse(d_multi["access_granted"])
        self.assertEqual(d_multi["reason_code"], "MULTIPLE_FACES_DETECTED")
        self.assertIsNone(d_multi["photo_url"])

        # D) Very dark image -> POOR_IMAGE_QUALITY (or NO_FACE_DETECTED depending on luminance)
        dark = (self.bgr_alice.astype(np.float32) * 0.08).astype(np.uint8)
        r_dark = self.client.post(
            "/api/auth/verify-face",
            files=[("frames", ("dark.jpg", encode_jpg(dark), "image/jpeg"))],
        )
        self.assertFalse(r_dark.json()["access_granted"])
        self.assertIsNone(r_dark.json()["photo_url"])

    def test_03_face_only_spoof_static_and_glare_rejected(self):
        self._set_policy(auth_mode="FACE_ONLY", liveness_required=True)
        app_state.lockout_manager.manual_reset_lockout()

        # A) Static identical frames repeated -> SPOOF_DETECTED
        static_jpg = encode_jpg(self.bgr_alice)
        r_static = self.client.post(
            "/api/auth/verify-face",
            files=[("frames", (f"s{i}.jpg", static_jpg, "image/jpeg")) for i in range(4)],
        )
        d_st = r_static.json()
        self.assertFalse(d_st["access_granted"])
        self.assertEqual(d_st["reason_code"], "SPOOF_DETECTED")
        self.assertEqual(d_st["door_state"], "LOCKED")
        self.assertIsNone(d_st["photo_url"])

        # B) Specular backlit LCD glare + motion -> SPOOF_DETECTED
        glare_frames = []
        base = self.bgr_alice.copy()
        for dx in (0, 6, 12, 18):
            f = base.copy()
            f[: int(f.shape[0] * 0.30), :] = 255
            M = np.float32([[1, 0, dx], [0, 1, 0]])
            f = cv2.warpAffine(f, M, (f.shape[1], f.shape[0]), borderMode=cv2.BORDER_REPLICATE)
            glare_frames.append(encode_jpg(f))
        r_glare = self.client.post(
            "/api/auth/verify-face",
            files=[("frames", (f"g{i}.jpg", b, "image/jpeg")) for i, b in enumerate(glare_frames)],
        )
        d_gl = r_glare.json()
        self.assertFalse(d_gl["access_granted"])
        self.assertEqual(d_gl["reason_code"], "SPOOF_DETECTED")
        self.assertIsNone(d_gl["photo_url"])

    def test_04_face_only_liveness_unavailable_must_fail_honestly(self):
        self._set_policy(auth_mode="FACE_ONLY", liveness_required=True)
        orig_avail = app_state.face_liveness._available
        try:
            app_state.face_liveness._available = False
            alice_live = make_live_motion_sequence(self.bgr_alice, 4)
            resp = self.client.post(
                "/api/auth/verify-face",
                files=[("frames", (f"u{i}.jpg", b, "image/jpeg")) for i, b in enumerate(alice_live)],
            )
            d = resp.json()
            self.assertFalse(d["access_granted"])
            self.assertEqual(d["reason_code"], "LIVENESS_UNAVAILABLE")
            self.assertEqual(d["liveness_status"], "UNAVAILABLE")
            self.assertIn("UNAVAILABLE", d["message"])
            self.assertEqual(d["door_state"], "LOCKED")
        finally:
            app_state.face_liveness._available = orig_avail

    def test_05_face_only_hardware_disconnected_reports_honest_state(self):
        self._set_policy(auth_mode="FACE_ONLY", liveness_required=True)
        app_state.lockout_manager.manual_reset_lockout()
        app_state.serial_manager.disconnect()
        try:
            alice_live = make_live_motion_sequence(self.bgr_alice, 5)
            resp = self.client.post(
                "/api/auth/verify-face",
                files=[("frames", (f"h{i}.jpg", b, "image/jpeg")) for i, b in enumerate(alice_live)],
            )
            d = resp.json()
            self.assertTrue(d["auth_granted"])
            self.assertFalse(d["command_sent"])
            self.assertFalse(d["hardware_acknowledged"])
            self.assertEqual(d["hardware_ack"], "DISCONNECTED")
            self.assertEqual(d["door_state"], "DISCONNECTED")
        finally:
            app_state.serial_manager.connect("MOCK")
            app_state.door_service.manual_close()

    # =========================================================================
    # MODE B: VOICE_ONLY (Challenge Phrase + Speaker + Anti-Replay + Policy)
    # =========================================================================
    def test_06_voice_only_blocks_face_endpoint_and_enforces_phrase_speaker_replay(self):
        self._set_policy(
            auth_mode="VOICE_ONLY",
            voice_challenge_phrase="ALPHA UNLOCK SEVEN",
            voice_anti_replay_enabled=True,
            similarity_threshold=0.70,
        )
        app_state.lockout_manager.manual_reset_lockout()

        # 1. Policy bypass check: Face verification MUST be rejected in VOICE_ONLY mode
        alice_live = make_live_motion_sequence(self.bgr_alice, 3)
        r_bypass = self.client.post(
            "/api/auth/verify-face",
            files=[("frames", (f"p{i}.jpg", b, "image/jpeg")) for i, b in enumerate(alice_live)],
        )
        self.assertFalse(r_bypass.json()["access_granted"])
        self.assertEqual(r_bypass.json()["reason_code"], "POLICY_VIOLATION")

        try:
            app_state.door_service.verifier = self.verifier

            # 2. Authorized speaker + WRONG phrase -> DENIED
            app_state.door_service.speech_rec = DeterministicSpeechRec("OPEN THE DOOR")
            self.verifier.active_tag = "ALICE"
            r_wrong_phr = self.client.post(
                "/api/auth/verify-voice",
                files={"audio_file": ("w.wav", self._fresh_speech_wav(), "audio/wav")},
            )
            self.assertFalse(r_wrong_phr.json()["access_granted"])
            self.assertEqual(r_wrong_phr.json()["reason_code"], "WRONG_CHALLENGE_PHRASE")

            # 3. Matching phrase + Impostor speaker -> DENIED
            app_state.door_service.speech_rec = DeterministicSpeechRec("ALPHA UNLOCK SEVEN")
            self.verifier.active_tag = "IMPOSTOR"
            r_imp = self.client.post(
                "/api/auth/verify-voice",
                files={"audio_file": ("imp.wav", self._fresh_speech_wav(), "audio/wav")},
            )
            self.assertFalse(r_imp.json()["access_granted"])
            self.assertEqual(r_imp.json()["reason_code"], "UNKNOWN_SPEAKER")
            self.assertIsNone(r_imp.json()["photo_url"])

            # 4. Authorized speaker + Matching phrase -> GRANTED
            self.verifier.active_tag = "ALICE"
            alice_live_wav = self._fresh_speech_wav()
            r_ok = self.client.post(
                "/api/auth/verify-voice",
                files={"audio_file": ("ok.wav", alice_live_wav, "audio/wav")},
            )
            d_ok = r_ok.json()
            self.assertTrue(d_ok["access_granted"], d_ok)
            self.assertEqual(d_ok["user_id"], self.alice_id)
            self.assertEqual(d_ok["door_state"], "UNLOCKED")

            # 5. Replay attack with identical audio bytes -> REPLAY_DETECTED
            r_rep = self.client.post(
                "/api/auth/verify-voice",
                files={"audio_file": ("replay.wav", alice_live_wav, "audio/wav")},
            )
            self.assertFalse(r_rep.json()["access_granted"])
            self.assertEqual(r_rep.json()["reason_code"], "REPLAY_DETECTED")
        finally:
            app_state.door_service.speech_rec = self.orig_speech_rec
            app_state.door_service.verifier = self.orig_verifier
            app_state.door_service.manual_close()

    # =========================================================================
    # MODE C: DUAL (Voice Step 1 -> Face Step 2 + Strict Identity Binding)
    # =========================================================================
    def test_07_dual_mode_same_person_granted_and_identity_mismatch_denied(self):
        self._set_policy(
            auth_mode="DUAL",
            liveness_required=True,
            voice_challenge_phrase="OPEN THE DOOR",
            voice_anti_replay_enabled=False,
            similarity_threshold=0.70,
        )
        app_state.lockout_manager.manual_reset_lockout()
        app_state.door_service.manual_close()

        # Enroll Bob's face so Bob is a real enrolled user for both Face & Voice in mismatch testing
        bob_live = make_live_motion_sequence(self.bgr_bob, 5)
        r_ef_bob = self.client.post(
            f"/api/users/{self.bob_id}/face-enroll",
            files=[("frames", (f"bob_m{i}.jpg", b, "image/jpeg")) for i, b in enumerate(bob_live)],
        )
        self.assertEqual(r_ef_bob.status_code, 200, r_ef_bob.text)

        try:
            app_state.door_service.speech_rec = DeterministicSpeechRec("OPEN THE DOOR")
            app_state.door_service.verifier = self.verifier

            # 1. Policy Bypass Check: Face-only attempt WITHOUT Voice Step 1 MUST FAIL
            alice_live = make_live_motion_sequence(self.bgr_alice, 5)
            r_no_voice = self.client.post(
                "/api/auth/verify-face",
                files=[("frames", (f"bypass_{i}.jpg", b, "image/jpeg")) for i, b in enumerate(alice_live)],
            )
            self.assertFalse(r_no_voice.json()["access_granted"])
            self.assertEqual(r_no_voice.json()["reason_code"], "VOICE_STEP_REQUIRED")
            self.assertEqual(r_no_voice.json()["door_state"], "LOCKED")

            # 2. Step 1: Alice speaks Voice + Challenge Phrase -> MUST NOT UNLOCK DOOR YET
            s1 = self.client.post("/api/auth/session/start").json()
            sid = s1["session_id"]
            self.verifier.active_tag = "ALICE"
            r_step1 = self.client.post(
                "/api/auth/verify-voice",
                data={"session_id": sid},
                files={"audio_file": ("alice_v1.wav", self._fresh_speech_wav(), "audio/wav")},
            )
            d1 = r_step1.json()
            self.assertFalse(d1["access_granted"], d1)
            self.assertEqual(d1["decision"], "VOICE_STEP_VERIFIED")
            self.assertEqual(d1["next_step"], "FACE_REQUIRED")
            self.assertEqual(d1["door_state"], "LOCKED")

            # 3. CRITICAL: Bob (another real authorized user!) presents Face in Step 2 -> IDENTITY_MISMATCH!
            r_mismatch = self.client.post(
                "/api/auth/verify-face",
                data={"session_id": sid},
                files=[("frames", (f"bob_f2_{i}.jpg", b, "image/jpeg")) for i, b in enumerate(bob_live)],
            )
            d_mm = r_mismatch.json()
            self.assertFalse(d_mm["access_granted"])
            self.assertEqual(d_mm["reason_code"], "IDENTITY_MISMATCH")
            self.assertEqual(d_mm["door_state"], "LOCKED")
            self.assertIsNone(d_mm["photo_url"])

            # 4. Session replay after consumption MUST fail
            r_reused = self.client.post(
                "/api/auth/verify-face",
                data={"session_id": sid},
                files=[("frames", (f"reuse_{i}.jpg", b, "image/jpeg")) for i, b in enumerate(alice_live)],
            )
            self.assertFalse(r_reused.json()["access_granted"])
            self.assertEqual(r_reused.json()["reason_code"], "SESSION_ALREADY_CONSUMED")

            # 5. Legitimate Dual Flow: Alice Voice Step 1 + Alice Face Step 2 -> GRANTED!
            sid2 = self.client.post("/api/auth/session/start").json()["session_id"]
            self.verifier.active_tag = "ALICE"
            r_s2_voice = self.client.post(
                "/api/auth/verify-voice",
                data={"session_id": sid2},
                files={"audio_file": ("alice_v2.wav", self._fresh_speech_wav(), "audio/wav")},
            )
            self.assertEqual(r_s2_voice.json()["decision"], "VOICE_STEP_VERIFIED")

            r_s2_face = self.client.post(
                "/api/auth/verify-face",
                data={"session_id": sid2},
                files=[("frames", (f"d2_{i}.jpg", b, "image/jpeg")) for i, b in enumerate(alice_live)],
            )
            d_grant = r_s2_face.json()
            self.assertTrue(d_grant["access_granted"], d_grant)
            self.assertEqual(d_grant["decision"], "GRANTED")
            self.assertEqual(d_grant["user_id"], self.alice_id)
            self.assertEqual(d_grant["auth_mode"], "DUAL")
            self.assertEqual(d_grant["door_state"], "UNLOCKED")
        finally:
            app_state.door_service.speech_rec = self.orig_speech_rec
            app_state.door_service.verifier = self.orig_verifier
            app_state.door_service.manual_close()

    # =========================================================================
    # DISABLED ACCOUNT + ENCRYPTION AT REST + INDEPENDENT DELETE + ADMIN PIN
    # =========================================================================
    def test_08_disabled_user_encryption_independent_deletion_and_admin_pin(self):
        self._set_policy(auth_mode="FACE_ONLY", liveness_required=True)
        app_state.lockout_manager.manual_reset_lockout()

        # Disabled Alice MUST be denied without revealing photo
        self.client.patch(f"/api/users/{self.alice_id}/status", json={"status": "DISABLED"})
        try:
            alice_live = make_live_motion_sequence(self.bgr_alice, 5)
            r_dis = self.client.post(
                "/api/auth/verify-face",
                files=[("frames", (f"dis{i}.jpg", b, "image/jpeg")) for i, b in enumerate(alice_live)],
            )
            d_dis = r_dis.json()
            self.assertFalse(d_dis["access_granted"])
            self.assertEqual(d_dis["reason_code"], "USER_DISABLED")
            self.assertIsNone(d_dis["photo_url"])
        finally:
            self.client.patch(f"/api/users/{self.alice_id}/status", json={"status": "ACTIVE"})

        # Enroll face biometrics onto Bob via /api/users/{id}/face-enroll
        bob_live = make_live_motion_sequence(self.bgr_bob, 5)
        r_ef = self.client.post(
            f"/api/users/{self.bob_id}/face-enroll",
            files=[("frames", (f"ef{i}.jpg", b, "image/jpeg")) for i, b in enumerate(bob_live)],
        )
        self.assertEqual(r_ef.status_code, 200, r_ef.text)
        self.assertTrue(r_ef.json()["user"]["has_face"])

        # Verify Fernet encryption at rest in SQLite for BOTH modalities
        with app_state.user_repo.db.get_connection() as conn:
            row = conn.execute(
                "SELECT embedding_blob, face_embedding_blob FROM users WHERE user_id = ?",
                (self.bob_id,),
            ).fetchone()
        self.assertIsNotNone(row)
        self.assertTrue(bytes(row["embedding_blob"]).startswith(b"FERNETv1:"))
        self.assertTrue(bytes(row["face_embedding_blob"]).startswith(b"FERNETv1:"))

        # Independent delete Face preserves Voice
        r_df = self.client.delete(f"/api/users/{self.bob_id}/face")
        self.assertEqual(r_df.status_code, 200)
        self.assertFalse(r_df.json()["has_face"])
        self.assertTrue(r_df.json()["has_voice"])

        # Admin PIN protection on PUT /api/system/settings
        curr = self.client.get("/api/system/settings").json()
        r_enable_pin = self.client.put(
            "/api/system/settings",
            json={**curr, "admin_pin_enabled": True, "new_admin_pin": "2468"},
        )
        self.assertEqual(r_enable_pin.status_code, 200)
        self.assertTrue(r_enable_pin.json()["admin_pin_enabled"])

        # Unauthorized settings change rejected with 403
        r_unauth = self.client.put(
            "/api/system/settings",
            json={**curr, "auth_mode": "FACE_ONLY", "admin_pin_enabled": False},
        )
        self.assertEqual(r_unauth.status_code, 403)

        # Valid Admin PIN allows settings change & restore
        r_auth = self.client.put(
            "/api/system/settings",
            headers={"X-Admin-Pin": "2468"},
            json={**curr, "admin_pin_enabled": False},
        )
        self.assertEqual(r_auth.status_code, 200)
        self.assertFalse(r_auth.json()["admin_pin_enabled"])


if __name__ == "__main__":
    unittest.main()
