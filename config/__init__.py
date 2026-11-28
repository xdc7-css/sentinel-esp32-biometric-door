import json
import os
from pathlib import Path
from typing import Any, Dict

CONFIG_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = CONFIG_DIR.parent
DEFAULT_SETTINGS_FILE = CONFIG_DIR / "settings.json"

class ConfigManager:
    """Manages application settings with persistent JSON storage."""
    _instance = None

    def __new__(cls, config_path: str = None):
        if cls._instance is None:
            cls._instance = super(ConfigManager, cls).__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self, config_path: str = None):
        if self._initialized:
            return
        self.config_path = Path(config_path) if config_path else DEFAULT_SETTINGS_FILE
        self._data: Dict[str, Any] = {}
        self.load()
        self._initialized = True

    def load(self) -> Dict[str, Any]:
        if self.config_path.exists():
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    self._data = json.load(f)
            except Exception as e:
                print(f"[ConfigManager] Error reading {self.config_path}: {e}")
                self._data = self._get_fallback_defaults()
        else:
            self._data = self._get_fallback_defaults()
            self.save()
        return self._data

    def save(self) -> None:
        try:
            self.config_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.config_path, "w", encoding="utf-8") as f:
                json.dump(self._data, f, indent=4)
        except Exception as e:
            print(f"[ConfigManager] Error saving {self.config_path}: {e}")

    def get(self, section: str, key: str = None, default: Any = None) -> Any:
        sec = self._data.get(section, {})
        if key is None:
            return sec
        return sec.get(key, default)

    def set(self, section: str, key: str, value: Any) -> None:
        if section not in self._data:
            self._data[section] = {}
        self._data[section][key] = value

    def _get_fallback_defaults(self) -> Dict[str, Any]:
        return {
            "hardware": {
                "com_port": "AUTO",
                "baud_rate": 115200,
                "timeout_seconds": 2.0,
                "auto_reconnect": True,
                "reconnect_interval_seconds": 3.0,
                "servo_locked_angle": 10,
                "servo_unlocked_angle": 90,
                "auto_lock_duration_ms": 5000,
                "use_mock_when_disconnected": True
            },
            "audio": {
                "device_index": None,
                "sample_rate": 16000,
                "channels": 1,
                "chunk_duration_ms": 30,
                "record_seconds": 3.0,
                "vad_energy_threshold": 0.015,
                "vad_min_speech_duration_ms": 400,
                "vad_max_silence_duration_ms": 800
            },
            "recognition": {
                "vosk_model_path": "models/vosk/vosk-model-small-en-us-0.15",
                "ecapa_model_dir": "models/ecapa_tdnn",
                "face_model_dir": "models/face",
                "similarity_threshold": 0.70,
                "confidence_threshold": 0.60,
                "face_similarity_threshold": 0.42,
                "valid_commands": ["OPEN THE DOOR", "OPEN", "CLOSE", "STATUS"]
            },
            "security": {
                "auth_mode": "VOICE_ONLY",
                "face_enabled": True,
                "voice_enabled": True,
                "liveness_required": True,
                "liveness_challenge_mode": "PASSIVE_AND_MOTION",
                "voice_anti_replay_enabled": True,
                "voice_challenge_phrase": "OPEN THE DOOR",
                "max_attempts": 5,
                "lockout_duration_seconds": 30.0,
                "auth_session_timeout_seconds": 60,
                "preferred_camera_id": "",
                "preferred_mic_id": "",
                "admin_pin_enabled": False,
                "admin_pin_hash": ""
            },
            "enrollment": {
                "samples_required": 5,
                "min_duration_seconds": 1.2,
                "max_duration_seconds": 4.5,
                "min_snr_db": 10.0
            },
            "database": {
                "db_path": "data/voice_door.db"
            }
        }
