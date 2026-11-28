# USER GUIDE & OPERATIONAL MANUAL
## Authorized Voice-Controlled Smart Door System

---

## 1. Overview of Web Pages

The web application features six main views accessible via the left sidebar:

1. **DASHBOARD**: Central security operations monitor.
2. **AUTHORIZED USERS**: Identity directory, status toggles, and photo manager.
3. **+ ENROLL NEW USER**: 5-sample biometric voice enrollment wizard.
4. **ACCESS HISTORY**: Immutable audit trail with CSV export.
5. **HARDWARE STATUS**: Live serial terminal and servo diagnostic tools.
6. **SETTINGS**: Calibrated thresholds, auto-lock timing, and COM port configuration.

---

## 2. Enrolling an Authorized User (Step-by-Step)

The enrollment process takes approximately 45 seconds:

```
[ Step 1: Personal Credentials ] ---> [ Step 2: 5 Voice Samples ] ---> [ Step 3: Complete & Save ]
  - Full Name                           - Sample 1: Speak "OPEN"          - Auto Centroid Embedding
  - Student / User ID                   - Sample 2: Speak "OPEN"          - Intra-Consistency Check
  - Upload Portrait Photo               - Sample 3: Speak "OPEN"          - Permanent SQLite Storage
                                        - Sample 4: Speak "OPEN"
                                        - Sample 5: Speak "OPEN"
```

1. Navigate to **+ ENROLL NEW USER**.
2. Enter the candidate's **Full Name** (e.g., `Hussein Ali`).
3. Enter their unique **Student / User ID** (e.g., `U20210045`).
4. Click **BROWSE PHOTO** and select a clear portrait image (PNG, JPG, WEBP).
5. Click **START VOICE BIOMETRIC ENROLLMENT**. Credentials lock for this session.
6. When prompted by the browser, click **Allow** for microphone access.
7. Click **RECORD SAMPLE #1** and speak the access command **"OPEN"** clearly.
8. The system validates the sample (checks duration, SNR, energy, and speech content) and marks Slot 1 as **VERIFIED**.
9. Click the **Play** ($\blacktriangleright$) icon to listen to your recorded sample. If needed, click **Delete** ($\text{trash}$) to re-record that individual sample without affecting other slots.
10. Repeat for samples 2, 3, 4, and 5.
11. When all 5 samples are green, click **COMPLETE REGISTRATION & SAVE BIOMETRIC PROFILE**.
12. The system calculates the centroid embedding, assesses intra-speaker consistency, and commits the user to the database.

---

## 3. Testing Physical Access & Impostor Rejection

### Scenario A: Authorized Entry
1. Navigate to the **DASHBOARD**.
2. Click the central microphone button.
3. Enrolled user speaks **"OPEN"**.
4. **Observations**:
   - The **Live Identity Card** displays the user's registered portrait photograph, full name, student ID, and similarity score ($>70\%$).
   - The **Door Visualizer** swings open to $90^\circ$.
   - The physical SG90 servo turns to $90^\circ$ (unlocked).
   - An auto-lock countdown begins from $5.0\text{ seconds}$.
   - After 5 seconds, the door closes and re-locks automatically ($10^\circ$).

### Scenario B: Impostor / Unknown Speaker Rejection
1. Have an un-enrolled person click the microphone and speak **"OPEN"**.
2. **Observations**:
   - The **Live Identity Card** switches to **ACCESS DENIED** with an **UNKNOWN USER** prohibition badge.
   - **Privacy Protection**: No enrolled user photograph or candidate name is leaked.
   - The servo remains completely stationary at $10^\circ$ (locked).
   - An audit alert is recorded in **ACCESS HISTORY**.

### Scenario C: 30-Second Security Lockout
- After **5 consecutive failed attempts**, the system enters **SECURITY LOCKOUT**:
  - Voice authentication is blocked for 30 seconds.
  - A red warning banner and countdown are displayed.
  - The lockout state is persisted in SQLite and survives application restarts.
