import enum
import logging
from typing import Callable, Optional, Tuple
import numpy as np
from src.audio.preprocessing import ensure_mono_16k, peak_normalize
from src.audio.vad import VoiceActivityDetector
from src.database.access_logs import AccessLogRepository
from src.database.user_repository import UserRepository, User
from src.hardware.arduino_controller import ArduinoDoorController
from src.recognition.speaker_verification import SpeakerVerificationEngine
from src.recognition.speech_recognition import OfflineSpeechRecognizer
from src.security.lockout_manager import SecurityLockoutManager

logger = logging.getLogger("AuthorizationEngine")

class SystemState(str, enum.Enum):
    DISCONNECTED = "DISCONNECTED"
    INITIALIZING = "INITIALIZING"
    READY = "READY"
    LISTENING = "LISTENING"
    PROCESSING_AUDIO = "PROCESSING_AUDIO"
    VERIFYING_SPEAKER = "VERIFYING_SPEAKER"
    VERIFYING_COMMAND = "VERIFYING_COMMAND"
    ACCESS_GRANTED = "ACCESS_GRANTED"
    ACCESS_DENIED = "ACCESS_DENIED"
    SECURITY_LOCKOUT = "SECURITY_LOCKOUT"
    DOOR_OPENING = "DOOR_OPENING"
    DOOR_UNLOCKED = "DOOR_UNLOCKED"
    DOOR_CLOSING = "DOOR_CLOSING"
    ERROR = "ERROR"

