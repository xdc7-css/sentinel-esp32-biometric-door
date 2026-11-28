import hashlib
import logging
import os
from pathlib import Path
from typing import Optional
import numpy as np

logger = logging.getLogger("BiometricCrypto")

ENCRYPTED_HEADER = b"FERNETv1:"

class BiometricCipher:
    """
    Encrypts and decrypts sensitive biometric embeddings (face & voice vectors)
    at rest using AES-128-CBC + HMAC-SHA256 (Fernet).
    Maintains transparent read compatibility with legacy raw float32 blobs.
    """

    def __init__(self, key_path: str = "config/.biometric_key"):
        self.key_path = Path(key_path)
        self._fernet = None
        self._initialize_cipher()

    def _initialize_cipher(self):
        try:
            from cryptography.fernet import Fernet
            self.key_path.parent.mkdir(parents=True, exist_ok=True)
            if self.key_path.exists():
                key = self.key_path.read_bytes().strip()
            else:
                key = Fernet.generate_key()
                self.key_path.write_bytes(key)
                try:
                    os.chmod(self.key_path, 0o600)
                except Exception:
                    pass
            self._fernet = Fernet(key)
        except Exception as e:
            logger.warning(f"Biometric encryption unavailable ({e}); storing raw blobs.")
            self._fernet = None

    @property
    def is_encryption_active(self) -> bool:
        return self._fernet is not None

    def encrypt_embedding(self, emb: Optional[np.ndarray]) -> bytes:
        if emb is None or emb.size == 0:
            return b""
        raw = emb.astype(np.float32).tobytes()
        if self._fernet is None:
            return raw
        token = self._fernet.encrypt(raw)
        return ENCRYPTED_HEADER + token

    def decrypt_embedding(self, blob: Optional[bytes]) -> Optional[np.ndarray]:
        if not blob:
            return None
        if blob.startswith(ENCRYPTED_HEADER):
            if self._fernet is None:
                raise RuntimeError("Encrypted biometric blob encountered, but cipher is unavailable.")
            raw = self._fernet.decrypt(blob[len(ENCRYPTED_HEADER):])
            return np.frombuffer(raw, dtype=np.float32).copy()
        # Legacy unencrypted float32 embedding
        return np.frombuffer(blob, dtype=np.float32).copy()

    @staticmethod
    def hash_pin(pin: str) -> str:
        return hashlib.sha256(f"SENTINEL_ADMIN::{pin}".encode("utf-8")).hexdigest()
