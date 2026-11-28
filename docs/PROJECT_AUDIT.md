# COMPREHENSIVE PROJECT AUDIT & DIAGNOSTIC REPORT
## Authorized Voice-Controlled Smart Door System
**Date:** November 2026  
**Auditor:** Senior Full-Stack, Speech AI & Embedded Systems Engineer  
**Scope:** Architecture, Audio Capture Pipeline, Biometrics, Firmware, Database, and UI/UX

---

## 1. Executive Summary

The **Authorized Voice-Controlled Smart Door System** is a university engineering project designed to provide secure, contactless physical door access via multimodal biometric voice recognition (Speaker Verification) and offline Automatic Speech Recognition (ASR). Physical door actuation is executed by an Arduino UNO governing an SG90 micro-servo motor.

This audit evaluates the codebase's current technical state, validates the foundational design, and pinpoints the **exact root causes of voice recording and enrollment failure** where the sample counter remained stuck at `Sample 0 of 5`. Furthermore, this document details the transition blueprint from the legacy desktop PySide6 interface to a modern, responsive Web Application (FastAPI + React/TypeScript).

---

## 2. Inventory of Existing Project Assets

```
x:\DOOR
├── app.py                      # Legacy PySide6 entry point & CLI parser
├── config/                     # Configuration management
│   ├── __init__.py             # ConfigManager class
│   └── settings.json           # Hardware, audio, recognition, & DB parameters
├── data/
│   ├── voice_door.db           # SQLite database (users, access_logs, security_lockout)
│   ├── logs/                   # System runtime logs (door_system.log)
│   └── users/                  # Enrolled user photograph storage
├── docs/                       # Technical documentation
├── firmware/
│   └── arduino_uno/
│       ├── arduino_uno.ino     # Production ATmega328P firmware (115200 baud)
│       └── platformio.ini      # PlatformIO embedded build configuration
├── models/
│   ├── vosk/                   # Offline Vosk speech recognition model
│   │   └── vosk-model-small-en-us-0.15/
│   └── ecapa_tdnn/             # SpeechBrain ECAPA-TDNN model cache
├── src/
│   ├── audio/                  # Audio capture, preprocessing, and VAD
│   │   ├── preprocessing.py    # SNR estimation, mono-16k conversion, peak normalization
│   │   ├── recorder.py         # SoundDevice synchronous capture engine
│   │   └── vad.py              # Time-domain energy Voice Activity Detector
│   ├── authentication/         # Access decision engine & enrollment session
│   │   ├── authorization.py    # Multimodal access state machine
│   │   ├── enrollment.py       # Multi-sample enrollment validation logic
│   │   └── user_manager.py     # User registration, CRUD, and photo linking
│   ├── database/               # Database management and repositories
│   │   ├── database.py         # Schema initialization and migrations
│   │   ├── user_repository.py  # User profiles & 192-dim embedding BLOBs
│   │   └── access_logs.py      # Timestamped audit trail & category filtering
│   ├── hardware/               # Serial communication & Arduino controller
│   │   ├── arduino_controller.py # High-level synchronous ACK/command state machine
│   │   ├── mock_arduino.py     # Deterministic software simulator for testing
│   │   └── serial_manager.py   # USB Serial auto-discovery & background reader
│   ├── recognition/            # ML inference pipelines
│   │   ├── speaker_verification.py # SpeechBrain ECAPA-TDNN & acoustic spectral fallback
│   │   └── speech_recognition.py   # Offline Vosk grammar-constrained recognizer
│   ├── security/               # Brute-force & replay attack protection
│   │   └── lockout_manager.py  # 5-failure 30s lockout persisted in SQLite
│   ├── ui/                     # Legacy PySide6 Desktop GUI
│   └── users/                  # User profile image manager
├── tests/                      # Automated unit and integration test suite (36 tests)
└── requirements.txt            # Python dependencies
```

---

## 3. Deep-Dive Diagnostic: Voice Recording & Enrollment Bug

### 3.1 The Observed Failure
In `EnrollmentWizardDialog`, when clicking **RECORD VOICE SAMPLE (3.0s)**:
- The UI status changed to `Recording 3.0s... Speak 'OPEN' now!`.
- The sample progress indicator remained fixed at **`Sample 0 of 5`**.
- The user was unable to complete registration because the counter never advanced.

### 3.2 Root Cause Analysis

Our code audit and live runtime inspection revealed **four interrelated compounding defects**:

