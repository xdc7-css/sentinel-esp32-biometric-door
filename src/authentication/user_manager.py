import logging
import uuid
from typing import List, Optional, Tuple
import numpy as np
from src.database.user_repository import User, UserRepository
from src.users.profile_image_manager import ProfileImageManager

logger = logging.getLogger("UserManager")

class UserManager:
    """
    Administrative management service for user profiles,
    photographs, status controls (ACTIVE/DISABLED), voice re-enrollment, and deletions.
    """

    def __init__(self, user_repo: UserRepository, image_manager: Optional[ProfileImageManager] = None):
        self.repo = user_repo
        self.image_manager = image_manager or ProfileImageManager()

    def register_user(
        self,
        full_name: str,
        student_id: str,
        embedding: Optional[np.ndarray] = None,
        sample_count: int = 5,
        photo_source_path: Optional[str] = None,
        photo_bytes: Optional[bytes] = None,
        photo_filename: Optional[str] = None,
        face_embedding: Optional[np.ndarray] = None,
        face_sample_count: int = 0,
    ) -> Tuple[bool, Optional[User], str]:
        """Registers a newly enrolled user profile with voice and/or face biometrics and portrait photo."""
        existing = self.repo.get_user_by_student_id(student_id)
        if existing:
            return False, None, f"A user with Student ID '{student_id}' is already registered ({existing.full_name})."

        user_id = str(uuid.uuid4())
        final_photo_path = None

        try:
            if embedding is not None:
                _, final_photo_path = self.image_manager.save_user_assets(
                    user_id=user_id,
                    full_name=full_name.strip(),
                    student_id=student_id.strip(),
                    embedding=embedding,
                    source_photo_path=photo_source_path
                )
            if not final_photo_path and photo_bytes:
                ok, p_path, _ = self.image_manager.save_user_photo_bytes(
                    user_id=user_id,
                    photo_bytes=photo_bytes,
                    filename=photo_filename or "photo.jpg"
                )
                if ok:
                    final_photo_path = p_path
        except Exception as e:
            logger.warning(f"Error saving user filesystem assets: {e}")

        try:
            user = self.repo.add_user(
                full_name=full_name,
                student_id=student_id,
                embedding=embedding,
                sample_count=sample_count if embedding is not None else 0,
                photo_path=final_photo_path,
                user_id=user_id,
                face_embedding=face_embedding,
                face_sample_count=face_sample_count,
            )
            return True, user, f"User {user.full_name} successfully registered."
        except Exception as e:
            logger.error(f"Failed to register user: {e}")
            self.image_manager.delete_user_assets(user_id)
            return False, None, f"Database error: {e}"

    def list_all_users(self) -> List[User]:
        return self.repo.get_all_users()

    def list_active_users(self) -> List[User]:
        return self.repo.get_active_users()

    def get_user_by_id(self, user_id: str) -> Optional[User]:
        return self.repo.get_user_by_id(user_id)

    def disable_user(self, user_id: str) -> bool:
        return self.repo.set_user_status(user_id, "DISABLED")

    def enable_user(self, user_id: str) -> bool:
        return self.repo.set_user_status(user_id, "ACTIVE")

    def toggle_user_status(self, user_id: str) -> Tuple[bool, str]:
        user = self.repo.get_user_by_id(user_id)
        if not user:
            return False, "User not found."
        new_status = "DISABLED" if user.status == "ACTIVE" else "ACTIVE"
        success = self.repo.set_user_status(user_id, new_status)
        return success, new_status

    def change_user_photo(self, user_id: str, new_source_path: str) -> Tuple[bool, Optional[str], str]:
        """Updates user's profile photo in filesystem and SQLite."""
        user = self.repo.get_user_by_id(user_id)
        if not user:
            return False, None, "User not found."

        ok, target_path, msg = self.image_manager.save_user_photo(user_id, new_source_path)
        if ok and target_path:
            self.repo.update_user_photo(user_id, target_path)
            return True, target_path, "Photo updated successfully."
        return False, None, msg

    def update_user_photo(self, user_id: str, photo_bytes: bytes, filename: str = "photo.jpg") -> Tuple[bool, Optional[str]]:
        user = self.repo.get_user_by_id(user_id)
        if not user:
            return False, None

        ok, target_path, _ = self.image_manager.save_user_photo_bytes(user_id, photo_bytes, filename)
        if ok and target_path:
            self.repo.update_user_photo(user_id, target_path)
            return True, target_path
        return False, None

    def delete_user(self, user_id: str) -> bool:
        # 1. Clean up local filesystem assets
        self.image_manager.delete_user_assets(user_id)
        # 2. Delete database record
        return self.repo.delete_user(user_id)

    def update_user_details(self, user_id: str, full_name: str, student_id: str) -> bool:
        return self.repo.update_user_details(user_id, full_name, student_id)

    def enroll_face(self, user_id: str, face_embedding: np.ndarray, face_sample_count: int = 1) -> bool:
        return self.repo.enroll_face(user_id, face_embedding, face_sample_count)

    def delete_face_biometrics(self, user_id: str) -> bool:
        return self.repo.delete_face_biometrics(user_id)

    def delete_voice_biometrics(self, user_id: str) -> bool:
        ok = self.repo.delete_voice_biometrics(user_id)
        if ok:
            try:
                emb_path = self.image_manager.get_user_dir(user_id) / "speaker_embeddings.npy"
                if emb_path.exists():
                    emb_path.unlink()
            except Exception:
                pass
        return ok

    def re_enroll_user(self, user_id: str, new_embedding: np.ndarray, sample_count: int = 5) -> bool:
        ok = self.repo.re_enroll_voice(user_id, new_embedding, sample_count)
        if ok:
            # Update embeddings.npy
            user = self.repo.get_user_by_id(user_id)
            if user:
                self.image_manager.save_user_assets(
                    user_id=user_id,
                    full_name=user.full_name,
                    student_id=user.student_id,
                    embedding=new_embedding,
                    source_photo_path=None
                )
        return ok
