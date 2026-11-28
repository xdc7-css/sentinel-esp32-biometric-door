try:
    from PySide6.QtCore import Qt, Signal
    from PySide6.QtWidgets import (
        QComboBox, QFrame, QHBoxLayout, QHeaderView, QLabel,
        QLineEdit, QMessageBox, QPushButton, QTableWidget,
        QTableWidgetItem, QVBoxLayout, QWidget
    )
except ImportError:
    class QWidget: pass
    Signal = lambda *args: None

from src.database.access_logs import AccessLogRepository

class AccessHistoryView(QWidget):
    """
    Comprehensive Audit Log and Security Events Panel.
    Enables search and filtering across authentication attempts,
    lockout events, hardware alerts, and door operations.
    """

    def __init__(self, log_repo: AccessLogRepository, parent=None):
        super().__init__(parent)
        self.log_repo = log_repo
        self._init_ui()
        self.refresh_logs()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(14)

        # Header
        header_layout = QHBoxLayout()
        lbl_title = QLabel("ACCESS HISTORY & AUDIT LOGS")
        lbl_title.setProperty("class", "heading1")
        header_layout.addWidget(lbl_title)
        header_layout.addStretch()

        self.btn_refresh = QPushButton("REFRESH LOGS")
        self.btn_refresh.clicked.connect(self.refresh_logs)
        header_layout.addWidget(self.btn_refresh)

        self.btn_clear = QPushButton("CLEAR LOGS")
        self.btn_clear.setProperty("class", "dangerButton")
        self.btn_clear.clicked.connect(self._clear_logs)
        header_layout.addWidget(self.btn_clear)

        layout.addLayout(header_layout)

        # Filter bar
        filter_bar = QFrame()
        filter_bar.setProperty("class", "cardFrame")
        filter_layout = QHBoxLayout(filter_bar)
        filter_layout.setContentsMargins(10, 8, 10, 8)
        filter_layout.setSpacing(12)

        filter_layout.addWidget(QLabel("Search User / ID:"))
        self.txt_search = QLineEdit()
        self.txt_search.setPlaceholderText("Filter by name, student ID, or detail...")
        self.txt_search.textChanged.connect(self._apply_filter)
        filter_layout.addWidget(self.txt_search, 1)

        filter_layout.addWidget(QLabel("Category:"))
        self.cmb_category = QComboBox()
        self.cmb_category.addItems(["ALL", "AUTHENTICATION", "SECURITY_ALERT", "LOCKOUT", "HARDWARE"])
        self.cmb_category.currentTextChanged.connect(self._apply_filter)
        filter_layout.addWidget(self.cmb_category)

        filter_layout.addWidget(QLabel("Decision:"))
        self.cmb_decision = QComboBox()
        self.cmb_decision.addItems(["ALL", "GRANTED", "DENIED", "LOCKED"])
        self.cmb_decision.currentTextChanged.connect(self._apply_filter)
        filter_layout.addWidget(self.cmb_decision)

        layout.addWidget(filter_bar)

        # History Table
        self.table = QTableWidget()
        self.table.setColumnCount(8)
        self.table.setHorizontalHeaderLabels([
            "Timestamp", "Category", "Speaker Identity", "Student ID", "Command",
            "Similarity", "Decision", "Audit Detail"
        ])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(7, QHeaderView.ResizeMode.Stretch)

        layout.addWidget(self.table)

    def refresh_logs(self):
        self._apply_filter()

    def _apply_filter(self):
        q = self.txt_search.text().strip()
        dec = self.cmb_decision.currentText()
        cat = self.cmb_category.currentText()
        logs = self.log_repo.search_logs(query=q, decision_filter=dec, category_filter=cat, limit=250)

        self.table.setRowCount(len(logs))
        for row, entry in enumerate(logs):
            ts = entry.timestamp.replace("T", " ")[:19]
            self.table.setItem(row, 0, QTableWidgetItem(ts))
            self.table.setItem(row, 1, QTableWidgetItem(entry.event_category))
            self.table.setItem(row, 2, QTableWidgetItem(entry.speaker_name))
            self.table.setItem(row, 3, QTableWidgetItem(entry.student_id or "—"))

            item_cmd = QTableWidgetItem(entry.command)
            item_cmd.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, 4, item_cmd)

            item_score = QTableWidgetItem(f"{entry.similarity_score:.3f}")
            item_score.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, 5, item_score)

            item_dec = QTableWidgetItem(entry.decision)
            item_dec.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, 6, item_dec)

            self.table.setItem(row, 7, QTableWidgetItem(entry.result_detail or ""))

    def _clear_logs(self):
        reply = QMessageBox.question(
            self,
            "Confirm Clear History",
            "Are you sure you want to delete all historical access and security records?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.log_repo.clear_all_logs()
            self.refresh_logs()
