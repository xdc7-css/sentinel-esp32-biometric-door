/**
 * ============================================================================
 * PROJECT: AUTHORIZED VOICE-CONTROLLED DOOR SYSTEM
 * MODULE:  Arduino UNO Firmware (SG90 Servo Controller)
 * TARGET:  Arduino UNO (ATmega328P) @ 16 MHz
 * BAUD:    115200 bps
 * ============================================================================
 *
 * Description:
 *   Handles hardware-level door actuation via SG90 micro-servo motor.
 *   Receives newline-terminated commands from Python over USB Serial, validates
 *   them, executes movement with smooth stepping to prevent current spikes,
 *   manages non-blocking automatic re-locking, and returns acknowledgments.
 *
 * Hardware Connections:
 *   - SG90 Orange (Signal): Arduino Digital Pin 9 (PWM)
 *   - SG90 Red    (VCC):    External Regulated +5V Power Supply
 *   - SG90 Brown  (GND):    External Power Supply GND & Arduino GND (Common Ground)
 *
 * Safety & Electrical Rules:
 *   - NEVER power the SG90 directly from the Arduino UNO 5V pin. Inrush stall
 *     current (~500mA-800mA) causes brownout resets on the ATmega328P.
 *   - ALWAYS tie external power supply GND directly to Arduino GND.
 * ============================================================================
 */

#include <Arduino.h>
#include <Servo.h>

// --- Pin Definitions ---
const uint8_t SERVO_PIN = 9;

// --- Default Angle and Timing Configurations ---
// Mechanical stops: calibrated safe margins (avoid physical binding at 0 and 180)
const int DEFAULT_LOCKED_ANGLE = 10;       // Safe locked position (degrees)
const int DEFAULT_UNLOCKED_ANGLE = 90;     // Safe unlocked position (degrees)
const unsigned long DEFAULT_AUTO_LOCK_MS = 5000; // Auto-lock timeout in ms

// Step timing for smooth non-blocking servo motion (degrees per interval)
const unsigned long SERVO_STEP_INTERVAL_MS = 15; // 15ms per degree

// --- Operational State Machine ---
enum DoorState {
    DOOR_LOCKED,
    DOOR_MOVING_TO_UNLOCK,
    DOOR_UNLOCKED,
    DOOR_MOVING_TO_LOCK
};

// --- Global Variables ---
Servo doorServo;
DoorState currentState = DOOR_LOCKED;

int lockedAngle = DEFAULT_LOCKED_ANGLE;
int unlockedAngle = DEFAULT_UNLOCKED_ANGLE;
unsigned long autoLockDuration = DEFAULT_AUTO_LOCK_MS;

int currentAngle = DEFAULT_LOCKED_ANGLE;
int targetAngle = DEFAULT_LOCKED_ANGLE;

unsigned long stateEnteredTimestamp = 0;
unsigned long lastStepTimestamp = 0;

// Serial reception buffer
const size_t SERIAL_BUF_SIZE = 64;
char rxBuffer[SERIAL_BUF_SIZE];
size_t rxIndex = 0;

// --- Function Declarations ---
void processIncomingCommand(const char* cmd);
void updateServoMotion();
void checkAutoLock();
void startDoorMovement(int destinationAngle, DoorState movingState);
void sendResponse(const char* resp);

void setup() {
    // 1. Initialize high-speed USB Serial communication
    Serial.begin(115200);
    while (!Serial && millis() < 2000) {
        ; // Wait up to 2 seconds for USB CDC (Leonardo/Micro), instant on UNO
    }

    // 2. Initialize servo
    doorServo.attach(SERVO_PIN);
    currentAngle = lockedAngle;
    targetAngle = lockedAngle;
    doorServo.write(currentAngle);
    currentState = DOOR_LOCKED;

    // 3. Signal readiness to host application
    // Standardized handshake token
    Serial.println(F("READY"));
    Serial.flush();
}

void loop() {
    // Non-blocking serial parser
    while (Serial.available() > 0) {
        char inChar = (char)Serial.read();

        if (inChar == '\n' || inChar == '\r') {
            if (rxIndex > 0) {
                rxBuffer[rxIndex] = '\0';
                processIncomingCommand(rxBuffer);
                rxIndex = 0;
            }
        } else {
            if (rxIndex < SERIAL_BUF_SIZE - 1) {
                rxBuffer[rxIndex++] = inChar;
            } else {
                // Buffer overflow protection: flush buffer and alert
                rxIndex = 0;
                sendResponse("ERROR:BUFFER_OVERFLOW");
            }
        }
    }

    // Update smooth servo movement
    updateServoMotion();

    // Check automatic locking timer
    checkAutoLock();
}

