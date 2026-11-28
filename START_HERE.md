# QUICKSTART GUIDE: START HERE
## AUTHORIZED VOICE-CONTROLLED DOOR SYSTEM
### Arduino UNO + SG90 Servo Actuator + Python 3.11/3.12 + Windows 11

Welcome to the **Authorized Voice-Controlled Door System**. This guide provides the fastest path to configure, test, and run the project on Windows 11.

---

## 1. Quick Verification (30-Second Sanity Check)

You can immediately verify the entire software stack, database, biometric engine, visual photo storage, security lockout system, and serial state machine without hardware attached:

```powershell
cd "C:\Users\InteL\.gemini\antigravity\scratch\authorized_voice_door"

# Run all 36 automated unit & integration tests
python tests/run_all_tests.py

# Run a headless demonstration cycle
python app.py --headless-demo --mock
```

---

## 2. Five-Step Complete Setup

### Step 1: Install Python Dependencies
```powershell
pip install -r requirements.txt
```

### Step 2: Download Offline Vosk Speech Model
1. Download the lightweight model (~40 MB): [vosk-model-small-en-us-0.15.zip](https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip)
2. Extract into `models/vosk/` so the path is:
   `models/vosk/vosk-model-small-en-us-0.15/`

*(SpeechBrain ECAPA-TDNN automatically caches into `models/ecapa_tdnn/` on first launch; in offline environments without torch/speechbrain, the system automatically runs the normalized spectral power acoustic fallback).*

### Step 3: Wire the Hardware
Connect your SG90 servo and Arduino UNO according to the electrical guide:
- **SG90 Red (+5V)** $\rightarrow$ **External +5V Regulated Supply** (Never Arduino 5V pin!)
- **SG90 Brown (GND)** $\rightarrow$ **External Power Supply GND**
- **SG90 Orange (Signal)** $\rightarrow$ **Arduino UNO Pin D9**
- **External Supply GND** $\rightarrow$ **Arduino UNO GND Pin** (Common Ground Reference)

*(Full electrical details and diagrams in [docs/HARDWARE_WIRING.md](docs/HARDWARE_WIRING.md)).*

### Step 4: Flash Arduino UNO Firmware
- **Option A (PlatformIO CLI)**:
  ```powershell
  pio run -d firmware/arduino_uno --target upload
  ```
- **Option B (Arduino IDE)**:
  Open `firmware/arduino_uno/arduino_uno.ino`, select Board **Arduino Uno**, select your **COM port**, and click **Upload**.

### Step 5: Launch the Application
```powershell
python app.py
```

---

## 3. How to Demonstrate to Reviewers / Evaluators

1. **Connect Arduino**:
   - In the **DASHBOARD**, click **CONNECT ARDUINO**. The indicator card turns green: `CONNECTED (Hardware)` or `CONNECTED (Simulated)` when running with `--mock`.
2. **Register Authorized Users with Photo**:
   - Go to **+ ENROLL NEW USER** (or click **ADD USER** in **AUTHORIZED USERS**).
   - Enter name (`Hussein Ali`) and Student ID (`U20210045`).
   - Click **BROWSE PHOTO...** and select a portrait image (PNG/JPG/WEBP). Notice the real-time photo preview.
   - Click **Record Sample** 5 times while speaking **"OPEN"**.
   - Click **COMPLETE ENROLLMENT**.
3. **Test Successful Authorized Entry**:
   - Go to **DASHBOARD** $\rightarrow$ Click **START LISTENING**.
   - Enrolled user speaks **"OPEN"**.
   - Observe:
     - The Live Identity Recognition card displays Hussein's registered photograph, full name, student ID, and similarity score ($>0.70$).
     - The 2D animated door panel visually swings open.
     - The Arduino acknowledges `ACK:OPEN` and the physical SG90 servo rotates to $90^\circ$ (unlocked).
     - The auto-lock countdown timer counts down from 5.0 seconds.
     - After 5 seconds, the door automatically closes and re-locks ($10^\circ$).
4. **Test Impostor Rejection (Strict Visual Privacy)**:
   - Have an un-enrolled person say **"OPEN"**.
   - Observe:
     - The Live Identity Card switches to **`ACCESS DENIED`** with the label **`UNKNOWN USER`** and a red prohibition icon.
     - **No enrolled user photos or names are displayed.**
     - The servo remains completely motionless.
5. **Test Security Lockout**:
   - Repeat 5 unauthorized attempts in a row.
   - Observe: The system triggers a **30-second Security Lockout**. Listening is blocked, the lockout overlay countdown is displayed, and closing and restarting the application preserves the remaining lockout duration.
6. **Inspect Audit History & Hardware Telemetry**:
   - Go to **ACCESS HISTORY** to review timestamped logs filtered by category (`Authentication`, `Security Alerts`, `Lockout Events`, `Hardware Events`).
   - Go to **HARDWARE STATUS** to test servo movement and inspect the live UART communication console.

---

## 4. Documentation Index

- **System Architecture**: [docs/SYSTEM_ARCHITECTURE.md](docs/SYSTEM_ARCHITECTURE.md)
- **Electrical Wiring & Safety Guide**: [docs/HARDWARE_WIRING.md](docs/HARDWARE_WIRING.md)
- **Windows 11 Installation Guide**: [docs/INSTALLATION.md](docs/INSTALLATION.md)
- **Operator & User Manual**: [docs/USER_GUIDE.md](docs/USER_GUIDE.md)
- **Troubleshooting Guide**: [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)
- **Testing & Verification Report**: [docs/TESTING_REPORT.md](docs/TESTING_REPORT.md)
