import datetime
import io
import logging
import pickle
import uuid
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import numpy as np

from backend.app.services.audio_service import AudioService
from src.recognition.speaker_verification import SpeakerVerificationEngine
from src.recognition.speech_recognition import OfflineSpeechRecognizer

logger = logging.getLogger("EnrollmentService")

class SampleSlot:
    """Holds individual voice sample data, raw bytes for audio playback, and extracted embedding."""
    def __init__(self, slot_index: int):
        self.slot_index = slot_index
        self.is_valid = False
        self.status = "PENDING"  # PENDING, RECORDED, VALIDATED, ERROR
        self.raw_audio: Optional[np.ndarray] = None
        self.wav_bytes: Optional[bytes] = None
        self.embedding: Optional[np.ndarray] = None
        self.duration_sec: Optional[float] = None
        self.snr_db: Optional[float] = None
        self.rms_energy: Optional[float] = None
        self.asr_command: Optional[str] = None
        self.asr_confidence: Optional[float] = None
        self.error_message: Optional[str] = None
        self.created_at: Optional[str] = None

    def reset(self):
        self.is_valid = False
        self.status = "PENDING"
        self.raw_audio = None
        self.wav_bytes = None
        self.embedding = None
        self.duration_sec = None
        self.snr_db = None
        self.rms_energy = None
        self.asr_command = None
        self.asr_confidence = None
        self.error_message = None
        self.created_at = None

class EnrollmentSession:
    """Session for enrolling independent voice samples for a candidate user."""
    def __init__(
        self,
        session_id: str,
        full_name: str,
        student_id: str,
        target_samples: int = 5,
        existing_user_id: Optional[str] = None
    ):
        self.session_id = session_id
        self.full_name = full_name.strip()
        self.student_id = student_id.strip()
        self.target_samples = target_samples
        self.existing_user_id = existing_user_id
        self.photo_bytes: Optional[bytes] = None
        self.photo_filename: Optional[str] = None
        self.face_embedding: Optional[np.ndarray] = None
        self.face_sample_count: int = 0
        self.created_at = datetime.datetime.now().isoformat()
        self.slots: Dict[int, SampleSlot] = {
            i: SampleSlot(i) for i in range(1, target_samples + 1)
        }

    @property
    def valid_count(self) -> int:
        return sum(1 for s in self.slots.values() if s.is_valid and s.embedding is not None)

    @property
    def is_complete(self) -> bool:
        return self.valid_count >= self.target_samples

    def get_valid_embeddings(self) -> List[np.ndarray]:
        return [s.embedding for s in self.slots.values() if s.is_valid and s.embedding is not None]

