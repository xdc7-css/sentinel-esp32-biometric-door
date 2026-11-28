import logging
import threading
import time
from typing import Optional
try:
    from PySide6.QtCore import Qt, QThread, QTimer, Signal
    from PySide6.QtWidgets import (
        QApplication, QMainWindow, QMessageBox, QStatusBar,
        QTabWidget, QVBoxLayout, QWidget
    )
except ImportError:
    class QMainWindow: pass
    Signal = lambda *args: None

from config import ConfigManager
from src.audio.recorder import AudioRecorder
from src.audio.vad import VoiceActivityDetector
from src.authentication.authorization import AuthorizationEngine, SystemState
from src.authentication.user_manager import UserManager
from src.database.access_logs import AccessLogRepository
from src.database.database import DatabaseManager
from src.database.user_repository import UserRepository
from src.hardware.arduino_controller import ArduinoDoorController
from src.hardware.serial_manager import SerialManager
from src.recognition.speaker_verification import SpeakerVerificationEngine
from src.recognition.speech_recognition import OfflineSpeechRecognizer
from src.security.lockout_manager import SecurityLockoutManager
from src.ui.dashboard import DashboardView
from src.ui.enrollment_dialog import EnrollmentWizardDialog
from src.ui.hardware_status_view import HardwareStatusView
from src.ui.history_view import AccessHistoryView
from src.ui.settings_window import SettingsView
from src.ui.styles import DARK_THEME_QSS
from src.ui.user_management import UserManagementView
from src.users.profile_image_manager import ProfileImageManager

logger = logging.getLogger("MainWindow")

class VoiceListenWorker(threading.Thread):
    """
    Background worker thread for continuous or single-shot audio capture & ML inference.
    Completely isolates audio I/O and neural computation from the Qt GUI event loop.
    """

    def __init__(self, recorder: AudioRecorder, auth_engine: AuthorizationEngine, on_finish_callback):
        super().__init__(daemon=True)
        self.recorder = recorder
        self.auth_engine = auth_engine
        self.on_finish = on_finish_callback
        self.stop_requested = False

    def run(self):
        logger.info("Voice listening worker started.")
        self.auth_engine.set_state(SystemState.LISTENING, "Listening for spoken command...")

        try:
            audio = self.recorder.record_seconds(3.0)
            if not self.stop_requested:
                success, result = self.auth_engine.process_voice_access_request(audio)
                if self.on_finish:
                    self.on_finish(success, result)
        except Exception as e:
            logger.error(f"Listening worker error: {e}")
            self.auth_engine.set_state(SystemState.ERROR, str(e))
            if self.on_finish:
                self.on_finish(False, {"decision": "ERROR", "reason": str(e)})

