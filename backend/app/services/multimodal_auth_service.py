import inspect
import logging
import threading
import time
import uuid
from typing import Any, Dict, List, Optional
import numpy as np

from backend.app.services.audio_service import AudioService
from backend.app.websocket.connection_manager import ws_manager
from config import ConfigManager
from src.database.access_logs import AccessLogRepository
from src.database.user_repository import User, UserRepository
from src.hardware.arduino_controller import ArduinoDoorController
from src.recognition.face_liveness import FaceLivenessAnalyzer, LIMITATIONS_NOTICE
from src.recognition.face_recognition import FaceRecognitionEngine
from src.recognition.speaker_verification import SpeakerVerificationEngine
from src.recognition.speech_recognition import OfflineSpeechRecognizer
from src.recognition.voice_anti_replay import VoiceAntiReplayGuard
from src.security.lockout_manager import SecurityLockoutManager

logger = logging.getLogger("MultimodalAuthService")

VALID_AUTH_MODES = ("FACE_ONLY", "VOICE_ONLY", "DUAL")


class AuthSession:
    """Thread-safe ephemeral authentication transaction binding sequential multimodal steps."""

    def __init__(self, session_id: str, auth_mode: str, ttl_seconds: float):
        self.session_id = session_id
        self.auth_mode = auth_mode
        self.created_at = time.time()
        self.expires_at = self.created_at + ttl_seconds
        self.lock = threading.Lock()
        self.used = False

        # Step 1 (Voice + Challenge Phrase) state for DUAL mode
        self.voice_verified = False
        self.voice_user_id: Optional[str] = None
        self.voice_user_name: Optional[str] = None
        self.voice_student_id: Optional[str] = None
        self.voice_similarity: float = 0.0
        self.voice_command: str = ""
        self.voice_asr_confidence: float = 0.0

        # Step 2 / general metadata
        self.liveness_status: str = "NOT_EVALUATED"
        self.liveness_confidence: float = 0.0
        self.liveness_checks: Dict[str, Any] = {}

    def is_expired(self) -> bool:
        return time.time() > self.expires_at


