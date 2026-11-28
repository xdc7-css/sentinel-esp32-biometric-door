# SENTINEL — Multimodal Biometric Security Architecture & Documentation

## 1. Overview
SENTINEL enforces server-side **Multimodal Biometric Access Control** over an offline FastAPI + SQLite + ESP32/Mock lock controller stack. All biometric templates are extracted locally and stored encrypted at rest using AES-128-CBC + HMAC-SHA256 (`Fernet`, `config/.biometric_key`).

Authentication modes are strictly enforced by `MultimodalAuthService` (`backend/app/services/multimodal_auth_service.py`) according to persisted configuration (`config/settings.json`):

1. **`FACE_ONLY`** — Multi-frame webcam detection, frame quality checks, anti-spoofing liveness checks, and 128-dim SFace cosine matching.
2. **`VOICE_ONLY`** — Audio signal quality + VAD validation, voice anti-replay spectral fingerprint check, offline Vosk constrained-grammar challenge phrase recognition, and speaker embedding verification.
3. **`DUAL`** — Sequential single-transaction workflow requiring **Step 1 (Voice + Challenge Phrase + Anti-Replay)** followed inside `auth_session_timeout_seconds` by **Step 2 (Live Face + Liveness)**, plus strict identity binding (`voice_user_id == face_user_id`). High confidence in one modality never compensates for failure or mismatch in the other.

---

## 2. Models & Libraries Used

| Capability | Model / Library | Details |
| :--- | :--- | :--- |
| Face Detection | OpenCV **YuNet** (`face_detection_yunet_2023mar.onnx`) | Real-time single/multi-face localization and 5 facial keypoints |
| Face Feature Extraction | OpenCV **SFace** (`face_recognition_sface_2021dec.onnx`) | L2-normalized 128-dimensional embedding matched via cosine similarity (`threshold >= 0.42` default) |
| Face Landmarks & Liveness | **MediaPipe FaceLandmarker** (`face_landmarker.task`) | 478 3D landmarks (`x, y, z`), 52 ARKit blendshapes (eye blink, mouth), facial pose matrix |
| Offline Speech Recognition | **Vosk** (`vosk-model-small-en-us-0.15`) | Dynamic grammar built around configurable `voice_challenge_phrase` (default `"OPEN THE DOOR"`) |
| Speaker Verification | `SpeakerVerificationEngine` (ECAPA-TDNN / acoustic fallback) | 192-d or spectral-statistical speaker embedding with cosine similarity threshold |
| Biometrics at Rest Encryption | `cryptography.fernet.Fernet` (`BiometricCipher`) | `FERNETv1:` ciphertext prefix in SQLite `embedding_blob` and `face_embedding_blob` |

---

## 3. Liveness, Anti-Spoofing & Honest Limitations

### Implemented Checks
- **Face Anti-Spoofing (`FaceLivenessAnalyzer`)**:
  - **Multi-Frame Temporal Continuity**: Rejects single-frame or static identical images (`frame_diff` and landmark displacement thresholds).
  - **3D Landmark Depth Relief**: Checks `z_depth_relief` across MediaPipe 3D facial mesh to detect flat planar cards/screens.
  - **Blink & Pose Blendshapes**: Optional `BLINK_OR_HEAD_TURN` challenge mode verifies natural eye blink or slight head pose movement.
  - **Screen Backlight & Print Defense**: Checks HSV specular glare saturation (`glare_ratio > 0.18`), skin YCrCb chrominance variance (`chrom_std < 3.5`), and FFT periodic pixel-grid anomalies (`moire_ratio`).
  - **Unavailable Model Fail-Closed**: If `liveness_required=True` and MediaPipe `FaceLandmarker` fails to load, returns explicit `LIVENESS_UNAVAILABLE` denial rather than marking spoof-free.
- **Voice Anti-Replay (`VoiceAntiReplayGuard`)**:
  - SHA-256 raw byte cache + quantized 128-bin spectral-envelope perceptual fingerprint cache with 30-minute TTL to reject identical audio replays.
  - Severe digital clipping/speaker playback distortion check.

### Honest RGB Webcam & Single-Mic Limitations
> Standard 2D RGB laptop webcams lack active infrared (IR) illumination and Time-of-Flight (ToF) depth hardware. While software multi-frame 3D landmark relief, motion, glare, and chrominance checks stop common printed photographs, static cutouts, and handheld phone replays under normal lighting, sophisticated high-refresh OLED playback or custom 3D silicone masks cannot be guaranteed 100% immune without dedicated IR/depth biometrics hardware.

---

## 4. Security Architecture & Database Schema
- **Strict Separation of Portrait vs Biometric Template**: Profile images (`data/users/<id>/profile.*`) are used strictly for authorized badge rendering after `GRANTED` decisions. Facial recognition templates (`face_embedding_blob`) are extracted exclusively from validated multi-frame camera enrollments and stored encrypted in SQLite.
- **No Photo Leakage on Failures**: All denied outcomes (`ACCESS_DENIED`, `UNKNOWN_FACE`, `UNKNOWN_SPEAKER`, `IDENTITY_MISMATCH`, `SPOOF_DETECTED`, `USER_DISABLED`) enforce `photo_url = None` in API responses, WebSocket events, and audit logs.
- **Honest Hardware Telemetry**: Responses report `auth_granted`, `command_sent`, `hardware_ack`, `hardware_acknowledged`, `door_state` (`DISCONNECTED`, `LOCKED`, `UNLOCKED`), and `is_simulated` (`SIM` vs physical serial hardware).
- **Admin PIN Lock**: When `admin_pin_enabled` is enabled, `PUT /api/system/settings` verifies the hashed Admin PIN (`X-Admin-Pin` header or payload) server-side before modifying policy or thresholds (`HTTP 403` on failure).
