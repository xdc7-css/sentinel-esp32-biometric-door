import os
import tempfile
import unittest
import numpy as np

from src.database.database import DatabaseManager
from src.database.user_repository import UserRepository
from src.database.access_logs import AccessLogRepository

class TestDatabaseLayer(unittest.TestCase):
    """Verifies SQLite storage, relational constraints, and audit logging."""

    def setUp(self):
        f = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.temp_db_name = f.name
        f.close()
        self.db_mgr = DatabaseManager(self.temp_db_name)
        self.user_repo = UserRepository(self.db_mgr)
        self.log_repo = AccessLogRepository(self.db_mgr)

    def tearDown(self):
        try:
            if os.path.exists(self.temp_db_name):
                os.unlink(self.temp_db_name)
        except Exception:
            pass

    def test_user_crud_and_embedding_serialization(self):
        emb = np.random.randn(192).astype(np.float32)
        emb /= np.linalg.norm(emb)

        user = self.user_repo.add_user(
            full_name="Hussein Al-Khafaji",
            student_id="U20210045",
            embedding=emb,
            sample_count=5
        )

        self.assertIsNotNone(user.user_id)
        self.assertEqual(user.full_name, "Hussein Al-Khafaji")
        self.assertEqual(user.status, "ACTIVE")

        # Fetch back and verify embedding integrity
        fetched = self.user_repo.get_user_by_id(user.user_id)
        self.assertIsNotNone(fetched)
        self.assertEqual(fetched.student_id, "U20210045")
        np.testing.assert_allclose(fetched.embedding, emb, atol=1e-6)

        # Toggle status
        self.user_repo.set_user_status(user.user_id, "DISABLED")
        fetched_disabled = self.user_repo.get_user_by_id(user.user_id)
        self.assertEqual(fetched_disabled.status, "DISABLED")

        # Active users should now exclude him
        active = self.user_repo.get_active_users()
        self.assertEqual(len(active), 0)

        # Re-enable
        self.user_repo.set_user_status(user.user_id, "ACTIVE")
        self.assertEqual(len(self.user_repo.get_active_users()), 1)

        # Delete user
        self.user_repo.delete_user(user.user_id)
        self.assertIsNone(self.user_repo.get_user_by_id(user.user_id))

    def test_access_log_search_and_filter(self):
        self.log_repo.log_attempt("Hussein", "OPEN", 0.88, "GRANTED", "U20210045", "ACK:OPEN", "DOOR_UNLOCKED")
        self.log_repo.log_attempt("UNKNOWN", "OPEN", 0.42, "DENIED", None, "NONE", "Voice mismatch")
        self.log_repo.log_attempt("Sajjad", "CLOSE", 0.82, "GRANTED", "U20210046", "ACK:CLOSE", "DOOR_LOCKED")

        # Query all
        all_logs = self.log_repo.get_recent_logs(10)
        self.assertEqual(len(all_logs), 3)

        # Filter by GRANTED
        granted = self.log_repo.search_logs(decision_filter="GRANTED")
        self.assertEqual(len(granted), 2)

        # Filter by DENIED
        denied = self.log_repo.search_logs(decision_filter="DENIED")
        self.assertEqual(len(denied), 1)

        # Search by query
        sajjad_logs = self.log_repo.search_logs(query="Sajjad")
        self.assertEqual(len(sajjad_logs), 1)
        self.assertEqual(sajjad_logs[0].student_id, "U20210046")

if __name__ == "__main__":
    unittest.main()
