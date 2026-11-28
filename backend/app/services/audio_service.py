import io
import logging
import wave
from typing import Dict, Optional, Tuple
import numpy as np
import soundfile as sf
from scipy import signal

from src.audio.preprocessing import calculate_rms, estimate_snr_db, peak_normalize
from src.audio.vad import VoiceActivityDetector

logger = logging.getLogger("AudioService")

class AudioService:
    """
    Robust Audio Preprocessing, Format Normalization, and Multi-Stage Validation Service.
    Converts arbitrary browser audio uploads (WAV, WebM, OGG, FLAC) into standard
    16,000 Hz, 1-channel, 32-bit float audio arrays for ASR and Biometric extraction.
    """

    TARGET_SAMPLE_RATE = 16000

    @staticmethod
    def decode_audio_bytes(raw_bytes: bytes) -> Tuple[np.ndarray, int]:
        """
        Decodes raw audio bytes into a 1D float32 numpy array and its original sample rate.
        Supports standard RIFF WAV, WebM/Opus, OGG, and FLAC containers.
        """
        if not raw_bytes or len(raw_bytes) < 44:
            raise ValueError("Audio buffer is empty or corrupted (less than minimum header size).")

        # 1. Primary decoder via soundfile (supports multi-format libsndfile)
        try:
            with io.BytesIO(raw_bytes) as bio:
                audio, orig_sr = sf.read(bio, dtype="float32", always_2d=False)
                if audio.ndim > 1:
                    audio = np.mean(audio, axis=1)
                return audio.astype(np.float32), orig_sr
        except Exception as sf_err:
            logger.debug(f"soundfile failed to decode audio ({sf_err}), trying standard wave module...")

        # 2. Fallback for standard PCM WAV
        try:
            with io.BytesIO(raw_bytes) as bio:
                with wave.open(bio, "rb") as wf:
                    orig_sr = wf.getframerate()
                    n_channels = wf.getnchannels()
                    sampwidth = wf.getsampwidth()
                    n_frames = wf.getnframes()
                    raw_frames = wf.readframes(n_frames)

                    if sampwidth == 2:
                        data = np.frombuffer(raw_frames, dtype=np.int16).astype(np.float32) / 32768.0
                    elif sampwidth == 4:
                        data = np.frombuffer(raw_frames, dtype=np.int32).astype(np.float32) / 2147483648.0
                    elif sampwidth == 1:
                        data = (np.frombuffer(raw_frames, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
                    else:
                        raise ValueError(f"Unsupported sample width: {sampwidth} bytes")

                    if n_channels > 1:
                        data = data.reshape(-1, n_channels)
                        data = np.mean(data, axis=1)

                    return data.astype(np.float32), orig_sr
        except Exception as wave_err:
            raise ValueError(f"Could not decode audio stream: {wave_err}")

    @classmethod
    def to_mono_16k(cls, audio: np.ndarray, orig_sr: int) -> np.ndarray:
        """
        Resamples and normalizes arbitrary audio array to 16,000 Hz mono float32.
        """
        if audio.ndim > 1:
            audio = np.mean(audio, axis=1)

        audio = audio.astype(np.float32)

        if orig_sr != cls.TARGET_SAMPLE_RATE and len(audio) > 0:
            target_length = int(round(len(audio) * cls.TARGET_SAMPLE_RATE / orig_sr))
            audio = signal.resample(audio, target_length).astype(np.float32)

        return audio

    @classmethod
    def float_to_wav_bytes(cls, audio: np.ndarray, sample_rate: int = 16000) -> bytes:
        """
        Encodes float32 array into standard 16-bit PCM WAV bytes for browser playback.
        """
        # Ensure within [-1.0, 1.0]
        clipped = np.clip(audio, -1.0, 1.0)
        pcm16 = (clipped * 32767.0).astype(np.int16)

        bio = io.BytesIO()
        with wave.open(bio, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(pcm16.tobytes())

        return bio.getvalue()

    @classmethod
    def validate_audio_sample(
        cls,
        audio: np.ndarray,
        sample_rate: int = 16000,
        min_duration_sec: float = 0.8,
        max_duration_sec: float = 6.0,
        min_rms_energy: float = 0.003,
        min_snr_db: float = 8.0,
        energy_threshold: float = 0.008,
        min_speech_ms: int = 250
    ) -> Tuple[bool, str, Dict[str, any]]:
        """
        Comprehensive multi-stage validation check for an audio utterance.
        Returns:
            (is_valid, status_message, metrics_dict)
        """
        duration = len(audio) / sample_rate
        rms = calculate_rms(audio)
        peak = float(np.max(np.abs(audio))) if len(audio) > 0 else 0.0

        # Check clipping (percentage of samples at or near peak)
        clipped_samples = int(np.sum(np.abs(audio) >= 0.99))
        clipping_ratio = clipped_samples / max(1, len(audio))

        metrics = {
            "duration_sec": round(duration, 2),
            "rms_energy": round(rms, 6),
            "peak_amplitude": round(peak, 4),
            "clipping_ratio": round(clipping_ratio, 4),
            "is_clipped": clipping_ratio > 0.05
        }

        # 1. Duration check
        if duration < min_duration_sec:
            msg = f"Audio is too short ({duration:.1f}s < {min_duration_sec}s). Speak clearly for 2-3 seconds."
            metrics["reason"] = "DURATION_TOO_SHORT"
            return False, msg, metrics

        if duration > max_duration_sec:
            msg = f"Audio exceeds maximum duration ({duration:.1f}s > {max_duration_sec}s)."
            metrics["reason"] = "DURATION_TOO_LONG"
            return False, msg, metrics

        # 2. Silence / Energy check
        if rms < min_rms_energy or peak < 0.01:
            msg = "Recording is silent or microphone volume is too low. Please check microphone permissions and speak up."
            metrics["reason"] = "AUDIO_SILENT"
            return False, msg, metrics

        # 3. Excessive clipping check
        if clipping_ratio > 0.05:
            msg = "Audio is distorted/clipped. Please lower your microphone input level."
            metrics["reason"] = "AUDIO_CLIPPED"
            return False, msg, metrics

        # 4. Voice Activity Detection (VAD)
        vad = VoiceActivityDetector(
            sample_rate=sample_rate,
            energy_threshold=energy_threshold,
            min_speech_ms=min_speech_ms
        )
        has_speech, trimmed, vad_metrics = vad.analyze(audio)
        metrics["vad_metrics"] = vad_metrics

        if not has_speech or len(trimmed) == 0:
            msg = f"No distinct voice activity detected. Please enunciate the word 'OPEN'."
            metrics["reason"] = "NO_VOICE_ACTIVITY"
            return False, msg, metrics

        # 5. Signal-to-Noise Ratio (SNR)
        snr = estimate_snr_db(trimmed, sample_rate=sample_rate)
        metrics["snr_db"] = round(snr, 1)

        if snr < min_snr_db:
            msg = f"Background noise too high (SNR: {snr:.1f} dB < {min_snr_db} dB). Record in a quieter space."
            metrics["reason"] = "LOW_SNR"
            return False, msg, metrics

        metrics["reason"] = "VALID_SPEECH"
        return True, "Audio sample successfully passed all physical and acoustic validations.", metrics
