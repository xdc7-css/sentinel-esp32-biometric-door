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
        self._configured_port = port
        self._last_physical_port: Optional[str] = None
        self._explicit_mock = (port == "MOCK")
        self.baud_rate = baud_rate
        self.timeout = timeout
        self.auto_reconnect = auto_reconnect
        self.reconnect_interval = reconnect_interval
        self.allow_mock_fallback = allow_mock_fallback

        self._serial = None
        self._is_mock = False
        self._connected = False
        self._running = False
        self._stop_reconnect = threading.Event()
        self._read_thread: Optional[threading.Thread] = None
        self._reconnect_thread: Optional[threading.Thread] = None
        self._write_lock = threading.Lock()
        self._connect_lock = threading.Lock()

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

    def connect(self, target_port: Optional[str] = None, allow_fallback: Optional[bool] = None) -> bool:
        """Connects to the specified or auto-detected COM port, or fallback mock."""
        with self._connect_lock:
            self._stop_reconnect.clear()
            if self.is_connected:
                self._close_serial("Reconnecting")

            if target_port is not None:
                if target_port == "MOCK":
                    self._configured_port = "MOCK"
                    self._explicit_mock = True
                elif target_port != "COM_MOCK (Simulated)":
                    self._configured_port = target_port
                    self._explicit_mock = False

            fallback_allowed = self.allow_mock_fallback if allow_fallback is None else allow_fallback
            port_to_use = target_port if target_port not in (None, "COM_MOCK (Simulated)") else self._configured_port
            if port_to_use == "COM_MOCK (Simulated)":
                port_to_use = "AUTO"

            if port_to_use == "MOCK":
                return self._connect_mock()

            if port_to_use == "AUTO":
                detected = self.find_arduino_port()
                if detected:
                    port_to_use = detected
                else:
                    available = self.list_available_ports()
                    available_names = [p[0] for p in available]
                    non_bt_ports = [
                        p[0] for p in available
                        if "bluetooth" not in (p[1] or "").lower() and "modem" not in (p[1] or "").lower()
                    ]
                    if self._last_physical_port and self._last_physical_port in available_names:
                        port_to_use = self._last_physical_port
                    elif non_bt_ports and not self._last_physical_port and fallback_allowed:
                        port_to_use = non_bt_ports[0]
                    elif fallback_allowed:
                        logger.info("No physical COM port found. Falling back to Mock Arduino.")
                        return self._connect_mock()
                    else:
                        msg = "No Arduino UNO COM port detected and mock fallback is disabled."
                        logger.warning(msg)
                        if self.on_error:
                            self.on_error(msg)
                        return False

            # Attempt physical serial connection
            ser = None
            try:
                logger.info(f"Opening physical serial port {port_to_use} at {self.baud_rate} baud...")
                ser = serial.Serial()
                ser.port = port_to_use
                ser.baudrate = self.baud_rate
                ser.timeout = self.timeout
                ser.write_timeout = self.timeout
                # Prevent ESP32 CP210x auto-reset / download-mode lockups on Windows open
                ser.dtr = False
                ser.rts = False
                ser.open()
                time.sleep(0.5)
                ser.reset_input_buffer()
                ser.reset_output_buffer()

                self._serial = ser
                self._is_mock = False
                self._explicit_mock = False
                self._connected = True
                self.port = port_to_use
                self._last_physical_port = port_to_use
                self._start_reader()

                if self.on_connected:
                    self.on_connected(self.port, False)
                return True

            except Exception as e:
                if ser:
                    try:
                        ser.close()
                    except Exception:
                        pass
                self._serial = None
                err_msg = f"Failed to connect to {port_to_use}: {e}"
                logger.error(err_msg)
                if fallback_allowed:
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

    def _close_serial(self, reason: str):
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

    def disconnect(self, reason: str = "User requested disconnect"):
        self._stop_reconnect.set()
        self._close_serial(reason)

    def write_line(self, line: str) -> bool:
        """Sends a newline-terminated string to Arduino."""
        if not self.is_connected:
            logger.warning(f"Cannot send '{line}': Serial disconnected.")
            return False

        formatted = (line.strip() + "\n").encode("utf-8")
        with self._write_lock:
            ser = self._serial
            if not self._connected or not ser or not ser.is_open:
                logger.warning(f"Cannot send '{line}': Serial handle closed.")
                return False
            try:
                ser.write(formatted)
                ser.flush()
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
        while self._running:
            ser = self._serial
            if not ser or not ser.is_open:
                break
            try:
                line_bytes = ser.readline()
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
        was_mock = self._is_mock
        self._close_serial(reason)

        if self.auto_reconnect and not was_mock and not self._stop_reconnect.is_set():
            self._start_auto_reconnect()

    def _start_auto_reconnect(self):
        if self._reconnect_thread and self._reconnect_thread.is_alive():
            return
        self._reconnect_thread = threading.Thread(target=self._auto_reconnect_loop, daemon=True)
        self._reconnect_thread.start()

    def _auto_reconnect_loop(self):
        logger.info("Entering physical auto-reconnect loop...")
        while not self.is_connected and not self._stop_reconnect.is_set():
            if self._stop_reconnect.wait(self.reconnect_interval):
                break
            if self.is_connected:
                break
            target = (
                self._configured_port
                if self._configured_port not in ("AUTO", "MOCK", "COM_MOCK (Simulated)")
                else None
            )
            logger.info(f"Attempting physical auto-reconnection (target={target or self._configured_port})...")
            # Never silently fall back to Mock during physical reconnect; keep waiting for hardware.
            success = self.connect(target, allow_fallback=False)
            if success:
                logger.info(f"Physical auto-reconnection successful on {self.port}.")
                break
