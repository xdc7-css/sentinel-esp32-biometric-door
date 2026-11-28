# INSTALLATION & QUICKSTART GUIDE
## Authorized Voice-Controlled Smart Door System
**Stack:** Python 3.11/3.12 (FastAPI) + React 19 / TypeScript (Vite + Tailwind CSS)

---

## 1. Prerequisites

- **Operating System:** Windows 11 / Windows 10 / Linux / macOS
- **Python:** Python 3.11 or Python 3.12 (64-bit)
- **Node.js:** Node.js v18+ or v20+ with npm
- **Hardware:** Arduino UNO R3 (Optional; software simulation activates automatically when disconnected)
- **Microphone:** Any standard USB, analog, or integrated laptop microphone

---

## 2. Step-by-Step Installation

### Step 1: Install Python Dependencies
From the project root (`x:\DOOR`):
```powershell
pip install -r requirements.txt
pip install soundfile python-multipart
```

### Step 2: Offline Speech Model (Vosk)
The lightweight Vosk speech model is located at `models/vosk/vosk-model-small-en-us-0.15/`.
If setting up on a new machine:
```powershell
Invoke-WebRequest -Uri "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip" -OutFile "models/vosk/model.zip"
Expand-Archive -Path "models/vosk/model.zip" -DestinationPath "models/vosk/" -Force
Remove-Item "models/vosk/model.zip"
```

### Step 3: Install Frontend Dependencies & Build SPA
```powershell
cd frontend
npm install
npm run build
cd ..
```
*(The production build output in `frontend/dist` is automatically served by FastAPI on port 8000).*

---

## 3. Running the Application

### Option A: Complete Unified Production Server (Single Command)
```powershell
python run_web.py
```
- Starts FastAPI server on port 8000.
- Serves the React web application at `http://localhost:8000/`.
- Accessible on local network at `http://<YOUR_IP>:8000/`.
- Automatically opens your default web browser.

### Option B: Development Mode (Hot Reloading)
**Terminal 1 (Backend):**
```powershell
python run_web.py --no-browser --reload
```
**Terminal 2 (Frontend with Vite HMR):**
```powershell
cd frontend
npm run dev
```
Open `http://localhost:5173/` in your browser.

---

## 4. Running the Test Suite

Execute all 40 automated unit, integration, and API tests:
```powershell
python tests/run_all_tests.py
```
Expected output:
```
Ran 40 tests in 4.2s
OK
=======================================================
TEST EXECUTION SUMMARY:
  Tests run:      40
  Passed:         40
  Failures:       0
  Errors:         0
=======================================================
```