#### Defect 1: Synchronous SoundDevice Capture Blocking the Main Qt Event Loop
In `src/ui/enrollment_dialog.py`:
```python
def _on_record_sample(self):
    ...
    self.btn_record_sample.setEnabled(False)
    self.lbl_feedback.setText("Recording 3.0s... Speak 'OPEN' now!")
    self.repaint()

    try:
        audio = self.recorder.record_seconds(3.0)  # <-- CRITICAL DEFECT
        valid, msg = self.session.add_sample(audio)
```
In `src/audio/recorder.py`:
```python
recording = self._sd.rec(..., samplerate=16000, channels=1, dtype="float32", device=self.device_index)
self._sd.wait()  # <-- BLOCKS UI THREAD FOR 3,000 MILLISECONDS
```
Because `record_seconds()` invokes `sounddevice.wait()` synchronously directly on the GUI thread, the Qt event loop was completely frozen. No countdown timers could tick, repainting was halted, and user events were discarded.

#### Defect 2: Virtual Audio Device Selection Producing Absolute Digital Silence
In Windows environments with virtual webcam software or third-party audio drivers (e.g., `e2eSoft iVCam`), `sounddevice.query_devices()` enumerates virtual capture devices ahead of physical hardware.
When `device_index` was `None` or defaulted to device index `0`/`1`, the application attached to `Microphone (e2eSoft iVCam)`.
Our live diagnosis revealed:
- Captured signal RMS: `0.0000146` (pure digital silence).
- Max amplitude: `0.0000305`.

#### Defect 3: VAD Energy Threshold Rejection without User Feedback
In `src/authentication/enrollment.py`:
```python
# 2. VAD check
has_speech, trimmed, vad_metrics = self.vad.analyze(audio)
if not has_speech or len(trimmed) == 0:
    return False, f"Voice activity check failed: {vad_metrics.get('reason', 'No speech detected')}."
```
When silent audio from the default input device was fed into `vad.analyze()`, `VoiceActivityDetector` evaluated:
- Energy threshold: `0.015`.
- Signal RMS: `0.000014` $\ll 0.015$.
- `total_speech_frames = 0` $\rightarrow$ `has_speech = False`.
- `add_sample()` returned `False`.

Because `valid == False`, `progress_bar.setValue(cur)` was **never executed**, leaving the UI counter permanently at `0 of 5`.

#### Defect 4: Lack of Sample Independence and Audio Playback
The legacy desktop dialog treated enrollment as an opaque "black-box" sequence without allowing the user to:
1. Visually monitor microphone input levels prior to clicking record.
2. Play back captured recordings to hear their own voice.
3. Select their microphone explicitly from a dropdown.
4. Delete or re-record an individual sample among the 5.

---

## 4. Web Architecture Solution

Migrating to a **FastAPI backend + React/TypeScript web application** completely eliminates these desktop audio driver issues:
1. **Client-Side Audio Capture**: The browser handles microphone enumeration and permissions via `navigator.mediaDevices.getUserMedia()`, presenting a live VU meter and waveform visualizer.
2. **Audio File Integrity**: Audio is captured via the browser's `MediaRecorder` API as high-fidelity Opus/WebM or standard PCM WAV, and sent to the backend as a standard `multipart/form-data` payload.
3. **Independent Sample Management**: The frontend stores 5 distinct sample slots with independent states (`EMPTY`, `RECORDED`, `VALIDATED`, `ERROR`), with instant browser-native `<audio>` playback and per-sample re-record/delete controls.
4. **Authoritative Backend Validation**: The FastAPI backend validates audio duration, signal energy, VAD, Vosk command recognition, and extracts 192-dim speaker embeddings before approving each slot.

---

## 5. Subsystem Audit & Preservation Strategy

| Subsystem | Existing Technology | Evaluation | Preservation & Migration Plan |
|---|---|---|---|
| **Command Recognition (ASR)** | Vosk (offline Kaldi) | Robust, offline, zero hallucination | **Preserve**: Wrap in `VoskService`, running on backend thread pool |
| **Speaker Verification** | SpeechBrain ECAPA-TDNN / Acoustic Fallback | 192-dim x-vectors, cosine matching | **Preserve**: Wrap in `BiometricService`, keeping same embedding structure |
| **Database** | SQLite (`voice_door.db`) | Relational, strict schema, indexed | **Preserve**: Retain existing tables and data; add ORM/repository wrapper |
| **Hardware Control** | PySerial + Arduino UNO | Smooth servo motion, 115200 baud | **Preserve**: Retain `ArduinoDoorController` and firmware protocol |
| **Security Lockout** | 5 consecutive failures = 30s | Database-backed, persists across restarts | **Preserve**: Expose status via REST & WebSocket |
| **User Interface** | PySide6 Desktop GUI | Rigid, desktop-only, audio issues | **Migrate**: Full replacement with React 19 + TypeScript + Vite + Tailwind CSS |
