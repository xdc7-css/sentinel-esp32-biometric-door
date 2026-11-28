import unittest
import numpy as np
from src.recognition.speaker_verification import SpeakerVerificationEngine

class DummyUser:
    def __init__(self, user_id: str, full_name: str, student_id: str, embedding: np.ndarray, is_active: bool = True):
        self.user_id = user_id
        self.full_name = full_name
        self.student_id = student_id
        self.embedding = embedding
        self.is_active = is_active

class TestSpeakerVerification(unittest.TestCase):
    """Verifies speaker embedding extraction, cosine similarity, and calibration."""

    def setUp(self):
        self.engine = SpeakerVerificationEngine()

    def test_extract_embedding_shape_and_norm(self):
        # Generate 1.0 second dummy speech audio
        t = np.linspace(0, 1.0, 16000, endpoint=False)
        audio = (0.5 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)

        emb = self.engine.extract_embedding(audio, sample_rate=16000)
        self.assertEqual(emb.shape, (192,))
        norm = np.linalg.norm(emb)
        self.assertAlmostEqual(norm, 1.0, places=4)

    def test_cosine_similarity_properties(self):
        v1 = np.random.randn(192).astype(np.float32)
        v1 /= np.linalg.norm(v1)

        # Self similarity must be 1.0
        self.assertAlmostEqual(self.engine.calculate_cosine_similarity(v1, v1), 1.0, places=4)

        # Opposite similarity must be -1.0
        self.assertAlmostEqual(self.engine.calculate_cosine_similarity(v1, -v1), -1.0, places=4)

    def test_enrollment_sample_aggregation(self):
        samples = []
        base = np.random.randn(192).astype(np.float32)
        base /= np.linalg.norm(base)

        # Create 5 slightly varied samples of the same speaker
        for _ in range(5):
            noise = np.random.normal(0, 0.015, 192).astype(np.float32)
            s = base + noise
            s /= np.linalg.norm(s)
            samples.append(s)

        centroid, consistency = self.engine.aggregate_enrollment_samples(samples)
        self.assertEqual(centroid.shape, (192,))
        self.assertAlmostEqual(np.linalg.norm(centroid), 1.0, places=4)
        self.assertGreater(consistency, 0.75)

    def test_verification_identifies_correct_speaker(self):
        # Create two enrolled users: Hussein and Sajjad
        emb_hussein = np.zeros(192, dtype=np.float32)
        emb_hussein[0:96] = 1.0
        emb_hussein /= np.linalg.norm(emb_hussein)

        emb_sajjad = np.zeros(192, dtype=np.float32)
        emb_sajjad[96:192] = 1.0
        emb_sajjad /= np.linalg.norm(emb_sajjad)

        user1 = DummyUser("u1", "Hussein", "U2021001", emb_hussein)
        user2 = DummyUser("u2", "Sajjad", "U2021002", emb_sajjad)
        enrolled = [user1, user2]

        # Test utterance from Hussein (with small noise)
        test_voice = emb_hussein + np.random.normal(0, 0.05, 192).astype(np.float32)
        test_voice /= np.linalg.norm(test_voice)

        verified, matched_id, score, details = self.engine.verify_against_enrolled(
            test_voice, enrolled, threshold=0.70
        )
        self.assertTrue(verified)
        self.assertEqual(matched_id, "u1")
        self.assertGreater(score, 0.70)
        self.assertEqual(details["matched_name"], "Hussein")

    def test_impostor_rejection(self):
        # Impostor with completely different acoustic profile
        emb_hussein = np.zeros(192, dtype=np.float32)
        emb_hussein[0:96] = 1.0
        emb_hussein /= np.linalg.norm(emb_hussein)
        user1 = DummyUser("u1", "Hussein", "U2021001", emb_hussein)

        impostor_voice = np.zeros(192, dtype=np.float32)
        impostor_voice[96:192] = 1.0
        impostor_voice /= np.linalg.norm(impostor_voice)

        verified, matched_id, score, details = self.engine.verify_against_enrolled(
            impostor_voice, [user1], threshold=0.70
        )
        self.assertFalse(verified)
        self.assertIsNone(matched_id)
        self.assertLess(score, 0.70)

    def test_calibration_metrics(self):
        genuine_scores = [0.85, 0.90, 0.78, 0.92, 0.65]  # 1 false rejection below 0.70
        impostor_scores = [0.35, 0.42, 0.51, 0.72, 0.48]  # 1 false acceptance above 0.70

        metrics = self.engine.evaluate_calibration_metrics(genuine_scores, impostor_scores, threshold=0.70)
        self.assertEqual(metrics["threshold"], 0.70)
        self.assertAlmostEqual(metrics["FRR"], 1 / 5, places=3)
        self.assertAlmostEqual(metrics["FAR"], 1 / 5, places=3)

if __name__ == "__main__":
    unittest.main()
