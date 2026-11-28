from typing import Optional
try:
    from PySide6.QtCore import Qt, Signal
    from PySide6.QtWidgets import (
        QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
        QTextEdit, QVBoxLayout, QWidget
    )
except ImportError:
    class QWidget: pass
    Signal = lambda *args: None

class HardwareStatusView(QWidget):
    """
    Dedicated Hardware Diagnostics and Serial Telemetry Monitor.
    Displays COM port link health, ping latency, raw serial logs,
    and mechanical sensor status.
    """
    request_ping = Signal()
    request_status = Signal()
    request_test_cycle = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(14)

        lbl_title = QLabel("HARDWARE DIAGNOSTICS & TELEMETRY MONITOR")
        lbl_title.setProperty("class", "heading1")
        layout.addWidget(lbl_title)

        # Telemetry metrics grid
        grid_frame = QFrame()
        grid_frame.setProperty("class", "cardFrame")
        grid = QGridLayout(grid_frame)
        grid.setSpacing(12)

        self.lbl_port = QLabel("AUTO")
        self.lbl_port.setProperty("class", "metricValue")
        self.lbl_baud = QLabel("115200 bps")
        self.lbl_baud.setProperty("class", "metricValue")
        self.lbl_hw_state = QLabel("DISCONNECTED")
        self.lbl_hw_state.setProperty("class", "metricValue")
        self.lbl_door_pos = QLabel("LOCKED (10°)")
        self.lbl_door_pos.setProperty("class", "metricValue")

        grid.addWidget(QLabel("Active COM Port:"), 0, 0)
        grid.addWidget(self.lbl_port, 0, 1)
        grid.addWidget(QLabel("Baud Rate:"), 0, 2)
        grid.addWidget(self.lbl_baud, 0, 3)

        grid.addWidget(QLabel("Connection State:"), 1, 0)
        grid.addWidget(self.lbl_hw_state, 1, 1)
        grid.addWidget(QLabel("Controller Reported Angle:"), 1, 2)
        grid.addWidget(self.lbl_door_pos, 1, 3)

        layout.addWidget(grid_frame)

        # Action Buttons
        btn_bar = QHBoxLayout()
        self.btn_ping = QPushButton("PING HARDWARE")
        self.btn_ping.setProperty("class", "primaryButton")
        self.btn_ping.clicked.connect(self.request_ping.emit)
        btn_bar.addWidget(self.btn_ping)

        self.btn_status = QPushButton("QUERY ACTUATOR STATUS")
        self.btn_status.clicked.connect(self.request_status.emit)
        btn_bar.addWidget(self.btn_status)

        self.btn_cycle = QPushButton("RUN SERVO TEST CYCLE")
        self.btn_cycle.clicked.connect(self.request_test_cycle.emit)
        btn_bar.addWidget(self.btn_cycle)

        layout.addLayout(btn_bar)

        # Raw Serial Console Log
        lbl_log = QLabel("RAW SERIAL PACKET LOG (USB CDC)")
        lbl_log.setProperty("class", "heading2")
        layout.addWidget(lbl_log)

        self.txt_console = QTextEdit()
        self.txt_console.setReadOnly(True)
        self.txt_console.setStyleSheet(
            "background-color: #0d1117; color: #58a6ff; font-family: Consolas, monospace; font-size: 11px; border: 1px solid #30363d; border-radius: 6px;"
        )
        layout.addWidget(self.txt_console, 1)

    def append_log(self, text: str):
        self.txt_console.append(text)
        if len(self.txt_console.toPlainText()) > 10000:
            self.txt_console.clear()

    def update_hardware_info(self, connected: bool, port: str, is_mock: bool, door_state: str):
        if connected:
            mock_str = " (SIMULATED)" if is_mock else " (PHYSICAL BENCH)"
            self.lbl_hw_state.setText("CONNECTED" + mock_str)
            self.lbl_port.setText(port)
        else:
            self.lbl_hw_state.setText("DISCONNECTED")
            self.lbl_port.setText("NONE")
        self.lbl_door_pos.setText(f"{door_state} ({'90°' if door_state == 'UNLOCKED' else '10°'})")
