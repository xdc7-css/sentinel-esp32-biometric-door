# ESP32 Smart Voice-Controlled Door Lock — Hardware Wiring & Firmware Guide

## 1. System Overview

This hardware implementation interfaces an **ESP32 DevKit V1 (38-pin)** with a **12V DC Electric Solenoid Door Lock** controlled via a **5V Single Channel Relay Module**.

- **Host PC**: Handles microphone audio capture, Vosk offline ASR command recognition (`OPEN`), and SpeechBrain biometric speaker verification.
- **ESP32 Controller**: Receives high-level serial commands (`UNLOCK`, `LOCK`, `STATUS`, `PING`) over USB Serial at **115200 baud** and safely drives **GPIO26** to actuate the relay and solenoid.

---

## 2. Complete Hardware Bill of Materials (BOM)

| # | Component | Specification | Purpose |
|---|---|---|---|
| 1 | **Microcontroller** | ESP32 DevKit V1 (38-pin, CP2102/CH340) | Controls relay actuation via GPIO26 |
| 2 | **Relay Module** | 5V Single-Channel Relay (Optocoupler Isolated) | Isolates 3.3V/5V logic from 12V high-current lock |
| 3 | **Door Lock** | 12V DC Electric Solenoid Lock (Power-to-Unlock) | Physical door latching mechanism |
| 4 | **Power Source** | 12V DC Battery / Power Supply | Powers 12V solenoid lock |
| 5 | **Protection Diode** | 1N4007 or 1N5408 (1A - 3A Rectifier Diode) | Absorbs back-EMF inductive kickback from solenoid |
| 6 | **Safety Fuse** | 2A to 3A Fast-Blow Inline Fuse | Protects battery against short-circuits |

---

## 3. Exact Pin-to-Pin Wiring Table

### 3.1 Low-Voltage Logic Connections (ESP32 $\leftrightarrow$ Relay Module)

| Relay Module Pin | ESP32 DevKit V1 Pin | Description |
|---|---|---|
| **IN** (Signal) | **GPIO26** (Pin D26) | Logic signal controlling relay coil |
| **VCC** (Power) | **VIN / 5V** | Regulated +5V supply from USB |
| **GND** (Ground) | **GND** | Shared common logic ground |

> [!IMPORTANT]
> **Common Ground Rule**: The relay module's GND **must** be connected directly to an ESP32 GND pin to ensure a stable reference voltage for GPIO26 switching.

---

### 3.2 High-Voltage Power Connections (12V Battery $\leftrightarrow$ Relay $\leftrightarrow$ Solenoid Lock)

| From Terminal | To Terminal | Cable Color Recommendation | Notes |
|---|---|---|---|
| **Battery (+12V)** | **Inline Fuse (2A)** | Red | Protects against short circuits |
| **Inline Fuse (output)** | **Relay COM** (Common) | Red | Switched 12V supply input |
| **Relay NO** (Normally Open) | **Solenoid Lock (+)** | Red / White | Energized only when door is unlocked |
| **Solenoid Lock (-)** | **Battery (-)** [GND] | Black | Return path to battery |
| **Flyback Diode Cathode (Band)** | **Solenoid Lock (+)** | Across Terminals | **Must observe polarity!** |
| **Flyback Diode Anode** | **Solenoid Lock (-)** | Across Terminals | Reverse-biased during normal operation |

```
                +12V Battery
                     │
                 [Fuse 2A]
                     │
                 Relay COM
                    /  (Normally Open switch)
                 Relay NO
                     │
                     ├───[Cathode ──|◀── Anode]──┐ (1N4007 Flyback Diode)
                     │                           │
              Solenoid Lock (+)           Solenoid Lock (-)
                     │                           │
                     └───────────────────────────┴── Battery (-) [GND]
```

---

## 4. Electrical Safety & Protection Guidelines

### 4.1 Flyback Diode (Crucial Inductive Protection)
An electric solenoid lock consists of a heavy wire coil. When the relay contact opens, the collapsing magnetic field generates a reverse voltage spike (inductive kickback) often exceeding **200V to 400V**.
- Without a flyback diode, this spike arcs across relay contacts, degrades contact life, and radiates severe electromagnetic interference (EMI) that causes microcontroller resets.
- Wire a **1N4007** or **1N5408** diode directly across the solenoid lock terminals:
  - **Cathode (marked with a white/silver band)** connects to the **positive (+)** lock terminal.
  - **Anode** connects to the **negative (-)** lock terminal.

### 4.2 Solenoid Duty-Cycle & Thermal Protection
Standard 12V solenoid locks are **intermittent-duty devices (ED 10%–25%)**:
- Continuous energization for longer than **10–15 seconds** causes severe coil overheating, thermal breakdown, and permanent damage.
- The ESP32 firmware enforces a strict **non-blocking auto-relock safety timer** (`3000ms` / 3.0 seconds).
- Once `UNLOCK` is received, the lock retracts for 3 seconds to allow entry, then automatically de-energizes (`LOCK`) back to safety.

