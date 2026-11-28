import uuid
from datetime import datetime
from typing import Dict, List, Optional
import numpy as np
from src.database.database import DatabaseManager
from src.security.biometric_crypto import BiometricCipher


class User:
    def __init__(
        self,
        user_id: str,
        full_name: str,
        student_id: str,
        status: str,
        embedding: Optional[np.ndarray],
        sample_count: int,
        enrolled_at: str,
        photo_path: Optional[str] = None,
        last_accessed_at: Optional[str] = None,
        face_embedding: Optional[np.ndarray] = None,
        face_sample_count: int = 0,
        face_enrolled_at: Optional[str] = None,
    ):
        self.user_id = user_id
        self.full_name = full_name
        self.student_id = student_id
        self.status = status
        self.embedding = embedding
        self.sample_count = sample_count
        self.enrolled_at = enrolled_at
        self.photo_path = photo_path
        self.last_accessed_at = last_accessed_at
        self.face_embedding = face_embedding
        self.face_sample_count = face_sample_count
        self.face_enrolled_at = face_enrolled_at

    @property
    def is_active(self) -> bool:
        return self.status == "ACTIVE"

    @property
    def has_voice(self) -> bool:
        return self.embedding is not None and self.sample_count > 0

    @property
    def has_face(self) -> bool:
        return self.face_embedding is not None and self.face_sample_count > 0


