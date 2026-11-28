import logging
import threading
import time
from typing import Callable, List, Optional, Tuple
import serial
import serial.tools.list_ports
from src.hardware.mock_arduino import MockArduinoSerial

logger = logging.getLogger("SerialManager")

# Known USB Vendor/Product IDs for Arduino UNO & ESP32 Microcontrollers
ARDUINO_VID_PIDS = [
    (0x2341, 0x0043),  # Arduino Uno R3
    (0x2341, 0x0001),  # Arduino Uno R1
    (0x2A03, 0x0043),  # Arduino Uno (dog hunter)
    (0x1A86, 0x7523),  # CH340 USB-to-Serial clone (Arduino / ESP32)
    (0x1A86, 0x5523),  # CH341 USB-to-Serial clone
    (0x10C4, 0xEA60),  # CP210x USB to UART Bridge (ESP32 DevKit V1)
    (0x303A, 0x1001),  # Espressif ESP32-S2/S3 USB JTAG/Serial
    (0x303A, 0x0002),  # Espressif ESP32-S2 CDC
    (0x0403, 0x6001),  # FTDI FT232R
]

class SerialManager:
    """
    Manages robust USB Serial communication with Arduino UNO.
    Supports auto-discovery, background reading, auto-reconnection,
    and a mock mode for independent software testing.
    """

    def __init__(
        self,
        port: str = "AUTO",
        baud_rate: int = 115200,
        timeout: float = 1.0,
        auto_reconnect: bool = True,
        reconnect_interval: float = 3.0,
        allow_mock_fallback: bool = True
    ):
        self.port = port
        self.baud_rate = baud_rate
        self.timeout = timeout
        self.auto_reconnect = auto_reconnect
        self.reconnect_interval = reconnect_interval
        self.allow_mock_fallback = allow_mock_fallback

        self._serial = None
        self._is_mock = False
        self._connected = False
        self._running = False
        self._read_thread: Optional[threading.Thread] = None
        self._reconnect_thread: Optional[threading.Thread] = None
        self._write_lock = threading.Lock()

        # Callbacks
        self.on_connected: Optional[Callable[[str, bool], None]] = None
        self.on_disconnected: Optional[Callable[[str], None]] = None
        self.on_line_received: Optional[Callable[[str], None]] = None
        self.on_error: Optional[Callable[[str], None]] = None

    @staticmethod
    def list_available_ports() -> List[Tuple[str, str, str]]:
        """Returns list of (device, description, hwid)."""
        ports = []
        for p in serial.tools.list_ports.comports():
            ports.append((p.device, p.description, p.hwid))
        return ports

    @staticmethod
    def find_arduino_port() -> Optional[str]:
        """Scans system COM ports for Arduino Uno and ESP32 descriptors."""
        keywords = ("arduino", "uno", "esp32", "cp210", "ch340", "ch341", "silicon labs", "espressif", "usb-serial", "uart")
        for p in serial.tools.list_ports.comports():
            desc = (p.description or "").lower()
            hwid = (p.hwid or "").lower()

            if any(k in desc or k in hwid for k in keywords):
                return p.device

            if p.vid and p.pid:
                for vid, pid in ARDUINO_VID_PIDS:
                    if p.vid == vid and p.pid == pid:
                        return p.device
        return None

    # Alias for microcontroller port discovery
    find_controller_port = find_arduino_port

    @property
    def is_connected(self) -> bool:
        return self._connected and (self._serial is not None and self._serial.is_open)

    @property
    def is_mock(self) -> bool:
        return self._is_mock

    def connect(self, target_port: Optional[str] = None) -> bool:
        """Connects to the specified or auto-detected COM port, or fallback mock."""
        if self.is_connected:
            self.disconnect()

        port_to_use = target_port or self.port

        if port_to_use == "MOCK":
            return self._connect_mock()

        if port_to_use == "AUTO":
            detected = self.find_arduino_port()
            if detected:
                port_to_use = detected
            else:
                available = self.list_available_ports()
                if available:
                    port_to_use = available[0][0]
                elif self.allow_mock_fallback:
                    logger.info("No physical COM port found. Falling back to Mock Arduino.")
                    return self._connect_mock()
                else:
                    msg = "No Arduino UNO COM port detected and mock fallback is disabled."
                    logger.warning(msg)
                    if self.on_error:
                        self.on_error(msg)
                    return False

        # Attempt physical serial connection
        try:
            logger.info(f"Opening physical serial port {port_to_use} at {self.baud_rate} baud...")
            self._serial = serial.Serial(
                port=port_to_use,
                baudrate=self.baud_rate,
                timeout=self.timeout,
                write_timeout=self.timeout
            )
            # Give Arduino UNO ~1.8 seconds to reset on DTR assertion
            time.sleep(1.8)
            self._serial.reset_input_buffer()
            self._serial.reset_output_buffer()

            self._is_mock = False
            self._connected = True
            self.port = port_to_use
            self._start_reader()

            if self.on_connected:
                self.on_connected(self.port, False)
            return True

        except Exception as e:
            err_msg = f"Failed to connect to {port_to_use}: {e}"
            logger.error(err_msg)
            if self.allow_mock_fallback:
                logger.info("Engaging Mock Arduino fallback...")
                return self._connect_mock()

            if self.on_error:
                self.on_error(err_msg)
            return False

    def _connect_mock(self) -> bool:
        try:
            self._serial = MockArduinoSerial(port="COM_MOCK", baudrate=self.baud_rate, timeout=self.timeout)
            self._is_mock = True
            self._connected = True
            self.port = "COM_MOCK (Simulated)"
            self._start_reader()

            if self.on_connected:
                self.on_connected(self.port, True)
            return True
        except Exception as e:
            err_msg = f"Failed to start Mock Arduino: {e}"
            logger.error(err_msg)
            if self.on_error:
                self.on_error(err_msg)
            return False

    def disconnect(self, reason: str = "User requested disconnect"):
        self._connected = False
        self._running = False

        if self._serial:
            try:
                self._serial.close()
            except Exception as e:
                logger.debug(f"Error during close: {e}")
            self._serial = None

        if self.on_disconnected:
            self.on_disconnected(reason)

    def write_line(self, line: str) -> bool:
        """Sends a newline-terminated string to Arduino."""
        if not self.is_connected:
            logger.warning(f"Cannot send '{line}': Serial disconnected.")
            return False

        formatted = (line.strip() + "\n").encode("utf-8")
        with self._write_lock:
            try:
                self._serial.write(formatted)
                self._serial.flush()
                return True
            except Exception as e:
                logger.error(f"Write failure: {e}")
                self._handle_disconnect(f"Write error: {e}")
                return False

    def _start_reader(self):
        self._running = True
        self._read_thread = threading.Thread(target=self._reader_loop, daemon=True)
        self._read_thread.start()

    def _reader_loop(self):
        """Continuously reads incoming lines from Arduino."""
        while self._running and self._serial and self._serial.is_open:
            try:
                line_bytes = self._serial.readline()
                if line_bytes:
                    line_str = line_bytes.decode("utf-8", errors="replace").strip()
                    if line_str:
                        if self.on_line_received:
                            self.on_line_received(line_str)
            except Exception as e:
                if self._running:
                    logger.error(f"Serial reader exception: {e}")
                    self._handle_disconnect(f"Read exception: {e}")
                break

    def _handle_disconnect(self, reason: str):
        if not self._connected:
            return
        self.disconnect(reason)

        if self.auto_reconnect and not self._is_mock:
            self._start_auto_reconnect()

    def _start_auto_reconnect(self):
        if self._reconnect_thread and self._reconnect_thread.is_alive():
            return
        self._reconnect_thread = threading.Thread(target=self._auto_reconnect_loop, daemon=True)
        self._reconnect_thread.start()

    def _auto_reconnect_loop(self):
        logger.info("Entering auto-reconnect loop...")
        while not self.is_connected:
            time.sleep(self.reconnect_interval)
            logger.info("Attempting auto-reconnection...")
            success = self.connect(self.port if self.port != "AUTO" else None)
            if success:
                logger.info("Auto-reconnection successful.")
                break
