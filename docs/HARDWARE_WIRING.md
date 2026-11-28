# HARDWARE WIRING, ELECTRICAL SAFETY & ASSEMBLY GUIDE
## AUTHORIZED VOICE-CONTROLLED DOOR SYSTEM
### Arduino UNO + SG90 Servo Actuator

---

## 1. Electrical Schematic & Pin Assignment

```
               EXTERNAL REGULATED +5V POWER SUPPLY (1A - 2A)
               +-------------------------------------------+
               |  (+) +5V (DC)             (-) GND (DC)    |
               +------|--------------------------|---------+
                      |                          |
                      |                          +-----------------+
                      |                                            |
                      |                                            v
                      |                                   COMMON GROUND JUNCTION
                      |                                            |
                      |  +--------------------+                    |
                      |  |   SG90 MICRO-SERVO |                    |
                      |  |                    |                    |
                      +->| RED    (VCC)       |                    |
                         | BROWN  (GND) <--------------------------+
                      +--| ORANGE (PWM Signal)|                    |
                      |  +--------------------+                    |
                      |                                            |
                      v                                            v
               +-----------------------------------------------------------+
               |                     ARDUINO UNO R3                        |
               |                                                           |
               |   [D9] Pin 9 (PWM) <----+                                 |
               |   [GND] Ground Pin <--------------------------------------+
               |                                                           |
               |   [USB-B Connector] <====================================> HOST PC
               +-----------------------------------------------------------+
```

### Complete Connection Table

| Component | Wire / Pin | Target Destination | Function | Notes |
|:---|:---|:---|:---|:---|
| **SG90 Servo** | **Brown** | External Power Supply **GND** | Power Ground Return | Must tie to Arduino GND |
| **SG90 Servo** | **Red** | External Power Supply **+5V** | Servo Motor Power | Regulated 5V, $\ge 1.0\text{ A}$ |
| **SG90 Servo** | **Orange** | Arduino UNO **Digital Pin 9** | 50 Hz PWM Control Signal | 1.0 ms to 2.0 ms pulse |
| **Ext. Supply** | **Negative / GND** | Arduino UNO **GND Pin** | Common Reference Ground | **MANDATORY** |
| **Arduino UNO** | **USB-B Port** | Windows 11 PC **USB Port** | Serial Telemetry & Logic Power | 115200 bps |

---

## 2. Critical Electrical Safety Rules

> [!CAUTION]
> **NEVER power the SG90 servo motor directly from the Arduino UNO 5V header pin.**
> An SG90 micro-servo draws approximately $100\text{ mA}$ to $250\text{ mA}$ while moving, but during initial acceleration or mechanical stall, its inrush current peaks between **$500\text{ mA}$ and $800\text{ mA}$**.
>
> If powered from the Arduino 5V pin:
> 1. The USB 500mA polyfuse or on-board linear regulator (NCP1117ST50) experiences excessive voltage sag ($<4.3\text{ V}$).
> 2. The ATmega328P microcontroller triggers its internal **Brownout Detection (BOD)** circuit and resets continuously in an infinite loop.
> 3. Electrical transients can corrupt the USB CDC serial communication and reset the PC's USB port.

> [!IMPORTANT]
> **A Common Ground is Non-Negotiable.**
> You must physically connect the External Power Supply GND directly to an Arduino UNO GND pin. The PWM signal on Digital Pin 9 is a voltage potential measured relative to ground. Without a shared ground reference, the servo control line will float, resulting in violent motor jitter, random angle jitter, and potential microcontroller damage.

> [!TIP]
> **Add a Decoupling Capacitor:**
> For optimal industrial stability, place an electrolytic capacitor ($100\,\mu\text{F}$ to $470\,\mu\text{F}$, rated for $10\text{ V}$ or higher) in parallel across the servo's $+5\text{ V}$ and $\text{GND}$ wires close to the motor. This absorbs back-EMF inductive voltage spikes caused by the motor brush commutators.

---

## 3. Mechanical Assembly & Servo Calibration

### 3.1 Calibrated Angle Configuration
Never assume that the physical door mechanism works at literal $0^\circ$ and $180^\circ$. SG90 micro-servos use molded nylon internal gears. Driving the servo into its internal physical plastic stops causes gear stripping and rapid motor burnout.

The firmware and software use calibrated safe travel margins:
- **`LOCKED_ANGLE = 10`** (Safe locked deadbolt position, leaving $10^\circ$ clearance).
- **`UNLOCKED_ANGLE = 90`** (Retracted door latch, $80^\circ$ total sweep).
- **`AUTO_LOCK_DURATION = 5000`** ($5.0$ seconds door open before automatic re-locking).

### 3.2 Horn Mounting Procedure
1. Flash the firmware `arduino_uno.ino` onto the Arduino UNO.
2. Power up the Arduino and external 5V supply **without** attaching the plastic horn arm to the SG90 shaft.
3. The firmware will initialize and move the bare servo shaft to the default locked angle ($10^\circ$).
4. Now, carefully push the plastic horn onto the splined shaft so that it holds your physical prototype door latch firmly in the **LOCKED** position.
5. Secure the horn with the small center retaining screw.
6. Verify smooth, unhindered mechanical travel between $10^\circ$ and $90^\circ$ using the **"TEST SERVO CYCLE"** button in the desktop application.

---

## 4. Closed-Loop Position Feedback (Limit Switch Upgrade)

The standard SG90 servo motor operates in an **open-loop PWM control mode**: the microcontroller commands a pulse width and assumes the motor reaches the destination. It cannot detect if an obstruction, jam, or person forced the door open.

### Recommended University Project Upgrade:
To convert this into a true closed-loop industrial security portal:
1. Mount a micro-lever limit switch (e.g., Omron SS-5GL) or magnetic reed switch on the door frame.
2. Connect one terminal to Arduino **Digital Pin 2** and the other to **GND**.
3. Enable internal pull-up in firmware (`pinMode(2, INPUT_PULLUP)`).
4. Pin 2 reads `LOW` when the door is physically shut and `HIGH` when the door is ajar.
5. This allows the system to distinguish between **Commanded Servo Angle** and **Confirmed Physical Door Position**, triggering an alarm if the door is forced open without voice authorization.
