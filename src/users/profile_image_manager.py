import json
import logging
import os
import shutil
from pathlib import Path
from typing import Optional, Tuple
import numpy as np

logger = logging.getLogger("ProfileImageManager")

SUPPORTED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}

class ProfileImageManager:
    """
    Manages personal photograph validation, persistence, and filesystem assets
    under data/users/<user_id>/ according to security and data retention rules.
    """

    def __init__(self, base_user_dir: str = "data/users"):
        self.base_dir = Path(base_user_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def get_user_dir(self, user_id: str) -> Path:
        user_dir = self.base_dir / user_id
        user_dir.mkdir(parents=True, exist_ok=True)
        return user_dir

    def validate_image_file(self, file_path: str) -> Tuple[bool, str]:
        """
        Validates image extension and decodability.
        Returns (is_valid, error_or_success_message).
        """
        p = Path(file_path)
        if not p.exists() or not p.is_file():
            return False, "File does not exist."

        ext = p.suffix.lower()
        if ext not in SUPPORTED_EXTENSIONS:
            return False, f"Unsupported format '{ext}'. Allowed: {', '.join(SUPPORTED_EXTENSIONS)}"

        # Validate file integrity with Pillow
        try:
            from PIL import Image
            with Image.open(p) as img:
                img.verify()
            return True, "Valid image file."
        except Exception as e:
            return False, f"Image decoding error: {e}"

    def save_user_photo(self, user_id: str, source_image_path: str) -> Tuple[bool, Optional[str], str]:
        """
        Copies and standardizes the user's personal photograph to
        data/users/<user_id>/profile.jpg.
        """
        valid, msg = self.validate_image_file(source_image_path)
        if not valid:
            return False, None, msg

        user_dir = self.get_user_dir(user_id)
        target_path = user_dir / "profile.jpg"

        try:
            from PIL import Image
            with Image.open(source_image_path) as img:
                # Convert to RGB (in case of RGBA PNG or WEBP) and save as high-quality JPEG
                rgb_img = img.convert("RGB")
                rgb_img.save(target_path, "JPEG", quality=92)

            norm_path = str(target_path).replace("\\", "/")
            logger.info(f"Saved profile photograph for {user_id} at {norm_path}")
            return True, norm_path, "Photo successfully saved."
        except Exception as e:
            logger.error(f"Failed to process and save image: {e}")
            return False, None, f"Failed to save image: {e}"

    def save_user_photo_bytes(self, user_id: str, photo_bytes: bytes, filename: str = "photo.jpg") -> Tuple[bool, Optional[str], str]:
        """
        Processes and standardizes raw photograph bytes into data/users/<user_id>/profile.jpg.
        """
        import io
        user_dir = self.get_user_dir(user_id)
        target_path = user_dir / "profile.jpg"

        try:
            from PIL import Image
            with Image.open(io.BytesIO(photo_bytes)) as img:
                rgb_img = img.convert("RGB")
                rgb_img.save(target_path, "JPEG", quality=92)

            norm_path = str(target_path).replace("\\", "/")
            logger.info(f"Saved profile photograph for {user_id} from bytes at {norm_path}")
            return True, norm_path, "Photo successfully saved."
        except Exception as e:
            logger.error(f"Failed to process and save image bytes: {e}")
            return False, None, f"Failed to save image: {e}"

    def save_user_assets(
        self,
        user_id: str,
        full_name: str,
        student_id: str,
        embedding: np.ndarray,
        source_photo_path: Optional[str] = None
    ) -> Tuple[bool, Optional[str]]:
        """
        Stores profile.jpg, speaker_embeddings.npy, and metadata.json in data/users/<user_id>/.
        """
        user_dir = self.get_user_dir(user_id)

        # 1. Save embeddings
        emb_path = user_dir / "speaker_embeddings.npy"
        np.save(emb_path, embedding.astype(np.float32))

        # 2. Save metadata.json
        meta_path = user_dir / "metadata.json"
        metadata = {
            "user_id": user_id,
            "full_name": full_name,
            "student_id": student_id,
            "embedding_shape": list(embedding.shape),
            "has_photo": bool(source_photo_path)
        }
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(metadata, f, indent=4)

        # 3. Save photo if provided
        final_photo_path = None
        if source_photo_path:
            ok, p_path, _ = self.save_user_photo(user_id, source_photo_path)
            if ok:
                final_photo_path = p_path

        return True, final_photo_path

    def delete_user_assets(self, user_id: str) -> bool:
        """Removes user's storage directory upon profile deletion."""
        user_dir = self.base_dir / user_id
        if user_dir.exists() and user_dir.is_dir():
            try:
                shutil.rmtree(user_dir)
                logger.info(f"Purged local assets directory for {user_id}")
                return True
            except Exception as e:
                logger.error(f"Error purging assets for {user_id}: {e}")
                return False
        return True

    def get_photo_path(self, user_id: str) -> Optional[str]:
        target = self.base_dir / user_id / "profile.jpg"
        if target.exists():
            return str(target).replace("\\", "/")
        return None
