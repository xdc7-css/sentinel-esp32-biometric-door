import logging
import threading
import time
from typing import Callable, Optional, Tuple
from src.hardware.serial_manager import SerialManager

logger = logging.getLogger("ArduinoController")

class ArduinoDoorController:
    """
    High-level controller managing door hardware actions via Arduino UNO.
    Enforces command validation, duplicate prevention, synchronous ACK waiting,
    and mechanical state synchronization.
    """

    def __init__(self, serial_manager: SerialManager):
        self.serial = serial_manager

        # Operational state
        self.door_state = "LOCKED"  # LOCKED, UNLOCKED, OPENING, CLOSING, UNKNOWN
        self.last_ack: Optional[str] = None
        self.is_ready = False

        # Synchronization primitives for command-response ACK
        self._pending_command: Optional[str] = None
        self._response_event = threading.Event()
        self._last_response: Optional[str] = None
        self._lock = threading.Lock()
        self._tx_lock = threading.Lock()

        # Callbacks
        self.on_state_change: Optional[Callable[[str], None]] = None
        self.on_hardware_ready: Optional[Callable[[], None]] = None
        self.on_log_message: Optional[Callable[[str], None]] = None

        # Wire serial callbacks
        self.serial.on_line_received = self._handle_incoming_line
        self.serial.on_connected = self._handle_connected
        self.serial.on_disconnected = self._handle_disconnected

    def _handle_connected(self, port: str, is_mock: bool):
        mock_str = " (SIMULATED)" if is_mock else " (PHYSICAL HARDWARE)"
        msg = f"Connected to Arduino on {port}{mock_str}"
        logger.info(msg)
        if self.on_log_message:
            self.on_log_message(msg)

        # Give 500ms and send handshake PING if READY was missed
        threading.Thread(target=self._handshake_worker, daemon=True).start()

    def _handshake_worker(self):
        time.sleep(0.5)
        if not self.is_ready:
            logger.info("Performing handshake PING...")
            if self.ping(timeout=2.0):
                self.is_ready = True
                if self.on_hardware_ready:
                    self.on_hardware_ready()

    def _handle_disconnected(self, reason: str):
        self.is_ready = False
        msg = f"Arduino disconnected: {reason}"
        logger.warning(msg)
        if self.on_log_message:
            self.on_log_message(msg)

    def _handle_incoming_line(self, line: str):
        line = line.strip()
        logger.debug(f"[RX] {line}")

        if line == "READY":
            self.is_ready = True
            logger.info("Arduino reported READY.")
            if self.on_hardware_ready:
                self.on_hardware_ready()
            return

        if line.startswith("STATUS:"):
            state = line.split(":", 1)[1]
            old_state = self.door_state
            self.door_state = state
            if old_state != state and self.on_state_change:
                self.on_state_change(self.door_state)

        # Check if line fulfills pending synchronous command
        with self._lock:
            if self._pending_command:
                if self._pending_command == "PING" and line == "PONG":
                    self._last_response = line
                    self._response_event.set()
                elif self._pending_command in ("OPEN", "UNLOCK") and (line in ("ACK:OPEN", "ACK:UNLOCK") or line.startswith("ERROR:")):
                    self._last_response = line
                    self._response_event.set()
                elif self._pending_command in ("CLOSE", "LOCK") and (line in ("ACK:CLOSE", "ACK:LOCK") or line.startswith("ERROR:")):
                    self._last_response = line
                    self._response_event.set()
                elif self._pending_command == "STATUS" and (line.startswith("STATUS:") or line.startswith("ERROR:")):
                    self._last_response = line
                    self._response_event.set()
                elif (self._pending_command.startswith("SET_CFG:") or self._pending_command.startswith("SET_TIMEOUT:")) and (line in ("ACK:SET_CFG", "ACK:SET_TIMEOUT") or line.startswith("ERROR:")):
                    self._last_response = line
                    self._response_event.set()

    def _send_sync_command(self, cmd: str, timeout: float = 3.0) -> Tuple[bool, str]:
        """Sends command and blocks calling thread until ACK is received or timeout."""
        with self._tx_lock:
            if not self.serial.is_connected:
                return False, "DISCONNECTED"

            with self._lock:
                self._pending_command = cmd
                self._last_response = None
                self._response_event.clear()

            sent = self.serial.write_line(cmd)
            if not sent:
                with self._lock:
                    self._pending_command = None
                return False, "TRANSMIT_FAILED"

            got_response = self._response_event.wait(timeout)

            with self._lock:
                resp = self._last_response
                self._pending_command = None

            if not got_response or resp is None:
                logger.warning(f"Command '{cmd}' timed out after {timeout}s.")
                return False, "TIMEOUT"

            if resp.startswith("ERROR:"):
                logger.error(f"Arduino returned error for '{cmd}': {resp}")
                return False, resp

            return True, resp

    def open_door(self, timeout: float = 3.0) -> Tuple[bool, str]:
        """Commands Arduino/ESP32 to open/unlock the door."""
        if self.door_state == "UNLOCKED":
            logger.info("Door is already UNLOCKED. Refreshing timer.")

        success, ack = self._send_sync_command("OPEN", timeout=timeout)
        if success:
            self.door_state = "UNLOCKED"
            self.last_ack = ack
            if self.on_state_change:
                self.on_state_change("UNLOCKED")
        return success, ack

    def unlock_door(self, timeout: float = 3.0) -> Tuple[bool, str]:
        """Commands Arduino/ESP32 to unlock door (sends UNLOCK)."""
        success, ack = self._send_sync_command("UNLOCK", timeout=timeout)
        if success:
            self.door_state = "UNLOCKED"
            self.last_ack = ack
            if self.on_state_change:
                self.on_state_change("UNLOCKED")
        return success, ack

    def close_door(self, timeout: float = 3.0) -> Tuple[bool, str]:
        """Commands Arduino/ESP32 to close/lock the door."""
        success, ack = self._send_sync_command("CLOSE", timeout=timeout)
        if success:
            self.door_state = "LOCKED"
            self.last_ack = ack
            if self.on_state_change:
                self.on_state_change("LOCKED")
        return success, ack

    def lock_door(self, timeout: float = 3.0) -> Tuple[bool, str]:
        """Commands Arduino/ESP32 to lock door (sends LOCK)."""
        success, ack = self._send_sync_command("LOCK", timeout=timeout)
        if success:
            self.door_state = "LOCKED"
            self.last_ack = ack
            if self.on_state_change:
                self.on_state_change("LOCKED")
        return success, ack

    def get_status(self, timeout: float = 2.0) -> Tuple[bool, str]:
        """Queries the current door position state from Arduino."""
        success, resp = self._send_sync_command("STATUS", timeout=timeout)
        if success and resp.startswith("STATUS:"):
            state = resp.split(":", 1)[1]
            self.door_state = state
            return True, state
        return False, resp

    def ping(self, timeout: float = 2.0) -> bool:
        """Pings Arduino to verify communication."""
        success, resp = self._send_sync_command("PING", timeout=timeout)
        return success and resp == "PONG"

    def configure_servo(self, locked_angle: int, unlocked_angle: int, auto_lock_ms: int, timeout: float = 2.0) -> bool:
        """Sends new calibration parameters to Arduino firmware."""
        cmd = f"SET_CFG:LOCK={locked_angle},UNLOCK={unlocked_angle},AUTOLOCK={auto_lock_ms}"
        success, resp = self._send_sync_command(cmd, timeout=timeout)
        return success and resp == "ACK:SET_CFG"
