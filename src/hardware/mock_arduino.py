import io
import queue
import threading
import time
from typing import Optional

class MockArduinoSerial:
    """
    Simulates the exact physical Arduino UNO firmware behavior over serial.
    Implements a full serial-like interface (write, readline, in_waiting, close).
    Useful for independent software testing and offline operation.
    """

    def __init__(
        self,
        port: str = "COM_MOCK",
        baudrate: int = 115200,
        timeout: float = 1.0,
        locked_angle: int = 10,
        unlocked_angle: int = 90,
        auto_lock_ms: int = 5000
    ):
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self.is_open = True

        self.locked_angle = locked_angle
        self.unlocked_angle = unlocked_angle
        self.auto_lock_ms = auto_lock_ms

        self.current_state = "LOCKED"  # LOCKED, UNLOCKED, MOVING_TO_UNLOCK, MOVING_TO_LOCK
        self.unlocked_timestamp: Optional[float] = None

        self._rx_queue: queue.Queue[bytes] = queue.Queue()
        self._tx_buffer = bytearray()
        self._lock = threading.Lock()
        self._running = True

        # Send initial READY message upon boot (just like Arduino UNO setup())
        self._enqueue_line("READY")

        # Background simulator thread for auto-locking and motion
        self._sim_thread = threading.Thread(target=self._run_simulation, daemon=True)
        self._sim_thread.start()

    def _enqueue_line(self, line: str):
        data = (line.strip() + "\r\n").encode("utf-8")
        self._rx_queue.put(data)

    def write(self, data: bytes) -> int:
        if not self.is_open:
            raise IOError("Mock serial port is closed.")

        with self._lock:
            self._tx_buffer.extend(data)
            if b"\n" in self._tx_buffer or b"\r" in self._tx_buffer:
                # Extract line
                raw = bytes(self._tx_buffer)
                lines = raw.split(b"\n")
                # Leave remainder
                self._tx_buffer = bytearray(lines[-1])
                for line_bytes in lines[:-1]:
                    line_str = line_bytes.decode("utf-8", errors="ignore").strip()
                    if line_str:
                        self._process_command(line_str)
        return len(data)

    def _process_command(self, cmd: str):
        cmd = cmd.strip()
        if not cmd:
            return

        if cmd == "PING":
            self._enqueue_line("PONG")
        elif cmd in ("OPEN", "UNLOCK"):
            self.current_state = "UNLOCKED"
            self.unlocked_timestamp = time.time()
            self._enqueue_line("ACK:UNLOCK" if cmd == "UNLOCK" else "ACK:OPEN")
            self._enqueue_line("STATUS:UNLOCKED")
        elif cmd in ("CLOSE", "LOCK"):
            self.current_state = "LOCKED"
            self.unlocked_timestamp = None
            self._enqueue_line("ACK:LOCK" if cmd == "LOCK" else "ACK:CLOSE")
            self._enqueue_line("STATUS:LOCKED")
        elif cmd == "STATUS":
            self._enqueue_line(f"STATUS:{self.current_state}")
        elif cmd.startswith("SET_TIMEOUT:"):
            try:
                ms = int(cmd.split(":")[1])
                self.auto_lock_ms = ms
                self._enqueue_line("ACK:SET_TIMEOUT")
            except Exception:
                self._enqueue_line("ERROR:PARSE_FAILED")
        elif cmd.startswith("SET_CFG:"):
            # Syntax: SET_CFG:LOCK=10,UNLOCK=90,AUTOLOCK=5000
            try:
                parts = cmd[8:].split(",")
                for p in parts:
                    k, v = p.split("=")
                    if k == "LOCK":
                        self.locked_angle = int(v)
                    elif k == "UNLOCK":
                        self.unlocked_angle = int(v)
                    elif k == "AUTOLOCK":
                        self.auto_lock_ms = int(v)
                self._enqueue_line("ACK:SET_CFG")
            except Exception:
                self._enqueue_line("ERROR:CONFIG_PARSE_FAILED")
        else:
            self._enqueue_line("ERROR:INVALID_COMMAND")

    def _run_simulation(self):
        while self._running:
            time.sleep(0.05)
            if self.current_state == "UNLOCKED" and self.unlocked_timestamp is not None:
                elapsed_ms = (time.time() - self.unlocked_timestamp) * 1000.0
                if elapsed_ms >= self.auto_lock_ms:
                    # Auto lock triggered
                    self.current_state = "LOCKED"
                    self.unlocked_timestamp = None
                    self._enqueue_line("STATUS:LOCKED")

    def readline(self) -> bytes:
        if not self.is_open:
            return b""
        try:
            return self._rx_queue.get(timeout=self.timeout)
        except queue.Empty:
            return b""

    @property
    def in_waiting(self) -> int:
        return self._rx_queue.qsize()

    def flush(self):
        pass

    def close(self):
        self.is_open = False
        self._running = False
