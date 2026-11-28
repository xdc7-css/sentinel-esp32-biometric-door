# HARDWARE SETUP & ELECTRICAL WIRING GUIDE
## Authorized Voice-Controlled Smart Door System
**Embedded Target:** Arduino UNO (ATmega328P @ 16 MHz)  
**Actuator:** TowerPro SG90 Micro-Servo Motor  
**UART Baud Rate:** 115200 bps  

---

## 1. Electrical Wiring Schematic

```
                      +-----------------------------+
                      |   EXTERNAL 5V POWER SUPPLY  |
                      |   (Regulated 5V, 1A - 2A)   |
                      +--------------+--------------+
                                     |  +5V (RED)
                                     |
                                     v
                      +-----------------------------+
                      |       SG90 MICRO-SERVO      |
                      |  - RED:    +5V External     |
                      |  - BROWN:  GND External     |
                      |  - ORANGE: PWM Signal       |
                      +--------------+--------------+
                               |     |
                  BROWN (GND)  |     |  ORANGE (PWM SIGNAL)
                               |     |
                               v     v
+------------------------+  COMMON   |
|   ARDUINO UNO (R3)     |  GROUND   |
|                        |           |
|  - Digital Pin 9 (PWM) <-----------+
|  - GND Pin             <-----+
|  - USB Type-B Port     |     |
+-----------+------------+     |
            |                  |
            +------------------+ (COMMON GROUND LINK)
            |
            v  USB Cable
    [Host PC / Raspberry Pi]
```

---

## 2. Critical Electrical & Safety Rules

1. **NEVER power the SG90 servo from the Arduino 5V pin**:
   - The SG90 stall current reaches $500\text{mA} - 800\text{mA}$ during movement. The Arduino onboard 5V linear regulator (NCP1117ST50T3G) overheats and trips thermal shutdown, resetting the ATmega328P microcontroller mid-operation.
2. **Mandatory Common Ground Reference**:
   - The negative terminal of the external power supply MUST be physically connected to one of the Arduino GND pins. Without a shared ground reference, the 50Hz PWM signal voltage floats, causing servo jitter and erratic actuation.
3. **Mechanical Safe Angle Limits**:
   - Safe locked position: $10^\circ$ (avoids driving the nylon gear into the hard stop at $0^\circ$).
   - Safe unlocked position: $90^\circ$ (or calibrated $90^\circ - 100^\circ$).

---

## 3. Firmware Flashing Guide

### Method A: Arduino IDE
1. Open `firmware/arduino_uno/arduino_uno.ino`.
2. Connect your Arduino UNO via USB.
3. Select **Tools** $\rightarrow$ **Board** $\rightarrow$ **Arduino Uno**.
4. Select **Tools** $\rightarrow$ **Port** $\rightarrow$ Choose your active COM port (e.g., `COM3`, `COM4`).
5. Click **Upload** ($\rightarrow$).
6. Open Serial Monitor at **115200 baud** to confirm the `READY` handshake token.

### Method B: PlatformIO CLI
```powershell
pio run -d firmware/arduino_uno --target upload
```

---

## 4. Hardware Verification Commands

From the **HARDWARE STATUS** page of the web application, you can test commands directly:
- **PING**: Tests UART round-trip latency (`PONG`).
- **OPEN**: Steps the servo to $90^\circ$ (unlocked).
- **CLOSE**: Returns the servo to $10^\circ$ (locked).
- **TEST**: Cycles through OPEN $\rightarrow$ 3s hold $\rightarrow$ CLOSE.
