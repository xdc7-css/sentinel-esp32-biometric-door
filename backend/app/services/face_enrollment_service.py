import logging
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple
import numpy as np

from src.recognition.face_recognition import FaceRecognitionEngine
from src.recognition.face_liveness import FaceLivenessAnalyzer

logger = logging.getLogger("FaceEnrollmentService")


class FaceEnrollmentSession:
    """Ephemeral session storing validated camera face embeddings for multi-frame enrollment."""

    def __init__(
        self,
        session_id: str,
        target_user_id: Optional[str] = None,
        target_samples: int = 5,
        min_samples: int = 3,
        ttl_seconds: float = 300.0,
    ):
        self.session_id = session_id
        self.target_user_id = target_user_id
        self.target_samples = target_samples
        self.min_samples = min_samples
        self.created_at = time.time()
        self.expires_at = self.created_at + ttl_seconds
        self.embeddings: List[np.ndarray] = []
        self.frames_bgr: List[np.ndarray] = []
        self.quality_logs: List[Dict[str, Any]] = []
        self.last_status = "Waiting for webcam frames."

    def is_expired(self) -> bool:
        return time.time() > self.expires_at


class FaceEnrollmentService:
    """
    Manages multi-frame facial biometric enrollment.
    Validates detection, framing/quality metrics, intra-session identity consistency,
    optional presentation-attack checks, and computes encrypted 128-dim SFace centroids.
    Note: Biometric vectors are strictly separated from display portrait photos.
    """

    MIN_INTRA_PERSON_SIMILARITY = 0.45

    def __init__(
        self,
        face_engine: FaceRecognitionEngine,
        liveness_analyzer: Optional[FaceLivenessAnalyzer] = None,
    ):
        self.face_engine = face_engine
        self.liveness_analyzer = liveness_analyzer
        self._sessions: Dict[str, FaceEnrollmentSession] = {}

    def _cleanup_expired(self):
        expired = [sid for sid, sess in self._sessions.items() if sess.is_expired()]
        for sid in expired:
            self._sessions.pop(sid, None)

    def start_session(
        self,
        target_user_id: Optional[str] = None,
        target_samples: int = 5,
        min_samples: int = 3,
    ) -> Dict[str, Any]:
        self._cleanup_expired()
        if not self.face_engine.is_available:
            return {
                "success": False,
                "reason": "Face recognition models are unavailable on the server.",
            }
        sid = f"face_enroll_{uuid.uuid4().hex[:12]}"
        sess = FaceEnrollmentSession(
            session_id=sid,
            target_user_id=target_user_id,
            target_samples=max(3, min(10, target_samples)),
            min_samples=max(2, min(target_samples, min_samples)),
        )
        self._sessions[sid] = sess
        return {
            "success": True,
            "session_id": sid,
            "target_samples": sess.target_samples,
            "min_samples": sess.min_samples,
            "expires_in_seconds": int(sess.expires_at - sess.created_at),
        }

    def get_session(self, session_id: str) -> Optional[FaceEnrollmentSession]:
        self._cleanup_expired()
        return self._sessions.get(session_id)

    def cancel_session(self, session_id: str) -> bool:
        return self._sessions.pop(session_id, None) is not None

    def add_frame(self, session_id: str, image_bytes: bytes) -> Dict[str, Any]:
        sess = self.get_session(session_id)
        if not sess:
            return {"accepted": False, "message": "Face enrollment session expired or not found."}

        if len(sess.embeddings) >= sess.target_samples:
            return {
                "accepted": False,
                "message": "Target face sample count already reached. Ready to finalize.",
                "captured_samples": len(sess.embeddings),
                "target_samples": sess.target_samples,
                "ready_to_finalize": True,
            }

        try:
            bgr = self.face_engine.decode_image_bytes(image_bytes)
        except Exception as e:
            return {
                "accepted": False,
                "message": f"Invalid image frame: {e}",
                "captured_samples": len(sess.embeddings),
                "target_samples": sess.target_samples,
            }

        ok, qcode, metrics, emb = self.face_engine.analyze_bgr(bgr, require_quality=True)
        msg = metrics.get("reason", qcode) if isinstance(metrics, dict) else qcode
        if not ok or emb is None:
            return {
                "accepted": False,
                "message": msg,
                "metrics": metrics,
                "captured_samples": len(sess.embeddings),
                "target_samples": sess.target_samples,
                "ready_to_finalize": len(sess.embeddings) >= sess.min_samples,
            }

        # Verify intra-person identity consistency with already accepted samples
        if sess.embeddings:
            sims = [
                self.face_engine.calculate_cosine_similarity(prev_emb, emb)
                for prev_emb in sess.embeddings
            ]
            min_sim = float(min(sims))
            if min_sim < self.MIN_INTRA_PERSON_SIMILARITY:
                return {
                    "accepted": False,
                    "message": (
                        f"Face inconsistency detected (similarity {min_sim:.2f} < {self.MIN_INTRA_PERSON_SIMILARITY:.2f}). "
                        "Keep the same single person in front of the camera."
                    ),
                    "metrics": {**metrics, "consistency_similarity": round(min_sim, 3)},
                    "captured_samples": len(sess.embeddings),
                    "target_samples": sess.target_samples,
                    "ready_to_finalize": len(sess.embeddings) >= sess.min_samples,
                }

        sess.embeddings.append(emb)
        sess.frames_bgr.append(bgr)
        sess.quality_logs.append(metrics)
        sess.last_status = f"Captured face sample {len(sess.embeddings)}/{sess.target_samples}."

        return {
            "accepted": True,
            "message": sess.last_status,
            "metrics": metrics,
            "captured_samples": len(sess.embeddings),
            "target_samples": sess.target_samples,
            "ready_to_finalize": len(sess.embeddings) >= sess.min_samples,
        }

    def finalize_session_centroid(
        self,
        session_id: str,
        check_liveness: bool = False,
    ) -> Tuple[bool, str, Optional[np.ndarray], Dict[str, Any]]:
        sess = self.get_session(session_id)
        if not sess:
            return False, "Face enrollment session expired or not found.", None, {}

        if len(sess.embeddings) < sess.min_samples:
            return (
                False,
                f"At least {sess.min_samples} valid face frames are required (captured {len(sess.embeddings)}).",
                None,
                {"captured_samples": len(sess.embeddings)},
            )

        liveness_info = None
        if check_liveness and self.liveness_analyzer and self.liveness_analyzer.is_available:
            liveness_info = self.liveness_analyzer.evaluate_sequence(
                sess.frames_bgr,
                challenge_mode="PASSIVE_AND_MOTION",
            )
            if not liveness_info.get("is_live", False):
                return (
                    False,
                    f"Enrollment rejected by anti-spoofing: {liveness_info.get('reason')}",
                    None,
                    {"liveness": liveness_info},
                )

        centroid, consistency = self.face_engine.aggregate_embeddings(sess.embeddings)
        sample_count = len(sess.embeddings)
        self._sessions.pop(session_id, None)

        return (
            True,
            f"Face template built from {sample_count} validated camera frames.",
            centroid,
            {
                "sample_count": sample_count,
                "consistency": round(consistency, 4),
                "liveness": liveness_info,
            },
        )

    def enroll_frames_batch(
        self,
        frame_bytes_list: List[bytes],
        require_liveness: bool = False,
        min_valid_frames: int = 3,
    ) -> Tuple[bool, str, Optional[np.ndarray], Dict[str, Any]]:
        """
        Validates a batch of captured webcam frames, checks quality & intra-person
        consistency, optionally enforces multi-frame liveness, and returns the centroid.
        """
        if not self.face_engine.is_available:
            return False, "Face recognition engine is unavailable on the server.", None, {}

        if not frame_bytes_list or len(frame_bytes_list) < min_valid_frames:
            return (
                False,
                f"Provide at least {min_valid_frames} camera frames for reliable face enrollment.",
                None,
                {"provided": len(frame_bytes_list or [])},
            )

        valid_embeddings: List[np.ndarray] = []
        valid_frames_bgr: List[np.ndarray] = []
        frame_errors: List[str] = []

        for idx, raw in enumerate(frame_bytes_list):
            try:
                bgr = self.face_engine.decode_image_bytes(raw)
            except Exception as e:
                frame_errors.append(f"Frame {idx + 1}: {e}")
                continue

            ok, qcode, metrics, emb = self.face_engine.analyze_bgr(bgr, require_quality=True)
            msg = metrics.get("reason", qcode) if isinstance(metrics, dict) else qcode
            if not ok or emb is None:
                frame_errors.append(f"Frame {idx + 1}: {msg}")
                continue

            if valid_embeddings:
                min_sim = float(
                    min(
                        self.face_engine.calculate_cosine_similarity(prev, emb)
                        for prev in valid_embeddings
                    )
                )
                if min_sim < self.MIN_INTRA_PERSON_SIMILARITY:
                    return (
                        False,
                        f"Face inconsistency across frames ({min_sim:.2f} < {self.MIN_INTRA_PERSON_SIMILARITY:.2f}). Enrollment rejected.",
                        None,
                        {"consistency_min": round(min_sim, 3)},
                    )

            valid_embeddings.append(emb)
            valid_frames_bgr.append(bgr)

        if len(valid_embeddings) < min_valid_frames:
            detail = frame_errors[0] if frame_errors else "Insufficient usable face frames."
            return (
                False,
                f"Only {len(valid_embeddings)}/{min_valid_frames} frames passed quality validation ({detail}).",
                None,
                {"valid_frames": len(valid_embeddings), "errors": frame_errors[:3]},
            )

        liveness_info = None
        if require_liveness:
            if not self.liveness_analyzer or not self.liveness_analyzer.is_available:
                return (
                    False,
                    "LIVENESS VERIFICATION UNAVAILABLE — cannot complete secure face enrollment.",
                    None,
                    {"liveness_status": "UNAVAILABLE"},
                )
            liveness_info = self.liveness_analyzer.evaluate_sequence(
                valid_frames_bgr,
                challenge_mode="PASSIVE_AND_MOTION",
            )
            if not liveness_info.get("is_live", False):
                return (
                    False,
                    f"Enrollment blocked by anti-spoofing check: {liveness_info.get('reason')}",
                    None,
                    {"liveness": liveness_info},
                )

        centroid, consistency = self.face_engine.aggregate_embeddings(valid_embeddings)
        return (
            True,
            f"Face biometrics enrolled from {len(valid_embeddings)} verified camera frames.",
            centroid,
            {
                "sample_count": len(valid_embeddings),
                "consistency": round(consistency, 4),
                "liveness": liveness_info,
            },
        )