class UserRepository:
    """Data Access Object for User Profiles, Photographs, Encrypted Face & Voice Embeddings."""

    def __init__(self, db_manager: DatabaseManager, cipher: Optional[BiometricCipher] = None):
        self.db = db_manager
        self.cipher = cipher or BiometricCipher()

    def _serialize_embedding(self, emb: Optional[np.ndarray]) -> bytes:
        return self.cipher.encrypt_embedding(emb)

    def _deserialize_embedding(self, blob: Optional[bytes]) -> Optional[np.ndarray]:
        return self.cipher.decrypt_embedding(blob)

    def add_user(
        self,
        full_name: str,
        student_id: str,
        embedding: Optional[np.ndarray],
        sample_count: int = 5,
        photo_path: Optional[str] = None,
        user_id: Optional[str] = None,
        face_embedding: Optional[np.ndarray] = None,
        face_sample_count: int = 0,
    ) -> User:
        user_id = user_id or str(uuid.uuid4())
        now = datetime.now().isoformat()
        emb_blob = self._serialize_embedding(embedding)
        face_blob = self._serialize_embedding(face_embedding) if face_embedding is not None else None
        face_ts = now if face_embedding is not None else None

        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO users (
                    user_id, full_name, student_id, status, embedding_blob, sample_count,
                    photo_path, enrolled_at, face_embedding_blob, face_sample_count, face_enrolled_at
                )
                VALUES (?, ?, ?, 'ACTIVE', ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    full_name.strip(),
                    student_id.strip(),
                    emb_blob,
                    sample_count if embedding is not None else 0,
                    photo_path,
                    now,
                    face_blob,
                    face_sample_count if face_embedding is not None else 0,
                    face_ts,
                ),
            )
            conn.commit()

        return User(
            user_id=user_id,
            full_name=full_name.strip(),
            student_id=student_id.strip(),
            status="ACTIVE",
            embedding=embedding,
            sample_count=sample_count if embedding is not None else 0,
            photo_path=photo_path,
            enrolled_at=now,
            face_embedding=face_embedding,
            face_sample_count=face_sample_count if face_embedding is not None else 0,
            face_enrolled_at=face_ts,
        )

    def get_user_by_id(self, user_id: str) -> Optional[User]:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
            row = cursor.fetchone()
            if not row:
                return None
            return self._row_to_user(row)

    def get_user_by_student_id(self, student_id: str) -> Optional[User]:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM users WHERE student_id = ?", (student_id.strip(),))
            row = cursor.fetchone()
            if not row:
                return None
            return self._row_to_user(row)

    def get_all_users(self) -> List[User]:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM users ORDER BY enrolled_at DESC")
            return [self._row_to_user(row) for row in cursor.fetchall()]

    def get_active_users(self) -> List[User]:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM users WHERE status = 'ACTIVE' ORDER BY full_name ASC")
            return [self._row_to_user(row) for row in cursor.fetchall()]

    def set_user_status(self, user_id: str, status: str) -> bool:
        if status not in ("ACTIVE", "DISABLED"):
            raise ValueError(f"Invalid status: {status}")
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("UPDATE users SET status = ? WHERE user_id = ?", (status, user_id))
            conn.commit()
            return cursor.rowcount > 0

    def update_status(self, user_id: str, status: str) -> bool:
        return self.set_user_status(user_id, status)

    def update_user_details(self, user_id: str, full_name: str, student_id: str) -> bool:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE users SET full_name = ?, student_id = ? WHERE user_id = ?",
                (full_name.strip(), student_id.strip(), user_id),
            )
            conn.commit()
            return cursor.rowcount > 0

    def update_user_photo(self, user_id: str, photo_path: Optional[str]) -> bool:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("UPDATE users SET photo_path = ? WHERE user_id = ?", (photo_path, user_id))
            conn.commit()
            return cursor.rowcount > 0

    def re_enroll_voice(self, user_id: str, new_embedding: np.ndarray, sample_count: int = 5) -> bool:
        emb_blob = self._serialize_embedding(new_embedding)
        now = datetime.now().isoformat()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE users
                SET embedding_blob = ?, sample_count = ?, enrolled_at = ?
                WHERE user_id = ?
                """,
                (emb_blob, sample_count, now, user_id),
            )
            conn.commit()
            return cursor.rowcount > 0

    def enroll_face(self, user_id: str, face_embedding: np.ndarray, face_sample_count: int = 1) -> bool:
        face_blob = self._serialize_embedding(face_embedding)
        now = datetime.now().isoformat()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE users
                SET face_embedding_blob = ?, face_sample_count = ?, face_enrolled_at = ?
                WHERE user_id = ?
                """,
                (face_blob, face_sample_count, now, user_id),
            )
            conn.commit()
            return cursor.rowcount > 0

    def delete_face_biometrics(self, user_id: str) -> bool:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE users
                SET face_embedding_blob = NULL, face_sample_count = 0, face_enrolled_at = NULL
                WHERE user_id = ?
                """,
                (user_id,),
            )
            conn.commit()
            return cursor.rowcount > 0

    def delete_voice_biometrics(self, user_id: str) -> bool:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE users
                SET embedding_blob = ?, sample_count = 0
                WHERE user_id = ?
                """,
                (b"", user_id),
            )
            conn.commit()
            return cursor.rowcount > 0

    def delete_user(self, user_id: str) -> bool:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM users WHERE user_id = ?", (user_id,))
            conn.commit()
            return cursor.rowcount > 0

    def update_last_accessed(self, user_id: str) -> None:
        now = datetime.now().isoformat()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("UPDATE users SET last_accessed_at = ? WHERE user_id = ?", (now, user_id))
            conn.commit()

    def _row_to_user(self, row) -> User:
        keys = set(row.keys())
        emb = self._deserialize_embedding(row["embedding_blob"])
        face_emb = (
            self._deserialize_embedding(row["face_embedding_blob"])
            if "face_embedding_blob" in keys and row["face_embedding_blob"]
            else None
        )
        photo = row["photo_path"] if "photo_path" in keys else None
        face_cnt = row["face_sample_count"] if "face_sample_count" in keys and row["face_sample_count"] is not None else 0
        face_ts = row["face_enrolled_at"] if "face_enrolled_at" in keys else None

        return User(
            user_id=row["user_id"],
            full_name=row["full_name"],
            student_id=row["student_id"],
            status=row["status"],
            embedding=emb,
            sample_count=row["sample_count"],
            enrolled_at=row["enrolled_at"],
            photo_path=photo,
            last_accessed_at=row["last_accessed_at"],
            face_embedding=face_emb,
            face_sample_count=face_cnt,
            face_enrolled_at=face_ts,
        )
