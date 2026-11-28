# SENTINEL — Authorized Voice & Face Controlled Door System

> **Course / Subject:** **Embedded Systems Laboratory Project**  
> **Architecture:** Multimodal Biometric Security Platform (Voice Verification + Facial Recognition + Liveness) powered by **FastAPI**, **React 19 / TypeScript**, **Python 3.12**, and **ESP32 DevKit V1**

---

## Project Team — Students Names

| ID / الرقم | Student Name / اسم الطالب |
| :---: | :--- |
| **28** | **حسين علي جاسب** |
| **29** | **حسين علي حسن** |
| **67** | **سجاد عباس نعمة** |
| **75** | **طه قاسم جبار** |
| **25** | **حسين خليل لفتة** |
| **23** | **حسين اياد عبد الرزاق** |

---

## Live System Preview & Diagrams

### Web Security Control Portal (`http://localhost:8000`)
![SENTINEL Dashboard](docs/images/sentinel_dashboard.png)

### Multimodal Biometric & Security Architecture
![Multimodal Biometric Security Pipeline](docs/images/multimodal_architecture.png)

### ESP32 Hardware Wiring Schematic
![ESP32 Hardware Wiring Diagram](docs/images/esp32_wiring_diagram.png)

---

## System Overview & Authentication Modes

**SENTINEL** eliminates the vulnerability of basic voice-triggered locks by enforcing real **server-side biometric authentication** before actuating the physical door lock over USB Serial.

### Supported Authentication Modes (Configurable in Settings)
1. **`DUAL` — Dual Biometric Authentication (`Voice -> Face`)**
   - **Step 1 (Voice First):** Captures live 16 kHz audio, validates acoustic quality (VAD + SNR), checks spectral anti-replay cache (`VoiceAntiReplayGuard`), verifies spoken configurable challenge phrase (`"OPEN THE DOOR"` via offline **Vosk ASR**), and matches speaker embedding. Door remains **LOCKED** (`VOICE_STEP_VERIFIED`).
   - **Step 2 (Face Second):** Opens live webcam, captures multi-frame sequence, runs **MediaPipe 3D FaceLandmarker** presentation-attack detection (temporal motion, 3D Z-depth relief, blink/pose blendshapes, screen glare, print chrominance), and matches **SFace 128-d** embedding.
   - **Strict Identity Binding:** Access is granted **ONLY** if `voice_user_id == face_user_id` for the same active session. Cross-user combinations return **`IDENTITY_MISMATCH`** and keep the door locked.
2. **`VOICE_ONLY`** — Spoken challenge phrase + speaker biometric verification + voice anti-replay protection.
3. **`FACE_ONLY`** — Webcam multi-frame facial recognition + anti-spoofing liveness verification.

### Core Security Guarantees
- **Encrypted Biometrics at Rest:** All voice (`embedding_blob`) and facial (`face_embedding_blob`) templates are encrypted with **AES-128-CBC + HMAC-SHA256 (`Fernet`)** inside SQLite (`data/voice_door.db`).
- **Display Photo Separation:** Profile avatar photographs are kept separate from biometric vectors and are **never returned or rendered** on denied, disabled, spoofed, or mismatch attempts.
- **Tamper Lockout & Admin PIN:** Configurable max failed attempts & lockout duration persisted in SQLite, plus optional Admin PIN lock (`X-Admin-Pin`) protecting security threshold changes.
- **Honest Hardware Telemetry:** Reports exact state (`auth_granted`, `command_sent`, `hardware_ack`, `door_state`, and `SIM` vs physical serial connection).

---

## Hardware Wiring Guide (ESP32 + Relay + 12V Solenoid Lock)

### 1. Bill of Materials (BOM)
| # | Component | Specification | Purpose |
| :---: | :--- | :--- | :--- |
| 1 | **Microcontroller** | **ESP32 DevKit V1** (38-pin, CP2102/CH340) | USB Serial controller driving GPIO26 |
| 2 | **Relay Module** | **5V 1-Channel Relay** (Optocoupler-isolated, Active-LOW) | Isolates 3.3V/5V logic from 12V solenoid |
| 3 | **Door Actuator** | **12V DC Electric Solenoid Lock** (Power-to-Unlock) | Physical door locking mechanism |
| 4 | **Power Source** | **12V DC Battery / Adapter** | Supplies solenoid coil current |
| 5 | **Flyback Diode** | **1N4007** (or 1N5408) Rectifier Diode | Suppresses reverse inductive EMF spikes |
| 6 | **Inline Fuse** | **2A – 3A Fast-Blow Fuse** | Overcurrent & short-circuit protection |

