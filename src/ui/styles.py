"""
Professional Dark Navy and Charcoal Theme for Authorized Voice-Controlled Door System.
Adheres to strict Embedded Systems and Industrial Control UI aesthetics.
"""

DARK_THEME_QSS = """
/* Global Window and Base Styles */
QMainWindow, QDialog, QWidget {
    background-color: #0d1117;
    color: #c9d1d9;
    font-family: 'Segoe UI', 'SF Pro Display', -apple-system, sans-serif;
    font-size: 13px;
}

/* Tab Widget & Navigation */
QTabWidget::pane {
    border: 1px solid #30363d;
    background-color: #161b22;
    border-radius: 6px;
    top: -1px;
}

QTabBar::tab {
    background-color: #0d1117;
    color: #8b949e;
    border: 1px solid #30363d;
    border-bottom: none;
    padding: 10px 22px;
    margin-right: 4px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    font-weight: 600;
}

QTabBar::tab:selected {
    background-color: #161b22;
    color: #58a6ff;
    border-top: 2px solid #58a6ff;
}

QTabBar::tab:hover:!selected {
    background-color: #21262d;
    color: #c9d1d9;
}

/* Card Frames and Containers */
QFrame.cardFrame {
    background-color: #161b22;
    border: 1px solid #30363d;
    border-radius: 6px;
    padding: 14px;
}

QFrame.highlightCard {
    background-color: #1c2128;
    border: 1px solid #444c56;
    border-radius: 6px;
    padding: 14px;
}

/* Headings */
QLabel.heading1 {
    font-size: 20px;
    font-weight: 700;
    color: #f0f6fc;
}

QLabel.heading2 {
    font-size: 15px;
    font-weight: 600;
    color: #e6edf3;
}

QLabel.subtext {
    font-size: 12px;
    color: #8b949e;
}

QLabel.metricValue {
    font-size: 22px;
    font-weight: bold;
    color: #58a6ff;
    font-family: 'Consolas', 'Courier New', monospace;
}

/* Status Badges */
QLabel.badgeReady {
    background-color: #1f6feb22;
    color: #58a6ff;
    border: 1px solid #1f6feb;
    border-radius: 4px;
    padding: 4px 10px;
    font-weight: 600;
    font-size: 12px;
}

QLabel.badgeGranted {
    background-color: #23863622;
    color: #3fb950;
    border: 1px solid #238636;
    border-radius: 4px;
    padding: 4px 10px;
    font-weight: 600;
    font-size: 12px;
}

QLabel.badgeDenied {
    background-color: #da363322;
    color: #f85149;
    border: 1px solid #da3633;
    border-radius: 4px;
    padding: 4px 10px;
    font-weight: 600;
    font-size: 12px;
}

QLabel.badgeWarning {
    background-color: #d2992222;
    color: #e3b341;
    border: 1px solid #d29922;
    border-radius: 4px;
    padding: 4px 10px;
    font-weight: 600;
    font-size: 12px;
}

/* Buttons */
QPushButton {
    background-color: #21262d;
    color: #c9d1d9;
    border: 1px solid #30363d;
    border-radius: 6px;
    padding: 8px 16px;
    font-weight: 600;
    font-size: 13px;
}

QPushButton:hover {
    background-color: #30363d;
    border-color: #8b949e;
    color: #f0f6fc;
}

QPushButton:pressed {
    background-color: #161b22;
}

QPushButton:disabled {
    background-color: #161b22;
    color: #484f58;
    border-color: #21262d;
}

QPushButton.primaryButton {
    background-color: #238636;
    color: #ffffff;
    border: 1px solid #2ea043;
}

QPushButton.primaryButton:hover {
    background-color: #2ea043;
    border-color: #3fb950;
}

QPushButton.dangerButton {
    background-color: #da3633;
    color: #ffffff;
    border: 1px solid #f85149;
}

QPushButton.dangerButton:hover {
    background-color: #f85149;
}

QPushButton.actionListen {
    background-color: #1f6feb;
    color: #ffffff;
    border: 1px solid #388bfd;
    font-size: 14px;
    padding: 10px 20px;
}

QPushButton.actionListen:hover {
    background-color: #388bfd;
}

/* Input Fields and Selectors */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: #0d1117;
    color: #c9d1d9;
    border: 1px solid #30363d;
    border-radius: 6px;
    padding: 6px 10px;
    selection-background-color: #1f6feb;
}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border: 1px solid #58a6ff;
}

QComboBox::drop-down {
    border: none;
    width: 20px;
}

QComboBox QAbstractItemView {
    background-color: #161b22;
    color: #c9d1d9;
    selection-background-color: #1f6feb;
    border: 1px solid #30363d;
}

/* Tables and Tree Views */
QTableWidget {
    background-color: #0d1117;
    color: #c9d1d9;
    gridline-color: #21262d;
    border: 1px solid #30363d;
    border-radius: 6px;
    selection-background-color: #1f6feb33;
    selection-color: #ffffff;
}

QHeaderView::section {
    background-color: #161b22;
    color: #8b949e;
    padding: 8px 10px;
    border: none;
    border-bottom: 1px solid #30363d;
    border-right: 1px solid #21262d;
    font-weight: 600;
}

/* Scroll Bars */
QScrollBar:vertical {
    background: #0d1117;
    width: 10px;
    margin: 0px;
}

QScrollBar::handle:vertical {
    background: #30363d;
    min-height: 20px;
    border-radius: 5px;
}

QScrollBar::handle:vertical:hover {
    background: #8b949e;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

/* Progress Bars */
QProgressBar {
    background-color: #21262d;
    border: 1px solid #30363d;
    border-radius: 4px;
    text-align: center;
    color: #c9d1d9;
    font-size: 11px;
    font-weight: bold;
}

QProgressBar::chunk {
    background-color: #238636;
    border-radius: 3px;
}

/* Group Box */
QGroupBox {
    border: 1px solid #30363d;
    border-radius: 6px;
    margin-top: 14px;
    font-weight: 600;
    color: #e6edf3;
    padding-top: 14px;
}

QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 12px;
    padding: 0 4px;
    background-color: #161b22;
}
"""
