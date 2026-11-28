import time
import unittest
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

if __name__ == "__main__":
    unittest.main()
