import logging
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import numpy as np

logger = logging.getLogger("FaceRecognition")


class FaceRecognitionEngine:
    """
    Production Facial Biometric Detection, Quality Assessment, Alignment & Embedding Engine.
    Uses OpenCV YuNet (face_detection_yunet_2023mar.onnx) for face + 5-landmark detection
    and SFace (face_recognition_sface_2021dec.onnx) for 128-dim unit-normalized embeddings.
    """

    DEFAULT_THRESHOLD = 0.42  # Calibrated for SFace 128-dim cosine similarity
    MIN_FACE_SIZE_PX = 68
    MIN_BRIGHTNESS = 35.0
    MAX_BRIGHTNESS = 228.0
    MIN_SHARPNESS_LAPLACIAN = 25.0

    def __init__(self, model_dir: str = "models/face"):
        self.model_dir = Path(model_dir)
        self.yunet_path = self.model_dir / "face_detection_yunet_2023mar.onnx"
        self.sface_path = self.model_dir / "face_recognition_sface_2021dec.onnx"
        self._lock = threading.RLock()
        self._cv2 = None
        self._detector = None
        self._recognizer = None
        self._available = False

        self._initialize_models()

    def _initialize_models(self):
        try:
            import cv2
            self._cv2 = cv2
            if not self.yunet_path.exists() or not self.sface_path.exists():
                logger.warning(f"Face models missing in {self.model_dir}. Face recognition unavailable.")
                return

            self._detector = cv2.FaceDetectorYN.create(
                str(self.yunet_path), "", (320, 320), 0.65, 0.3, 5000
            )
            self._recognizer = cv2.FaceRecognizerSF.create(str(self.sface_path), "")
            self._available = True
            logger.info("YuNet + SFace Facial Biometric Engine initialized successfully.")
        except Exception as e:
            logger.error(f"Failed to initialize face models: {e}")
            self._available = False

    @property
    def is_available(self) -> bool:
        return self._available and self._detector is not None and self._recognizer is not None

    def decode_image_bytes(self, image_bytes: bytes) -> np.ndarray:
        if not self._cv2:
            raise RuntimeError("OpenCV is not available.")
        arr = np.frombuffer(image_bytes, dtype=np.uint8)
        bgr = self._cv2.imdecode(arr, self._cv2.IMREAD_COLOR)
        if bgr is None or bgr.size == 0:
            raise ValueError("Unable to decode image frame.")
        return self._resize_for_inference(bgr, max_dim=960)

    def _resize_for_inference(self, bgr: np.ndarray, max_dim: int = 960) -> np.ndarray:
        h, w = bgr.shape[:2]
        if max(h, w) <= max_dim:
            return bgr
        scale = max_dim / float(max(h, w))
        new_w = max(1, int(w * scale))
        new_h = max(1, int(h * scale))
        return self._cv2.resize(bgr, (new_w, new_h), interpolation=self._cv2.INTER_AREA)

    def analyze_bgr(
        self, bgr: np.ndarray, require_quality: bool = True
    ) -> Tuple[bool, str, Dict[str, Any], Optional[np.ndarray]]:
        """
        Detects face, checks count == 1, validates lighting/blur/size quality,
        aligns via 5-point landmarks, and extracts 128-dim SFace embedding.
        Returns:
            (ok, status_code_or_msg, metrics_dict, embedding_128d)
        """
        if not self.is_available:
            return False, "FACE_MODEL_UNAVAILABLE", {"error": "Face recognition model not loaded"}, None

        bgr_resized = self._resize_for_inference(bgr, max_dim=960)
        h, w = bgr_resized.shape[:2]

        with self._lock:
            self._detector.setInputSize((w, h))
            _, faces = self._detector.detect(bgr_resized)

        face_count = 0 if faces is None else len(faces)
        if face_count == 0:
            return False, "NO_FACE_DETECTED", {"face_count": 0, "reason": "No face detected in frame."}, None

        if face_count > 1:
            return (
                False,
                "MULTIPLE_FACES_DETECTED",
                {"face_count": face_count, "reason": f"Multiple faces ({face_count}) detected. Only one person allowed."},
                None,
            )

        face = faces[0]
        x, y, fw, fh = [int(v) for v in face[:4]]
        det_conf = float(face[-1])

        # Clamp ROI safely
        x1 = max(0, x)
        y1 = max(0, y)
        x2 = min(w, x + fw)
        y2 = min(h, y + fh)
        roi = bgr_resized[y1:y2, x1:x2]

        if roi.size == 0 or fw < self.MIN_FACE_SIZE_PX or fh < self.MIN_FACE_SIZE_PX:
            return (
                False,
                "FACE_TOO_SMALL",
                {
                    "face_count": 1,
                    "face_width": fw,
                    "face_height": fh,
                    "detection_confidence": round(det_conf, 3),
                    "reason": "Face is too far from camera. Move closer.",
                },
                None,
            )

        # Quality assessment: Brightness (YCrCb) + Sharpness (Laplacian)
        gray_roi = self._cv2.cvtColor(roi, self._cv2.COLOR_BGR2GRAY)
        ycrcb_roi = self._cv2.cvtColor(roi, self._cv2.COLOR_BGR2YCrCb)
        brightness = float(np.mean(ycrcb_roi[:, :, 0]))
        sharpness = float(self._cv2.Laplacian(gray_roi, self._cv2.CV_64F).var())

        # Centering check
        cx = x + fw / 2.0
        cy = y + fh / 2.0
        centered = (0.15 * w <= cx <= 0.85 * w) and (0.12 * h <= cy <= 0.88 * h)

        metrics = {
            "face_count": 1,
            "face_width": fw,
            "face_height": fh,
            "detection_confidence": round(det_conf, 3),
            "brightness": round(brightness, 1),
            "sharpness": round(sharpness, 1),
            "centered": centered,
            "bbox": [x1, y1, x2 - x1, y2 - y1],
            "frame_size": [w, h],
        }

        if require_quality:
            if brightness < self.MIN_BRIGHTNESS:
                metrics["reason"] = f"Lighting too dark ({brightness:.0f} < {self.MIN_BRIGHTNESS:.0f}). Improve illumination."
                return False, "POOR_LIGHTING_DARK", metrics, None
            if brightness > self.MAX_BRIGHTNESS:
                metrics["reason"] = f"Frame overexposed ({brightness:.0f} > {self.MAX_BRIGHTNESS:.0f}). Reduce glare."
                return False, "POOR_LIGHTING_BRIGHT", metrics, None
            if sharpness < self.MIN_SHARPNESS_LAPLACIAN:
                metrics["reason"] = f"Face image too blurry (sharpness {sharpness:.1f} < {self.MIN_SHARPNESS_LAPLACIAN}). Hold steady."
                return False, "BLURRY_FACE", metrics, None
            if not centered:
                metrics["reason"] = "Center your face inside the camera guide frame."
                return False, "FACE_OFF_CENTER", metrics, None

        # Align & extract 128-dim SFace embedding
        with self._lock:
            aligned = self._recognizer.alignCrop(bgr_resized, face)
            feat = self._recognizer.feature(aligned)

        emb = self.normalize_embedding(feat.flatten())
        return True, "OK", metrics, emb

    @staticmethod
    def normalize_embedding(emb: np.ndarray) -> np.ndarray:
        norm = float(np.linalg.norm(emb))
        if norm > 1e-8:
            return (emb / norm).astype(np.float32)
        return emb.astype(np.float32)

    @staticmethod
    def calculate_cosine_similarity(emb1: np.ndarray, emb2: np.ndarray) -> float:
        dot = float(np.dot(emb1.flatten(), emb2.flatten()))
        return float(np.clip(dot, -1.0, 1.0))

    def aggregate_embeddings(self, embeddings: List[np.ndarray]) -> Tuple[np.ndarray, float]:
        if not embeddings:
            raise ValueError("At least 1 valid face sample is required.")
        if len(embeddings) == 1:
            return self.normalize_embedding(embeddings[0]), 1.0

        sims = []
        for i in range(len(embeddings)):
            for j in range(i + 1, len(embeddings)):
                sims.append(self.calculate_cosine_similarity(embeddings[i], embeddings[j]))
        mean_sim = float(np.mean(sims)) if sims else 1.0
        mean_vec = np.mean(np.stack(embeddings, axis=0), axis=0)
        return self.normalize_embedding(mean_vec), mean_sim

    def match_face(
        self,
        test_embedding: np.ndarray,
        all_users: list,
        threshold: float = DEFAULT_THRESHOLD,
    ) -> Tuple[Optional[Any], float, bool, dict]:
        """
        Matches face embedding against all enrolled users.
        Returns:
            (matched_user_if_above_thresh, best_similarity, is_disabled_match, details)
        """
        face_users = [u for u in all_users if getattr(u, "has_face", False)]
        if not face_users:
            return None, 0.0, False, {"reason": "No users with face biometrics enrolled."}

        best_active_user = None
        best_active_score = -1.0
        scores_by_user: Dict[str, float] = {}

        for u in face_users:
            sim = self.calculate_cosine_similarity(test_embedding, u.face_embedding)
            if u.is_active:
                scores_by_user[u.full_name] = round(sim, 4)
                if sim > best_active_score:
                    best_active_score = sim
                    best_active_user = u
            elif sim >= threshold and sim > best_active_score:
                return None, sim, True, {
                    "reason": f"Account for '{u.full_name}' is DISABLED.",
                    "matched_disabled_user": u.full_name,
                    "similarity": round(sim, 4),
                    "threshold": threshold,
                }

        details = {
            "best_score": round(max(0.0, best_active_score), 4),
            "threshold": threshold,
            "model": "YuNet + SFace (128-dim)",
            "scores_by_user": scores_by_user,
        }

        if best_active_user is not None and best_active_score >= threshold:
            details["matched_name"] = best_active_user.full_name
            details["student_id"] = best_active_user.student_id
            return best_active_user, best_active_score, False, details

        details["reason"] = f"Face similarity {max(0.0, best_active_score):.3f} below threshold {threshold:.3f}"
        return None, max(0.0, best_active_score), False, details
