import logging
import queue
import threading
import time
from typing import Dict, List, Optional, Tuple
import numpy as np

logger = logging.getLogger("AudioRecorder")

class AudioRecorder:
    """
    Microphone recording engine using SoundDevice with fallback simulation.
    Captures 16,000 Hz, 1-channel, 32-bit float audio suitable for
    SpeechBrain ECAPA-TDNN and Vosk speech recognition.
    """

    def __init__(
        self,
        sample_rate: int = 16000,
        channels: int = 1,
        device_index: Optional[int] = None
    ):
        self.sample_rate = sample_rate
        self.channels = channels
        self.device_index = device_index
        self._sounddevice_available = False

        self._check_sounddevice()

    def _check_sounddevice(self):
        try:
            import sounddevice as sd
            self._sd = sd
            self._sounddevice_available = True
            logger.info("sounddevice library loaded successfully.")
        except Exception as e:
            self._sd = None
            self._sounddevice_available = False
            logger.warning(f"sounddevice unavailable ({e}). Fallback simulator active.")

    @property
    def is_hardware_available(self) -> bool:
        return self._sounddevice_available

    def list_devices(self) -> List[Dict[str, any]]:
        """Returns list of available audio input devices."""
        if not self._sounddevice_available:
            return [{"index": -1, "name": "Simulated Microphone (Hardware not detected)", "channels": 1}]

        devices = []
        try:
            raw_devices = self._sd.query_devices()
            for idx, dev in enumerate(raw_devices):
                if dev.get("max_input_channels", 0) > 0:
                    devices.append({
                        "index": idx,
                        "name": dev.get("name", f"Microphone {idx}"),
                        "channels": dev.get("max_input_channels", 1),
                        "default_sr": dev.get("default_samplerate", 16000)
                    })
        except Exception as e:
            logger.error(f"Failed to query devices: {e}")
            return [{"index": -1, "name": "Simulated Microphone (Query error)", "channels": 1}]

        if not devices:
            devices.append({"index": -1, "name": "Simulated Microphone (No input devices found)", "channels": 1})

        return devices

    def record_seconds(self, duration_sec: float = 3.0) -> np.ndarray:
        """
        Synchronously records audio from microphone for `duration_sec`.
        Returns numpy 1D float32 array normalized between -1.0 and 1.0.
        """
        num_samples = int(duration_sec * self.sample_rate)

        if self._sounddevice_available and self.device_index != -1:
            try:
                logger.info(f"Recording {duration_sec}s from device {self.device_index}...")
                recording = self._sd.rec(
                    num_samples,
                    samplerate=self.sample_rate,
                    channels=self.channels,
                    dtype="float32",
                    device=self.device_index
                )
                self._sd.wait()
                audio = recording.flatten()
                return audio
            except Exception as e:
                logger.warning(f"Microphone recording failed ({e}). Falling back to simulated audio.")

        # Fallback synthetic audio generator for offline/headless test runs
        return self._generate_simulated_speech(duration_sec)

    def _generate_simulated_speech(self, duration_sec: float) -> np.ndarray:
        """Generates synthetic speech-like harmonic bursts for headless testing."""
        t = np.linspace(0, duration_sec, int(duration_sec * self.sample_rate), endpoint=False)
        # 150 Hz base pitch with formants at 500, 1500, 2500 Hz
        signal = 0.4 * np.sin(2 * np.pi * 150 * t) + \
                 0.25 * np.sin(2 * np.pi * 500 * t) + \
                 0.15 * np.sin(2 * np.pi * 1500 * t)
        # Envelope window (speech active from 0.5s to 2.5s)
        envelope = np.zeros_like(t)
        speech_start = int(0.5 * self.sample_rate)
        speech_end = min(len(t), int(2.5 * self.sample_rate))
        envelope[speech_start:speech_end] = np.hanning(speech_end - speech_start)
        # Add slight background room noise
        noise = np.random.normal(0, 0.003, size=len(t))
        return (signal * envelope + noise).astype(np.float32)

    @staticmethod
    def float_to_pcm16(audio: np.ndarray) -> bytes:
        """Converts float32 audio [-1.0, 1.0] to 16-bit signed PCM byte string (Vosk format)."""
        clamped = np.clip(audio, -1.0, 1.0)
        pcm = (clamped * 32767.0).astype(np.int16)
        return pcm.tobytes()
