from typing import Optional
try:
    from PySide6.QtCore import Qt, Signal
    from PySide6.QtWidgets import (
        QComboBox, QDoubleSpinBox, QFormLayout, QFrame, QGroupBox,
        QHBoxLayout, QLabel, QMessageBox, QPushButton, QSlider,
        QSpinBox, QVBoxLayout, QWidget
    )
except ImportError:
    class QWidget: pass
    Signal = lambda *args: None

from config import ConfigManager
from src.hardware.serial_manager import SerialManager

class SettingsView(QWidget):
    """
    Settings and Hardware Calibration Configuration Panel.
    Allows tuning servo mechanical angles, auto-lock timeouts,
    biometric similarity thresholds, and audio devices.
    """
    settings_saved = Signal()
    apply_servo_calibration = Signal(int, int, int)

    def __init__(self, config_manager: ConfigManager, audio_recorder, parent=None):
        super().__init__(parent)
        self.config = config_manager
        self.recorder = audio_recorder
        self._init_ui()
        self.load_from_config()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(14)

        lbl_title = QLabel("SYSTEM CONFIGURATION & CALIBRATION")
        lbl_title.setProperty("class", "heading1")
        layout.addWidget(lbl_title)

        # 1. Hardware Settings Group
        grp_hw = QGroupBox("Arduino UNO & SG90 Servo Actuator")
        hw_layout = QFormLayout(grp_hw)

        self.cmb_port = QComboBox()
        self.cmb_port.addItem("AUTO")
        self.cmb_port.addItem("MOCK")
        for port, desc, _ in SerialManager.list_available_ports():
            self.cmb_port.addItem(f"{port} — {desc}", port)
        hw_layout.addRow("Serial COM Port:", self.cmb_port)

        self.cmb_baud = QComboBox()
        for b in [115200, 57600, 38400, 19200, 9600]:
            self.cmb_baud.addItem(str(b), b)
        hw_layout.addRow("Baud Rate:", self.cmb_baud)

        self.spin_locked = QSpinBox()
        self.spin_locked.setRange(0, 90)
        self.spin_locked.setValue(10)
        self.spin_locked.setSuffix("° (Safe mechanical lock)")
        hw_layout.addRow("Servo Locked Angle:", self.spin_locked)

        self.spin_unlocked = QSpinBox()
        self.spin_unlocked.setRange(45, 180)
        self.spin_unlocked.setValue(90)
        self.spin_unlocked.setSuffix("° (Retracted latch)")
        hw_layout.addRow("Servo Unlocked Angle:", self.spin_unlocked)

        self.spin_autolock = QSpinBox()
        self.spin_autolock.setRange(1000, 30000)
        self.spin_autolock.setSingleStep(500)
        self.spin_autolock.setValue(5000)
        self.spin_autolock.setSuffix(" ms")
        hw_layout.addRow("Auto-Lock Duration:", self.spin_autolock)

        btn_calib = QPushButton("TRANSMIT CALIBRATION TO ARDUINO")
        btn_calib.setProperty("class", "primaryButton")
        btn_calib.clicked.connect(self._on_apply_calibration)
        hw_layout.addRow("", btn_calib)

        layout.addWidget(grp_hw)

        # 2. Audio & Biometric Engine Group
        grp_audio = QGroupBox("Audio Sensor & Biometric Decision Engine")
        audio_layout = QFormLayout(grp_audio)

        self.cmb_mic = QComboBox()
        for dev in self.recorder.list_devices():
            self.cmb_mic.addItem(f"[{dev['index']}] {dev['name']}", dev["index"])
        audio_layout.addRow("Microphone Device:", self.cmb_mic)

        # Threshold slider and spinbox
        thresh_box = QHBoxLayout()
        self.slider_thresh = QSlider(Qt.Orientation.Horizontal)
        self.slider_thresh.setRange(50, 95)
        self.slider_thresh.setValue(70)

        self.spin_thresh = QDoubleSpinBox()
        self.spin_thresh.setRange(0.50, 0.95)
        self.spin_thresh.setSingleStep(0.01)
        self.spin_thresh.setValue(0.70)

        self.slider_thresh.valueChanged.connect(lambda v: self.spin_thresh.setValue(v / 100.0))
        self.spin_thresh.valueChanged.connect(lambda v: self.slider_thresh.setValue(int(v * 100)))

        thresh_box.addWidget(self.slider_thresh)
        thresh_box.addWidget(self.spin_thresh)
        audio_layout.addRow("Verification Threshold:", thresh_box)

        layout.addWidget(grp_audio)

        # 3. Security Analysis Card
        sec_card = QFrame()
        sec_card.setProperty("class", "highlightCard")
        sec_layout = QVBoxLayout(sec_card)
        sec_layout.setSpacing(6)

        lbl_sec_title = QLabel("SECURITY ENGINEERING SPECIFICATIONS & LIMITATIONS")
        lbl_sec_title.setProperty("class", "heading2")
        sec_layout.addWidget(lbl_sec_title)

        sec_text = (
            "• FAR vs. FRR Tradeoff: A higher threshold (e.g. 0.75-0.80) minimizes False Acceptance Rate (impostors "
            "denied) at the cost of higher False Rejection Rate (genuine users having to repeat). A threshold of 0.70 "
            "represents the optimal Equal Error Rate (EER) baseline for ECAPA-TDNN.\n"
            "• Replay & Synthetic Voice Limitation: ECAPA-TDNN extracts acoustic speaker representations. It does NOT "
            "guarantee acoustic liveness. An attacker replaying a smartphone recording of an authorized user may pass "
            "acoustic verification. Production systems must combine this with dynamic challenge phrases or liveness detection."
        )
        lbl_sec_desc = QLabel(sec_text)
        lbl_sec_desc.setProperty("class", "subtext")
        lbl_sec_desc.setWordWrap(True)
        sec_layout.addWidget(lbl_sec_desc)

        layout.addWidget(sec_card)

        # Save Button
        btn_save = QPushButton("SAVE ALL SETTINGS")
        btn_save.setProperty("class", "primaryButton")
        btn_save.clicked.connect(self._save_to_config)
        layout.addWidget(btn_save)

        layout.addStretch()

    def load_from_config(self):
        hw = self.config.get("hardware")
        rec = self.config.get("recognition")

        self.spin_locked.setValue(hw.get("servo_locked_angle", 10))
        self.spin_unlocked.setValue(hw.get("servo_unlocked_angle", 90))
        self.spin_autolock.setValue(hw.get("auto_lock_duration_ms", 5000))

        sim_th = rec.get("similarity_threshold", 0.70)
        self.spin_thresh.setValue(sim_th)

    def _save_to_config(self):
        self.config.set("hardware", "servo_locked_angle", self.spin_locked.value())
        self.config.set("hardware", "servo_unlocked_angle", self.spin_unlocked.value())
        self.config.set("hardware", "auto_lock_duration_ms", self.spin_autolock.value())
        self.config.set("recognition", "similarity_threshold", round(self.spin_thresh.value(), 3))

        mic_idx = self.cmb_mic.currentData()
        self.config.set("audio", "device_index", mic_idx)

        self.config.save()
        QMessageBox.information(self, "Settings Saved", "Configuration successfully persisted to settings.json.")
        self.settings_saved.emit()

    def _on_apply_calibration(self):
        lock_a = self.spin_locked.value()
        unlock_a = self.spin_unlocked.value()
        auto_ms = self.spin_autolock.value()
        self.apply_servo_calibration.emit(lock_a, unlock_a, auto_ms)
