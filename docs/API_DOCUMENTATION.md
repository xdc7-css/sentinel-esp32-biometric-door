# REST & WEBSOCKET API DOCUMENTATION
## Authorized Voice-Controlled Smart Door System
**Version:** 2.0.0  
**Base URL:** `http://localhost:8000` (or `http://<LAN_IP>:8000`)  
**WebSocket URL:** `ws://localhost:8000/ws/events`  

---

## 1. Authentication Endpoints

### 1.1 Verify Spoken Access Command
- **Endpoint:** `POST /api/auth/verify-voice`
- **Content-Type:** `multipart/form-data`
- **Parameters:**
  - `audio_file`: Binary audio stream (`.wav`, `.webm`, `.ogg`, `.flac`)
- **Response (200 OK):**
```json
{
  "access_granted": true,
  "decision": "GRANTED",
  "speaker_name": "Hussein Ali",
  "student_id": "U20210045",
  "user_id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
  "photo_url": "/api/users/photo/9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
  "recognized_command": "OPEN",
  "command_confidence": 0.95,
  "similarity_score": 0.842,
  "similarity_threshold": 0.70,
  "door_state": "UNLOCKED",
  "message": "Access Granted. Welcome, Hussein Ali!",
  "lockout_remaining_seconds": null,
  "detail": "Linguistic command and speaker biometric identity successfully verified."
}
```

### 1.2 Query Security Lockout Status
- **Endpoint:** `GET /api/auth/lockout-status`
- **Response:**
```json
{
  "lockout_active": false,
  "remaining_seconds": 0.0,
  "failed_attempts": 0
}
```

---

## 2. Biometric Enrollment Endpoints

### 2.1 Start 5-Sample Enrollment Session
- **Endpoint:** `POST /api/enrollment/start`
- **Body:**
```json
{
  "full_name": "Hussein Ali",
  "student_id": "U20210045"
}
```
- **Response (200 OK):**
```json
{
  "session_id": "4a1e944c-3549-4976-b5cf-3b957640c793",
  "full_name": "Hussein Ali",
  "student_id": "U20210045",
  "target_samples": 5,
  "collected_count": 0,
  "is_ready_to_finalize": false,
  "samples": [
    { "slot_index": 1, "is_valid": false, "status": "PENDING" },
    { "slot_index": 2, "is_valid": false, "status": "PENDING" },
    { "slot_index": 3, "is_valid": false, "status": "PENDING" },
    { "slot_index": 4, "is_valid": false, "status": "PENDING" },
    { "slot_index": 5, "is_valid": false, "status": "PENDING" }
  ],
  "photo_attached": false
}
```

### 2.2 Upload Personal Photograph
- **Endpoint:** `POST /api/enrollment/{session_id}/photo`
- **Content-Type:** `multipart/form-data`
- **Parameters:** `photo` (PNG, JPG, WEBP)

### 2.3 Upload and Validate Voice Sample
- **Endpoint:** `POST /api/enrollment/{session_id}/sample/{slot_index}`
- **Content-Type:** `multipart/form-data`
- **Parameters:** `audio_file` (PCM WAV / WebM)
- **Response (200 OK):**
```json
{
  "success": true,
  "message": "Sample 1 verified successfully (1/5 completed).",
  "sample": {
    "slot_index": 1,
    "is_valid": true,
    "status": "VALIDATED",
    "duration_sec": 2.85,
    "snr_db": 22.4,
    "rms_energy": 0.045,
    "asr_command": "OPEN",
    "asr_confidence": 0.95,
    "audio_url": "/api/enrollment/4a1e944c-3549-4976-b5cf-3b957640c793/sample/1/audio"
  },
  "valid_count": 1,
  "is_ready_to_finalize": false
}
```

### 2.4 Stream Sample Audio for Playback
- **Endpoint:** `GET /api/enrollment/{session_id}/sample/{slot_index}/audio`
- **Response:** Standard audio stream (`Content-Type: audio/wav`)

### 2.5 Delete / Reset Individual Sample Slot
- **Endpoint:** `DELETE /api/enrollment/{session_id}/sample/{slot_index}`
- **Response:** `{"success": true, "message": "Sample 2 reset successfully."}`

### 2.6 Finalize Enrollment
- **Endpoint:** `POST /api/enrollment/{session_id}/finalize`
- **Response (200 OK):**
```json
{
  "success": true,
  "user": {
    "user_id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
    "full_name": "Hussein Ali",
    "student_id": "U20210045",
    "status": "ACTIVE",
    "sample_count": 5,
    "photo_url": "/api/users/photo/9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d"
  },
  "mean_consistency": 0.884,
  "message": "User Hussein Ali (U20210045) successfully enrolled into Authorized Directory!"
}
```

---

## 3. User Management Endpoints

- `GET /api/users` — List all registered users (optional `?search=`).
- `GET /api/users/{user_id}` — Get single user.
- `PATCH /api/users/{user_id}/status` — Toggle status (`{"status": "ACTIVE" | "DISABLED"}`).
- `DELETE /api/users/{user_id}` — Permanently remove user, embeddings, and photo.
- `GET /api/users/photo/{identifier}` — Serve user portrait photo.
- `POST /api/users/{user_id}/photo` — Update portrait photo.

---

## 4. Hardware Actuation Endpoints

- `GET /api/hardware/status` — Returns serial connection, door state, COM port, baud rate, lockout status.
- `POST /api/hardware/command` — Direct manual command (`{"command": "OPEN" | "CLOSE" | "PING" | "STATUS" | "TEST"}`).
- `POST /api/hardware/connect?port=AUTO` — Connects serial COM port.
- `POST /api/hardware/disconnect` — Closes serial connection.

---

## 5. Audit History & System Endpoints

- `GET /api/logs` — Query access logs (`?decision=GRANTED|DENIED`, `?search=`, `?limit=100`).
- `GET /api/logs/export/csv` — Download CSV spreadsheet.
- `GET /api/system/stats` — Dashboard KPIs.
- `GET /api/system/settings` — Thresholds and parameters.
- `PUT /api/system/settings` — Update and persist configuration.

---

## 6. Real-Time WebSocket Channel (`/ws/events`)

Duplex connection streaming system events:
```json
{
  "event": "DOOR_STATE_CHANGED",
  "timestamp": "2026-11-24T13:40:00.000Z",
  "data": {
    "door_state": "UNLOCKED",
    "auto_lock_remaining": 4.8
  }
}
```
Event types: `INITIAL_STATUS`, `DOOR_STATE_CHANGED`, `ACCESS_GRANTED`, `ACCESS_DENIED`, `SERIAL_LOG_ENTRY`, `DOOR_COUNTDOWN_TICK`.
