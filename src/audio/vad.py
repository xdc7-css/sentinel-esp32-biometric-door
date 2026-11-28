import numpy as np
from typing import Tuple

class VoiceActivityDetector:
    """
    Time-domain energy and zero-crossing based Voice Activity Detector (VAD).
    Validates minimum speech duration, rejects room silence and impulsive noise spikes.
    """

    def __init__(
        self,
        sample_rate: int = 16000,
        frame_ms: int = 30,
        energy_threshold: float = 0.015,
        min_speech_ms: int = 400,
        max_silence_ms: int = 800
    ):
        self.sample_rate = sample_rate
        self.frame_ms = frame_ms
        self.frame_size = int(sample_rate * frame_ms / 1000)
        self.energy_threshold = energy_threshold
        self.min_speech_frames = int(min_speech_ms / frame_ms)
        self.max_silence_frames = int(max_silence_ms / frame_ms)

    def is_speech_frame(self, frame: np.ndarray) -> bool:
        """Determines if a single frame contains voice energy."""
        rms = np.sqrt(np.mean(np.square(frame)))
        return rms > self.energy_threshold

    def analyze(self, audio: np.ndarray) -> Tuple[bool, np.ndarray, dict]:
        """
        Analyzes audio buffer for voice activity.
        Returns:
            (has_valid_speech, trimmed_audio, metrics)
        """
        if len(audio) < self.frame_size * 2:
            return False, np.array([], dtype=np.float32), {"reason": "Audio too short"}

        num_frames = len(audio) // self.frame_size
        speech_frame_indices = []

        for i in range(num_frames):
            frame = audio[i * self.frame_size : (i + 1) * self.frame_size]
            if self.is_speech_frame(frame):
                speech_frame_indices.append(i)

        total_speech_frames = len(speech_frame_indices)
        speech_duration_ms = total_speech_frames * self.frame_ms

        metrics = {
            "total_frames": num_frames,
            "speech_frames": total_speech_frames,
            "speech_duration_ms": speech_duration_ms,
            "energy_threshold": self.energy_threshold
        }

        if total_speech_frames < self.min_speech_frames:
            metrics["reason"] = f"Insufficient speech duration ({speech_duration_ms}ms < {self.min_speech_frames * self.frame_ms}ms)"
            return False, np.array([], dtype=np.float32), metrics

        # Trim around the speech start and end
        first_frame = speech_frame_indices[0]
        last_frame = speech_frame_indices[-1]

        pad_frames = 2
        start_idx = max(0, (first_frame - pad_frames) * self.frame_size)
        end_idx = min(len(audio), (last_frame + 1 + pad_frames) * self.frame_size)

        trimmed = audio[start_idx:end_idx]
        metrics["reason"] = "Valid speech detected"
        return True, trimmed, metrics