### 2. Pin-to-Pin Connections

#### A. Logic Side (`ESP32 <-> 5V Relay Module`)
| Relay Module Pin | ESP32 DevKit V1 Pin | Notes |
| :--- | :--- | :--- |
| **`IN`** (Signal) | **`GPIO26`** (Pin D26) | Trigger control (`RELAY_ACTIVE_LOW = true`) |
| **`VCC`** (Power) | **`VIN` / `5V`** | +5V power from ESP32 USB bus |
| **`GND`** (Ground) | **`GND`** | Common ground reference |

> *(Onboard ESP32 blue status LED uses `GPIO2`.)*

#### B. Load Side (`12V Battery <-> Relay <-> Solenoid Lock`)
| From | To | Notes |
| :--- | :--- | :--- |
| **Battery `+12V`** | **Inline Fuse (2A–3A)** | Overcurrent safety |
| **Fuse Output** | **Relay `COM`** | Common terminal |
| **Relay `NO`** (Normally Open) | **Solenoid Lock `(+)`** | Energized only when unlocked |
| **Solenoid Lock `(-)`** | **Battery `(-)` GND** | Power return path |
| **`1N4007` Cathode (Band)** | **Solenoid Lock `(+)`** | Directly across solenoid terminals |
| **`1N4007` Anode** | **Solenoid Lock `(-)`** | Absorbs back-EMF kickback when relay opens |

### 3. Flashing ESP32 Firmware (`firmware/esp32_door_lock/esp32_door_lock.ino`)
- **Arduino IDE:** Select **DOIT ESP32 DEVKIT V1**, open `firmware/esp32_door_lock/esp32_door_lock.ino`, select your COM port, and click **Upload**.
- **PlatformIO CLI:**
  ```powershell
  pio run -d firmware/esp32_door_lock -t upload
  ```
- **Serial Protocol (`115200 baud, 8N1`):** Supports `UNLOCK` / `OPEN`, `LOCK` / `CLOSE`, `STATUS`, `PING` (`-> PONG`), and `SET_TIMEOUT:<ms>`. Safety auto-relock timer defaults to `3000ms` to protect the solenoid coil from overheating.

*(Alternative Arduino UNO firmware is also preserved in `firmware/arduino_uno/arduino_uno.ino`.)*

---

## Quickstart & One-Command Launch

### 1. First-Time Setup (After Cloning)
```powershell
pip install -r requirements.txt
cd frontend
npm install
npm run build
cd ..
```
*(Ensure offline models are placed in `models/vosk/vosk-model-small-en-us-0.15/` and `models/face/` — `RUN ESP32` automatically checks Python, packages, models, and serial ports on launch.)*

### 2. Launch with One Command
From Windows PowerShell, Command Prompt, or by double-clicking [`RUN ESP32.bat`](RUN%20ESP32.bat):
```powershell
RUN ESP32
```
*(If calling directly inside `x:\DOOR` without `PATH`, use `.\RUN ESP32`. Optional flags: `--no-browser`, `--restart`.)*

### 3. Run Automated Verification Suite (`53 Tests`)
```powershell
python tests/run_all_tests.py
```
Covers Serial protocol, Door state controller, Speaker verification, Authorization engine, SQLite database encryption, FastAPI endpoints, and full Multimodal (`FACE_ONLY` / `VOICE_ONLY` / `DUAL` / Spoof / Identity Mismatch) test cases.

---

## Documentation Index
- [Multimodal Biometrics & Liveness Architecture](docs/MULTIMODAL_BIOMETRICS_ARCHITECTURE.md)
- [ESP32 Hardware Wiring & Firmware Guide](docs/ESP32_HARDWARE_WIRING.md)
- [System Architecture](docs/SYSTEM_ARCHITECTURE.md)
- [API Documentation](docs/API_DOCUMENTATION.md)
- [Troubleshooting Guide](docs/TROUBLESHOOTING.md)
