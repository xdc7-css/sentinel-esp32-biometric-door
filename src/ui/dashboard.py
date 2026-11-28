from pathlib import Path
from typing import Optional
try:
    from PySide6.QtCore import Qt, Signal
    from PySide6.QtGui import QColor, QFont, QIcon, QPixmap
    from PySide6.QtWidgets import (
        QFrame, QGridLayout, QHBoxLayout, QLabel, QMessageBox,
        QProgressBar, QPushButton, QTableWidget, QTableWidgetItem,
        QVBoxLayout, QWidget
    )
except ImportError:
    class QWidget: pass
    class QFrame: pass
    Signal = lambda *args: None

from src.ui.door_animation import InteractiveDoorWidget

class DashboardView(QWidget):
    """
    Master Operational Security and Biometric Access Dashboard.
    Integrates 2D animated door actuator, live identity visualizer,
    lockout alert countdown, and hardware controls.
    """
    request_start_listen = Signal()
    request_stop_listen = Signal()
    request_connect_arduino = Signal()
    request_disconnect_arduino = Signal()
    request_manual_open = Signal()
    request_manual_close = Signal()
    request_check_status = Signal()
    request_test_servo = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._init_ui()

    def _init_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(14, 14, 14, 14)
        root_layout.setSpacing(12)

        # 1. Top System State Banner
        self.banner_frame = QFrame()
        self.banner_frame.setProperty("class", "cardFrame")
        banner_layout = QHBoxLayout(self.banner_frame)
        banner_layout.setContentsMargins(14, 8, 14, 8)

        self.lbl_system_title = QLabel("SECURITY SYSTEM:")
        self.lbl_system_title.setProperty("class", "heading2")
        self.lbl_state_badge = QLabel("READY")
        self.lbl_state_badge.setProperty("class", "badgeReady")
        self.lbl_state_detail = QLabel("System idle. Ready for biometric authentication.")
        self.lbl_state_detail.setProperty("class", "subtext")

        self.lbl_lockout_banner = QLabel("")
        self.lbl_lockout_banner.setProperty("class", "badgeDenied")
        self.lbl_lockout_banner.setVisible(False)

        banner_layout.addWidget(self.lbl_system_title)
        banner_layout.addWidget(self.lbl_state_badge)
        banner_layout.addWidget(self.lbl_state_detail, 1)
        banner_layout.addWidget(self.lbl_lockout_banner)

        root_layout.addWidget(self.banner_frame)

        # 2. Main 3-Column Work Area (Left: Telemetry/Controls | Center: Animated Door | Right: Identity Panel)
        work_area = QHBoxLayout()
        work_area.setSpacing(12)

        # --- LEFT SECTION: System Telemetry & Controls ---
        left_panel = QFrame()
        left_panel.setProperty("class", "cardFrame")
        left_layout = QVBoxLayout(left_panel)
        left_layout.setSpacing(10)
        left_layout.setContentsMargins(12, 12, 12, 12)

        lbl_hw_title = QLabel("HARDWARE & SENSORS")
        lbl_hw_title.setProperty("class", "heading2")
        left_layout.addWidget(lbl_hw_title)

        # Status tiles
        self.card_arduino = self._create_tile("Arduino UNO", "DISCONNECTED", "AUTO (115200 baud)")
        left_layout.addWidget(self.card_arduino)

        self.card_door = self._create_tile("SG90 Servo", "LOCKED", "Angle: 10° | Auto-lock: 5s")
        left_layout.addWidget(self.card_door)

        self.card_mic = self._create_tile("Microphone", "READY", "16,000 Hz Mono")
        left_layout.addWidget(self.card_mic)

        self.card_lockout = self._create_tile("Security Guard", "ACTIVE", "5-Fail Lockout Armed")
        left_layout.addWidget(self.card_lockout)

        # Manual controls
        lbl_ctrl_title = QLabel("ACCESS CONTROLS")
        lbl_ctrl_title.setProperty("class", "heading2")
        left_layout.addWidget(lbl_ctrl_title)

        self.btn_listen = QPushButton("START LISTENING")
        self.btn_listen.setProperty("class", "actionListen")
        self.btn_listen.clicked.connect(self._on_listen_clicked)
        left_layout.addWidget(self.btn_listen)

        conn_box = QHBoxLayout()
        self.btn_connect = QPushButton("CONNECT")
        self.btn_connect.clicked.connect(self.request_connect_arduino.emit)
        self.btn_disconnect = QPushButton("DISCONNECT")
        self.btn_disconnect.clicked.connect(self.request_disconnect_arduino.emit)
        conn_box.addWidget(self.btn_connect)
        conn_box.addWidget(self.btn_disconnect)
        left_layout.addLayout(conn_box)

        action_box = QHBoxLayout()
        self.btn_manual_open = QPushButton("OPEN DOOR")
        self.btn_manual_open.setProperty("class", "primaryButton")
        self.btn_manual_open.clicked.connect(self._confirm_manual_open)
        self.btn_manual_close = QPushButton("CLOSE DOOR")
        self.btn_manual_close.setProperty("class", "dangerButton")
        self.btn_manual_close.clicked.connect(self.request_manual_close.emit)
        action_box.addWidget(self.btn_manual_open)
        action_box.addWidget(self.btn_manual_close)
        left_layout.addLayout(action_box)

        self.btn_test_servo = QPushButton("TEST SERVO CYCLE")
        self.btn_test_servo.clicked.connect(self.request_test_servo.emit)
        left_layout.addWidget(self.btn_test_servo)

        left_layout.addStretch()
        work_area.addWidget(left_panel, 2)

        # --- CENTER SECTION: Animated Door Visualization ---
        center_panel = QFrame()
        center_panel.setProperty("class", "cardFrame")
        center_layout = QVBoxLayout(center_panel)
        center_layout.setContentsMargins(8, 8, 8, 8)
        center_layout.setSpacing(6)

        lbl_door_header = QLabel("PHYSICAL DOOR SIMULATOR")
        lbl_door_header.setProperty("class", "heading2")
        lbl_door_header.setAlignment(Qt.AlignmentFlag.AlignCenter)
        center_layout.addWidget(lbl_door_header)

        # The interactive 2D animated door
        self.door_widget = InteractiveDoorWidget()
        center_layout.addWidget(self.door_widget, 1)

        work_area.addWidget(center_panel, 3)

        # --- RIGHT SECTION: Live Identity Recognition ---
        self.right_panel = QFrame()
        self.right_panel.setProperty("class", "highlightCard")
        right_layout = QVBoxLayout(self.right_panel)
        right_layout.setSpacing(10)
        right_layout.setContentsMargins(14, 14, 14, 14)

        lbl_auth_header = QLabel("LIVE IDENTITY RECOGNITION")
        lbl_auth_header.setProperty("class", "heading2")
        lbl_auth_header.setAlignment(Qt.AlignmentFlag.AlignCenter)
        right_layout.addWidget(lbl_auth_header)

        # Photograph preview container
        photo_container = QHBoxLayout()
        photo_container.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.lbl_profile_photo = QLabel("NO ACTIVE\nAUTHENTICATION")
        self.lbl_profile_photo.setFixedSize(130, 150)
        self.lbl_profile_photo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_profile_photo.setStyleSheet(
            "border: 2px solid #30363d; background-color: #0d1117; color: #8b949e; border-radius: 8px; font-weight: bold;"
        )
        photo_container.addWidget(self.lbl_profile_photo)
        right_layout.addLayout(photo_container)

        # User details grid
        grid = QGridLayout()
        grid.setSpacing(6)

        grid.addWidget(QLabel("Name:"), 0, 0)
        self.val_name = QLabel("—")
        self.val_name.setProperty("class", "metricValue")
        self.val_name.setStyleSheet("font-size: 16px;")
        grid.addWidget(self.val_name, 0, 1)

        grid.addWidget(QLabel("Student ID:"), 1, 0)
        self.val_id = QLabel("—")
        self.val_id.setProperty("class", "subtext")
        grid.addWidget(self.val_id, 1, 1)

        grid.addWidget(QLabel("Command:"), 2, 0)
        self.val_cmd = QLabel("—")
        self.val_cmd.setProperty("class", "metricValue")
        self.val_cmd.setStyleSheet("font-size: 16px;")
        grid.addWidget(self.val_cmd, 2, 1)

        grid.addWidget(QLabel("Verification:"), 3, 0)
        self.val_verif = QLabel("IDLE")
        self.val_verif.setProperty("class", "badgeReady")
        grid.addWidget(self.val_verif, 3, 1)

        grid.addWidget(QLabel("Decision:"), 4, 0)
        self.val_decision = QLabel("WAITING")
        self.val_decision.setProperty("class", "badgeReady")
        grid.addWidget(self.val_decision, 4, 1)

        grid.addWidget(QLabel("Arduino ACK:"), 5, 0)
        self.val_ack = QLabel("—")
        self.val_ack.setProperty("class", "subtext")
        grid.addWidget(self.val_ack, 5, 1)

        right_layout.addLayout(grid)

        # Match similarity meter
        right_layout.addWidget(QLabel("Voiceprint Cosine Match:"))
        self.score_bar = QProgressBar()
        self.score_bar.setRange(0, 100)
        self.score_bar.setValue(0)
        self.score_bar.setFormat("%v% (Threshold: 70%)")
        right_layout.addWidget(self.score_bar)

        right_layout.addStretch()
        work_area.addWidget(self.right_panel, 2)

        root_layout.addLayout(work_area, 1)

        # 3. Bottom Recent Events Mini-Table
        bottom_frame = QFrame()
        bottom_frame.setProperty("class", "cardFrame")
        bottom_layout = QVBoxLayout(bottom_frame)
        bottom_layout.setContentsMargins(10, 8, 10, 8)
        bottom_layout.setSpacing(6)

        lbl_recent = QLabel("RECENT ACCESS & SECURITY EVENTS")
        lbl_recent.setProperty("class", "subtext")
        lbl_recent.setStyleSheet("font-weight: bold;")
        bottom_layout.addWidget(lbl_recent)

        self.mini_log_table = QTableWidget()
        self.mini_log_table.setColumnCount(6)
        self.mini_log_table.setHorizontalHeaderLabels([
            "Timestamp", "Event Category", "Identity", "Command", "Decision", "Audit Detail"
        ])
        self.mini_log_table.horizontalHeader().setStretchLastSection(True)
        self.mini_log_table.setMaximumHeight(90)
        self.mini_log_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        bottom_layout.addWidget(self.mini_log_table)

        root_layout.addWidget(bottom_frame)

    def _create_tile(self, title: str, status: str, detail: str) -> QFrame:
        tile = QFrame()
        tile.setStyleSheet("background-color: #0d1117; border: 1px solid #30363d; border-radius: 4px; padding: 4px;")
        layout = QVBoxLayout(tile)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(2)

        lbl_t = QLabel(title.upper())
        lbl_t.setProperty("class", "subtext")
        lbl_s = QLabel(status)
        lbl_s.setObjectName("tile_val")
        lbl_s.setStyleSheet("font-size: 13px; font-weight: bold; color: #58a6ff;")
        lbl_d = QLabel(detail)
        lbl_d.setObjectName("tile_det")
        lbl_d.setProperty("class", "subtext")

        layout.addWidget(lbl_t)
        layout.addWidget(lbl_s)
        layout.addWidget(lbl_d)
        return tile

    def _on_listen_clicked(self):
        if self.btn_listen.text() == "START LISTENING":
            self.request_start_listen.emit()
        else:
            self.request_stop_listen.emit()

    def _confirm_manual_open(self):
        reply = QMessageBox.question(
            self,
            "Confirm Manual Actuation",
            "Manually unlock door? This will bypass voice biometric authentication.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.request_manual_open.emit()

    def update_system_state(self, state_str: str, detail: str):
        self.lbl_state_badge.setText(state_str)
        self.lbl_state_detail.setText(detail)

        if "GRANTED" in state_str or "UNLOCKED" in state_str:
            self.lbl_state_badge.setProperty("class", "badgeGranted")
            self.door_widget.set_state("ACCESS_GRANTED")
        elif "LOCKOUT" in state_str:
            self.lbl_state_badge.setProperty("class", "badgeDenied")
        elif "DENIED" in state_str or "ERROR" in state_str:
            self.lbl_state_badge.setProperty("class", "badgeDenied")
            self.door_widget.set_state("LOCKED")
        elif "PROCESSING" in state_str or "VERIFYING" in state_str:
            self.lbl_state_badge.setProperty("class", "badgeWarning")
            self.door_widget.set_state("PROCESSING")
        elif "DOOR_OPENING" in state_str:
            self.door_widget.set_state("OPENING")
        elif "DOOR_CLOSING" in state_str:
            self.door_widget.set_state("CLOSING")
        else:
            self.lbl_state_badge.setProperty("class", "badgeReady")
            if self.door_widget._state not in ("OPEN", "OPENING", "CLOSING", "LOCKOUT"):
                self.door_widget.set_state("LOCKED")

        self.lbl_state_badge.style().polish(self.lbl_state_badge)

    def display_auth_success(self, speaker: str, student_id: str, photo_path: Optional[str], command: str, score: float, ack: str):
        """Displays verified user identity with registered personal photo."""
        self.val_name.setText(speaker)
        self.val_id.setText(student_id or "—")
        self.val_cmd.setText(command)
        self.val_verif.setText("PASSED")
        self.val_verif.setProperty("class", "badgeGranted")
        self.val_verif.style().polish(self.val_verif)

        self.val_decision.setText("APPROVED")
        self.val_decision.setProperty("class", "badgeGranted")
        self.val_decision.style().polish(self.val_decision)

        self.val_ack.setText(ack or "ACK:OPEN")
        self.score_bar.setValue(int(max(0.0, min(1.0, score)) * 100))

        # Display actual registered photograph
        if photo_path and Path(photo_path).exists():
            pix = QPixmap(photo_path)
            if not pix.isNull():
                scaled = pix.scaled(
                    130, 150,
                    Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                    Qt.TransformationMode.SmoothTransformation
                )
                self.lbl_profile_photo.setPixmap(scaled)
                self.lbl_profile_photo.setStyleSheet("border: 3px solid #238636; border-radius: 8px;")
            else:
                self._set_default_avatar(speaker)
        else:
            self._set_default_avatar(speaker)

        self.door_widget.set_state("ACCESS_GRANTED", user_info={"speaker": speaker, "student_id": student_id})

    def display_auth_denied(self, command: str, score: float, reason: str, failed_attempts: int = 0):
        """
        STRICT SECURITY ENFORCEMENT:
        Displays UNKNOWN USER with prohibition icon on failure.
        NEVER reveals any registered photograph or guessed identity!
        """
        self.val_name.setText("UNKNOWN USER")
        self.val_id.setText("—")
        self.val_cmd.setText(command or "OPEN")
        self.val_verif.setText("FAILED")
        self.val_verif.setProperty("class", "badgeDenied")
        self.val_verif.style().polish(self.val_verif)

        self.val_decision.setText("DENIED")
        self.val_decision.setProperty("class", "badgeDenied")
        self.val_decision.style().polish(self.val_decision)

        self.val_ack.setText("NONE (LOCKED)")
        self.score_bar.setValue(int(max(0.0, min(1.0, score)) * 100))

        # Red prohibition icon / access denied badge
        self.lbl_profile_photo.clear()
        self.lbl_profile_photo.setText("⛔\nACCESS\nDENIED\nUNKNOWN")
        self.lbl_profile_photo.setStyleSheet(
            "border: 3px solid #da3633; background-color: #210e11; color: #f85149; font-size: 14px; font-weight: bold; border-radius: 8px;"
        )

        self.door_widget.set_state("LOCKED")

    def display_lockout_active(self, seconds_remaining: int):
        """Displays prominent security lockout overlay and banner."""
        self.lbl_lockout_banner.setText(f"🔒 LOCKOUT ACTIVE: {seconds_remaining}s")
        self.lbl_lockout_banner.setVisible(True)

        self.val_name.setText("SECURITY LOCKOUT")
        self.val_id.setText("LOCKED")
        self.val_verif.setText("BLOCKED")
        self.val_verif.setProperty("class", "badgeDenied")
        self.val_verif.style().polish(self.val_verif)
        self.val_decision.setText("LOCKOUT")
        self.val_decision.setProperty("class", "badgeDenied")
        self.val_decision.style().polish(self.val_decision)

        self.lbl_profile_photo.clear()
        self.lbl_profile_photo.setText(f"🔒\nLOCKOUT\n{seconds_remaining:02d}s")
        self.lbl_profile_photo.setStyleSheet(
            "border: 3px solid #da3633; background-color: #3b1115; color: #f85149; font-size: 15px; font-weight: bold; border-radius: 8px;"
        )

        self.door_widget.set_lockout_countdown(seconds_remaining)

    def clear_lockout(self):
        self.lbl_lockout_banner.setVisible(False)
        self.door_widget.set_lockout_countdown(0)
        self.door_widget.set_state("LOCKED")
        self.lbl_profile_photo.clear()
        self.lbl_profile_photo.setText("NO ACTIVE\nAUTHENTICATION")
        self.lbl_profile_photo.setStyleSheet(
            "border: 2px solid #30363d; background-color: #0d1117; color: #8b949e; border-radius: 8px;"
        )

    def _set_default_avatar(self, name: str):
        initials = "".join([part[0] for part in name.split()[:2]]).upper() or "ID"
        self.lbl_profile_photo.clear()
        self.lbl_profile_photo.setText(f"👤\n{initials}")
        self.lbl_profile_photo.setStyleSheet(
            "border: 2px solid #238636; background-color: #16241b; color: #3fb950; font-size: 20px; font-weight: bold; border-radius: 8px;"
        )

    def update_arduino_status(self, connected: bool, port: str, is_mock: bool):
        val = self.card_arduino.findChild(QLabel, "tile_val")
        det = self.card_arduino.findChild(QLabel, "tile_det")
        if connected:
            mock_tag = " (Sim)" if is_mock else " (Hardware)"
            if val: val.setText("CONNECTED")
            if det: det.setText(f"{port}{mock_tag}")
            self.btn_connect.setEnabled(False)
            self.btn_disconnect.setEnabled(True)
        else:
            if val: val.setText("DISCONNECTED")
            if det: det.setText("No device active")
            self.btn_connect.setEnabled(True)
            self.btn_disconnect.setEnabled(False)

    def update_door_state(self, state: str):
        val = self.card_door.findChild(QLabel, "tile_val")
        if val: val.setText(state)
        if state == "UNLOCKED":
            self.door_widget.set_state("OPEN")
        elif state == "LOCKED":
            if self.door_widget._state not in ("LOCKOUT",):
                self.door_widget.set_state("LOCKED")

    def update_recent_events(self, logs: list):
        self.mini_log_table.setRowCount(min(5, len(logs)))
        for row, entry in enumerate(logs[:5]):
            ts = entry.timestamp.split("T")[1][:8] if "T" in entry.timestamp else entry.timestamp
            self.mini_log_table.setItem(row, 0, QTableWidgetItem(ts))
            self.mini_log_table.setItem(row, 1, QTableWidgetItem(entry.event_category))
            self.mini_log_table.setItem(row, 2, QTableWidgetItem(entry.speaker_name))
            self.mini_log_table.setItem(row, 3, QTableWidgetItem(entry.command))

            item_dec = QTableWidgetItem(entry.decision)
            item_dec.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.mini_log_table.setItem(row, 4, item_dec)
            self.mini_log_table.setItem(row, 5, QTableWidgetItem(entry.result_detail or ""))
