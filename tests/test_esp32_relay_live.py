"""
Live Hardware Relay Test for SENTINEL ESP32 Controller (NO MOCK ALLOWED).

Tests real SerialManager communication on COM11 @ 115200 baud:
  - PING -> PONG
  - RELAY_STATUS -> GPIO26 electrical telemetry + ACK:RELAY_STATUS
  - RELAY_TEST_ON -> wait 1.0s -> RELAY_TEST_OFF (ACKs + GPIO26 readback telemetry)
  - Immediate RELAY_TEST_OFF override check
  - UNLOCK / LOCK GPIO26 transition verification

Requires physical ESP32 connected on COM11 with no other process holding the port.
"""

import queue
import sys
import time
import unittest
from pathlib import Path
from typing import Dict, List, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.hardware.serial_manager import SerialManager


class TestESP32RelayLive(unittest.TestCase):
    TARGET_PORT = "COM11"
    BAUD_RATE = 115200

    def setUp(self):
        self.rx_queue: "queue.Queue[str]" = queue.Queue()
        self.disconnect_events: List[str] = []
        self.error_events: List[str] = []

        self.mgr = SerialManager(
            port=self.TARGET_PORT,
            baud_rate=self.BAUD_RATE,
            timeout=2.0,
            auto_reconnect=False,
            allow_mock_fallback=False,
        )
        self.mgr.on_line_received = lambda line: self.rx_queue.put(line)
        self.mgr.on_disconnected = lambda reason: self.disconnect_events.append(reason)
        self.mgr.on_error = lambda err: self.error_events.append(err)

        ok = self.mgr.connect(self.TARGET_PORT, allow_fallback=False)
        self.assertTrue(ok, f"Failed to open physical {self.TARGET_PORT}: {self.error_events}")
        self.assertFalse(self.mgr.is_mock, "Mock fallback must NOT be active in live relay test.")
        self.assertEqual(self.mgr.port, self.TARGET_PORT)
        self.assertEqual(self.mgr.baud_rate, self.BAUD_RATE)
        time.sleep(0.2)
        self._drain_lines()

    def tearDown(self):
        try:
            if self.mgr.is_connected:
                self.mgr.write_line("RELAY_TEST_OFF")
                time.sleep(0.1)
                self.mgr.write_line("LOCK")
                time.sleep(0.1)
        finally:
            self.mgr.disconnect("Live test complete")

    def _drain_lines(self) -> List[str]:
        lines: List[str] = []
        while True:
            try:
                lines.append(self.rx_queue.get_nowait())
            except queue.Empty:
                break
        return lines

    def _send_and_collect(self, cmd: str, wait_ack: str, timeout: float = 2.5) -> List[str]:
        self._drain_lines()
        sent = self.mgr.write_line(cmd)
        self.assertTrue(sent, f"SerialManager.write_line failed for {cmd}")

        collected: List[str] = []
        deadline = time.time() + timeout
        found_ack = False
        while time.time() < deadline:
            remaining = max(0.05, deadline - time.time())
            try:
                line = self.rx_queue.get(timeout=remaining)
                collected.append(line)
                print(f"  [RX <- ESP32] {line}")
                if line == wait_ack:
                    found_ack = True
                    break
            except queue.Empty:
                break

        self.assertTrue(found_ack, f"Timed out waiting for '{wait_ack}'. Collected: {collected}")
        return collected

    @staticmethod
    def _parse_telemetry(lines: List[str], cmd_name: str) -> Optional[Dict[str, str]]:
        for line in lines:
            if line.startswith("TELEMETRY:") and f"CMD={cmd_name}" in line:
                payload = line[len("TELEMETRY:"):]
                parsed: Dict[str, str] = {}
                for part in payload.split(","):
                    if "=" in part:
                        k, v = part.split("=", 1)
                        parsed[k.strip()] = v.strip()
                return parsed
        return None

    def test_01_live_relay_test_cycle_and_gpio26_telemetry(self):
        print(f"\n[LIVE TEST] Connected to {self.mgr.port} @ {self.mgr.baud_rate} baud (is_mock={self.mgr.is_mock})")

        # 1. PING handshake
        pong_lines = self._send_and_collect("PING", "PONG")
        self.assertIn("PONG", pong_lines)

        # 2. Initial diagnostic status
        status_lines = self._send_and_collect("RELAY_STATUS", "ACK:RELAY_STATUS")
        st_tel = self._parse_telemetry(status_lines, "RELAY_STATUS")
        self.assertIsNotNone(st_tel, f"Missing RELAY_STATUS telemetry: {status_lines}")
        self.assertEqual(st_tel["PIN"], "GPIO26")
        self.assertEqual(st_tel["READBACK_MATCH"], "TRUE")

        # 3. RELAY_TEST_ON -> wait 1.0s -> RELAY_TEST_OFF
        print("[LIVE TEST] Sending RELAY_TEST_ON...")
        on_lines = self._send_and_collect("RELAY_TEST_ON", "ACK:RELAY_TEST_ON")
        on_tel = self._parse_telemetry(on_lines, "RELAY_TEST_ON")
        self.assertIsNotNone(on_tel, f"Missing RELAY_TEST_ON telemetry: {on_lines}")
        self.assertEqual(on_tel["PIN"], "GPIO26")
        self.assertEqual(on_tel["RELAY_STATE"], "ON")
        self.assertEqual(
            on_tel["READBACK_MATCH"],
            "TRUE",
            f"GPIO26 electrical readback mismatch (possible short/conflict): {on_tel}",
        )

        print("[LIVE TEST] Waiting 1.0s...")
        time.sleep(1.0)
        mid_lines = self._drain_lines()
        for ln in mid_lines:
            print(f"  [RX <- ESP32 (async)] {ln}")

        print("[LIVE TEST] Sending RELAY_TEST_OFF...")
        off_lines = self._send_and_collect("RELAY_TEST_OFF", "ACK:RELAY_TEST_OFF")
        off_tel = self._parse_telemetry(off_lines, "RELAY_TEST_OFF")
        self.assertIsNotNone(off_tel, f"Missing RELAY_TEST_OFF telemetry: {off_lines}")
        self.assertEqual(off_tel["PIN"], "GPIO26")
        self.assertEqual(off_tel["RELAY_STATE"], "OFF")
        self.assertEqual(off_tel["READBACK_MATCH"], "TRUE")

        # 4. Immediate interrupt check (OFF before 1s elapses)
        print("[LIVE TEST] Testing immediate RELAY_TEST_OFF before 1.0s timer...")
        self._send_and_collect("RELAY_TEST_ON", "ACK:RELAY_TEST_ON")
        time.sleep(0.25)
        imm_off = self._send_and_collect("RELAY_TEST_OFF", "ACK:RELAY_TEST_OFF")
        imm_tel = self._parse_telemetry(imm_off, "RELAY_TEST_OFF")
        self.assertIsNotNone(imm_tel)
        self.assertEqual(imm_tel["RELAY_STATE"], "OFF")
        self.assertEqual(imm_tel["READBACK_MATCH"], "TRUE")

        # 5. UNLOCK -> LOCK GPIO26 pad verification
        print("[LIVE TEST] Verifying UNLOCK / LOCK GPIO26 electrical transitions...")
        unlock_lines = self._send_and_collect("UNLOCK", "STATUS:UNLOCKED")
        unlock_tel = self._parse_telemetry(unlock_lines, "UNLOCK")
        self.assertIsNotNone(unlock_tel, f"Missing UNLOCK telemetry: {unlock_lines}")
        self.assertEqual(unlock_tel["RELAY_STATE"], "ON")
        self.assertEqual(unlock_tel["READBACK_MATCH"], "TRUE")

        lock_lines = self._send_and_collect("LOCK", "STATUS:LOCKED")
        lock_tel = self._parse_telemetry(lock_lines, "LOCK")
        self.assertIsNotNone(lock_tel, f"Missing LOCK telemetry: {lock_lines}")
        self.assertEqual(lock_tel["RELAY_STATE"], "OFF")
        self.assertEqual(lock_tel["READBACK_MATCH"], "TRUE")

        # Assert zero unexpected disconnects or serial errors during entire run
        self.assertEqual(self.disconnect_events, [], f"Unexpected serial disconnects: {self.disconnect_events}")
        self.assertEqual(self.error_events, [], f"Unexpected serial errors: {self.error_events}")
        print(
            "[LIVE TEST NOTE] SerialManager & GPIO26 digital pad readback verified "
            f"(ACTIVE={on_tel['TARGET_LEVEL']}, INACTIVE={off_tel['TARGET_LEVEL']}). "
            "Physical relay click still requires verifying module VCC=5V (VIN), GND, IN, and Active-LOW/HIGH compatibility."
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
