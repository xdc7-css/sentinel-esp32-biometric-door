# WEB APPLICATION MIGRATION PLAN
## Authorized Voice-Controlled Smart Door System

---

## 1. Migration Goals & Target Stack

The goal of this migration is to modernize the existing project from a PySide6 desktop GUI into a high-performance, responsive Full-Stack Web Application while strictly preserving:
- All core biometric models (SpeechBrain ECAPA-TDNN & acoustic fallback).
- Offline speech recognition (Vosk grammar-constrained Kaldi engine).
- SQLite user profiles, photos, and historical access audit trails.
- Arduino UNO firmware communication (PySerial 115200 baud).

### Selected Technology Stack:

| Tier | Technology | Description |
|---|---|---|
| **Frontend Framework** | **React 19 + TypeScript** | Component-driven UI with strict type safety |
| **Build Tooling** | **Vite** | Sub-second HMR and optimized ES modules bundling |
| **Styling & Design** | **Tailwind CSS** | Dark-mode enterprise palette (`#090D14`, `#0D1420`, `#141D2B`) |
| **Iconography & Visuals** | **Lucide Icons + Recharts** | High-density telemetry & access analytics |
| **Audio Capture** | **MediaRecorder + Web Audio API** | Real-time VU meter, canvas waveform, audio blob capture |
| **Backend Framework** | **FastAPI (Python 3.11/3.12)** | Asynchronous REST endpoints, Pydantic validation, CORS |
| **Real-Time Layer** | **WebSockets (`/ws/events`)** | Duplex event streaming for door state, telemetry, and audio |
| **Database** | **SQLite3** | `data/voice_door.db` with user and log repositories |
| **Embedded Gateway** | **PySerial** | Threaded UART communication to Arduino UNO on COM port |

---

## 2. Directory Structure

```
x:\DOOR
├── backend/
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py                     # FastAPI application factory & routes
│   │   ├── config.py                   # Environment & settings abstraction
│   │   ├── api/
│   │   │   ├── __init__.py
│   │   │   ├── auth_routes.py          # /api/auth/verify-voice (access control)
│   │   │   ├── user_routes.py          # /api/users (CRUD, profile photos)
│   │   │   ├── enrollment_routes.py    # /api/enrollment (validate sample, finalize)
│   │   │   ├── hardware_routes.py      # /api/hardware (status, ping, open, close, config)
│   │   │   ├── history_routes.py       # /api/logs (filtering, CSV export)
│   │   │   └── system_routes.py        # /api/system (health, stats, thresholds)
│   │   ├── schemas/
│   │   │   └── schemas.py              # Pydantic request/response models
│   │   ├── services/
│   │   │   ├── audio_service.py        # Audio normalization & SNR/VAD checks
│   │   │   ├── biometric_service.py    # ECAPA-TDNN embedding extractor
│   │   │   ├── speech_service.py       # Vosk speech recognizer wrapper
│   │   │   ├── enrollment_service.py   # Multi-sample session management
│   │   │   ├── door_service.py         # Door state coordinator & lockout engine
│   │   │   └── serial_service.py       # PySerial hardware connection manager
│   │   └── websocket/
│   │       └── connection_manager.py   # WebSocket broadcast manager
├── frontend/
│   ├── package.json
│   ├── tsconfig.json
│   ├── vite.config.ts
│   ├── tailwind.config.js
│   ├── index.html
│   └── src/
│       ├── main.tsx
│       ├── App.tsx
│       ├── layouts/
│       │   └── MainLayout.tsx          # Sidebar navigation + header + status pill
│       ├── pages/
│       │   ├── DashboardPage.tsx       # Interactive 2D door, live auth card, metrics
│       │   ├── UsersPage.tsx           # User directory, search, filter, status toggles
│       │   ├── EnrollmentPage.tsx      # 5-sample voice wizard + photo upload + VU meter
│       │   ├── HistoryPage.tsx         # Filterable event logs with CSV export
│       │   ├── HardwarePage.tsx        # Serial terminal, servo test, ping, diagnostics
│       │   └── SettingsPage.tsx        # Thresholds, timeouts, COM port selection
│       ├── components/
│       │   ├── DoorVisualizer.tsx      # Animated SVG door with lock mechanism
│       │   ├── AudioRecorderWidget.tsx # Web Audio microphone recording with waveform
│       │   ├── LiveIdentityCard.tsx    # Access granted/denied multimodal card
│       │   └── MetricCard.tsx          # High-density telemetry cards
│       ├── hooks/
│       │   ├── useWebSocket.ts         # Real-time event subscription with auto-reconnect
│       │   └── useAudioRecorder.ts     # MediaRecorder hook with live RMS level
│       ├── services/
│       │   └── api.ts                  # Axios/Fetch client for REST endpoints
│       └── types/
│           └── index.ts                # TypeScript interface definitions
├── data/                               # Preserved database, photos, and logs
├── models/                             # Preserved Vosk and ECAPA-TDNN models
├── firmware/                           # Preserved Arduino sketch
└── docs/                               # Re-engineered documentation
```

---

## 3. WebSocket Event Schema

All real-time notifications follow a standardized JSON envelope:
```json
{
  "event": "DOOR_STATE_CHANGED",
  "timestamp": "2026-11-24T13:30:00.000Z",
  "data": {
    "door_state": "UNLOCKED",
    "servo_angle": 90,
    "user": {
      "full_name": "Hussein Ali",
      "student_id": "U20210045",
      "photo_url": "/api/users/photo/U20210045"
    },
    "similarity": 0.842,
    "command": "OPEN",
    "auto_lock_countdown": 5.0
  }
}
```

### Supported Events:
- `SYSTEM_STATUS`
- `DOOR_STATE_CHANGED`
- `ACCESS_GRANTED`
- `ACCESS_DENIED`
- `SECURITY_LOCKOUT_TRIGGERED`
- `SECURITY_LOCKOUT_CLEARED`
- `HARDWARE_CONNECTED`
- `HARDWARE_DISCONNECTED`
- `SERIAL_LOG_ENTRY`
- `ENROLLMENT_PROGRESS`