class AuthorizationEngine:
    """
    Central Access Decision and Authentication Engine.
    Enforces multi-factor verification (Biometric Voice Identity + Valid Spoken Command).
    Integrates persistent security lockout (30s lockout after 5 consecutive failures).
    Strictly guarantees that no registered photograph is ever revealed on authentication failure.
    """

    def __init__(
        self,
        user_repo: UserRepository,
        log_repo: AccessLogRepository,
        arduino_controller: ArduinoDoorController,
        vad_detector: VoiceActivityDetector,
        speech_recognizer: OfflineSpeechRecognizer,
        verification_engine: SpeakerVerificationEngine,
        lockout_manager: Optional[SecurityLockoutManager] = None,
        similarity_threshold: float = 0.70,
        command_confidence_threshold: float = 0.60
    ):
        self.user_repo = user_repo
        self.log_repo = log_repo
        self.arduino = arduino_controller
        self.vad = vad_detector
        self.asr = speech_recognizer
        self.verifier = verification_engine
        self.lockout = lockout_manager or SecurityLockoutManager(user_repo.db)

        self.similarity_threshold = similarity_threshold
        self.command_confidence_threshold = command_confidence_threshold
        self.state: SystemState = SystemState.READY

        # Callback for real-time GUI state and activity display
        self.on_state_change: Optional[Callable[[SystemState, str], None]] = None

    def set_state(self, new_state: SystemState, detail: str = ""):
        self.state = new_state
        logger.info(f"System State -> {new_state.value}: {detail}")
        if self.on_state_change:
            self.on_state_change(new_state, detail)

    def process_voice_access_request(
        self,
        raw_audio: np.ndarray,
        sample_rate: int = 16000
    ) -> Tuple[bool, dict]:
        """
        Executes complete verification pipeline:
        Stage 0: Security Lockout Check
        Stage A: Preprocessing & VAD
        Stage B: Offline Speech Recognition
        Stage C: Speaker Verification
        Stage D: Authorization Decision & Actuation
        """
        # --- Stage 0: Security Lockout Check ---
        is_locked, rem_sec = self.lockout.check_lockout_status()
        if is_locked:
            reason = f"Access blocked: Security lockout active ({rem_sec:.1f}s remaining)."
            logger.warning(reason)
            self.set_state(SystemState.SECURITY_LOCKOUT, reason)
            return False, {
                "decision": "SECURITY_LOCKOUT",
                "speaker": "UNKNOWN USER",
                "photo_path": None,
                "reason": reason,
                "remaining_lockout_seconds": rem_sec
            }

        self.set_state(SystemState.PROCESSING_AUDIO, "Filtering and analyzing audio")

        audio, sr = ensure_mono_16k(raw_audio, sample_rate)

        # --- Stage A: Voice Activity Detection ---
        has_speech, trimmed, vad_metrics = self.vad.analyze(audio)
        if not has_speech or len(trimmed) == 0:
            # Rule: Normal microphone silence or room quiet does NOT count as an attack attempt
            reason = f"No valid speech: {vad_metrics.get('reason', 'Too quiet')}"
            self._log_and_deny("UNKNOWN USER", None, "NONE", 0.0, reason, category="AUDIO_REJECT")
            self.set_state(SystemState.ACCESS_DENIED, reason)
            return False, {
                "decision": "DENIED",
                "speaker": "UNKNOWN USER",
                "photo_path": None,
                "reason": reason
            }

        norm_audio = peak_normalize(trimmed)

        # --- Stage B: Speech Recognition (Vosk) ---
        self.set_state(SystemState.VERIFYING_COMMAND, "Recognizing spoken command")
        command, asr_conf, asr_details = self.asr.recognize(
            norm_audio,
            confidence_threshold=self.command_confidence_threshold
        )

        # --- Stage C: Speaker Verification (ECAPA-TDNN) ---
        self.set_state(SystemState.VERIFYING_SPEAKER, "Verifying biometric voiceprint")
        try:
            test_embedding = self.verifier.extract_embedding(norm_audio, sample_rate=sr)
        except Exception as e:
            # Rule: Application or mathematical inference errors do not count as unauthorized attempts
            reason = f"Voiceprint extraction error: {e}"
            self._log_and_deny("UNKNOWN USER", None, command, 0.0, reason, category="SYSTEM_ERROR")
            self.set_state(SystemState.ERROR, reason)
            return False, {
                "decision": "DENIED",
                "speaker": "UNKNOWN USER",
                "photo_path": None,
                "reason": reason
            }

        all_users = self.user_repo.get_all_users()

        # Compare against all enrolled identities
        is_verified, matched_user_id, sim_score, verif_details = self.verifier.verify_against_enrolled(
            test_embedding,
            all_users,
            threshold=self.similarity_threshold
        )

        matched_user = self.user_repo.get_user_by_id(matched_user_id) if matched_user_id else None

        # --- Stage D: Authorization & Lockout Decision Engine ---

        # Case 1: Speaker Verification Failed (Unknown speaker / impostor)
        if not is_verified or matched_user is None:
            reason = f"Speaker verification failed. Top similarity {sim_score:.3f} < threshold {self.similarity_threshold:.3f}"
            is_now_locked, attempts, rem_sec = self.lockout.record_auth_failure(reason)

            # Security: NEVER reveal nearest enrolled user photo or name on failure!
            self._log_and_deny("UNKNOWN USER", None, command, sim_score, reason, category="SECURITY_ALERT")

            if is_now_locked:
                lockout_msg = f"SECURITY LOCKOUT ACTIVATED: 5 consecutive failures. System locked for {rem_sec:.0f}s."
                self.log_repo.log_security_event("LOCKOUT", "LOCKED", lockout_msg)
                self.set_state(SystemState.SECURITY_LOCKOUT, lockout_msg)
                return False, {
                    "decision": "SECURITY_LOCKOUT",
                    "speaker": "UNKNOWN USER",
                    "photo_path": None,
                    "similarity": sim_score,
                    "command": command,
                    "reason": lockout_msg,
                    "remaining_lockout_seconds": rem_sec
                }

            self.set_state(SystemState.ACCESS_DENIED, reason)
            return False, {
                "decision": "DENIED",
                "speaker": "UNKNOWN USER",
                "photo_path": None,
                "similarity": sim_score,
                "command": command,
                "reason": reason,
                "failed_attempts": attempts
            }

        speaker_name = matched_user.full_name
        student_id = matched_user.student_id

        # Case 2: Speaker matched an enrolled profile, but account is DISABLED
        if not matched_user.is_active:
            reason = f"Account for '{speaker_name}' is DISABLED by administrator."
            is_now_locked, attempts, rem_sec = self.lockout.record_auth_failure(reason)

            # Security: Do not display photograph as authenticated user
            self._log_and_deny(speaker_name, student_id, command, sim_score, reason, user_id=matched_user.user_id, category="SECURITY_ALERT")

            if is_now_locked:
                lockout_msg = f"SECURITY LOCKOUT ACTIVATED: 5 consecutive failures. System locked for {rem_sec:.0f}s."
                self.set_state(SystemState.SECURITY_LOCKOUT, lockout_msg)
                return False, {
                    "decision": "SECURITY_LOCKOUT",
                    "speaker": "UNKNOWN USER (DISABLED)",
                    "photo_path": None,
                    "similarity": sim_score,
                    "command": command,
                    "reason": lockout_msg,
                    "remaining_lockout_seconds": rem_sec
                }

            self.set_state(SystemState.ACCESS_DENIED, reason)
            return False, {
                "decision": "DENIED",
                "speaker": "UNKNOWN USER (DISABLED)",
                "student_id": student_id,
                "photo_path": None,
                "similarity": sim_score,
                "command": command,
                "reason": reason,
                "failed_attempts": attempts
            }

        # Case 3: Valid active speaker, but spoken command is invalid
        if command not in ("OPEN", "OPEN THE DOOR", "CLOSE", "STATUS"):
            # Rule: A recognized user saying an invalid command does NOT count as an attack
            reason = f"Command '{command}' is not a valid door command."
            self._log_and_deny(speaker_name, student_id, command, sim_score, reason, user_id=matched_user.user_id)
            self.set_state(SystemState.ACCESS_DENIED, reason)
            return False, {
                "decision": "DENIED",
                "speaker": speaker_name,
                "student_id": student_id,
                "photo_path": None,
                "similarity": sim_score,
                "command": command,
                "reason": reason
            }

        # Case 4: Complete Authentication & Command Success!
        # Reset consecutive failed attempt counter immediately
        self.lockout.record_auth_success()

        if command in ("OPEN", "OPEN THE DOOR"):
            self.set_state(SystemState.ACCESS_GRANTED, f"Authorized user '{speaker_name}' confirmed. Opening door.")
            self.set_state(SystemState.DOOR_OPENING, "Commanding Arduino UNO")

            success, ack = self.arduino.open_door()
            result_detail = "DOOR_UNLOCKED" if success else f"ARDUINO_FAILED: {ack}"

            self.log_repo.log_attempt(
                speaker_name=speaker_name,
                student_id=student_id,
                user_id=matched_user.user_id,
                command="OPEN",
                similarity_score=sim_score,
                decision="GRANTED",
                arduino_ack=ack,
                event_category="AUTHENTICATION",
                result_detail=result_detail
            )
            self.user_repo.update_last_accessed(matched_user.user_id)

            if success:
                self.set_state(SystemState.DOOR_UNLOCKED, "Door unlocked. Auto-lock armed.")
                return True, {
                    "decision": "GRANTED",
                    "speaker": speaker_name,
                    "student_id": student_id,
                    "user_id": matched_user.user_id,
                    "photo_path": matched_user.photo_path,
                    "command": "OPEN",
                    "similarity": sim_score,
                    "arduino_ack": ack
                }
            else:
                self.set_state(SystemState.ERROR, f"Arduino communication failed: {ack}")
                return False, {
                    "decision": "GRANTED_BUT_ACTUATION_FAILED",
                    "speaker": speaker_name,
                    "student_id": student_id,
                    "photo_path": matched_user.photo_path,
                    "reason": ack
                }

        elif command == "CLOSE":
            self.set_state(SystemState.DOOR_CLOSING, f"Authorized user '{speaker_name}' requested CLOSE.")
            success, ack = self.arduino.close_door()
            result_detail = "DOOR_LOCKED" if success else f"ARDUINO_FAILED: {ack}"

            self.log_repo.log_attempt(
                speaker_name=speaker_name,
                student_id=student_id,
                user_id=matched_user.user_id,
                command="CLOSE",
                similarity_score=sim_score,
                decision="GRANTED",
                arduino_ack=ack,
                event_category="AUTHENTICATION",
                result_detail=result_detail
            )

            self.set_state(SystemState.READY, "Door manually locked by user command.")
            return True, {
                "decision": "GRANTED",
                "speaker": speaker_name,
                "student_id": student_id,
                "user_id": matched_user.user_id,
                "photo_path": matched_user.photo_path,
                "command": "CLOSE",
                "arduino_ack": ack
            }

        elif command == "STATUS":
            success, status_resp = self.arduino.get_status()
            self.set_state(SystemState.READY, f"Door status: {status_resp}")
            return True, {
                "decision": "GRANTED",
                "speaker": speaker_name,
                "student_id": student_id,
                "user_id": matched_user.user_id,
                "photo_path": matched_user.photo_path,
                "command": "STATUS",
                "status": status_resp
            }

        return False, {"decision": "DENIED", "reason": "Unhandled path"}

    def _log_and_deny(
        self,
        speaker_name: str,
        student_id: Optional[str],
        command: str,
        sim_score: float,
        reason: str,
        user_id: Optional[str] = None,
        category: str = "AUTHENTICATION"
    ):
        self.log_repo.log_attempt(
            speaker_name=speaker_name,
            student_id=student_id,
            user_id=user_id,
            command=command,
            similarity_score=sim_score,
            decision="DENIED",
            arduino_ack="NONE",
            event_category=category,
            result_detail=reason
        )
