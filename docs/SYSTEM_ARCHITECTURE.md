# SYSTEM ARCHITECTURE & TECHNICAL SPECIFICATION
## Authorized Voice-Controlled Smart Door System
**Platform:** Modern Web Application (FastAPI + React 19 / TypeScript)  
**Embedded Target:** Arduino UNO (ATmega328P @ 16 MHz) + SG90 Micro-Servo  
**Operating Systems:** Windows 11 / Linux / macOS  

---

## 1. High-Level Architecture Overview

The system operates as a distributed multimodal physical access control platform. Client devices run a responsive React web interface that communicates over HTTP/REST and WebSockets with an asynchronous FastAPI application. The backend performs offline speech recognition, speaker verification, database transaction management, and serial hardware actuation.

```mermaid
graph TB
    subgraph ClientBrowser["Client Browser Tier (React 19 + TypeScript)"]
        UI["Modern Security Dashboard (Tailwind CSS)"]
        WebAudio["Web Audio API / MediaRecorder"]
        WSC["WebSocket Event Client"]
    end

    subgraph BackendTier["Server Backend Tier (FastAPI / Python 3.12)"]
        API["FastAPI REST & WebSocket Controllers"]
        AuthEngine["Authorization State Machine & Security Lockout"]
        EnrollEngine["5-Sample Enrollment & Consistency Engine"]
        
        subgraph MLSpeech["Speech & Biometrics Subsystem"]
            Vosk["Vosk Offline ASR (Kaldi)"]
            ECAPA["SpeechBrain ECAPA-TDNN (192-dim x-vector)"]
            VAD["Time-Domain Energy VAD & Preprocessing"]
        end
        
        subgraph DataLayer["Storage Layer (SQLite3)"]
            DB[(voice_door.db)]
            PhotoStorage["User Photo Storage (PNG/JPG)"]
            LogRepo["Audit Trail & Category Repository"]
        end

        subgraph HardwareLayer["Embedded Interface Tier"]
            SerialMgr["PySerial Manager (115200 Baud)"]
            DoorCtrl["Arduino Door Controller (ACK Protocol)"]
        end
    end

    subgraph EmbeddedHardware["Physical Hardware Tier"]
        Arduino["Arduino UNO (ATmega328P)"]
        SG90["SG90 Micro-Servo Actuator"]
        ExtPower["External Regulated 5V Supply (Common GND)"]
    end

    WebAudio -->|Multipart Audio Blob| API
    UI -->|REST Operations| API
    API <-->|Duplex Real-Time Events| WSC
    API --> AuthEngine
    API --> EnrollEngine
    AuthEngine --> MLSpeech
    EnrollEngine --> MLSpeech
    AuthEngine --> DataLayer
    EnrollEngine --> DataLayer
    AuthEngine --> DoorCtrl
    DoorCtrl --> SerialMgr
    SerialMgr <== USB Serial UART ==> Arduino
    Arduino -->|PWM Pin 9| SG90
    ExtPower --> SG90
    ExtPower -. Common Ground .- Arduino
```

---

## 2. Core Operational Flow & Decision Logic

Physical door actuation requires joint satisfaction of two independent criteria:
1. **Linguistic Accuracy**: Spoken command must equal `"OPEN"` with ASR confidence $\ge 0.60$.
2. **Biometric Identity**: Cosine similarity between the speaker's embedding and an enrolled active user profile must exceed $\theta = 0.70$.

```mermaid
flowchart TD
    Start["User speaks 'OPEN' into Browser Microphone"] --> Capture["Browser captures 3s Audio via MediaRecorder"]
    Capture --> Upload["POST /api/auth/verify-voice (WAV/WebM)"]
    Upload --> Normal["Audio Service: Normalize to 16kHz, Mono Float32"]
    Normal --> LockCheck{"Is System in 30s Security Lockout?"}
    LockCheck -- Yes --> DenyLockout["Block Request (Remaining Lockout Countdown)"]
    LockCheck -- No --> PreCheck{"VAD & SNR Check Passed?"}
    PreCheck -- No --> DenyQuiet["Reject: Silent / No Speech Detected"]
    PreCheck -- Yes --> VoskASR["Vosk Offline ASR Inference"]
    VoskASR --> CmdCheck{"Command == 'OPEN'?"}
    CmdCheck -- No --> LogFail["Increment Consecutive Failures"]
    CmdCheck -- Yes --> EmbExtract["Extract 192-dim ECAPA-TDNN Embedding"]
    EmbExtract --> MatchProfiles["Compute Cosine Similarity across Enrolled Active Users"]
    MatchProfiles --> SimCheck{"Top Similarity Score >= 0.70?"}
    SimCheck -- No --> LogFail
    SimCheck -- Yes --> GrantAccess["Decision: ACCESS_GRANTED"]
    GrantAccess --> ResetFailures["Reset Failed Attempts to 0"]
    GrantAccess --> SendArduino["Send UART Command 'OPEN\n' to Arduino UNO"]
    SendArduino --> HardwareACK{"Arduino Returns 'ACK:OPEN'?"}
    HardwareACK -- Yes --> RotateServo["SG90 Rotates from 10° (Locked) to 90° (Unlocked)"]
    RotateServo --> Broadcast["Broadcast ACCESS_GRANTED WebSocket Event with User Photo"]
    RotateServo --> Timer["Arduino Non-Blocking Timer: 5000ms"]
    Timer --> ReLock["SG90 Automatically Returns to 10° (Locked)"]
    ReLock --> BroadcastClose["Broadcast DOOR_STATE_CHANGED (LOCKED) Event"]
    LogFail --> CheckFive{"5 Consecutive Failures?"}
    CheckFive -- Yes --> TriggerLockout["Trigger 30s Security Lockout (Persisted in DB)"]
    CheckFive -- No --> DenyNormal["Decision: ACCESS_DENIED (Unknown User)"]
    TriggerLockout --> BroadcastDeny["Broadcast ACCESS_DENIED with Red Prohibition Icon"]
```

---

## 3. Physical & Embedded Security Architecture

1. **Hardware Power Isolation**: The SG90 servo draws up to 800mA stall current during abrupt turns. Drawing power from the Arduino 5V pin causes brownout resets. The system strictly adheres to an external regulated 5V power supply with common ground reference.
2. **Smooth Non-Blocking Actuation**: The firmware steps the servo by $1^\circ$ every 15ms, eliminating mechanical jerking and current spikes.
3. **State Machine Self-Recovery**: If communication is severed while unlocked, the firmware's internal hardware timer automatically forces the servo back to $10^\circ$ (safe locked state).
4. **Visual Impostor Privacy**: In the event of an access denial or unauthorized speaker, no enrolled user photograph, name, or candidate similarity score is ever displayed on the UI or leaked over the WebSocket.