class EnrollmentService:
    """Manages all active enrollment sessions, sample validation, and centroid aggregation."""

    def __init__(
        self,
        verification_engine: SpeakerVerificationEngine,
        speech_recognizer: OfflineSpeechRecognizer
    ):
        self.verifier = verification_engine
        self.recognizer = speech_recognizer
        self._sessions: Dict[str, EnrollmentSession] = {}
        self._session_dir = Path("data/enrollment_sessions")
        self._session_dir.mkdir(parents=True, exist_ok=True)

    def _save_session(self, session: EnrollmentSession):
        try:
            with open(self._session_dir / f"{session.session_id}.pkl", "wb") as f:
                pickle.dump(session, f)
        except Exception as e:
            logger.warning(f"Failed to persist enrollment session {session.session_id}: {e}")

    def create_session(
        self,
        full_name: str,
        student_id: str,
        target_samples: int = 5,
        existing_user_id: Optional[str] = None
    ) -> EnrollmentSession:
        session_id = str(uuid.uuid4())
        session = EnrollmentSession(
            session_id,
            full_name,
            student_id,
            target_samples=max(1, target_samples),
            existing_user_id=existing_user_id
        )
        self._sessions[session_id] = session
        self._save_session(session)
        logger.info(f"Created enrollment session {session_id} for {full_name} ({student_id}) with {target_samples} target samples")
        return session

    def attach_face_template(
        self,
        session_id: str,
        face_embedding: np.ndarray,
        sample_count: int,
    ) -> bool:
        session = self._sessions.get(session_id)
        if not session:
            return False
        session.face_embedding = face_embedding.astype(np.float32)
        session.face_sample_count = int(sample_count)
        self._save_session(session)
        return True

    def get_session(self, session_id: str) -> Optional[EnrollmentSession]:
        if session_id in self._sessions:
            return self._sessions[session_id]
        session_file = self._session_dir / f"{session_id}.pkl"
        if session_file.exists():
            try:
                with open(session_file, "rb") as f:
                    session = pickle.load(f)
                self._sessions[session_id] = session
                return session
            except Exception as e:
                logger.warning(f"Failed to load persisted session {session_id}: {e}")
        return None

    def attach_photo(self, session_id: str, photo_bytes: bytes, filename: str) -> bool:
        session = self.get_session(session_id)
        if not session:
            return False
        session.photo_bytes = photo_bytes
        session.photo_filename = filename
        self._save_session(session)
        return True

    def process_sample_upload(
        self,
        session_id: str,
        slot_index: int,
        raw_audio_bytes: bytes
    ) -> Tuple[bool, str, SampleSlot]:
        """
        Processes and validates an uploaded voice sample for a specific slot.
        Decodes audio, performs multi-stage acoustic checks, runs Vosk ASR,
        extracts speaker embedding, and tests intra-speaker consistency.
        """
        session = self.get_session(session_id)
        if not session:
            raise KeyError("Enrollment session not found or expired.")

        if slot_index < 1:
            raise ValueError("Slot index must be >= 1.")

        if slot_index not in session.slots:
            for idx in range(session.target_samples + 1, slot_index + 1):
                session.slots[idx] = SampleSlot(idx)
            session.target_samples = max(session.target_samples, slot_index)

        slot = session.slots[slot_index]
        slot.status = "RECORDED"

        # 1. Decode arbitrary browser audio format to 16kHz float32
        try:
            audio_raw, orig_sr = AudioService.decode_audio_bytes(raw_audio_bytes)
            audio_16k = AudioService.to_mono_16k(audio_raw, orig_sr)
        except Exception as e:
            slot.status = "ERROR"
            slot.error_message = f"Audio decoding failed: {e}"
            return False, slot.error_message, slot

        # 2. Multi-stage acoustic validation (duration, energy, clipping, VAD, SNR)
        is_valid, msg, metrics = AudioService.validate_audio_sample(
            audio_16k,
            sample_rate=16000,
            min_duration_sec=0.8,
            max_duration_sec=5.5,
            min_rms_energy=0.003,
            min_snr_db=8.0
        )

        slot.duration_sec = metrics.get("duration_sec")
        slot.snr_db = metrics.get("snr_db")
        slot.rms_energy = metrics.get("rms_energy")

        if not is_valid:
            slot.status = "ERROR"
            slot.error_message = msg
            return False, msg, slot

        # 3. Offline Vosk ASR Command Telemetry (Check speech content)
        cmd, conf, details = self.recognizer.recognize(audio_16k, confidence_threshold=0.50)
        slot.asr_command = cmd
        slot.asr_confidence = round(conf, 2)

        # 4. Extract 192-dim speaker embedding
        try:
            emb = self.verifier.extract_embedding(audio_16k, sample_rate=16000)
        except Exception as e:
            slot.status = "ERROR"
            slot.error_message = f"Biometric embedding extraction failed: {e}"
            return False, slot.error_message, slot

        # 5. Intra-speaker consistency check against other valid slots in this session
        existing_embs = [
            s.embedding for s_idx, s in session.slots.items()
            if s_idx != slot_index and s.is_valid and s.embedding is not None
        ]
        if existing_embs:
            sims = [
                self.verifier.calculate_cosine_similarity(emb, prev_emb)
                for prev_emb in existing_embs
            ]
            avg_sim = float(np.mean(sims))
            if avg_sim < 0.45:
                slot.status = "ERROR"
                slot.error_message = f"Sample voice does not match your other samples (similarity: {avg_sim:.2f} < 0.45). Speak naturally."
                return False, slot.error_message, slot

        # 6. Success: Store normalized WAV bytes for browser playback and mark valid
        slot.is_valid = True
        slot.status = "VALIDATED"
        slot.raw_audio = audio_16k
        slot.wav_bytes = AudioService.float_to_wav_bytes(audio_16k, 16000)
        slot.embedding = emb
        slot.error_message = None
        slot.created_at = datetime.datetime.now().isoformat()

        self._save_session(session)
        cur_valid = session.valid_count
        success_msg = f"Sample {slot_index} verified successfully ({cur_valid}/{session.target_samples} completed)."
        return True, success_msg, slot

    def delete_sample(self, session_id: str, slot_index: int) -> bool:
        session = self.get_session(session_id)
        if not session or slot_index not in session.slots:
            return False
        session.slots[slot_index].reset()
        self._save_session(session)
        return True

    def get_sample_wav_bytes(self, session_id: str, slot_index: int) -> Optional[bytes]:
        session = self.get_session(session_id)
        if not session or slot_index not in session.slots:
            return None
        return session.slots[slot_index].wav_bytes

    def finalize_session(
        self,
        session_id: str
    ) -> Tuple[bool, Optional[np.ndarray], float, str]:
        """
        Aggregates all 5 validated sample embeddings into a centroid profile.
        Returns:
            (success, centroid_embedding, mean_consistency_score, report_message)
        """
        session = self.get_session(session_id)
        if not session:
            return False, None, 0.0, "Session not found."

        if not session.is_complete:
            return False, None, 0.0, f"Cannot finalize: {session.valid_count}/{session.target_samples} samples completed."

        embeddings = session.get_valid_embeddings()
        try:
            centroid, mean_consistency = self.verifier.aggregate_enrollment_samples(embeddings)
            report = (
                f"Biometric profile generated successfully from 5 samples. "
                f"Mean consistency: {mean_consistency:.3f}."
            )
            return True, centroid, float(mean_consistency), report
        except Exception as e:
            return False, None, 0.0, f"Failed to aggregate biometric profile: {e}"

    def remove_session(self, session_id: str):
        if session_id in self._sessions:
            del self._sessions[session_id]
        session_file = self._session_dir / f"{session_id}.pkl"
        if session_file.exists():
            try:
                session_file.unlink()
            except Exception:
                pass
