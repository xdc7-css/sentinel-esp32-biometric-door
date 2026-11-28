#!/usr/bin/env python3
"""
==============================================================================
PROJECT: AUTHORIZED VOICE-CONTROLLED DOOR SYSTEM
ENTRY POINT: app.py
TARGET PLATFORM: Windows 11 / Python 3.11+
==============================================================================
"""

import argparse
import logging
import os
import sys
from pathlib import Path

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT))

from config import ConfigManager

def setup_logging(log_dir: Path):
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "door_system.log"

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] [%(name)s] %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(str(log_file), encoding="utf-8")
        ]
    )
    logging.info("=======================================================")
    logging.info("AUTHORIZED VOICE-CONTROLLED DOOR SYSTEM STARTING UP")
    logging.info("Platform: Windows 11 | Arduino UNO + SG90 Servo Actuator")
    logging.info("=======================================================")

def main():
    parser = argparse.ArgumentParser(description="Authorized Voice-Controlled Door System")
    parser.add_argument("--port", type=str, default=None, help="Specific COM port to connect (e.g. COM3 or MOCK)")
    parser.add_argument("--baud", type=int, default=115200, help="Baud rate (default 115200)")
    parser.add_argument("--mock", action="store_true", help="Force software simulated Arduino and SG90")
    parser.add_argument("--headless-demo", action="store_true", help="Run automated CLI demonstration without GUI")
    args = parser.parse_args()

    cfg = ConfigManager()
    if args.port:
        cfg.set("hardware", "com_port", args.port)
    if args.baud:
        cfg.set("hardware", "baud_rate", args.baud)
    if args.mock:
        cfg.set("hardware", "com_port", "MOCK")
        cfg.set("hardware", "use_mock_when_disconnected", True)

    setup_logging(PROJECT_ROOT / "data" / "logs")

    if args.headless_demo:
        from src.hardware.serial_manager import SerialManager
        from src.hardware.arduino_controller import ArduinoDoorController
        logging.info("Executing headless verification cycle...")
        sm = SerialManager(port="MOCK" if args.mock else "AUTO", allow_mock_fallback=True)
        ac = ArduinoDoorController(sm)
        sm.connect()
        logging.info("Querying door status...")
        _, st = ac.get_status()
        logging.info(f"Initial status: {st}")
        logging.info("Sending OPEN command...")
        ac.open_door()
        logging.info("Waiting 3s...")
        import time; time.sleep(3.0)
        logging.info("Sending CLOSE command...")
        ac.close_door()
        sm.disconnect()
        logging.info("Headless verification completed successfully.")
        return 0

    # Launch PySide6 GUI
    try:
        from PySide6.QtWidgets import QApplication
        from PySide6.QtCore import Qt
        from src.ui.main_window import MainWindow

        # High DPI scaling attributes
        os.environ["QT_AUTO_SCREEN_SCALE_FACTOR"] = "1"
        app = QApplication(sys.argv)
        app.setApplicationName("AuthorizedVoiceDoorSystem")
        app.setOrganizationName("EmbeddedBiometrics")

        window = MainWindow(cfg)
        window.show()
        return app.exec()

    except ImportError as e:
        logging.error(
            f"PySide6 could not be imported ({e}). "
            "To install GUI dependencies, run: pip install -r requirements.txt. "
            "To test without GUI, use: python app.py --headless-demo"
        )
        return 1

if __name__ == "__main__":
    sys.exit(main())
