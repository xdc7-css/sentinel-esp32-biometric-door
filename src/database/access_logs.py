from datetime import datetime
from typing import Dict, List, Optional
from src.database.database import DatabaseManager


class AccessLogEntry:
    def __init__(
        self,
        log_id: int,
        timestamp: str,
        speaker_name: str,
        student_id: Optional[str],
        command: str,
        similarity_score: float,
        decision: str,
        arduino_ack: Optional[str],
        result_detail: Optional[str],
        user_id: Optional[str] = None,
        event_category: str = "AUTHENTICATION",
        auth_mode: str = "VOICE_ONLY",
        face_result: Optional[str] = None,
        voice_result: Optional[str] = None,
        liveness_status: Optional[str] = None,
        session_id: Optional[str] = None,
    ):
        self.log_id = log_id
        self.timestamp = timestamp
        self.user_id = user_id
        self.speaker_name = speaker_name
        self.student_id = student_id
        self.command = command
        self.similarity_score = similarity_score
        self.decision = decision
        self.arduino_ack = arduino_ack
        self.event_category = event_category
        self.result_detail = result_detail
        self.auth_mode = auth_mode
        self.face_result = face_result
        self.voice_result = voice_result
        self.liveness_status = liveness_status
        self.session_id = session_id


class AccessLogRepository:
    """Data Access Object for Multimodal Access History and Security Audit Logging."""

    def __init__(self, db_manager: DatabaseManager):
        self.db = db_manager

    def log_attempt(
        self,
        speaker_name: str,
        command: str,
        similarity_score: float,
        decision: str,
        student_id: Optional[str] = None,
        user_id: Optional[str] = None,
        arduino_ack: Optional[str] = None,
        event_category: str = "AUTHENTICATION",
        result_detail: Optional[str] = None,
        auth_mode: str = "VOICE_ONLY",
        face_result: Optional[str] = None,
        voice_result: Optional[str] = None,
        liveness_status: Optional[str] = None,
        session_id: Optional[str] = None,
    ) -> int:
        now = datetime.now().isoformat()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO access_logs (
                    timestamp, user_id, speaker_name, student_id, command,
                    similarity_score, decision, arduino_ack, event_category, result_detail,
                    auth_mode, face_result, voice_result, liveness_status, session_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    now,
                    user_id,
                    speaker_name,
                    student_id,
                    command,
                    float(similarity_score),
                    decision,
                    arduino_ack,
                    event_category,
                    result_detail,
                    auth_mode,
                    face_result,
                    voice_result,
                    liveness_status,
                    session_id,
                ),
            )
            conn.commit()
            return cursor.lastrowid

    def log_security_event(
        self,
        event_category: str,
        decision: str,
        detail: str,
        speaker_name: str = "SYSTEM",
        user_id: Optional[str] = None,
        command: str = "EVENT",
        auth_mode: str = "SYSTEM",
    ) -> int:
        return self.log_attempt(
            speaker_name=speaker_name,
            command=command,
            similarity_score=0.0,
            decision=decision,
            user_id=user_id,
            event_category=event_category,
            result_detail=detail,
            auth_mode=auth_mode,
        )

    def get_recent_logs(self, limit: int = 100) -> List[AccessLogEntry]:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT * FROM access_logs
                ORDER BY timestamp DESC
                LIMIT ?
                """,
                (limit,),
            )
            return [self._row_to_entry(r) for r in cursor.fetchall()]

    def search_logs(
        self,
        query: Optional[str] = None,
        decision_filter: Optional[str] = None,
        category_filter: Optional[str] = None,
        limit: int = 250,
    ) -> List[AccessLogEntry]:
        sql = "SELECT * FROM access_logs WHERE 1=1"
        params = []

        if query and query.strip():
            term = f"%{query.strip()}%"
            sql += " AND (speaker_name LIKE ? OR student_id LIKE ? OR command LIKE ? OR result_detail LIKE ? OR face_result LIKE ? OR voice_result LIKE ?)"
            params.extend([term, term, term, term, term, term])

        if decision_filter and decision_filter.upper() != "ALL":
            sql += " AND decision = ?"
            params.append(decision_filter.upper())

        if category_filter and category_filter.upper() != "ALL":
            sql += " AND event_category = ?"
            params.append(category_filter.upper())

        sql += " ORDER BY timestamp DESC LIMIT ?"
        params.append(limit)

        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, tuple(params))
            return [self._row_to_entry(r) for r in cursor.fetchall()]

    def clear_all_logs(self) -> None:
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM access_logs")
            conn.commit()

    @staticmethod
    def _row_to_entry(row) -> AccessLogEntry:
        keys = set(row.keys())
        return AccessLogEntry(
            log_id=row["log_id"],
            timestamp=row["timestamp"],
            user_id=row["user_id"] if "user_id" in keys else None,
            speaker_name=row["speaker_name"],
            student_id=row["student_id"],
            command=row["command"],
            similarity_score=row["similarity_score"],
            decision=row["decision"],
            arduino_ack=row["arduino_ack"],
            event_category=row["event_category"] if "event_category" in keys else "AUTHENTICATION",
            result_detail=row["result_detail"],
            auth_mode=row["auth_mode"] if "auth_mode" in keys and row["auth_mode"] else "VOICE_ONLY",
            face_result=row["face_result"] if "face_result" in keys else None,
            voice_result=row["voice_result"] if "voice_result" in keys else None,
            liveness_status=row["liveness_status"] if "liveness_status" in keys else None,
            session_id=row["session_id"] if "session_id" in keys else None,
        )