/**
 * Parses and executes valid serial commands.
 */
void processIncomingCommand(const char* rawCmd) {
    // Trim leading whitespace
    const char* cmd = rawCmd;
    while (*cmd == ' ' || *cmd == '\t') cmd++;

    if (strlen(cmd) == 0) return;

    if (strcmp(cmd, "OPEN") == 0) {
        if (currentState == DOOR_UNLOCKED || currentState == DOOR_MOVING_TO_UNLOCK) {
            // Already unlocked or unlocking: refresh timer
            stateEnteredTimestamp = millis();
            sendResponse("ACK:OPEN");
        } else {
            startDoorMovement(unlockedAngle, DOOR_MOVING_TO_UNLOCK);
            sendResponse("ACK:OPEN");
        }
    }
    else if (strcmp(cmd, "CLOSE") == 0) {
        if (currentState == DOOR_LOCKED || currentState == DOOR_MOVING_TO_LOCK) {
            sendResponse("ACK:CLOSE");
        } else {
            startDoorMovement(lockedAngle, DOOR_MOVING_TO_LOCK);
            sendResponse("ACK:CLOSE");
        }
    }
    else if (strcmp(cmd, "STATUS") == 0) {
        if (currentState == DOOR_LOCKED || currentState == DOOR_MOVING_TO_LOCK) {
            sendResponse("STATUS:LOCKED");
        } else {
            sendResponse("STATUS:UNLOCKED");
        }
    }
    else if (strcmp(cmd, "PING") == 0) {
        sendResponse("PONG");
    }
    else if (strncmp(cmd, "SET_CFG:", 8) == 0) {
        int newLock = lockedAngle;
        int newUnlock = unlockedAngle;
        unsigned long newAuto = autoLockDuration;

        const char* p = cmd + 8;
        if (sscanf(p, "LOCK=%d,UNLOCK=%d,AUTOLOCK=%lu", &newLock, &newUnlock, &newAuto) >= 2) {
            if (newLock >= 0 && newLock <= 180 && newUnlock >= 0 && newUnlock <= 180) {
                lockedAngle = newLock;
                unlockedAngle = newUnlock;
                if (newAuto >= 1000) autoLockDuration = newAuto;
                sendResponse("ACK:SET_CFG");
            } else {
                sendResponse("ERROR:INVALID_ANGLE_RANGE");
            }
        } else {
            sendResponse("ERROR:CONFIG_PARSE_FAILED");
        }
    }
    else {
        sendResponse("ERROR:INVALID_COMMAND");
    }
}

/**
 * Starts non-blocking motion to destination angle.
 */
void startDoorMovement(int destinationAngle, DoorState movingState) {
    targetAngle = destinationAngle;
    currentState = movingState;
    lastStepTimestamp = millis();
}

/**
 * Progressively moves servo towards target angle at fixed time intervals.
 * Smooth motion prevents violent jerks and large inductive voltage dips.
 */
void updateServoMotion() {
    if (currentAngle == targetAngle) return;

    unsigned long now = millis();
    if (now - lastStepTimestamp >= SERVO_STEP_INTERVAL_MS) {
        lastStepTimestamp = now;

        if (currentAngle < targetAngle) {
            currentAngle++;
        } else if (currentAngle > targetAngle) {
            currentAngle--;
        }

        doorServo.write(currentAngle);

        // Check if movement completed
        if (currentAngle == targetAngle) {
            if (currentState == DOOR_MOVING_TO_UNLOCK) {
                currentState = DOOR_UNLOCKED;
                stateEnteredTimestamp = millis(); // Start auto-lock timer
                sendResponse("STATUS:UNLOCKED");
            } else if (currentState == DOOR_MOVING_TO_LOCK) {
                currentState = DOOR_LOCKED;
                sendResponse("STATUS:LOCKED");
            }
        }
    }
}

/**
 * Handles non-blocking auto-locking after the configured door-open duration.
 */
void checkAutoLock() {
    if (currentState == DOOR_UNLOCKED) {
        unsigned long now = millis();
        if (now - stateEnteredTimestamp >= autoLockDuration) {
            // Auto lock duration expired, begin closing
            startDoorMovement(lockedAngle, DOOR_MOVING_TO_LOCK);
        }
    }
}

/**
 * Standardized newline-terminated response transmitter.
 */
void sendResponse(const char* resp) {
    Serial.println(resp);
    Serial.flush();
}