class MainWindow(QMainWindow):
    """
    Master Application Window for the Authorized Voice-Controlled Door System.
    Manages top-level navigation, background threads, security lockout polling,
    and visual door state synchronization.
    """
    sig_state_updated = Signal(str, str)
    sig_auth_completed = Signal(bool, dict)
    sig_arduino_status = Signal(bool, str, bool)
    sig_door_state = Signal(str)
    sig_raw_serial_log = Signal(str)

    def __init__(self, config_manager: ConfigManager):
        super().__init__()
        self.config = config_manager

        self.setWindowTitle("AUTHORIZED VOICE-CONTROLLED DOOR SYSTEM — Multimodal Security Portal")
        self.resize(1200, 780)
        self.setMinimumSize(1050, 680)

        # 1. Initialize Subsystems
        self._init_subsystems()

        # 2. Build User Interface
        self._init_ui()

        # 3. Connect Signals
        self._connect_signals()

        # 4. Start Background Timers & Connections
        self._start_timers()
        self._startup_connection()

    def _init_subsystems(self):
        # Database & Assets
        db_path = self.config.get("database", "db_path", "data/voice_door.db")
        self.db_manager = DatabaseManager(db_path)
        self.user_repo = UserRepository(self.db_manager)
        self.log_repo = AccessLogRepository(self.db_manager)
        self.image_manager = ProfileImageManager("data/users")
        self.user_manager = UserManager(self.user_repo, self.image_manager)

        # Security Lockout Manager
        self.lockout_manager = SecurityLockoutManager(self.db_manager, lockout_duration=30.0)

        # Audio
        aud_cfg = self.config.get("audio")
        self.audio_recorder = AudioRecorder(
            sample_rate=aud_cfg.get("sample_rate", 16000),
            channels=aud_cfg.get("channels", 1),
            device_index=aud_cfg.get("device_index")
        )
        self.vad = VoiceActivityDetector(
            sample_rate=aud_cfg.get("sample_rate", 16000),
            energy_threshold=aud_cfg.get("vad_energy_threshold", 0.015),
            min_speech_ms=aud_cfg.get("vad_min_speech_duration_ms", 400),
            max_silence_ms=aud_cfg.get("vad_max_silence_duration_ms", 800)
        )

        # Recognition & Verification
        rec_cfg = self.config.get("recognition")
        self.speech_recognizer = OfflineSpeechRecognizer(
            model_path=rec_cfg.get("vosk_model_path", "models/vosk/vosk-model-small-en-us-0.15"),
            sample_rate=aud_cfg.get("sample_rate", 16000)
        )
        self.verification_engine = SpeakerVerificationEngine(
            model_dir=rec_cfg.get("ecapa_model_dir", "models/ecapa_tdnn")
        )

        # Hardware & Serial
        hw_cfg = self.config.get("hardware")
        self.serial_manager = SerialManager(
            port=hw_cfg.get("com_port", "AUTO"),
            baud_rate=hw_cfg.get("baud_rate", 115200),
            timeout=hw_cfg.get("timeout_seconds", 2.0),
            auto_reconnect=hw_cfg.get("auto_reconnect", True),
            reconnect_interval=hw_cfg.get("reconnect_interval_seconds", 3.0),
            allow_mock_fallback=hw_cfg.get("use_mock_when_disconnected", True)
        )
        self.arduino_controller = ArduinoDoorController(self.serial_manager)

        # Central Authorization Engine
        self.auth_engine = AuthorizationEngine(
            user_repo=self.user_repo,
            log_repo=self.log_repo,
            arduino_controller=self.arduino_controller,
            vad_detector=self.vad,
            speech_recognizer=self.speech_recognizer,
            verification_engine=self.verification_engine,
            lockout_manager=self.lockout_manager,
            similarity_threshold=rec_cfg.get("similarity_threshold", 0.70),
            command_confidence_threshold=rec_cfg.get("confidence_threshold", 0.60)
        )

        self._listen_worker: Optional[VoiceListenWorker] = None
        self._unlocked_timestamp: Optional[float] = None

    def _init_ui(self):
        self.setStyleSheet(DARK_THEME_QSS)

        # Master Tab Widget with 6 Navigation Views
        self.tabs = QTabWidget()
        self.setCentralWidget(self.tabs)

        # 1. Main Dashboard
        self.dashboard_view = DashboardView()
        self.tabs.addTab(self.dashboard_view, "DASHBOARD")

        # 2. Authorized Users
        self.user_mgmt_view = UserManagementView(
            self.user_manager, self.audio_recorder, self.verification_engine, self.vad
        )
        self.tabs.addTab(self.user_mgmt_view, "AUTHORIZED USERS")

        # 3. Enroll New User (Placeholder tab that triggers enrollment wizard)
        self.enroll_tab_placeholder = QWidget()
        self.tabs.addTab(self.enroll_tab_placeholder, "+ ENROLL NEW USER")

        # 4. Access History
        self.history_view = AccessHistoryView(self.log_repo)
        self.tabs.addTab(self.history_view, "ACCESS HISTORY")

        # 5. Hardware Status
        self.hw_status_view = HardwareStatusView()
        self.tabs.addTab(self.hw_status_view, "HARDWARE STATUS")

        # 6. Settings
        self.settings_view = SettingsView(self.config, self.audio_recorder)
        self.tabs.addTab(self.settings_view, "SETTINGS")

        # Status Bar
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("Authorized Voice-Controlled Door System operational.")

        # Intercept tab change for "+ ENROLL NEW USER"
        self.tabs.currentChanged.connect(self._on_tab_changed)

    def _connect_signals(self):
        # Thread-safe Qt signals
        self.sig_state_updated.connect(self._on_ui_state_update)
        self.sig_auth_completed.connect(self._on_ui_auth_completed)
        self.sig_arduino_status.connect(self._on_ui_arduino_status)
        self.sig_door_state.connect(self._on_ui_door_state)
        self.sig_raw_serial_log.connect(self.hw_status_view.append_log)

        # Auth engine state callback
        def engine_state_cb(state: SystemState, detail: str):
            self.sig_state_updated.emit(state.value, detail)
        self.auth_engine.on_state_change = engine_state_cb

        # Serial & Door callbacks
        def serial_conn_cb(port: str, is_mock: bool):
            self.sig_arduino_status.emit(True, port, is_mock)
        def serial_disc_cb(reason: str):
            self.sig_arduino_status.emit(False, "", False)
        def door_state_cb(state: str):
            self.sig_door_state.emit(state)
        def line_rx_cb(line: str):
            self.sig_raw_serial_log.emit(f"[RX] {line}")

        self.serial_manager.on_connected = serial_conn_cb
        self.serial_manager.on_disconnected = serial_disc_cb
        self.serial_manager.on_line_received = line_rx_cb
        self.arduino_controller.on_state_change = door_state_cb

        # Dashboard action bindings
        self.dashboard_view.request_start_listen.connect(self._start_listening)
        self.dashboard_view.request_stop_listen.connect(self._stop_listening)
        self.dashboard_view.request_connect_arduino.connect(self._connect_arduino)
        self.dashboard_view.request_disconnect_arduino.connect(self.serial_manager.disconnect)
        self.dashboard_view.request_manual_open.connect(self._manual_open)
        self.dashboard_view.request_manual_close.connect(self._manual_close)
        self.dashboard_view.request_check_status.connect(self._check_status)
        self.dashboard_view.request_test_servo.connect(self._test_servo_cycle)

        # Hardware status view bindings
        self.hw_status_view.request_ping.connect(lambda: threading.Thread(target=self.arduino_controller.ping, daemon=True).start())
        self.hw_status_view.request_status.connect(lambda: threading.Thread(target=self.arduino_controller.get_status, daemon=True).start())
        self.hw_status_view.request_test_cycle.connect(self._test_servo_cycle)

        # Settings calibration binding
        self.settings_view.apply_servo_calibration.connect(self._apply_servo_calibration)

    def _start_timers(self):
        # 1. High-frequency timer for auto-lock countdown & lockout watchdog (every 250ms)
        self._watchdog_timer = QTimer(self)
        self._watchdog_timer.setInterval(250)
        self._watchdog_timer.timeout.connect(self._on_watchdog_tick)
        self._watchdog_timer.start()

    def _on_watchdog_tick(self):
        # 1. Check Security Lockout
        is_locked, rem_sec = self.lockout_manager.check_lockout_status()
        if is_locked:
            self.dashboard_view.display_lockout_active(int(rem_sec) + 1)
        else:
            if self.dashboard_view.lbl_lockout_banner.isVisible():
                self.dashboard_view.clear_lockout()
                self.auth_engine.set_state(SystemState.READY, "Security lockout expired. System ready.")

        # 2. Check Door Auto-Lock Countdown
        if self.arduino_controller.door_state == "UNLOCKED" and self._unlocked_timestamp is not None:
            auto_ms = self.config.get("hardware", "auto_lock_duration_ms", 5000)
            elapsed_sec = time.time() - self._unlocked_timestamp
            remaining_sec = max(0.0, (auto_ms / 1000.0) - elapsed_sec)
            self.dashboard_view.door_widget.set_countdown(remaining_sec)
            if remaining_sec <= 0.0:
                self._unlocked_timestamp = None
        else:
            self._unlocked_timestamp = None

    def _startup_connection(self):
        threading.Thread(target=self.serial_manager.connect, daemon=True).start()

    def _on_tab_changed(self, index: int):
        if index == 2:  # "+ ENROLL NEW USER" tab
            self.tabs.setCurrentIndex(1)  # switch to Users tab
            wiz = EnrollmentWizardDialog(
                self.user_manager, self.audio_recorder, self.verification_engine, self.vad, self
            )
            if wiz.exec() == EnrollmentWizardDialog.DialogCode.Accepted:
                self.user_mgmt_view.refresh_users()
        elif index == 3:  # Access History tab
            self.history_view.refresh_logs()

    def _start_listening(self):
        # Check lockout
        is_locked, rem = self.lockout_manager.check_lockout_status()
        if is_locked:
            QMessageBox.warning(self, "Security Lockout", f"Voice access is currently locked out ({rem:.0f}s remaining).")
            return

        self.dashboard_view.btn_listen.setText("STOP LISTENING")
        self.dashboard_view.btn_listen.setProperty("class", "dangerButton")
        self.dashboard_view.btn_listen.style().polish(self.dashboard_view.btn_listen)

        def worker_done(success: bool, result: dict):
            self.sig_auth_completed.emit(success, result)

        self._listen_worker = VoiceListenWorker(self.audio_recorder, self.auth_engine, worker_done)
        self._listen_worker.start()

    def _stop_listening(self):
        if self._listen_worker:
            self._listen_worker.stop_requested = True
        self.dashboard_view.btn_listen.setText("START LISTENING")
        self.dashboard_view.btn_listen.setProperty("class", "actionListen")
        self.dashboard_view.btn_listen.style().polish(self.dashboard_view.btn_listen)
        self.auth_engine.set_state(SystemState.READY, "Listening stopped.")

    def _on_ui_state_update(self, state_str: str, detail: str):
        self.dashboard_view.update_system_state(state_str, detail)
        self.status_bar.showMessage(f"[{state_str}] {detail}")

    def _on_ui_auth_completed(self, success: bool, result: dict):
        self.dashboard_view.btn_listen.setText("START LISTENING")
        self.dashboard_view.btn_listen.setProperty("class", "actionListen")
        self.dashboard_view.btn_listen.style().polish(self.dashboard_view.btn_listen)

        decision = result.get("decision", "DENIED")
        speaker = result.get("speaker", "UNKNOWN USER")
        student_id = result.get("student_id", "")
        photo_path = result.get("photo_path")
        command = result.get("command", "NONE")
        score = result.get("similarity", 0.0)
        ack = result.get("arduino_ack", "NONE")
        reason = result.get("reason", "")
        failed_attempts = result.get("failed_attempts", 0)

        if decision == "GRANTED":
            self.dashboard_view.display_auth_success(
                speaker, student_id, photo_path, command, score, ack
            )
            if command == "OPEN":
                self._unlocked_timestamp = time.time()
                self.dashboard_view.door_widget.set_state("OPENING")
            elif command == "CLOSE":
                self._unlocked_timestamp = None
                self.dashboard_view.door_widget.set_state("CLOSING")

        elif decision == "SECURITY_LOCKOUT":
            rem = result.get("remaining_lockout_seconds", 30.0)
            self.dashboard_view.display_lockout_active(int(rem))
            QMessageBox.critical(
                self,
                "SECURITY LOCKOUT ACTIVATED",
                f"Five consecutive unauthorized access attempts detected.\n"
                f"Voice access is suspended for {rem:.0f} seconds.\n"
                f"The door remains securely locked."
            )

        else:
            # STRICT RULE: UNKNOWN USER, prohibition icon, no photo
            self.dashboard_view.display_auth_denied(command, score, reason, failed_attempts)

        # Update recent logs table on dashboard
        recent = self.log_repo.get_recent_logs(5)
        self.dashboard_view.update_recent_events(recent)

    def _on_ui_arduino_status(self, connected: bool, port: str, is_mock: bool):
        self.dashboard_view.update_arduino_status(connected, port, is_mock)
        self.hw_status_view.update_hardware_info(
            connected, port, is_mock, self.arduino_controller.door_state
        )

    def _on_ui_door_state(self, state: str):
        self.dashboard_view.update_door_state(state)
        self.hw_status_view.lbl_door_pos.setText(f"{state} ({'90°' if state == 'UNLOCKED' else '10°'})")

    def _connect_arduino(self):
        port = self.config.get("hardware", "com_port", "AUTO")
        threading.Thread(target=lambda: self.serial_manager.connect(port), daemon=True).start()

    def _manual_open(self):
        # Check lockout
        is_locked, rem = self.lockout_manager.check_lockout_status()
        if is_locked:
            QMessageBox.warning(self, "Security Lockout", f"Manual actuation blocked during security lockout ({rem:.0f}s remaining).")
            return
        def open_proc():
            ok, ack = self.arduino_controller.open_door()
            if ok:
                self._unlocked_timestamp = time.time()
                self.sig_state_updated.emit("DOOR_UNLOCKED", "Manual open acknowledged by controller.")
        threading.Thread(target=open_proc, daemon=True).start()

    def _manual_close(self):
        def close_proc():
            ok, ack = self.arduino_controller.close_door()
            if ok:
                self._unlocked_timestamp = None
                self.sig_state_updated.emit("READY", "Door closed manually.")
        threading.Thread(target=close_proc, daemon=True).start()

    def _check_status(self):
        def query():
            ok, resp = self.arduino_controller.get_status()
            logger.info(f"Hardware status response: {resp}")
        threading.Thread(target=query, daemon=True).start()

    def _test_servo_cycle(self):
        def run_cycle():
            logger.info("Executing servo test cycle: OPEN -> 2.5s -> CLOSE")
            self.arduino_controller.open_door()
            self._unlocked_timestamp = time.time()
            time.sleep(2.5)
            self.arduino_controller.close_door()
            self._unlocked_timestamp = None
        threading.Thread(target=run_cycle, daemon=True).start()

    def _apply_servo_calibration(self, lock_a: int, unlock_a: int, auto_ms: int):
        def apply():
            ok = self.arduino_controller.configure_servo(lock_a, unlock_a, auto_ms)
            if ok:
                logger.info("Servo calibration successfully transmitted to Arduino.")
            else:
                logger.warning("Failed to transmit servo calibration.")
        threading.Thread(target=apply, daemon=True).start()

    def closeEvent(self, event):
        """Clean shutdown handler."""
        if self._listen_worker and self._listen_worker.is_alive():
            self._listen_worker.stop_requested = True
        self.serial_manager.disconnect("Application exit")
        event.accept()
