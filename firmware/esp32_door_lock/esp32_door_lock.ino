/**
 * ============================================================================
 * PROJECT: AUTHORIZED VOICE-CONTROLLED SMART DOOR SYSTEM
 * MODULE:  ESP32 Relay & 12V Solenoid Door Lock Controller
 * TARGET:  ESP32 DevKit V1 (38-Pin / NodeMCU-32S / ESP32-WROOM-32)
 * BAUD:    115200 bps
 * ============================================================================
 *
 * HARDWARE CONFIGURATION:
 *   1. ESP32 DevKit V1 (38-pin)
 *   2. 5V Single Channel Relay Module (Optocoupler-isolated)
 *   3. 12V DC Electric Solenoid Door Lock
 *   4. 12V DC Battery (External Power Source)
 *   5. Flyback Diode (1N4007 or 1N5408 across solenoid terminals)
 *
 * EXACT PIN ASSIGNMENT:
 *   - Relay IN   --> ESP32 GPIO26
 *   - Relay VCC  --> Regulated +5V Supply (or ESP32 VIN when USB powered)
 *   - Relay GND  --> ESP32 GND (Common Ground)
 *
 * RELAY & 12V SOLENOID WIRING:
 *   - Battery (+12V) --> Inline Fuse (2A-3A) --> Relay COM (Common)
 *   - Relay NO (Normally Open) --> Solenoid Lock (+)
 *   - Solenoid Lock (-) --> Battery (-) [GND]
 *   - Flyback Diode: Cathode (striped band) to Solenoid (+), Anode to Solenoid (-)
 *
 * SAFETY & FAIL-SAFE RULES:
 *   1. Safe Inactive State: GPIO26 defaults to DE-ENERGIZED upon startup.
 *   2. Solenoid Coil Protection: Electric locks are intermittent duty.
 *      Firmware enforces non-blocking auto-relock timeout (default 3000ms)
 *      to prevent coil overheating and burn-out.
 *   3. Re-lock on Reset: ESP32 restarts ALWAYS leave the lock secured.
 *   4. Strict Command Validation: Noise or unknown serial bytes NEVER unlock.
 * ============================================================================
 */

#include <Arduino.h>

// --- Hardware Pin Definitions ---
const uint8_t RELAY_PIN = 26;       // GPIO26 controls relay module IN
const uint8_t STATUS_LED_PIN = 2;   // Onboard Blue LED on ESP32 DevKit V1

// --- Relay Trigger Configuration ---
// Set 'true' for Active-LOW relay modules (most common 5V relay boards)
// Set 'false' for Active-HIGH relay modules
#define RELAY_ACTIVE_LOW true

#if RELAY_ACTIVE_LOW
  #define RELAY_ON   LOW
  #define RELAY_OFF  HIGH
#else
  #define RELAY_ON   HIGH
  #define RELAY_OFF  LOW
#endif

// --- Solenoid Protection & Timing Configurations ---
// Default auto-relock duration: 3000ms (3.0s). 
// Keeps coil cool and prevents thermal damage.
const unsigned long DEFAULT_AUTO_RELOCK_MS = 3000;
const unsigned long MIN_AUTO_RELOCK_MS     = 1000;
const unsigned long MAX_AUTO_RELOCK_MS     = 10000; // Hard clamp for coil safety

// --- Lock State Enum ---
enum LockState {
    LOCK_SECURED,   // Relay de-energized, lock engaged
    LOCK_UNSECURED  // Relay energized, solenoid retracted
};

// --- Global Operational State ---
LockState currentLockState = LOCK_SECURED;
unsigned long autoRelockDuration = DEFAULT_AUTO_RELOCK_MS;
unsigned long unlockedTimestamp = 0;

// --- Serial RX Buffer ---
const size_t SERIAL_BUF_SIZE = 64;
char rxBuffer[SERIAL_BUF_SIZE];
size_t rxIndex = 0;

// --- Function Prototypes ---
void processSerialCommand(const char* cmd);
void unlockDoor();
void lockDoor();
void checkAutoRelockTimer();
void sendResponse(const char* resp);

void setup() {
    // 1. Immediately establish safe relay state BEFORE setting pin mode
    // This prevents relay "clicking" during boot/reset
    digitalWrite(RELAY_PIN, RELAY_OFF);
    pinMode(RELAY_PIN, OUTPUT);
    digitalWrite(RELAY_PIN, RELAY_OFF);

    // 2. Setup onboard LED
    pinMode(STATUS_LED_PIN, OUTPUT);
    digitalWrite(STATUS_LED_PIN, LOW);

    // 3. Initialize high-speed USB Serial communication
    Serial.begin(115200);

    // Brief stabilization delay for ESP32 UART
    delay(50);

    // 4. Confirm safe initial state
    currentLockState = LOCK_SECURED;

    // 5. Signal ready status to Python host application
    Serial.println(F("READY"));
    Serial.flush();
}