class MultimodalAuthService:
    """
    Centralized Server-Enforced Multimodal Biometric Decision Engine.
    Supports FACE_ONLY, VOICE_ONLY, and DUAL (Step 1: Voice + Challenge Phrase -> Step 2: Face + Liveness)
    with strict identity consistency (`voice_user_id == face_user_id`), rate/lockout
    enforcement, anti-spoofing, and honest hardware actuation reporting.
    """

    def __init__(
        self,
        config: ConfigManager,
        user_repo: UserRepository,
        log_repo: AccessLogRepository,
        lockout_manager: SecurityLockoutManager,
        arduino_controller: ArduinoDoorController,
        speech_recognizer: OfflineSpeechRecognizer,
        speaker_verifier: SpeakerVerificationEngine,
        face_engine: FaceRecognitionEngine,
        face_liveness: FaceLivenessAnalyzer,
        voice_anti_replay: VoiceAntiReplayGuard,
        door_service: Any = None,
    ):
        self.config = config
        self.user_repo = user_repo
        self.log_repo = log_repo
        self.lockout = lockout_manager
        self.arduino = arduino_controller
        self.speech_recognizer = speech_recognizer
        self.speaker_verifier = speaker_verifier
        self.face_engine = face_engine
        self.face_liveness = face_liveness
        self.voice_anti_replay = voice_anti_replay
        self.door_service = door_service

        self._sessions_lock = threading.RLock()
        self._sessions: Dict[str, AuthSession] = {}
        self.sync_policy_from_config()

    def sync_policy_from_config(self):
        """Reloads active policy parameters from ConfigManager and applies lockout limits."""
        sec = self.config.get("security") or {}
        max_attempts = int(sec.get("max_attempts", 5))
        lockout_sec = int(sec.get("lockout_duration_seconds", 30))
        self.lockout.configure(max_attempts=max_attempts, lockout_duration=lockout_sec)

    def get_policy(self) -> Dict[str, Any]:
        sec = self.config.get("security") or {}
        rec = self.config.get("recognition") or {}
        auth_mode = str(sec.get("auth_mode", "VOICE_ONLY")).upper()
        if auth_mode not in VALID_AUTH_MODES:
            auth_mode = "VOICE_ONLY"

        return {
            "auth_mode": auth_mode,
            "face_enabled": bool(sec.get("face_enabled", auth_mode in ("FACE_ONLY", "DUAL"))),
            "voice_enabled": bool(sec.get("voice_enabled", auth_mode in ("VOICE_ONLY", "DUAL"))),
            "liveness_required": bool(sec.get("liveness_required", True)),
            "liveness_challenge_mode": str(sec.get("liveness_challenge_mode", "PASSIVE_AND_MOTION")),
            "voice_anti_replay_enabled": bool(sec.get("voice_anti_replay_enabled", True)),
            "voice_challenge_phrase": str(sec.get("voice_challenge_phrase", "OPEN THE DOOR")).strip() or "OPEN THE DOOR",
            "max_attempts": int(sec.get("max_attempts", 5)),
            "lockout_duration_seconds": int(sec.get("lockout_duration_seconds", 30)),
            "auth_session_timeout_seconds": int(sec.get("auth_session_timeout_seconds", 25)),
            "face_similarity_threshold": float(rec.get("face_similarity_threshold", 0.42)),
            "similarity_threshold": float(rec.get("similarity_threshold", 0.70)),
            "confidence_threshold": float(rec.get("confidence_threshold", 0.60)),
            "preferred_camera_id": str(sec.get("preferred_camera_id", "default")),
            "preferred_mic_id": str(sec.get("preferred_mic_id", "default")),
            "admin_pin_enabled": bool(sec.get("admin_pin_enabled", False)),
            "face_engine_available": self.face_engine.is_available,
            "liveness_engine_available": self.face_liveness.is_available,
            "liveness_limitations_notice": LIMITATIONS_NOTICE,
        }

    def _prune_sessions(self):
        with self._sessions_lock:
            now = time.time()
            to_del = [
                sid
                for sid, s in self._sessions.items()
                if s.is_expired() or (s.used and now - s.created_at > 60)
            ]
            for sid in to_del:
                self._sessions.pop(sid, None)

    def start_session(self) -> Dict[str, Any]:
        self._prune_sessions()
        policy = self.get_policy()
        timeout = max(5, min(120, policy["auth_session_timeout_seconds"]))
        sid = f"auth_{uuid.uuid4().hex[:16]}"
        session = AuthSession(session_id=sid, auth_mode=policy["auth_mode"], ttl_seconds=timeout)
        with self._sessions_lock:
            self._sessions[sid] = session

        return {
            "session_id": sid,
            "auth_mode": policy["auth_mode"],
            "challenge_phrase": policy["voice_challenge_phrase"],
            "liveness_required": policy["liveness_required"],
            "liveness_challenge_mode": policy["liveness_challenge_mode"],
            "expires_in_seconds": timeout,
        }

    def _get_session(self, session_id: Optional[str]) -> tuple[Optional[AuthSession], Optional[str]]:
        if not session_id:
            return None, None
        self._prune_sessions()
        with self._sessions_lock:
            sess = self._sessions.get(session_id)
        if sess is None:
            return None, "SESSION_NOT_FOUND_OR_EXPIRED"
        if sess.is_expired():
            return None, "SESSION_EXPIRED"
        if sess.used:
            return None, "SESSION_ALREADY_CONSUMED"
        return sess, None

    def _get_active_door_state(self) -> str:
        if not self.arduino.serial.is_connected:
            return "DISCONNECTED"
        return self.arduino.door_state

    def _build_denial_result(
        self,
        *,
        auth_mode: str,
        reason: str,
        reason_code: str = "ACCESS_DENIED",
        decision: str = "DENIED",
        command: Optional[str] = None,
        similarity_score: float = 0.0,
        threshold_used: float = 0.0,
        face_result: str = "NOT_EVALUATED",
        voice_result: str = "NOT_EVALUATED",
        liveness_status: str = "NOT_EVALUATED",
        liveness_details: Optional[Dict[str, Any]] = None,
        session_id: Optional[str] = None,
        remaining_lockout_seconds: Optional[float] = None,
        next_step: str = "NONE",
        stage: str = "AUTH_ENGINE",
        log_event: bool = True,
        count_failure: bool = True,
        category: Optional[str] = None,
    ) -> Dict[str, Any]:
        if count_failure and not self.lockout.is_locked:
            self.lockout.record_auth_failure(reason)

        is_locked_now, rem_after = self.lockout.check_lockout_status()
        rem = rem_after if rem_after > 0 else remaining_lockout_seconds
        final_decision = "LOCKED_OUT" if is_locked_now else decision

        cat = category or f"AUTH_{auth_mode.split('_')[0]}"
        if log_event:
            self.log_repo.log_attempt(
                user_id=None,
                speaker_name="UNKNOWN USER",
                command=command or auth_mode,
                similarity_score=similarity_score,
                decision="DENIED",
                event_category=cat,
                result_detail=reason,
                auth_mode=auth_mode,
                face_result=face_result,
                voice_result=voice_result,
                liveness_status=liveness_status,
                session_id=session_id,
            )

        door_state = self._get_active_door_state()
        rem_val = round(float(rem), 1) if (rem is not None and rem > 0) else None

        payload = {
            "access_granted": False,
            "granted": False,
            "auth_granted": False,
            "decision": final_decision,
            "reason_code": reason_code,
            "auth_mode": auth_mode,
            "session_id": session_id,
            "next_step": next_step,
            "user_id": None,
            "speaker_name": "UNKNOWN USER",
            "student_id": None,
            "photo_url": None,  # Strictly NEVER expose any user photo on denial
            "recognized_command": command or "NONE",
            "command_confidence": 0.0,
            "asr_confidence": 0.0,
            "similarity_score": round(float(similarity_score), 4),
            "similarity_threshold": round(float(threshold_used), 4),
            "threshold_used": round(float(threshold_used), 4),
            "face_result": face_result,
            "voice_result": voice_result,
            "liveness_status": liveness_status,
            "liveness_details": liveness_details,
            "command_sent": False,
            "hardware_ack": "NONE",
            "hardware_acknowledged": False,
            "door_state": door_state,
            "is_simulated": bool(self.arduino.serial.is_mock),
            "lockout_remaining_seconds": rem_val,
            "remaining_lockout_seconds": rem_val or 0.0,
            "message": reason,
            "reason": reason,
            "detail": reason,
            "stage": stage,
        }

        ws_manager.broadcast_sync(
            "ACCESS_DENIED",
            {
                "decision": final_decision,
                "reason_code": reason_code,
                "auth_mode": auth_mode,
                "reason": reason,
                "face_result": face_result,
                "voice_result": voice_result,
                "liveness_status": liveness_status,
                "lockout_remaining_seconds": rem_val or 0.0,
            },
        )
        return payload

    def _grant_and_actuate(
        self,
        *,
        user: User,
        auth_mode: str,
        trigger_command: str,
        primary_score: float,
        threshold_used: float,
        asr_confidence: float,
        face_result: str,
        voice_result: str,
        liveness_status: str,
        liveness_details: Optional[Dict[str, Any]],
        session_id: Optional[str],
        detail_msg: str,
    ) -> Dict[str, Any]:
        """Records auth success, actuates physical/mock door lock honestly, logs audit entry, and notifies clients."""
        self.lockout.record_auth_success()

        hw_connected = bool(self.arduino.serial.is_connected)
        is_mock = bool(self.arduino.serial.is_mock)

        if hw_connected:
            command_sent = True
            hw_ok, ack = self.arduino.open_door()
        else:
            command_sent = False
            hw_ok, ack = False, "DISCONNECTED"

        if hw_ok and self.door_service is not None:
            self.door_service._unlocked_timestamp = time.time()

        door_state = "UNLOCKED" if hw_ok else self._get_active_door_state()

        self.log_repo.log_attempt(
            user_id=user.user_id,
            speaker_name=user.full_name,
            student_id=user.student_id,
            command=trigger_command,
            similarity_score=primary_score,
            decision="GRANTED",
            arduino_ack=ack,
            event_category=f"AUTH_{auth_mode}",
            result_detail=detail_msg if hw_ok else f"{detail_msg} (Hardware actuation failed: {ack})",
            auth_mode=auth_mode,
            face_result=face_result,
            voice_result=voice_result,
            liveness_status=liveness_status,
            session_id=session_id,
        )

        photo_url = f"/api/users/photo/{user.user_id}"
        msg = (
            detail_msg
            if hw_ok
            else f"Identity authorized, but door unlock failed ({ack}). Door remains {door_state}."
        )
        payload = {
            "access_granted": True,
            "granted": True,
            "auth_granted": True,
            "decision": "GRANTED",
            "reason_code": "ACCESS_GRANTED",
            "auth_mode": auth_mode,
            "session_id": session_id,
            "next_step": "GRANTED",
            "user_id": user.user_id,
            "speaker_name": user.full_name,
            "student_id": user.student_id,
            "photo_url": photo_url,
            "recognized_command": trigger_command,
            "command_confidence": round(float(asr_confidence), 3),
            "asr_confidence": round(float(asr_confidence), 3),
            "similarity_score": round(float(primary_score), 4),
            "similarity_threshold": round(float(threshold_used), 4),
            "threshold_used": round(float(threshold_used), 4),
            "face_result": face_result,
            "voice_result": voice_result,
            "liveness_status": liveness_status,
            "liveness_details": liveness_details,
            "command_sent": command_sent,
            "hardware_ack": ack,
            "hardware_acknowledged": bool(hw_ok),
            "door_state": door_state,
            "is_simulated": is_mock,
            "lockout_remaining_seconds": None,
            "remaining_lockout_seconds": 0.0,
            "message": msg,
            "reason": msg,
            "stage": "HARDWARE_ACTUATION",
        }

        ws_manager.broadcast_sync(
            "ACCESS_GRANTED",
            {
                "user_id": user.user_id,
                "speaker_name": user.full_name,
                "student_id": user.student_id,
                "photo_url": photo_url,
                "auth_mode": auth_mode,
                "command": trigger_command,
                "score": round(float(primary_score), 3),
                "hardware_ack": ack,
                "hardware_acknowledged": bool(hw_ok),
                "door_state": door_state,
                "is_simulated": is_mock,
            },
        )
        return payload

    def verify_face_attempt(
        self,
        frames_bytes: List[bytes],
        session_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        policy = self.get_policy()
        auth_mode = policy["auth_mode"]

        # 1. Policy Enforcement
        if auth_mode == "VOICE_ONLY":
            return self._build_denial_result(
                auth_mode=auth_mode,
                reason_code="POLICY_VIOLATION",
                reason="Face authentication is disabled under VOICE_ONLY security policy.",
                face_result="BLOCKED_BY_POLICY",
                session_id=session_id,
                stage="POLICY_CHECK",
                count_failure=False,
            )

        # 2. Lockout Check
        is_locked, rem_sec = self.lockout.check_lockout_status()
        if is_locked:
            return self._build_denial_result(
                auth_mode=auth_mode,
                decision="LOCKED_OUT",
                reason_code="SECURITY_LOCKOUT",
                reason=f"System is locked out due to repeated failed attempts ({rem_sec:.1f}s remaining).",
                face_result="LOCKED_OUT",
                session_id=session_id,
                remaining_lockout_seconds=rem_sec,
                stage="LOCKOUT_CHECK",
                count_failure=False,
            )

        # 3. Session Lock & Validation (mandatory for DUAL, optional for FACE_ONLY)
        sess, sess_err = self._get_session(session_id)
        if sess_err:
            return self._build_denial_result(
                auth_mode=auth_mode,
                reason_code=sess_err,
                reason=f"Authentication session invalid ({sess_err}). Please restart verification.",
                face_result=sess_err,
                session_id=session_id,
                stage="SESSION_CHECK",
                count_failure=False,
            )
        if auth_mode == "DUAL":
            if sess is None or not sess.voice_verified or not sess.voice_user_id:
                return self._build_denial_result(
                    auth_mode="DUAL",
                    reason_code="VOICE_STEP_REQUIRED",
                    reason="DUAL mode requires Step 1 (Voice + Challenge Phrase) before Face verification.",
                    face_result="BLOCKED",
                    voice_result="MISSING" if sess is None else "NOT_VERIFIED",
                    session_id=session_id,
                    stage="DUAL_PREREQUISITE",
                    count_failure=False,
                )

        voice_res_label = (
            f"VERIFIED:{sess.voice_user_name} ({sess.voice_similarity:.3f})"
            if (auth_mode == "DUAL" and sess)
            else "NOT_REQUIRED"
        )

        lock_ctx = sess.lock if sess else threading.Lock()
        if not lock_ctx.acquire(blocking=False):
            return self._build_denial_result(
                auth_mode=auth_mode,
                reason_code="CONCURRENT_REQUEST",
                reason="Authentication step already processing for this session.",
                face_result="CONCURRENT_LOCK",
                session_id=session_id,
                stage="SESSION_LOCK",
                count_failure=False,
            )

        try:
            if sess and (sess.used or sess.is_expired()):
                return self._build_denial_result(
                    auth_mode=auth_mode,
                    reason_code="SESSION_EXPIRED",
                    reason="Authentication session expired or already consumed.",
                    face_result="SESSION_EXPIRED",
                    session_id=session_id,
                    stage="SESSION_CHECK",
                    count_failure=False,
                )

            if not self.face_engine.is_available:
                return self._build_denial_result(
                    auth_mode=auth_mode,
                    reason_code="FACE_ENGINE_UNAVAILABLE",
                    reason="Server facial recognition models are not available.",
                    face_result="ENGINE_UNAVAILABLE",
                    session_id=session_id,
                    stage="MODEL_CHECK",
                    count_failure=False,
                )

            if not frames_bytes:
                return self._build_denial_result(
                    auth_mode=auth_mode,
                    reason_code="NO_FRAMES",
                    reason="No camera frames received for verification.",
                    face_result="NO_FRAMES",
                    session_id=session_id,
                    stage="CAPTURE",
                    count_failure=False,
                )

            frames_bgr: List[np.ndarray] = []
            for raw in frames_bytes:
                try:
                    frames_bgr.append(self.face_engine.decode_image_bytes(raw))
                except Exception:
                    continue

            if not frames_bgr:
                return self._build_denial_result(
                    auth_mode=auth_mode,
                    reason_code="INVALID_IMAGE",
                    reason="Unable to decode any valid camera frame.",
                    face_result="INVALID_IMAGE",
                    session_id=session_id,
                    stage="IMAGE_DECODE",
                    count_failure=False,
                )

            # 4. Evaluate face quality across frames
            best_emb: Optional[np.ndarray] = None
            best_sharpness = -1.0
            last_quality_code = "NO_FACE_DETECTED"
            last_quality_reason = "No usable face detected."

            for bgr in frames_bgr:
                ok, qcode, qmetrics, emb = self.face_engine.analyze_bgr(bgr, require_quality=True)
                if ok and emb is not None:
                    sharp = float(qmetrics.get("sharpness", 0.0))
                    if sharp > best_sharpness:
                        best_sharpness = sharp
                        best_emb = emb
                else:
                    last_quality_code = qcode
                    last_quality_reason = (
                        qmetrics.get("reason", qcode) if isinstance(qmetrics, dict) else qcode
                    )

            if best_emb is None:
                if last_quality_code == "MULTIPLE_FACES_DETECTED":
                    code = "MULTIPLE_FACES_DETECTED"
                elif last_quality_code == "NO_FACE_DETECTED":
                    code = "NO_FACE_DETECTED"
                else:
                    code = "POOR_IMAGE_QUALITY"
                return self._build_denial_result(
                    auth_mode=auth_mode,
                    reason_code=code,
                    reason=last_quality_reason,
                    face_result=code,
                    liveness_status="NOT_EVALUATED",
                    session_id=session_id,
                    stage="FACE_QUALITY",
                    count_failure=False,
                )

            # 5. Liveness & Anti-Spoofing Verification
            liveness_required = policy["liveness_required"]
            liveness_status = "BYPASSED_BY_CONFIG"
            liveness_details: Dict[str, Any] = {}

            if liveness_required:
                liveness_res = self.face_liveness.evaluate_sequence(
                    frames_bgr,
                    challenge_mode=policy["liveness_challenge_mode"],
                )
                liveness_status = liveness_res.get("status", "UNAVAILABLE")
                liveness_details = liveness_res

                if liveness_status == "UNAVAILABLE":
                    return self._build_denial_result(
                        auth_mode=auth_mode,
                        reason_code="LIVENESS_UNAVAILABLE",
                        reason=liveness_res.get("reason", "LIVENESS VERIFICATION UNAVAILABLE"),
                        face_result="BLOCKED_LIVENESS_UNAVAILABLE",
                        liveness_status="UNAVAILABLE",
                        liveness_details=liveness_details,
                        session_id=session_id,
                        stage="LIVENESS_CHECK",
                        count_failure=False,
                    )

                if not liveness_res.get("is_live", False):
                    if sess and auth_mode == "DUAL":
                        sess.used = True
                    return self._build_denial_result(
                        auth_mode=auth_mode,
                        reason_code=liveness_status,
                        reason=liveness_res.get("reason", "Face anti-spoofing check failed."),
                        face_result="SPOOF_REJECTED",
                        voice_result=voice_res_label,
                        liveness_status=liveness_status,
                        liveness_details=liveness_details,
                        session_id=session_id,
                        stage="LIVENESS_CHECK",
                        count_failure=True,
                    )

            # 6. Biometric Face Matching against enrolled face vectors
            all_users = self.user_repo.get_all_users()
            enrolled_face_users = [u for u in all_users if u.has_face]
            face_threshold = policy["face_similarity_threshold"]

            if not enrolled_face_users:
                return self._build_denial_result(
                    auth_mode=auth_mode,
                    reason_code="NO_ENROLLED_FACES",
                    reason="No users have enrolled facial biometrics yet.",
                    face_result="NO_ENROLLED_FACES",
                    liveness_status=liveness_status,
                    liveness_details=liveness_details,
                    session_id=session_id,
                    stage="FACE_MATCHING",
                    count_failure=False,
                )

            matched_user, best_score, is_disabled_match, diag = self.face_engine.match_face(
                best_emb, all_users, threshold=face_threshold
            )

            if is_disabled_match:
                if sess and auth_mode == "DUAL":
                    sess.used = True
                return self._build_denial_result(
                    auth_mode=auth_mode,
                    reason_code="USER_DISABLED",
                    reason="Matched user account is currently disabled by administrator.",
                    similarity_score=best_score,
                    threshold_used=face_threshold,
                    face_result="USER_DISABLED",
                    voice_result=voice_res_label,
                    liveness_status=liveness_status,
                    liveness_details=liveness_details,
                    session_id=session_id,
                    stage="ACCOUNT_STATUS",
                    count_failure=True,
                )

            if matched_user is None:
                if sess and auth_mode == "DUAL":
                    sess.used = True
                return self._build_denial_result(
                    auth_mode=auth_mode,
                    reason_code="UNKNOWN_FACE",
                    reason=f"Face not recognized (score {best_score:.3f} < threshold {face_threshold:.3f}).",
                    similarity_score=best_score,
                    threshold_used=face_threshold,
                    face_result=f"UNKNOWN ({best_score:.3f})",
                    voice_result=voice_res_label,
                    liveness_status=liveness_status,
                    liveness_details=liveness_details,
                    session_id=session_id,
                    stage="FACE_MATCHING",
                    count_failure=True,
                )

            # 7. Decision by Mode
            if auth_mode == "FACE_ONLY":
                if sess:
                    sess.used = True
                return self._grant_and_actuate(
                    user=matched_user,
                    auth_mode="FACE_ONLY",
                    trigger_command="FACE_AUTH",
                    primary_score=best_score,
                    threshold_used=face_threshold,
                    asr_confidence=1.0,
                    face_result=f"VERIFIED:{matched_user.full_name} ({best_score:.3f})",
                    voice_result="NOT_REQUIRED",
                    liveness_status=liveness_status,
                    liveness_details=liveness_details,
                    session_id=session_id,
                    detail_msg=f"Authorized face identity verified ({matched_user.full_name}).",
                )

            # DUAL MODE (Step 2): Strict cross-biometric identity binding (Voice Step 1 == Face Step 2)
            assert sess is not None
            sess.used = True

            if sess.voice_user_id != matched_user.user_id:
                mismatch_msg = (
                    f"IDENTITY MISMATCH: Voice matched '{sess.voice_user_name}' "
                    f"but Face matched '{matched_user.full_name}'. Access strictly denied."
                )
                return self._build_denial_result(
                    auth_mode="DUAL",
                    reason_code="IDENTITY_MISMATCH",
                    command=sess.voice_command or "DUAL_AUTH",
                    similarity_score=min(sess.voice_similarity, best_score),
                    threshold_used=face_threshold,
                    reason=mismatch_msg,
                    face_result=f"MISMATCH:{matched_user.full_name} ({best_score:.3f})",
                    voice_result=voice_res_label,
                    liveness_status=liveness_status,
                    liveness_details=liveness_details,
                    session_id=sess.session_id,
                    stage="IDENTITY_BINDING",
                    count_failure=True,
                    category="AUTH_DUAL",
                )

            combined_score = (sess.voice_similarity + best_score) / 2.0
            return self._grant_and_actuate(
                user=matched_user,
                auth_mode="DUAL",
                trigger_command=sess.voice_command or "DUAL_AUTH",
                primary_score=combined_score,
                threshold_used=face_threshold,
                asr_confidence=sess.voice_asr_confidence,
                face_result=f"VERIFIED:{matched_user.full_name} ({best_score:.3f})",
                voice_result=voice_res_label,
                liveness_status=liveness_status,
                liveness_details=liveness_details,
                session_id=sess.session_id,
                detail_msg=(
                    f"Dual biometric identity verified for {matched_user.full_name} "
                    f"(Voice {sess.voice_similarity:.2f}, Face {best_score:.2f}, Liveness {liveness_status})."
                ),
            )

        finally:
            lock_ctx.release()

    def verify_voice_attempt(
        self,
        raw_audio_bytes: bytes,
        session_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        policy = self.get_policy()
        auth_mode = policy["auth_mode"]

        # Resolve active speech_rec / verifier dynamically (preserves test overrides on DoorService)
        speech_rec = (
            self.door_service.speech_rec
            if (self.door_service is not None and getattr(self.door_service, "speech_rec", None) is not None)
            else self.speech_recognizer
        )
        verifier = (
            self.door_service.verifier
            if (self.door_service is not None and getattr(self.door_service, "verifier", None) is not None)
            else self.speaker_verifier
        )

        # 1. Policy Enforcement
        if auth_mode == "FACE_ONLY":
            return self._build_denial_result(
                auth_mode=auth_mode,
                reason_code="POLICY_VIOLATION",
                reason="Voice authentication is disabled under FACE_ONLY security policy.",
                voice_result="BLOCKED_BY_POLICY",
                session_id=session_id,
                stage="POLICY_CHECK",
                count_failure=False,
            )

        # 2. Lockout Check
        is_locked, rem_sec = self.lockout.check_lockout_status()
        if is_locked:
            return self._build_denial_result(
                auth_mode=auth_mode,
                decision="LOCKED_OUT",
                reason_code="SECURITY_LOCKOUT",
                reason=f"System is locked out due to repeated failed attempts ({rem_sec:.1f}s remaining).",
                voice_result="LOCKED_OUT",
                session_id=session_id,
                remaining_lockout_seconds=rem_sec,
                stage="LOCKOUT_CHECK",
                count_failure=False,
            )

        # 3. DUAL mode Session Verification
        sess, sess_err = self._get_session(session_id)
        if sess_err:
            return self._build_denial_result(
                auth_mode=auth_mode,
                reason_code=sess_err,
                reason=f"Authentication session invalid ({sess_err}). Restart verification.",
                voice_result=sess_err,
                session_id=session_id,
                stage="SESSION_CHECK",
                count_failure=False,
            )

        if auth_mode == "DUAL" and sess is None:
            return self._build_denial_result(
                auth_mode="DUAL",
                reason_code="SESSION_REQUIRED",
                reason="DUAL mode requires a valid active authentication session.",
                face_result="PENDING",
                voice_result="NO_SESSION",
                stage="SESSION_CHECK",
                count_failure=False,
            )

        lock_ctx = sess.lock if sess else threading.Lock()
        if not lock_ctx.acquire(blocking=False):
            return self._build_denial_result(
                auth_mode=auth_mode,
                reason_code="CONCURRENT_REQUEST",
                reason="Authentication step already processing for this session.",
                voice_result="CONCURRENT_LOCK",
                session_id=session_id,
                stage="SESSION_LOCK",
                count_failure=False,
            )

        face_res_label = "PENDING_FACE" if auth_mode == "DUAL" else "NOT_REQUIRED"
        liveness_status = "PENDING" if auth_mode == "DUAL" else "NOT_REQUIRED"
        liveness_details = None

        try:
            # 4. Audio Decode & Quality Validation
            try:
                audio, sr = AudioService.decode_audio_bytes(raw_audio_bytes)
                audio_16k = AudioService.to_mono_16k(audio, sr)
            except Exception as e:
                return self._build_denial_result(
                    auth_mode=auth_mode,
                    reason_code="AUDIO_DECODE_FAILED",
                    reason=f"Audio decoding failed: {e}",
                    face_result=face_res_label,
                    voice_result="DECODE_FAILED",
                    liveness_status=liveness_status,
                    liveness_details=liveness_details,
                    session_id=session_id,
                    stage="AUDIO_DECODE",
                    count_failure=False,
                )

            is_valid_audio, audio_msg, audio_metrics = AudioService.validate_audio_sample(
                audio_16k, min_duration_sec=0.5, min_snr_db=4.0
            )
            if not is_valid_audio:
                return self._build_denial_result(
                    auth_mode=auth_mode,
                    reason_code=audio_metrics.get("reason", "POOR_AUDIO_QUALITY"),
                    reason=audio_msg,
                    face_result=face_res_label,
                    voice_result="POOR_AUDIO_QUALITY",
                    liveness_status=liveness_status,
                    liveness_details=liveness_details,
                    session_id=session_id,
                    stage="AUDIO_QUALITY",
                    count_failure=True,
                )

            # 5. Voice Anti-Replay Protection
            if policy["voice_anti_replay_enabled"]:
                replay_ok, replay_code, replay_info = self.voice_anti_replay.check_audio(
                    raw_audio_bytes, audio_16k, record_on_pass=True
                )
                if not replay_ok:
                    return self._build_denial_result(
                        auth_mode=auth_mode,
                        reason_code=replay_code,
                        reason=replay_info.get("reason", "Voice replay attack detected."),
                        face_result=face_res_label,
                        voice_result=replay_code,
                        liveness_status=liveness_status,
                        liveness_details=liveness_details,
                        session_id=session_id,
                        stage="ANTI_REPLAY",
                        count_failure=True,
                    )

            # 6. Challenge Phrase Recognition (backward-compatible signature check)
            challenge_phrase = policy["voice_challenge_phrase"]
            conf_thresh = policy["confidence_threshold"]
            rec_sig = inspect.signature(speech_rec.recognize)
            if "expected_phrase" in rec_sig.parameters:
                cmd_text, asr_conf, asr_meta = speech_rec.recognize(
                    audio_16k,
                    confidence_threshold=conf_thresh,
                    expected_phrase=challenge_phrase,
                )
            else:
                cmd_text, asr_conf, asr_meta = speech_rec.recognize(
                    audio_16k,
                    confidence_threshold=conf_thresh,
                )

            expected_norm = " ".join(challenge_phrase.upper().split())
            if isinstance(asr_meta, dict) and "phrase_matched" in asr_meta:
                phrase_ok = bool(asr_meta["phrase_matched"])
            else:
                phrase_ok = (cmd_text == expected_norm) or (
                    expected_norm == "OPEN THE DOOR" and cmd_text == "OPEN"
                )

            if not phrase_ok:
                raw_text = asr_meta.get("raw_text", "") if isinstance(asr_meta, dict) else ""
                raw_disp = raw_text or "(silence/unrecognized)"
                return self._build_denial_result(
                    auth_mode=auth_mode,
                    reason_code="WRONG_CHALLENGE_PHRASE",
                    command=raw_text or None,
                    reason=f"Challenge phrase mismatch. Expected \"{expected_norm}\", heard \"{raw_disp}\".",
                    face_result=face_res_label,
                    voice_result=f"WRONG_PHRASE:{raw_disp}",
                    liveness_status=liveness_status,
                    liveness_details=liveness_details,
                    session_id=session_id,
                    stage="ASR_PHRASE",
                    count_failure=True,
                )

            # 7. Speaker Verification (against users with enrolled voice embeddings)
            test_emb = verifier.extract_embedding(audio_16k)
            all_users = self.user_repo.get_all_users()
            voice_users = [u for u in all_users if u.has_voice and u.embedding is not None]
            voice_thresh = policy["similarity_threshold"]

            if not voice_users:
                return self._build_denial_result(
                    auth_mode=auth_mode,
                    reason_code="NO_ENROLLED_VOICES",
                    command=cmd_text,
                    threshold_used=voice_thresh,
                    reason="No users have enrolled voiceprints yet.",
                    face_result=face_res_label,
                    voice_result="NO_ENROLLED_VOICES",
                    liveness_status=liveness_status,
                    liveness_details=liveness_details,
                    session_id=session_id,
                    stage="SPEAKER_VERIFICATION",
                    count_failure=False,
                )

            matched_user: Optional[User] = None
            best_sim = -1.0
            for u in voice_users:
                sim = float(verifier.calculate_cosine_similarity(test_emb, u.embedding))
                if sim > best_sim:
                    best_sim = sim
                    matched_user = u

            if matched_user is None or best_sim < voice_thresh:
                return self._build_denial_result(
                    auth_mode=auth_mode,
                    reason_code="UNKNOWN_SPEAKER",
                    command=cmd_text,
                    similarity_score=max(0.0, best_sim),
                    threshold_used=voice_thresh,
                    reason=f"Speaker voiceprint rejected (score {best_sim:.3f} < threshold {voice_thresh:.3f}).",
                    face_result=face_res_label,
                    voice_result=f"UNKNOWN_SPEAKER ({best_sim:.3f})",
                    liveness_status=liveness_status,
                    liveness_details=liveness_details,
                    session_id=session_id,
                    stage="SPEAKER_VERIFICATION",
                    count_failure=True,
                )

            if not matched_user.is_active:
                return self._build_denial_result(
                    auth_mode=auth_mode,
                    reason_code="USER_DISABLED",
                    command=cmd_text,
                    similarity_score=best_sim,
                    threshold_used=voice_thresh,
                    reason="Matched speaker account is currently disabled.",
                    face_result=face_res_label,
                    voice_result="USER_DISABLED",
                    liveness_status=liveness_status,
                    liveness_details=liveness_details,
                    session_id=session_id,
                    stage="ACCOUNT_STATUS",
                    count_failure=True,
                )

            # 8. Mode-Specific Final Authorization
            if auth_mode == "VOICE_ONLY":
                if sess:
                    sess.used = True
                return self._grant_and_actuate(
                    user=matched_user,
                    auth_mode="VOICE_ONLY",
                    trigger_command=cmd_text,
                    primary_score=best_sim,
                    threshold_used=voice_thresh,
                    asr_confidence=asr_conf,
                    face_result="NOT_REQUIRED",
                    voice_result=f"VERIFIED:{matched_user.full_name} ({best_sim:.3f})",
                    liveness_status="NOT_REQUIRED",
                    liveness_details=None,
                    session_id=session_id,
                    detail_msg=f"Authorized speaker & phrase verified ({matched_user.full_name}).",
                )

            # DUAL MODE (Step 1): Voice verified, store pending binding in session; NEVER unlock yet!
            assert sess is not None
            sess.voice_verified = True
            sess.voice_user_id = matched_user.user_id
            sess.voice_user_name = matched_user.full_name
            sess.voice_student_id = matched_user.student_id
            sess.voice_similarity = best_sim
            sess.voice_command = cmd_text
            sess.voice_asr_confidence = asr_conf

            ws_manager.broadcast_sync(
                "VOICE_STEP_VERIFIED",
                {
                    "session_id": sess.session_id,
                    "user_id": matched_user.user_id,
                    "speaker_name": matched_user.full_name,
                    "voice_similarity": round(best_sim, 3),
                    "next_step": "FACE_REQUIRED",
                },
            )

            msg = (
                f"Voice verified for {matched_user.full_name}. "
                "Present live face to the camera to complete Dual Authentication."
            )
            return {
                "access_granted": False,
                "granted": False,
                "auth_granted": False,
                "decision": "VOICE_STEP_VERIFIED",
                "reason_code": "VOICE_STEP_VERIFIED",
                "auth_mode": "DUAL",
                "session_id": sess.session_id,
                "next_step": "FACE_REQUIRED",
                "user_id": matched_user.user_id,
                "speaker_name": matched_user.full_name,
                "student_id": matched_user.student_id,
                "photo_url": None,  # Keep photo hidden until full Dual GRANT succeeds
                "recognized_command": cmd_text,
                "command_confidence": round(float(asr_conf), 3),
                "asr_confidence": round(float(asr_conf), 3),
                "similarity_score": round(best_sim, 4),
                "similarity_threshold": round(voice_thresh, 4),
                "threshold_used": round(voice_thresh, 4),
                "face_result": "PENDING",
                "voice_result": f"VERIFIED:{matched_user.full_name} ({best_sim:.3f})",
                "liveness_status": "PENDING",
                "liveness_details": None,
                "command_sent": False,
                "hardware_ack": "PENDING_FACE",
                "hardware_acknowledged": False,
                "door_state": self._get_active_door_state(),
                "is_simulated": bool(self.arduino.serial.is_mock),
                "lockout_remaining_seconds": None,
                "remaining_lockout_seconds": 0.0,
                "message": msg,
                "reason": msg,
                "stage": "DUAL_STEP1_VOICE_OK",
            }

        finally:
            lock_ctx.release()
