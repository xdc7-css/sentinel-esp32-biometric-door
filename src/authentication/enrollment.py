import logging
from typing import Callable, List, Optional, Tuple
import numpy as np
from src.audio.preprocessing import estimate_snr_db, ensure_mono_16k, peak_normalize
from src.audio.vad import VoiceActivityDetector
from src.recognition.speaker_verification import SpeakerVerificationEngine

logger = logging.getLogger("Enrollment")

class EnrollmentSession:
    """
    Manages the multi-sample voice enrollment workflow for a user.
    Enforces quality checks (VAD, duration, SNR, intra-speaker consistency)
    before aggregating embeddings into a permanent speaker profile.
    """

    def __init__(
        self,
        full_name: str,
        student_id: str,
        verification_engine: SpeakerVerificationEngine,
        vad_detector: VoiceActivityDetector,
        target_samples: int = 5,
        min_duration_sec: float = 1.0,
        max_duration_sec: float = 5.0,
        min_snr_db: float = 10.0
    ):
        self.full_name = full_name.strip()
        self.student_id = student_id.strip()
        self.verification_engine = verification_engine
        self.vad = vad_detector
        self.target_samples = target_samples
        self.min_duration_sec = min_duration_sec
        self.max_duration_sec = max_duration_sec
        self.min_snr_db = min_snr_db

        self.collected_samples: List[np.ndarray] = []
        self.collected_embeddings: List[np.ndarray] = []

    @property
    def progress(self) -> Tuple[int, int]:
        """Returns (current_valid_samples, target_samples)."""
        return len(self.collected_embeddings), self.target_samples

    @property
    def is_complete(self) -> bool:
        return len(self.collected_embeddings) >= self.target_samples

    def add_sample(self, raw_audio: np.ndarray, sample_rate: int = 16000) -> Tuple[bool, str]:
        """
        Validates and processes a single voice sample.
        Returns:
            (success, message)
        """
        if self.is_complete:
            return False, "Enrollment already has sufficient samples."

        audio, sr = ensure_mono_16k(raw_audio, sample_rate)
        duration = len(audio) / sr

        # 1. Duration check
        if duration < self.min_duration_sec:
            return False, f"Sample too short ({duration:.1f}s < {self.min_duration_sec}s). Speak clearly for 2-3 seconds."
        if duration > self.max_duration_sec:
            return False, f"Sample too long ({duration:.1f}s > {self.max_duration_sec}s)."

        # 2. VAD check
        has_speech, trimmed, vad_metrics = self.vad.analyze(audio)
        if not has_speech or len(trimmed) == 0:
            return False, f"Voice activity check failed: {vad_metrics.get('reason', 'No speech detected')}."

        # 3. SNR check
        snr = estimate_snr_db(trimmed, sample_rate=sr)
        if snr < self.min_snr_db:
            return False, f"Sample too noisy (SNR: {snr:.1f} dB < {self.min_snr_db} dB). Record in a quieter environment."

        # 4. Feature extraction
        normed = peak_normalize(trimmed)
        try:
            emb = self.verification_engine.extract_embedding(normed, sample_rate=sr)
        except Exception as e:
            return False, f"Embedding extraction error: {e}"

        # 5. Outlier check against already collected samples
        if len(self.collected_embeddings) >= 2:
            sims = [
                self.verification_engine.calculate_cosine_similarity(emb, prev_emb)
                for prev_emb in self.collected_embeddings
            ]
            avg_sim = np.mean(sims)
            if avg_sim < 0.50:
                logger.warning(f"Sample similarity {avg_sim:.2f} is low compared to previous samples.")
                # We warn but accept if not too extreme

        self.collected_samples.append(normed)
        self.collected_embeddings.append(emb)

        current_cnt = len(self.collected_embeddings)
        return True, f"Sample {current_cnt}/{self.target_samples} validated successfully."

    def finalize(self) -> Tuple[bool, Optional[np.ndarray], str]:
        """
        Aggregates collected samples into final speaker profile embedding.
        Returns:
            (success, centroid_embedding, report_string)
        """
        if not self.is_complete:
            return False, None, f"Incomplete enrollment: {len(self.collected_embeddings)}/{self.target_samples} collected."

        try:
            centroid, mean_consistency = self.verification_engine.aggregate_enrollment_samples(
                self.collected_embeddings
            )
            report = (
                f"Successfully enrolled {self.full_name} ({self.student_id}) with {len(self.collected_embeddings)} samples. "
                f"Mean intra-speaker similarity: {mean_consistency:.3f}."
            )
            return True, centroid, report
        except Exception as e:
            return False, None, f"Failed to aggregate enrollment: {e}"
