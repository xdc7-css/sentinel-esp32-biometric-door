import logging
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional
import numpy as np

logger = logging.getLogger("FaceLiveness")

LIMITATIONS_NOTICE = (
    "Software RGB webcam liveness analyzes multi-frame facial motion, MediaPipe 3D landmarks, "
    "blink/expression blendshapes, static-frame variance, glare, and screen Moire artifacts. "
    "Without dedicated IR/3D depth hardware, ultra-high-resolution live 3D masks cannot be "
    "considered 100% immune."
)


class FaceLivenessAnalyzer:
    """
    Multi-frame Anti-Spoofing & Presentation Attack Detection (PAD) Engine.
    Combines MediaPipe FaceLandmarker (478 3D landmarks, blendshapes, 3D pose matrix)
    with temporal pixel/landmark motion, specular glare, and FFT screen Moire analysis.
    Honesty guarantee: If landmark model cannot load and liveness is required, returns UNAVAILABLE.
    """

    def __init__(self, model_path: str = "models/face/face_landmarker.task"):
        self.model_path = Path(model_path)
        self._lock = threading.RLock()
        self._cv2 = None
        self._mp = None
        self._landmarker = None
        self._available = False

        self._initialize()

    def _initialize(self):
        try:
            import cv2
            import mediapipe as mp
            self._cv2 = cv2
            self._mp = mp

            if not self.model_path.exists():
                logger.warning(f"MediaPipe FaceLandmarker missing at {self.model_path}.")
                return

            opts = mp.tasks.vision.FaceLandmarkerOptions(
                base_options=mp.tasks.BaseOptions(model_asset_path=str(self.model_path)),
                running_mode=mp.tasks.vision.RunningMode.IMAGE,
                output_face_blendshapes=True,
                output_facial_transformation_matrixes=True,
                num_faces=2,
            )
            self._landmarker = mp.tasks.vision.FaceLandmarker.create_from_options(opts)
            self._available = True
            logger.info("MediaPipe FaceLandmarker Liveness Engine initialized.")
        except Exception as e:
            logger.error(f"FaceLivenessAnalyzer init failed: {e}")
            self._available = False

    @property
    def is_available(self) -> bool:
        return self._available and self._landmarker is not None

    def evaluate_sequence(
        self,
        frames_bgr: List[np.ndarray],
        challenge_mode: str = "PASSIVE_AND_MOTION",
    ) -> Dict[str, Any]:
        """
        Evaluates a sequence of webcam BGR frames for genuine live human presence.
        Returns structured assessment including status:
            VERIFIED | SPOOF_DETECTED | LIVENESS_FAILED | UNAVAILABLE
        """
        if not self.is_available:
            return {
                "is_live": False,
                "status": "UNAVAILABLE",
                "confidence": 0.0,
                "reason": "LIVENESS VERIFICATION UNAVAILABLE (landmark model not loaded).",
                "checks": {},
                "limitations_notice": LIMITATIONS_NOTICE,
            }

        if len(frames_bgr) < 2:
            return {
                "is_live": False,
                "status": "LIVENESS_FAILED",
                "confidence": 0.0,
                "reason": "Insufficient frames for live motion verification (single static frame rejected).",
                "checks": {"frame_count": len(frames_bgr)},
                "limitations_notice": LIMITATIONS_NOTICE,
            }

        grays = []
        nose_points = []
        z_spans = []
        blink_scores = []
        mouth_scores = []
        pose_vectors = []
        glare_ratios = []
        moire_ratios = []
        chrom_stds = []

        for bgr in frames_bgr:
            h, w = bgr.shape[:2]
            if max(h, w) > 640:
                scale = 640.0 / max(h, w)
                bgr_s = self._cv2.resize(bgr, (int(w * scale), int(h * scale)))
            else:
                bgr_s = bgr

            gray = self._cv2.cvtColor(bgr_s, self._cv2.COLOR_BGR2GRAY)
            grays.append(gray)

            # 1. Specular Glare & Screen Reflection Check
            clipped_ratio = float(np.mean(gray > 246))
            glare_ratios.append(clipped_ratio)

            # 2. High-Frequency Periodic Moire FFT Check
            f = np.fft.fft2(gray.astype(np.float32))
            fshift = np.fft.fftshift(f)
            mag = np.log1p(np.abs(fshift))
            cy, cx = mag.shape[0] // 2, mag.shape[1] // 2
            yy, xx = np.ogrid[: mag.shape[0], : mag.shape[1]]
            dist = np.sqrt((yy - cy) ** 2 + (xx - cx) ** 2)
            max_r = min(cy, cx)
            outer_band = mag[(dist > 0.35 * max_r) & (dist < 0.85 * max_r)]
            total_mean = float(np.mean(mag)) + 1e-6
            moire_ratios.append(float(np.mean(outer_band)) / total_mean if outer_band.size else 0.0)

            # 3. Skin Color Space Chrominance Spread (YCrCb Cr/Cb std)
            ycrcb = self._cv2.cvtColor(bgr_s, self._cv2.COLOR_BGR2YCrCb)
            chrom_std = float((np.std(ycrcb[:, :, 1]) + np.std(ycrcb[:, :, 2])) / 2.0)
            chrom_stds.append(chrom_std)

            # 4. MediaPipe 478 3D Landmark & Blendshape Inference
            rgb = self._cv2.cvtColor(bgr_s, self._cv2.COLOR_BGR2RGB)
            mp_img = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)
            with self._lock:
                res = self._landmarker.detect(mp_img)

            if not res.face_landmarks:
                continue
            if len(res.face_landmarks) > 1:
                return {
                    "is_live": False,
                    "status": "SPOOF_DETECTED",
                    "confidence": 0.0,
                    "reason": "Multiple faces detected during liveness verification.",
                    "checks": {"face_count": len(res.face_landmarks)},
                    "limitations_notice": LIMITATIONS_NOTICE,
                }

            lms = res.face_landmarks[0]
            # Nose tip (1), left cheek (234), right cheek (454)
            nose = lms[1]
            left_c = lms[234]
            right_c = lms[454]
            nose_points.append([nose.x, nose.y, nose.z])
            z_span = abs(nose.z - ((left_c.z + right_c.z) / 2.0))
            z_spans.append(z_span)

            if res.face_blendshapes:
                bs = {b.category_name: b.score for b in res.face_blendshapes[0]}
                blink_max = max(bs.get("eyeBlinkLeft", 0.0), bs.get("eyeBlinkRight", 0.0))
                blink_scores.append(blink_max)
                mouth_scores.append(bs.get("jawOpen", 0.0) + bs.get("mouthSmileLeft", 0.0))

            if res.facial_transformation_matrixes:
                mat = np.array(res.facial_transformation_matrixes[0])
                pose_vectors.append(mat[:3, 2].tolist())

        if len(nose_points) < 2:
            return {
                "is_live": False,
                "status": "LIVENESS_FAILED",
                "confidence": 0.0,
                "reason": "Could not track facial landmarks reliably across frames.",
                "checks": {"tracked_frames": len(nose_points)},
                "limitations_notice": LIMITATIONS_NOTICE,
            }

        # Temporal frame-to-frame pixel variance
        frame_diffs = []
        for i in range(1, len(grays)):
            if grays[i].shape == grays[i - 1].shape:
                frame_diffs.append(float(np.mean(np.abs(grays[i].astype(np.float32) - grays[i - 1].astype(np.float32)))))
        mean_pixel_diff = float(np.mean(frame_diffs)) if frame_diffs else 0.0

        # Landmark motion delta across frames
        nose_arr = np.array(nose_points)
        landmark_motion = float(np.sum(np.std(nose_arr[:, :2], axis=0)))
        mean_z_depth = float(np.mean(z_spans)) if z_spans else 0.0

        # Blink & pose metrics
        blink_delta = float(max(blink_scores) - min(blink_scores)) if blink_scores else 0.0
        blink_peak = float(max(blink_scores)) if blink_scores else 0.0
        pose_motion = (
            float(np.sum(np.std(np.array(pose_vectors), axis=0)))
            if len(pose_vectors) >= 2
            else 0.0
        )

        max_glare = float(max(glare_ratios)) if glare_ratios else 0.0
        mean_moire = float(np.mean(moire_ratios)) if moire_ratios else 0.0
        mean_chrom_std = float(np.mean(chrom_stds)) if chrom_stds else 0.0

        checks = {
            "frames_analyzed": len(frames_bgr),
            "tracked_frames": len(nose_points),
            "mean_pixel_diff": round(mean_pixel_diff, 3),
            "landmark_motion": round(landmark_motion, 5),
            "pose_motion": round(pose_motion, 4),
            "z_depth_relief": round(mean_z_depth, 4),
            "blink_peak": round(blink_peak, 3),
            "blink_delta": round(blink_delta, 3),
            "glare_ratio": round(max_glare, 4),
            "moire_ratio": round(mean_moire, 3),
            "chrominance_std": round(mean_chrom_std, 2),
        }

        # Decision Rules against Presentation Attacks:
        # 1. Held static photo / identical replayed frame detection
        if mean_pixel_diff < 0.70 and landmark_motion < 0.0018:
            return {
                "is_live": False,
                "status": "SPOOF_DETECTED",
                "confidence": 0.10,
                "reason": "Static presentation attack suspected (zero natural live motion across frames).",
                "checks": checks,
                "limitations_notice": LIMITATIONS_NOTICE,
            }

        # 2. Screen glare / backlit LCD presentation anomaly
        if max_glare > 0.18:
            return {
                "is_live": False,
                "status": "SPOOF_DETECTED",
                "confidence": 0.15,
                "reason": f"Excessive specular screen glare detected ({max_glare*100:.1f}%). Screen replay rejected.",
                "checks": checks,
                "limitations_notice": LIMITATIONS_NOTICE,
            }

        # 3. Printed / desaturated spoof check
        if mean_chrom_std < 3.5:
            return {
                "is_live": False,
                "status": "SPOOF_DETECTED",
                "confidence": 0.20,
                "reason": "Low natural skin chrominance variance (printed photo suspected).",
                "checks": checks,
                "limitations_notice": LIMITATIONS_NOTICE,
            }

        # 4. 3D relief check (flat printed card or flat monitor held parallel has near-zero z relief)
        if mean_z_depth < 0.015:
            return {
                "is_live": False,
                "status": "SPOOF_DETECTED",
                "confidence": 0.25,
                "reason": "Insufficient 3D facial depth relief detected (2D flat photo/screen suspected).",
                "checks": checks,
                "limitations_notice": LIMITATIONS_NOTICE,
            }

        # 5. Challenge-specific check if BLINK_OR_HEAD_TURN is enforced
        blink_detected = blink_peak >= 0.35 or blink_delta >= 0.18
        head_motion_ok = pose_motion >= 0.012 or landmark_motion >= 0.004

        if challenge_mode == "BLINK_OR_HEAD_TURN" and not (blink_detected or head_motion_ok):
            return {
                "is_live": False,
                "status": "LIVENESS_FAILED",
                "confidence": 0.35,
                "reason": "Liveness challenge incomplete: please blink naturally or slightly turn your head.",
                "checks": checks,
                "limitations_notice": LIMITATIONS_NOTICE,
            }

        # Aggregate honest liveness confidence score
        score = 0.55
        if head_motion_ok:
            score += 0.20
        if blink_detected:
            score += 0.15
        if mean_z_depth >= 0.035:
            score += 0.10
        score = min(0.98, score)

        return {
            "is_live": True,
            "status": "VERIFIED",
            "confidence": round(score, 3),
            "reason": "Live multi-frame 3D facial motion and depth verified.",
            "checks": checks,
            "limitations_notice": LIMITATIONS_NOTICE,
        }
