import numpy as np
from scipy import signal
from typing import Tuple

def ensure_mono_16k(audio: np.ndarray, orig_sr: int = 16000) -> Tuple[np.ndarray, int]:
    """
    Ensures the audio array is single-channel float32 at 16,000 Hz.
    """
    if audio.ndim > 1:
        audio = np.mean(audio, axis=1)

    audio = audio.astype(np.float32)

    # Resample to 16000 Hz if necessary
    if orig_sr != 16000 and len(audio) > 0:
        target_len = int(len(audio) * 16000 / orig_sr)
        audio = signal.resample(audio, target_len).astype(np.float32)

    return audio, 16000

def peak_normalize(audio: np.ndarray, target_peak: float = 0.95) -> np.ndarray:
    """Normalizes audio waveform to the specified peak amplitude."""
    max_val = np.max(np.abs(audio))
    if max_val > 1e-6:
        return (audio / max_val * target_peak).astype(np.float32)
    return audio

def calculate_rms(audio: np.ndarray) -> float:
    """Calculates root mean square (energy) of signal."""
    if len(audio) == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(audio))))

def estimate_snr_db(audio: np.ndarray, frame_ms: int = 30, sample_rate: int = 16000) -> float:
    """
    Estimates Signal-to-Noise Ratio (SNR) in dB by comparing the loudest 20%
    energy frames with the quietest 10% (assumed noise floor).
    """
    frame_size = int(sample_rate * frame_ms / 1000)
    if len(audio) < frame_size * 4:
        return 0.0

    num_frames = len(audio) // frame_size
    energies = []
    for i in range(num_frames):
        chunk = audio[i * frame_size : (i + 1) * frame_size]
        rms = calculate_rms(chunk)
        energies.append(rms)

    energies = np.sort(np.array(energies))
    noise_est = np.mean(energies[: max(1, int(len(energies) * 0.10))])
    signal_est = np.mean(energies[int(len(energies) * 0.80) :])

    if noise_est < 1e-6:
        noise_est = 1e-6
    if signal_est < 1e-6:
        return 0.0

    snr = 20.0 * np.log10(signal_est / noise_est)
    return float(max(0.0, snr))

def trim_silence(audio: np.ndarray, threshold: float = 0.015, pad_samples: int = 1600) -> np.ndarray:
    """Trims leading and trailing audio samples below energy threshold."""
    non_silent = np.where(np.abs(audio) > threshold)[0]
    if len(non_silent) == 0:
        return np.array([], dtype=np.float32)

    start = max(0, non_silent[0] - pad_samples)
    end = min(len(audio), non_silent[-1] + pad_samples)
    return audio[start:end]
