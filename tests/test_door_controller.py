import time
import unittest
from src.hardware.arduino_controller import ArduinoDoorController
from src.hardware.serial_manager import SerialManager

class TestDoorController(unittest.TestCase):
    """Verifies high-level door actuation, state tracking, and auto-locking."""

    def setUp(self):
        # Force mock connection
        self.serial_mgr = SerialManager(port="MOCK", allow_mock_fallback=True)
        self.controller = ArduinoDoorController(self.serial_mgr)
        self.serial_mgr.connect("MOCK")
        time.sleep(0.1)

    def tearDown(self):
        self.serial_mgr.disconnect()

    def test_initial_handshake_and_ping(self):
        self.assertTrue(self.serial_mgr.is_connected)
        pong = self.controller.ping(timeout=1.0)
        self.assertTrue(pong)

    def test_open_and_close_cycle(self):
        ok, ack = self.controller.open_door(timeout=1.0)
        self.assertTrue(ok)
        self.assertEqual(ack, "ACK:OPEN")
        self.assertEqual(self.controller.door_state, "UNLOCKED")

        ok, ack = self.controller.close_door(timeout=1.0)
        self.assertTrue(ok)
        self.assertEqual(ack, "ACK:CLOSE")
        self.assertEqual(self.controller.door_state, "LOCKED")

    def test_query_status(self):
        ok, st = self.controller.get_status(timeout=1.0)
        self.assertTrue(ok)
        self.assertIn(st, ["LOCKED", "UNLOCKED"])

    def test_configure_servo_angles(self):
        ok = self.controller.configure_servo(locked_angle=12, unlocked_angle=88, auto_lock_ms=3000)
        self.assertTrue(ok)

    def test_automatic_locking_after_timeout(self):
        # Configure short auto-lock duration of 300 ms for test speed
        self.controller.configure_servo(locked_angle=10, unlocked_angle=90, auto_lock_ms=300)
        self.serial_mgr._serial.auto_lock_ms = 300

        ok, ack = self.controller.open_door()
        self.assertTrue(ok)
        self.assertEqual(self.controller.door_state, "UNLOCKED")

        # Wait for auto-lock timer to fire (approx 400ms)
        time.sleep(0.5)

        # Check status
        ok, st = self.controller.get_status()
        self.assertTrue(ok)
        self.assertEqual(st, "LOCKED")

if __name__ == "__main__":
    unittest.main()
