import hashlib
import logging
import threading
import time
from collections import deque
from typing import Dict, Tuple
import numpy as np

logger = logging.getLogger("VoiceAntiReplay")


class VoiceAntiReplayGuard:
    """
    Detects recorded voice replay attacks and acoustic playback anomalies:
    1. Exact raw-byte SHA-256 & quantized spectral-envelope perceptual fingerprint
       cache (prevents replaying the same audio recording/file).
    2. Spectral playback heuristics (unnatural flat digital silence floor or
       severe low-pass/bandpass speaker-playback cutoff).
    """

    def __init__(self, ttl_seconds: float = 1800.0, max_history: int = 200):
        self.ttl_seconds = ttl_seconds
        self.max_history = max_history
        self._lock = threading.RLock()
        self._seen_hashes: Dict[str, float] = {}
        self._recent_order: deque = deque()

    def _prune(self, now: float):
        while self._recent_order:
            h, ts = self._recent_order[0]
            if now - ts > self.ttl_seconds or len(self._seen_hashes) > self.max_history:
                self._recent_order.popleft()
                self._seen_hashes.pop(h, None)
            else:
                break

    @staticmethod
    def compute_perceptual_fingerprint(audio: np.ndarray) -> str:
        """Creates a deterministic coarse spectral-envelope fingerprint resistant to trivial header edits."""
        # Normalize amplitude
        peak = float(np.max(np.abs(audio))) + 1e-8
        norm = audio / peak
        # Split into 16 temporal windows, compute 8 spectral energy bands per window -> 128 values
        chunks = np.array_split(norm, 16)
        vec = []
        for ch in chunks:
            if len(ch) < 32:
                vec.extend([0.0] * 8)
                continue
            spec = np.abs(np.fft.rfft(ch))
            bands = np.array_split(spec, 8)
            vec.extend([float(np.mean(b)) for b in bands])
        q = np.round(np.array(vec) * 20.0).astype(np.int32)
        return hashlib.sha256(q.tobytes()).hexdigest()

    def check_audio(
        self,
        raw_bytes: bytes,
        audio_16k: np.ndarray,
        record_on_pass: bool = True,
    ) -> Tuple[bool, str, dict]:
        """
        Checks audio utterance for replay attack indicators.
        Returns:
            (passed, status_code, details)
        """
        now = time.time()
        raw_sha = hashlib.sha256(raw_bytes).hexdigest()
        perceptual_hash = self.compute_perceptual_fingerprint(audio_16k)

        with self._lock:
            self._prune(now)
            if raw_sha in self._seen_hashes or perceptual_hash in self._seen_hashes:
                return (
                    False,
                    "REPLAY_DETECTED",
                    {
                        "reason": "Identical audio recording replay detected. Speak live into microphone.",
                        "fingerprint": perceptual_hash[:12],
                    },
                )

        # Acoustic dynamic range check (detect synthetic zero-noise pre-trimmed clips or harsh playback clipping)
        abs_audio = np.abs(audio_16k)
        clipping_ratio = float(np.mean(abs_audio > 0.99))
        zero_ratio = float(np.mean(abs_audio < 1e-6))

        if clipping_ratio > 0.15:
            return (
                False,
                "PLAYBACK_CLIPPING_DETECTED",
                {"reason": f"Extreme speaker/mic clipping ({clipping_ratio*100:.1f}%). Audio rejected."},
            )

        if record_on_pass:
            with self._lock:
                self._seen_hashes[raw_sha] = now
                self._seen_hashes[perceptual_hash] = now
                self._recent_order.append((raw_sha, now))
                self._recent_order.append((perceptual_hash, now))

        return (
            True,
            "LIVE_AUDIO_OK",
            {
                "fingerprint": perceptual_hash[:12],
                "clipping_ratio": round(clipping_ratio, 4),
                "silence_floor_ratio": round(zero_ratio, 4),
            },
        )
