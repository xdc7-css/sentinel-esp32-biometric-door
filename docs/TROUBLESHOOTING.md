# COMPREHENSIVE TROUBLESHOOTING GUIDE
## Authorized Voice-Controlled Smart Door System

---

## 1. Voice Recording & Microphone Issues

### Symptom: Browser displays "Microphone access denied"
- **Cause**: Browser security permissions blocked access to the microphone.
- **Fix**:
  1. Click the lock/permission icon on the browser address bar (left of `localhost:8000`).
  2. Ensure **Microphone** is toggled to **Allow**.
  3. Reload the page.

### Symptom: Sample rejected with "Recording is silent or volume too low"
- **Cause**: Microphone input gain in Windows is muted or too low, or a virtual webcam driver is selected as default.
- **Fix**:
  1. In Windows: Go to **Settings** $\rightarrow$ **System** $\rightarrow$ **Sound** $\rightarrow$ **Input**.
  2. Ensure the active input device is your physical microphone (e.g. `Realtek Audio` or USB headset), not a virtual camera like `iVCam`.
  3. Set input volume to at least 75%-85%.
  4. In the web enrollment wizard, check that the green VU meter reacts when you speak.

### Symptom: "Sample voice does not match your other samples"
- **Cause**: Pairwise cosine similarity with previous samples dropped below 0.45 (e.g. whispering, shouting, or another person spoke).
- **Fix**: Speak in a natural, consistent tone across all 5 enrollment samples.

---

## 2. Arduino & Hardware Communication Issues

### Symptom: Hardware status displays "SIMULATED" instead of COM port
- **Cause**: No physical Arduino was detected, so the system safely initialized the built-in software simulation.
- **Fix**:
  1. Connect your Arduino UNO via USB.
  2. Open Windows **Device Manager** $\rightarrow$ **Ports (COM & LPT)** to find the assigned port (e.g., `COM3`, `COM4`, `COM5`).
  3. In the web application, go to **HARDWARE STATUS** or **SETTINGS**, enter your COM port, and click **Connect Arduino**.

### Symptom: Arduino reboots continuously when servo turns
- **Cause**: Powering the SG90 servo from the Arduino 5V pin causes inrush current brownouts.
- **Fix**: Power the SG90 directly from an **external 5V power supply (1A-2A)** and connect external GND to Arduino GND.

---

## 3. Speech Recognition & Biometrics Issues

### Symptom: ASR says "Command recognized as UNKNOWN instead of OPEN"
- **Cause**: Word was spoken too quietly, clipped, or muddled.
- **Fix**: Enunciate the word `"OPEN"` with clear vowels. Verify that the Vosk model exists in `models/vosk/vosk-model-small-en-us-0.15/`.

### Symptom: Security lockout active countdown
- **Cause**: 5 consecutive unauthorized attempts were triggered.
- **Fix**: Wait 30 seconds for the anti-tamper security timer to expire. The system will automatically return to `READY`.
