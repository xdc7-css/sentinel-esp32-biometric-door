import time
import unittest
from unittest.mock import patch
from src.hardware.mock_arduino import MockArduinoSerial
from src.hardware.serial_manager import SerialManager

class TestSerialProtocol(unittest.TestCase):
    """Verifies low-level serial communication, protocol parsing, and timeouts."""

    def setUp(self):
        self.mock_serial = MockArduinoSerial(port="COM_TEST", baudrate=115200)

    def tearDown(self):
        self.mock_serial.close()

    def test_mock_initial_ready(self):
        line = self.mock_serial.readline().decode().strip()
        self.assertEqual(line, "READY")

    def test_ping_pong_exchange(self):
        # Discard READY
        _ = self.mock_serial.readline()
        self.mock_serial.write(b"PING\n")
        resp = self.mock_serial.readline().decode().strip()
        self.assertEqual(resp, "PONG")

    def test_open_ack_sequence(self):
        _ = self.mock_serial.readline()
        self.mock_serial.write(b"OPEN\n")
        resp1 = self.mock_serial.readline().decode().strip()
        resp2 = self.mock_serial.readline().decode().strip()
        self.assertEqual(resp1, "ACK:OPEN")
        self.assertEqual(resp2, "STATUS:UNLOCKED")

    def test_close_ack_sequence(self):
        _ = self.mock_serial.readline()
        self.mock_serial.write(b"CLOSE\n")
        resp1 = self.mock_serial.readline().decode().strip()
        resp2 = self.mock_serial.readline().decode().strip()
        self.assertEqual(resp1, "ACK:CLOSE")
        self.assertEqual(resp2, "STATUS:LOCKED")

    def test_invalid_command_error(self):
        _ = self.mock_serial.readline()
        self.mock_serial.write(b"EXPLODE\n")
        resp = self.mock_serial.readline().decode().strip()
        self.assertEqual(resp, "ERROR:INVALID_COMMAND")

    def test_set_configuration_ack(self):
        _ = self.mock_serial.readline()
        self.mock_serial.write(b"SET_CFG:LOCK=15,UNLOCK=95,AUTOLOCK=4000\n")
        resp = self.mock_serial.readline().decode().strip()
        self.assertEqual(resp, "ACK:SET_CFG")
        self.assertEqual(self.mock_serial.locked_angle, 15)
        self.assertEqual(self.mock_serial.unlocked_angle, 95)
        self.assertEqual(self.mock_serial.auto_lock_ms, 4000)

    def test_mock_fallback_preserves_configured_port(self):
        mgr = SerialManager(port="AUTO", auto_reconnect=False, allow_mock_fallback=True)
        with patch.object(SerialManager, "find_arduino_port", return_value=None), \
             patch.object(SerialManager, "list_available_ports", return_value=[]):
            ok = mgr.connect()
        self.assertTrue(ok)
        self.assertTrue(mgr.is_mock)
        self.assertEqual(mgr.port, "COM_MOCK (Simulated)")
        self.assertEqual(mgr._configured_port, "AUTO")
        mgr.disconnect()

    def test_physical_reconnect_does_not_fallback_to_mock(self):
        mgr = SerialManager(port="COM11", auto_reconnect=True, reconnect_interval=0.05, allow_mock_fallback=True)
        mgr._connected = True
        mgr._is_mock = False
        mgr._configured_port = "COM11"
        mgr._last_physical_port = "COM11"

        with patch("src.hardware.serial_manager.serial.Serial", side_effect=FileNotFoundError("COM11 missing")):
            mgr._handle_disconnect("Write error: Write timeout")
            time.sleep(0.15)
            mgr.disconnect()

        self.assertFalse(mgr.is_mock)
        self.assertFalse(mgr.is_connected)
        self.assertEqual(mgr._configured_port, "COM11")

if __name__ == "__main__":
    unittest.main()
