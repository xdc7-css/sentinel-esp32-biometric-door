import sqlite3
import os
from pathlib import Path
from typing import Optional

class DatabaseManager:
    """Handles SQLite database initialization, schema migrations, and connection lifecycle."""

    def __init__(self, db_path: str = "data/voice_door.db"):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize_schema()

    def get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def initialize_schema(self) -> None:
        """Create necessary tables with strict constraints, indexes, and migrations."""
        with self.get_connection() as conn:
            cursor = conn.cursor()

            # 1. Users table (supports voice and/or face biometrics)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY,
                    full_name TEXT NOT NULL,
                    student_id TEXT UNIQUE NOT NULL,
                    status TEXT NOT NULL DEFAULT 'ACTIVE',
                    embedding_blob BLOB NOT NULL,
                    sample_count INTEGER NOT NULL DEFAULT 5,
                    photo_path TEXT,
                    enrolled_at TEXT NOT NULL,
                    last_accessed_at TEXT,
                    face_embedding_blob BLOB,
                    face_sample_count INTEGER NOT NULL DEFAULT 0,
                    face_enrolled_at TEXT
                )
            """)

            # 2. Access logs table with multimodal audit columns
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS access_logs (
                    log_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    user_id TEXT,
                    speaker_name TEXT NOT NULL,
                    student_id TEXT,
                    command TEXT NOT NULL,
                    similarity_score REAL NOT NULL,
                    decision TEXT NOT NULL,
                    arduino_ack TEXT,
                    event_category TEXT NOT NULL DEFAULT 'AUTHENTICATION',
                    result_detail TEXT,
                    auth_mode TEXT NOT NULL DEFAULT 'VOICE_ONLY',
                    face_result TEXT,
                    voice_result TEXT,
                    liveness_status TEXT,
                    session_id TEXT
                )
            """)

            # 3. Security lockout persistence table (single row singleton)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS security_lockout (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    failed_attempts INTEGER NOT NULL DEFAULT 0,
                    locked_until_epoch REAL NOT NULL DEFAULT 0.0,
                    lockout_reason TEXT
                )
            """)

            # Seed default lockout row if empty
            cursor.execute("""
                INSERT OR IGNORE INTO security_lockout (id, failed_attempts, locked_until_epoch, lockout_reason)
                VALUES (1, 0, 0.0, '')
            """)

            # 4. Automatic Schema Migrations for existing databases
            self._apply_migrations(cursor)

            # Indexes for high performance querying and filtering
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_logs_timestamp ON access_logs(timestamp DESC)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_logs_speaker ON access_logs(speaker_name)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_logs_decision ON access_logs(decision)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_logs_category ON access_logs(event_category)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_users_status ON users(status)")

            conn.commit()

    def _apply_migrations(self, cursor: sqlite3.Cursor) -> None:
        """Migrates older schemas without losing data."""
        # Check users table columns
        cursor.execute("PRAGMA table_info(users)")
        user_cols = {col["name"] for col in cursor.fetchall()}
        if "photo_path" not in user_cols:
            cursor.execute("ALTER TABLE users ADD COLUMN photo_path TEXT")
        if "face_embedding_blob" not in user_cols:
            cursor.execute("ALTER TABLE users ADD COLUMN face_embedding_blob BLOB")
        if "face_sample_count" not in user_cols:
            cursor.execute("ALTER TABLE users ADD COLUMN face_sample_count INTEGER NOT NULL DEFAULT 0")
        if "face_enrolled_at" not in user_cols:
            cursor.execute("ALTER TABLE users ADD COLUMN face_enrolled_at TEXT")

        # Check access_logs table columns
        cursor.execute("PRAGMA table_info(access_logs)")
        log_cols = {col["name"] for col in cursor.fetchall()}
        if "user_id" not in log_cols:
            cursor.execute("ALTER TABLE access_logs ADD COLUMN user_id TEXT")
        if "event_category" not in log_cols:
            cursor.execute("ALTER TABLE access_logs ADD COLUMN event_category TEXT NOT NULL DEFAULT 'AUTHENTICATION'")
        if "auth_mode" not in log_cols:
            cursor.execute("ALTER TABLE access_logs ADD COLUMN auth_mode TEXT NOT NULL DEFAULT 'VOICE_ONLY'")
        if "face_result" not in log_cols:
            cursor.execute("ALTER TABLE access_logs ADD COLUMN face_result TEXT")
        if "voice_result" not in log_cols:
            cursor.execute("ALTER TABLE access_logs ADD COLUMN voice_result TEXT")
        if "liveness_status" not in log_cols:
            cursor.execute("ALTER TABLE access_logs ADD COLUMN liveness_status TEXT")
        if "session_id" not in log_cols:
            cursor.execute("ALTER TABLE access_logs ADD COLUMN session_id TEXT")
