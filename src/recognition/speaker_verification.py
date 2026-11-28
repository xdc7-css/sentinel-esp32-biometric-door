import logging
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import numpy as np

logger = logging.getLogger("SpeakerVerification")

class SpeakerVerificationEngine:
    """
    Speaker Verification and Biometric Identification Engine.
    Uses SpeechBrain ECAPA-TDNN (192-dimensional x-vector/embeddings)
    with cosine similarity matching, multi-sample enrollment aggregation,
    and threshold calibration.
    """

    DEFAULT_THRESHOLD = 0.70  # Calibrated for ECAPA-TDNN cosine similarity

    def __init__(self, model_dir: str = "models/ecapa_tdnn"):
        self.model_dir = Path(model_dir)
        self.model_dir.mkdir(parents=True, exist_ok=True)
        self._classifier = None
        self._torch = None
        self._speechbrain_available = False

        self._initialize_model()

    def _initialize_model(self):
        try:
            import torch
            from speechbrain.inference.speaker import EncoderClassifier
            self._torch = torch

            logger.info("Loading SpeechBrain ECAPA-TDNN model...")
            self._classifier = EncoderClassifier.from_hparams(
                source="speechbrain/spkrec-ecapa-voxceleb",
                savedir=str(self.model_dir),
                run_opts={"device": "cpu"}
            )
            self._speechbrain_available = True
            logger.info("SpeechBrain ECAPA-TDNN loaded successfully.")
        except ImportError:
            logger.warning("torch or speechbrain not available. Operating in acoustic feature fallback mode.")
        except Exception as e:
            logger.warning(f"Could not load ECAPA-TDNN from {self.model_dir}: {e}. Operating in fallback mode.")

    @property
    def is_speechbrain_loaded(self) -> bool:
        return self._speechbrain_available and self._classifier is not None

    def extract_embedding(self, audio: np.ndarray, sample_rate: int = 16000) -> np.ndarray:
        """
        Extracts 192-dimensional normalized speaker embedding.
        Returns:
            np.ndarray of shape (192,), float32, normalized to unit L2 norm.
        """
        if len(audio) < sample_rate * 0.3:
            raise ValueError("Audio utterance is too short for reliable speaker embedding extraction.")

        if self.is_speechbrain_loaded:
            return self._extract_ecapa_tdnn(audio)
        else:
            return self._extract_fallback_acoustic_embedding(audio, sample_rate)

    def _extract_ecapa_tdnn(self, audio: np.ndarray) -> np.ndarray:
        # ECAPA-TDNN expects torch tensor (1, time_samples)
        tensor = self._torch.from_numpy(audio).float().unsqueeze(0)
        with self._torch.no_grad():
            emb_tensor = self._classifier.encode_batch(tensor)
            # Squeeze to shape (192,)
            emb_np = emb_tensor.squeeze().cpu().numpy().astype(np.float32)
        return self.normalize_embedding(emb_np)

    def _extract_fallback_acoustic_embedding(self, audio: np.ndarray, sample_rate: int) -> np.ndarray:
        """
        Deterministic 192-dimensional acoustic spectral representation.
        Extracts normalized power distribution across 192 frequency bands.
        Provides high discrimination between different fundamental frequencies,
        formants, and speaker timbres without artificial empty-bin correlation.
        """
        n_fft = 4096
        fft_vals = np.abs(np.fft.rfft(audio, n=n_fft))
        power = np.square(fft_vals)
        power_sum = np.sum(power)
        if power_sum > 1e-8:
            power /= power_sum

        bins = np.array_split(power, 192)
        band_energies = np.array([np.sum(b) for b in bins], dtype=np.float32)
        return self.normalize_embedding(band_energies)

    @staticmethod
    def normalize_embedding(emb: np.ndarray) -> np.ndarray:
        """Projects embedding onto unit hypersphere (L2 norm = 1.0)."""
        norm = np.linalg.norm(emb)
        if norm > 1e-8:
            return (emb / norm).astype(np.float32)
        return emb.astype(np.float32)

    @staticmethod
    def calculate_cosine_similarity(emb1: np.ndarray, emb2: np.ndarray) -> float:
        """
        Computes cosine similarity between two unit-normalized embeddings.
        Score range: -1.0 to +1.0 (typically 0.0 to 1.0 for valid speakers).
        """
        dot = float(np.dot(emb1, emb2))
        return float(np.clip(dot, -1.0, 1.0))

    def aggregate_enrollment_samples(self, sample_embeddings: List[np.ndarray]) -> Tuple[np.ndarray, float]:
        """
        Aggregates multiple voice samples into a centroid speaker profile.
        Returns:
            (centroid_embedding, mean_intra_speaker_similarity)
        """
        if len(sample_embeddings) < 2:
            raise ValueError("At least 2 samples required for enrollment aggregation.")

        # Calculate pairwise similarities to assess consistency
        sims = []
        for i in range(len(sample_embeddings)):
            for j in range(i + 1, len(sample_embeddings)):
                sims.append(self.calculate_cosine_similarity(sample_embeddings[i], sample_embeddings[j]))

        mean_sim = float(np.mean(sims)) if sims else 1.0

        # Mean vector
        stacked = np.stack(sample_embeddings, axis=0)
        mean_vec = np.mean(stacked, axis=0)
        centroid = self.normalize_embedding(mean_vec)

        return centroid, mean_sim

    def verify_against_enrolled(
        self,
        test_embedding: np.ndarray,
        enrolled_users: list,
        threshold: float = DEFAULT_THRESHOLD
    ) -> Tuple[bool, Optional[str], float, dict]:
        """
        Compares test utterance against all enrolled active users.
        Returns:
            (is_verified, matched_user_id, best_similarity_score, details_dict)
        """
        if not enrolled_users:
            return False, None, 0.0, {"reason": "No enrolled users registered in database"}

        best_score = -1.0
        best_user = None
        scores_by_user = {}

        for user in enrolled_users:
            sim = self.calculate_cosine_similarity(test_embedding, user.embedding)
            scores_by_user[user.full_name] = round(sim, 4)

            if sim > best_score:
                best_score = sim
                best_user = user

        details = {
            "best_score": round(best_score, 4),
            "threshold": threshold,
            "backend": "ecapa_tdnn" if self.is_speechbrain_loaded else "acoustic_fallback",
            "scores_by_user": scores_by_user
        }

        if best_user and best_score >= threshold:
            details["matched_name"] = best_user.full_name
            details["student_id"] = best_user.student_id
            return True, best_user.user_id, best_score, details
        else:
            details["reason"] = f"Top similarity {best_score:.3f} below threshold {threshold:.3f}"
            return False, None, best_score, details

    @staticmethod
    def evaluate_calibration_metrics(
        genuine_scores: List[float],
        impostor_scores: List[float],
        threshold: float
    ) -> Dict[str, float]:
        """
        Calculates biometric decision metrics:
        - False Acceptance Rate (FAR): Impostor score >= threshold
        - False Rejection Rate (FRR): Genuine score < threshold
        """
        far = 0.0
        frr = 0.0

        if impostor_scores:
            false_accepts = sum(1 for s in impostor_scores if s >= threshold)
            far = false_accepts / len(impostor_scores)

        if genuine_scores:
            false_rejects = sum(1 for s in genuine_scores if s < threshold)
            frr = false_rejects / len(genuine_scores)

        return {
            "threshold": threshold,
            "FAR": round(far, 4),
            "FRR": round(frr, 4),
            "genuine_count": len(genuine_scores),
            "impostor_count": len(impostor_scores)
        }
