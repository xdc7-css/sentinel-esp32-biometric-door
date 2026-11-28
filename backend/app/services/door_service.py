import asyncio
import datetime
import logging
import threading
import time
from typing import Dict, Optional, Tuple
import numpy as np

from backend.app.schemas.schemas import VerificationResult
from backend.app.services.audio_service import AudioService
from backend.app.websocket.connection_manager import ws_manager
from config import ConfigManager
from src.database.access_logs import AccessLogRepository
from src.database.user_repository import User, UserRepository
from src.hardware.arduino_controller import ArduinoDoorController
from src.recognition.speaker_verification import SpeakerVerificationEngine
from src.recognition.speech_recognition import OfflineSpeechRecognizer
from src.security.lockout_manager import SecurityLockoutManager

logger = logging.getLogger("DoorService")

class DoorService:
    """
    Central Access Control & Physical Actuation Coordinator.
    Enforces dual-factor linguistic + biometric verification, handles
    anti-tamper security lockout, logs audit events, and commands Arduino UNO.
    """

    def __init__(
        self,
        config: ConfigManager,
        user_repo: UserRepository,
        log_repo: AccessLogRepository,
        lockout_mgr: SecurityLockoutManager,
        arduino_controller: ArduinoDoorController,
        speech_recognizer: OfflineSpeechRecognizer,
        verification_engine: SpeakerVerificationEngine
    ):
        self.config = config
        self.user_repo = user_repo
        self.log_repo = log_repo
        self.lockout_mgr = lockout_mgr
        self.arduino = arduino_controller
        self.speech_rec = speech_recognizer
        self.verifier = verification_engine

        # Door state & timing
        self._unlocked_timestamp: Optional[float] = None
        self._auto_lock_duration = float(self.config.get("hardware", "auto_lock_duration_ms", 5000)) / 1000.0
        self._similarity_threshold = float(self.config.get("recognition", "similarity_threshold", 0.70))
        self._confidence_threshold = float(self.config.get("recognition", "confidence_threshold", 0.60))

        # Hardware event bindings
        self.arduino.on_state_change = self._handle_door_state_change
        self.arduino.on_log_message = self._handle_serial_log
        self.multimodal_auth = None

    @property
    def current_state(self) -> str:
        return self.arduino.door_state

    @property
    def auto_lock_remaining(self) -> Optional[float]:
        if self.current_state == "UNLOCKED" and self._unlocked_timestamp is not None:
            elapsed = time.time() - self._unlocked_timestamp
            return max(0.0, round(self._auto_lock_duration - elapsed, 1))
        return None

    def _handle_door_state_change(self, state: str):
        if state == "UNLOCKED":
            self._unlocked_timestamp = time.time()
        elif state == "LOCKED":
            self._unlocked_timestamp = None

        ws_manager.broadcast_sync("DOOR_STATE_CHANGED", {
            "door_state": state,
            "auto_lock_remaining": self.auto_lock_remaining
        })

    def _handle_serial_log(self, msg: str):
        ws_manager.broadcast_sync("SERIAL_LOG_ENTRY", {"message": msg})

    def broadcast_hardware_status(self):
        ws_manager.broadcast_sync("HARDWARE_STATUS", self.get_hardware_status())

    def get_hardware_status(self, sync_with_hardware: bool = False) -> Dict[str, any]:
        if sync_with_hardware and self.arduino.serial.is_connected:
            ok, st = self.arduino.get_status(timeout=1.0)
            if ok and st in ("LOCKED", "UNLOCKED"):
                self.arduino.door_state = st
        is_locked, remaining_sec = self.lockout_mgr.check_lockout_status()
        return {
            "connected": self.arduino.serial.is_connected,
            "is_mock": self.arduino.serial._is_mock,
            "com_port": self.arduino.serial.port,
            "baud_rate": self.arduino.serial.baud_rate,
            "door_state": self.current_state,
            "auto_lock_countdown": self.auto_lock_remaining,
            "lockout_active": is_locked,
            "lockout_remaining_seconds": round(remaining_sec, 1),
            "failed_attempts": self.lockout_mgr.failed_attempts
        }

    def manual_open(self, cmd: str = "OPEN") -> Tuple[bool, str]:
        # OPEN checks security lockout (standard operation); UNLOCK provides direct manual testing override
        if cmd == "OPEN":
            is_locked, rem = self.lockout_mgr.check_lockout_status()
            if is_locked:
                return False, f"Action blocked: Security lockout active ({rem:.0f}s remaining)."
        if cmd == "UNLOCK":
            success, ack = self.arduino.unlock_door()
        else:
            success, ack = self.arduino.open_door()
        if success:
            self._unlocked_timestamp = time.time()
            self.log_repo.log_security_event("HARDWARE", cmd, f"Manual door {cmd.lower()} via Web Dashboard")
            self.broadcast_hardware_status()
            return True, f"{cmd} command executed successfully ({ack})."
        return False, f"Hardware {cmd} command failed ({ack})."

    def manual_close(self, cmd: str = "CLOSE") -> Tuple[bool, str]:
        if cmd == "LOCK":
            success, ack = self.arduino.lock_door()
        else:
            success, ack = self.arduino.close_door()
        if success:
            self._unlocked_timestamp = None
            self.log_repo.log_security_event("HARDWARE", cmd, f"Manual door {cmd.lower()} via Web Dashboard")
            self.broadcast_hardware_status()
            return True, f"{cmd} command executed successfully ({ack})."
        return False, f"Hardware {cmd} command failed ({ack})."

    def ping_hardware(self) -> bool:
        return self.arduino.ping()

    def process_voice_access_request(self, raw_audio_bytes: bytes) -> VerificationResult:
        """
        Executes complete multimodal voice authentication pipeline via centralized decision engine.
        """
        if self.multimodal_auth is not None:
            res = self.multimodal_auth.verify_voice_attempt(raw_audio_bytes)
            return VerificationResult(**res)

        # Fallback Check Security Lockout
        is_locked, rem_sec = self.lockout_mgr.check_lockout_status()
        if is_locked:
            msg = f"System locked due to excessive failed attempts ({rem_sec:.0f}s remaining)."
            logger.warning(f"Access blocked: {msg}")
            ws_manager.broadcast_sync("ACCESS_DENIED", {
                "reason": "SECURITY_LOCKOUT",
                "remaining_seconds": rem_sec,
                "message": msg
            })
            return VerificationResult(
                access_granted=False,
                decision="LOCKED_OUT",
                speaker_name="UNKNOWN",
                recognized_command="UNKNOWN",
                command_confidence=0.0,
                similarity_score=0.0,
                similarity_threshold=self._similarity_threshold,
                door_state=self.current_state,
                message=msg,
                lockout_remaining_seconds=rem_sec
            )

        # 2. Decode & Normalize Audio
        try:
            audio_raw, orig_sr = AudioService.decode_audio_bytes(raw_audio_bytes)
            audio_16k = AudioService.to_mono_16k(audio_raw, orig_sr)
        except Exception as e:
            return self._handle_failed_attempt(
                speaker_name="UNKNOWN",
                command="UNKNOWN",
                conf=0.0,
                score=0.0,
                reason=f"Corrupted audio stream: {e}",
                detail="AUDIO_DECODE_ERROR",
                count_as_failure=False
            )

        # 3. Audio Validation (Duration & VAD)
        is_valid, val_msg, metrics = AudioService.validate_audio_sample(
            audio_16k,
            sample_rate=16000,
            min_duration_sec=0.8,
            max_duration_sec=6.0
        )
        if not is_valid:
            return self._handle_failed_attempt(
                speaker_name="UNKNOWN",
                command="UNKNOWN",
                conf=0.0,
                score=0.0,
                reason=val_msg,
                detail=metrics.get("reason", "AUDIO_VALIDATION_ERROR"),
                count_as_failure=False
            )

        # 4. Speech Recognition (Vosk ASR)
        command, conf, details = self.speech_rec.recognize(
            audio_16k,
            confidence_threshold=self._confidence_threshold
        )
        logger.info(f"ASR result: command='{command}', confidence={conf:.2f}")

        # 5. Speaker Verification Embedding Extraction
        try:
            sample_emb = self.verifier.extract_embedding(audio_16k, sample_rate=16000)
        except Exception as e:
            return self._handle_failed_attempt(
                speaker_name="UNKNOWN",
                command=command,
                conf=conf,
                score=0.0,
                reason=f"Embedding extraction error: {e}",
                detail="EMBEDDING_ERROR",
                count_as_failure=False
            )

        # 6. Biometric Matching Against Enrolled Active Users
        enrolled_users = self.user_repo.get_all_users()
        active_users = [u for u in enrolled_users if u.is_active and u.embedding is not None]

        best_user: Optional[User] = None
        best_similarity = 0.0

        for user in active_users:
            sim = self.verifier.calculate_cosine_similarity(sample_emb, user.embedding)
            if sim > best_similarity:
                best_similarity = sim
                best_user = user

        # Check if voice matched a disabled account with high similarity
        for user in enrolled_users:
            if not user.is_active and user.embedding is not None:
                sim = self.verifier.calculate_cosine_similarity(sample_emb, user.embedding)
                if sim >= self._similarity_threshold and (best_user is None or sim > best_similarity):
                    return self._handle_failed_attempt(
                        speaker_name=user.full_name,
                        command=command,
                        conf=conf,
                        score=sim,
                        reason=f"Access Denied: Account for '{user.full_name}' is DISABLED by administrator.",
                        detail="USER_DISABLED",
                        count_as_failure=True
                    )

        logger.info(
            f"Biometric matching: best_candidate='{best_user.full_name if best_user else 'None'}' "
            f"score={best_similarity:.3f} (threshold={self._similarity_threshold})"
        )

        # 7. Access Decision Logic
        # Condition A: Command recognized as 'OPEN THE DOOR' (or legacy 'OPEN') with sufficient confidence
        # Condition B: Speaker verification score >= threshold
        is_command_valid = (command in ("OPEN", "OPEN THE DOOR") and conf >= self._confidence_threshold)
        is_speaker_valid = (best_user is not None and best_similarity >= self._similarity_threshold)

        if is_command_valid and is_speaker_valid:
            # === ACCESS GRANTED ===
            self.lockout_mgr.record_auth_success()
            self.user_repo.update_last_accessed(best_user.user_id)

            # Actuate hardware
            servo_ok, ack = self.arduino.open_door()
            self._unlocked_timestamp = time.time()

            photo_url = f"/api/users/photo/{best_user.user_id}" if best_user.photo_path else None

            # Log audit
            self.log_repo.log_attempt(
                speaker_name=best_user.full_name,
                student_id=best_user.student_id,
                command=command,
                similarity_score=best_similarity,
                decision="GRANTED",
                user_id=best_user.user_id,
                arduino_ack=ack if servo_ok else "ERROR:SERVO_FAIL",
                event_category="AUTHENTICATION",
                result_detail=f"Verified with similarity {best_similarity:.3f} (confidence {conf:.2f})"
            )

            # Real-time WebSocket broadcast
            ws_manager.broadcast_sync("ACCESS_GRANTED", {
                "decision": "GRANTED",
                "speaker_name": best_user.full_name,
                "student_id": best_user.student_id,
                "user_id": best_user.user_id,
                "photo_url": photo_url,
                "command": command,
                "similarity_score": round(best_similarity, 3),
                "similarity_threshold": self._similarity_threshold,
                "door_state": "UNLOCKED",
                "auto_lock_remaining": self._auto_lock_duration
            })

            return VerificationResult(
                access_granted=True,
                decision="GRANTED",
                speaker_name=best_user.full_name,
                student_id=best_user.student_id,
                user_id=best_user.user_id,
                photo_url=photo_url,
                recognized_command=command,
                command_confidence=round(conf, 2),
                similarity_score=round(best_similarity, 3),
                similarity_threshold=self._similarity_threshold,
                door_state=self.current_state,
                message=f"Access Granted. Welcome, {best_user.full_name}!",
                detail="Linguistic command and speaker biometric identity successfully verified."
            )

        # === ACCESS DENIED ===
        failure_reason = []
        if not is_command_valid:
            failure_reason.append(f"Command not accepted ('{command}' at {conf:.2f})")
        if not is_speaker_valid:
            failure_reason.append(f"Biometric similarity ({best_similarity:.2f}) below {self._similarity_threshold:.2f}")

        # Strict security policy: never expose photos or identity details on denied attempts
        reason_str = " & ".join(failure_reason)
        return self._handle_failed_attempt(
            speaker_name="UNKNOWN",
            command=command,
            conf=conf,
            score=best_similarity,
            reason=f"Access Denied: {reason_str}",
            detail="UNAUTHORIZED_SPEAKER" if is_command_valid else "INVALID_COMMAND",
            count_as_failure=True
        )

    def _handle_failed_attempt(
        self,
        speaker_name: str,
        command: str,
        conf: float,
        score: float,
        reason: str,
        detail: str,
        count_as_failure: bool = True,
        student_id: Optional[str] = None,
        user_id: Optional[str] = None,
        photo_url: Optional[str] = None
    ) -> VerificationResult:
        if count_as_failure:
            locked_out, attempts, remaining_sec = self.lockout_mgr.record_auth_failure(reason)
        else:
            locked_out, remaining_sec = self.lockout_mgr.check_lockout_status()
            attempts = self.lockout_mgr.failed_attempts

        decision = "LOCKED_OUT" if locked_out else "DENIED"

        self.log_repo.log_attempt(
            speaker_name=speaker_name,
            student_id=student_id,
            user_id=user_id,
            command=command,
            similarity_score=score,
            decision=decision,
            arduino_ack="NONE",
            event_category="SECURITY_ALERT" if locked_out else "AUTHENTICATION",
            result_detail=reason
        )

        ws_manager.broadcast_sync("ACCESS_DENIED", {
            "decision": decision,
            "speaker_name": "UNKNOWN USER" if speaker_name == "UNKNOWN" else speaker_name,
            "student_id": student_id,
            "user_id": user_id,
            "photo_url": photo_url,
            "command": command,
            "similarity_score": round(score, 3),
            "similarity_threshold": self._similarity_threshold,
            "reason": reason,
            "door_state": "LOCKED",
            "is_locked_out": locked_out,
            "lockout_remaining_seconds": round(remaining_sec, 1) if locked_out else 0.0,
            "failed_attempts": attempts
        })

        return VerificationResult(
            access_granted=False,
            decision=decision,
            speaker_name=speaker_name,
            student_id=student_id,
            user_id=user_id,
            photo_url=photo_url,
            recognized_command=command,
            command_confidence=round(conf, 2),
            similarity_score=round(score, 3),
            similarity_threshold=self._similarity_threshold,
            door_state=self.current_state,
            message=reason,
            lockout_remaining_seconds=round(remaining_sec, 1) if locked_out else None,
            detail=detail
        )