void loop() {
    // 1. Non-blocking Serial Parser
    while (Serial.available() > 0) {
        char inChar = (char)Serial.read();

        if (inChar == '\n' || inChar == '\r') {
            if (rxIndex > 0) {
                rxBuffer[rxIndex] = '\0';
                processSerialCommand(rxBuffer);
                rxIndex = 0;
            }
        } else {
            if (rxIndex < SERIAL_BUF_SIZE - 1) {
                // Buffer printable characters only
                if (inChar >= 32 && inChar <= 126) {
                    rxBuffer[rxIndex++] = inChar;
                }
            } else {
                // Buffer overflow protection: flush and alert
                rxIndex = 0;
                sendResponse("ERROR:BUFFER_OVERFLOW");
            }
        }
    }

    // 2. Non-blocking Solenoid Auto-Relock Timer
    checkAutoRelockTimer();
}

/**
 * Validates and executes commands from computer.
 * Supports UNLOCK, LOCK, STATUS, PING, and backward-compatible OPEN/CLOSE.
 */
void processSerialCommand(const char* rawCmd) {
    // Trim leading whitespace
    const char* cmd = rawCmd;
    while (*cmd == ' ' || *cmd == '\t') cmd++;

    if (strlen(cmd) == 0) return;

    // --- Command: UNLOCK / OPEN ---
    if (strcmp(cmd, "UNLOCK") == 0 || strcmp(cmd, "OPEN") == 0) {
        unlockDoor();
        sendResponse("ACK:OPEN");
        sendResponse("STATUS:UNLOCKED");
    }
    // --- Command: LOCK / CLOSE ---
    else if (strcmp(cmd, "LOCK") == 0 || strcmp(cmd, "CLOSE") == 0) {
        lockDoor();
        sendResponse("ACK:CLOSE");
        sendResponse("STATUS:LOCKED");
    }
    // --- Command: STATUS ---
    else if (strcmp(cmd, "STATUS") == 0) {
        if (currentLockState == LOCK_UNSECURED) {
            sendResponse("STATUS:UNLOCKED");
        } else {
            sendResponse("STATUS:LOCKED");
        }
    }
    // --- Command: PING ---
    else if (strcmp(cmd, "PING") == 0) {
        sendResponse("PONG");
    }
    // --- Command: SET_TIMEOUT:<ms> ---
    else if (strncmp(cmd, "SET_TIMEOUT:", 12) == 0) {
        unsigned long timeoutMs = 0;
        if (sscanf(cmd + 12, "%lu", &timeoutMs) == 1) {
            if (timeoutMs >= MIN_AUTO_RELOCK_MS && timeoutMs <= MAX_AUTO_RELOCK_MS) {
                autoRelockDuration = timeoutMs;
                sendResponse("ACK:SET_TIMEOUT");
            } else {
                sendResponse("ERROR:TIMEOUT_OUT_OF_RANGE");
            }
        } else {
            sendResponse("ERROR:PARSE_FAILED");
        }
    }
    // --- Command: SET_CFG (Backward Compatibility with Legacy Protocol) ---
    else if (strncmp(cmd, "SET_CFG:", 8) == 0) {
        unsigned long timeoutMs = DEFAULT_AUTO_RELOCK_MS;
        const char* p = strstr(cmd, "AUTOLOCK=");
        if (p) {
            sscanf(p + 9, "%lu", &timeoutMs);
            if (timeoutMs >= MIN_AUTO_RELOCK_MS && timeoutMs <= MAX_AUTO_RELOCK_MS) {
                autoRelockDuration = timeoutMs;
            }
        }
        sendResponse("ACK:SET_CFG");
    }
    // --- Unknown Command: Ignore safely and report error ---
    else {
        sendResponse("ERROR:INVALID_COMMAND");
    }
}

/**
 * Energizes relay to pull solenoid lock into unlocked state.
 */
void unlockDoor() {
    digitalWrite(RELAY_PIN, RELAY_ON);
    digitalWrite(STATUS_LED_PIN, HIGH);
    currentLockState = LOCK_UNSECURED;
    unlockedTimestamp = millis(); // Reset countdown timer
}

/**
 * De-energizes relay, releasing solenoid lock back into secure locked state.
 */
void lockDoor() {
    digitalWrite(RELAY_PIN, RELAY_OFF);
    digitalWrite(STATUS_LED_PIN, LOW);
    currentLockState = LOCK_SECURED;
    unlockedTimestamp = 0;
}

/**
 * Automatic re-locking timer check.
 * Ensures the 12V solenoid coil is NEVER left continuously energized.
 */
void checkAutoRelockTimer() {
    if (currentLockState == LOCK_UNSECURED) {
        unsigned long now = millis();
        if (now - unlockedTimestamp >= autoRelockDuration) {
            lockDoor();
            sendResponse("STATUS:LOCKED");
        }
    }
}

/**
 * Standard newline-terminated response transmitter.
 */
void sendResponse(const char* resp) {
    Serial.println(resp);
    Serial.flush();
}