### 4.3 Relay Trigger Logic (Active-LOW vs. Active-HIGH)
Most 5V relay modules trigger on **Active-LOW** (a `LOW` 0V signal on IN energizes the relay).
In the firmware (`firmware/esp32_door_lock/esp32_door_lock.ino`), this is configurable:

```cpp
#define RELAY_ACTIVE_LOW true

#if RELAY_ACTIVE_LOW
  #define RELAY_ON   LOW
  #define RELAY_OFF  HIGH
#else
  #define RELAY_ON   HIGH
  #define RELAY_OFF  LOW
#endif
```

During startup (`setup()`), the pin is driven to `RELAY_OFF` **before** enabling `pinMode(OUTPUT)` to prevent unwanted relay triggering or clicks upon ESP32 power-on or brownout.

---

## 5. Serial Command Protocol

Communication runs over USB Serial at **115200 baud, 8N1**, with `\n` (newline) termination.

| Command Sent | ESP32 Action | Microcontroller Response | Description |
|---|---|---|---|
| `UNLOCK` | Energizes relay on GPIO26 | `ACK:OPEN`<br>`STATUS:UNLOCKED` | Unlocks door, starts 3s auto-relock timer |
| `OPEN` | Energizes relay on GPIO26 | `ACK:OPEN`<br>`STATUS:UNLOCKED` | Backward-compatible alias for UNLOCK |
| `LOCK` | De-energizes relay on GPIO26 | `ACK:CLOSE`<br>`STATUS:LOCKED` | Returns lock immediately to safe state |
| `CLOSE` | De-energizes relay on GPIO26 | `ACK:CLOSE`<br>`STATUS:LOCKED` | Backward-compatible alias for LOCK |
| `STATUS` | Reads current lock state | `STATUS:LOCKED` or `STATUS:UNLOCKED` | Returns real-time state |
| `PING` | Health check | `PONG` | Verifies serial link |
| `SET_TIMEOUT:<ms>` | Adjusts auto-lock duration | `ACK:SET_TIMEOUT` | Configures timer (1000ms–10000ms) |

---

## 6. How to Flash the Firmware to ESP32

### Option A: Using Arduino IDE
1. Open **Arduino IDE**.
2. Go to **File $\rightarrow$ Preferences**, add the ESP32 board URL to *Additional Boards Manager URLs*:
   ```
   https://raw.githubusercontent.com/espressif/arduino-esp32/gh-pages/package_esp32_index.json
   ```
3. Open **Tools $\rightarrow$ Board $\rightarrow$ Boards Manager**, search for `esp32` by Espressif Systems and install it.
4. Select board: **Tools $\rightarrow$ Board $\rightarrow$ ESP32 Arduino $\rightarrow$ DOIT ESP32 DEVKIT V1** (or ESP32 Dev Module).
5. Open file: `firmware/esp32_door_lock/esp32_door_lock.ino`.
6. Select your ESP32 COM port under **Tools $\rightarrow$ Port**.
7. Click **Upload** (If the IDE gets stuck on `Connecting...___...`, hold down the `BOOT` button on the ESP32 until the upload starts).

### Option B: Using PlatformIO CLI
From the project root:
```powershell
pio run -d firmware/esp32_door_lock -t upload
```

---

## 7. Step-by-Step Testing & Verification

1. **Bench Test (Without 12V Battery)**:
   - Connect ESP32 to PC USB.
   - Connect Relay `IN` $\rightarrow$ GPIO26, `VCC` $\rightarrow$ 5V, `GND` $\rightarrow$ GND.
   - Open Arduino Serial Monitor or Python terminal at **115200 baud**.
   - Type `PING` $\rightarrow$ verify response `PONG`.
   - Type `UNLOCK` $\rightarrow$ relay LED turns ON, relay clicks, returns `ACK:OPEN`.
   - Wait 3 seconds $\rightarrow$ relay automatically clicks OFF, returns `STATUS:LOCKED`.
2. **Full Load Test (With 12V Solenoid)**:
   - Connect 12V battery, fuse, and lock through Relay COM/NO as shown above.
   - Double check flyback diode polarity.
   - Send `UNLOCK` $\rightarrow$ lock plunger pulls in for 3 seconds, then releases smoothly.
3. **Voice Verification Test**:
   - Start web system (`start.bat` or `.\start.ps1`).
   - Open `http://localhost:8000/`.
   - Speak registered command **"OPEN"**.
   - System confirms speaker identity, sends `OPEN`/`UNLOCK` over USB Serial, and the door opens.
