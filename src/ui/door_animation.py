import math
import time
from typing import Optional
try:
    from PySide6.QtCore import Property, QPointF, QRectF, QTimer, Qt, Signal
    from PySide6.QtGui import (
        QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath,
        QPen, QPixmap, QPolygonF
    )
    from PySide6.QtWidgets import QWidget
except ImportError:
    class QWidget: pass
    Signal = lambda *args: None

class InteractiveDoorWidget(QWidget):
    """
    High-Fidelity 2D Interactive Animated Door Visualization.
    Renders realistic door frame, swinging panel, deadbolt latch,
    electronic biometric status LED, and real-time controller feedback.
    """
    animation_finished = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(320, 360)

        # Operational Door States:
        # LOCKED, PROCESSING, ACCESS_GRANTED, OPENING, OPEN, CLOSING, LOCKOUT
        self._state = "LOCKED"
        self._swing_progress = 0.0  # 0.0 = fully closed, 1.0 = fully open (85 degrees swing)
        self._countdown_val = 0.0
        self._lockout_countdown = 0
        self._authorized_info = {}

        # Scanner animation variable
        self._scanner_pos = 0.0
        self._scanner_dir = 1.0

        # Animation timer (60 FPS rendering)
        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(16)  # ~60 fps
        self._anim_timer.timeout.connect(self._on_anim_tick)

        # Pulse timer for status LED / lockout
        self._pulse_alpha = 255
        self._pulse_dir = -4

        # Start timer for dynamic UI elements
        self._anim_timer.start()

    def get_swing_progress(self) -> float:
        return self._swing_progress

    def set_swing_progress(self, val: float):
        self._swing_progress = max(0.0, min(1.0, val))
        self.update()

    swing_progress = Property(float, get_swing_progress, set_swing_progress)

    def set_state(self, state: str, detail: str = "", user_info: Optional[dict] = None):
        """Transitions door visualization state machine."""
        self._state = state
        if user_info:
            self._authorized_info = user_info

        if state == "OPENING":
            # Target opening
            self._target_progress = 1.0
        elif state == "CLOSING":
            # Target closing
            self._target_progress = 0.0
        elif state == "LOCKED":
            self._target_progress = 0.0
            self._swing_progress = 0.0
            self._countdown_val = 0.0
        elif state == "OPEN":
            self._target_progress = 1.0
            self._swing_progress = 1.0

        self.update()

    def set_countdown(self, seconds: float):
        self._countdown_val = max(0.0, seconds)
        self.update()

    def set_lockout_countdown(self, seconds: int):
        self._lockout_countdown = max(0, seconds)
        if seconds > 0:
            self._state = "LOCKOUT"
        self.update()

    def _on_anim_tick(self):
        need_update = False

        # 1. Swing animation step
        if self._state == "OPENING":
            if self._swing_progress < 1.0:
                self._swing_progress = min(1.0, self._swing_progress + 0.035)
                need_update = True
            else:
                self._state = "OPEN"
                self.animation_finished.emit("OPEN")
        elif self._state == "CLOSING":
            if self._swing_progress > 0.0:
                self._swing_progress = max(0.0, self._swing_progress - 0.035)
                need_update = True
            else:
                self._state = "LOCKED"
                self.animation_finished.emit("LOCKED")

        # 2. Scanner animation for PROCESSING
        if self._state == "PROCESSING":
            self._scanner_pos += 0.03 * self._scanner_dir
            if self._scanner_pos >= 1.0:
                self._scanner_pos = 1.0
                self._scanner_dir = -1.0
            elif self._scanner_pos <= 0.0:
                self._scanner_pos = 0.0
                self._scanner_dir = 1.0
            need_update = True

        # 3. Pulse alpha for lockout and warning states
        if self._state in ("LOCKOUT", "ACCESS_GRANTED"):
            self._pulse_alpha += self._pulse_dir * 5
            if self._pulse_alpha <= 120:
                self._pulse_alpha = 120
                self._pulse_dir = 1
            elif self._pulse_alpha >= 255:
                self._pulse_alpha = 255
                self._pulse_dir = -1
            need_update = True

        if need_update:
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w = self.width()
        h = self.height()

        # Canvas background (dark navy charcoal)
        painter.fillRect(0, 0, w, h, QColor("#0d1117"))

        # Frame geometry
        frame_margin_x = max(30, int(w * 0.12))
        frame_margin_top = 40
        frame_margin_bottom = 60

        door_frame_rect = QRectF(
            frame_margin_x,
            frame_margin_top,
            w - (2 * frame_margin_x),
            h - frame_margin_top - frame_margin_bottom
        )

        # 1. Draw Door Frame (Outer structure)
        self._draw_door_frame(painter, door_frame_rect)

        # 2. Draw Door Interior / Room (When opened)
        self._draw_interior_room(painter, door_frame_rect)

        # 3. Draw 2D Perspective Swinging Door Panel
        self._draw_door_panel(painter, door_frame_rect)

        # 4. Draw HUD Overlays, Status Badges & Lockout
        self._draw_hud_overlays(painter, door_frame_rect)

    def _draw_door_frame(self, painter: QPainter, rect: QRectF):
        # Outer heavy metallic frame
        frame_thickness = 10.0
        outer_rect = rect.adjusted(-frame_thickness, -frame_thickness, frame_thickness, 0)

        frame_grad = QLinearGradient(outer_rect.topLeft(), outer_rect.topRight())
        frame_grad.setColorAt(0.0, QColor("#21262d"))
        frame_grad.setColorAt(0.5, QColor("#30363d"))
        frame_grad.setColorAt(1.0, QColor("#161b22"))

        painter.setPen(QPen(QColor("#484f58"), 2.0))
        painter.setBrush(QBrush(frame_grad))
        painter.drawRect(outer_rect)

        # Inner frame border
        painter.setPen(QPen(QColor("#0d1117"), 2.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(rect)

        # Base threshold / door sill
        sill_rect = QRectF(rect.left() - 14, rect.bottom(), rect.width() + 28, 8)
        painter.fillRect(sill_rect, QColor("#484f58"))

    def _draw_interior_room(self, painter: QPainter, rect: QRectF):
        # When door opens, shows room interior with warm ambient illumination
        interior_grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        interior_grad.setColorAt(0.0, QColor("#0a192f"))
        interior_grad.setColorAt(0.6, QColor("#0f2744"))
        interior_grad.setColorAt(1.0, QColor("#081220"))

        painter.fillRect(rect, QBrush(interior_grad))

        # Interior depth perspective lines
        painter.setPen(QPen(QColor("#1f6feb33"), 1.0, Qt.PenStyle.DashLine))
        painter.drawLine(rect.topLeft(), QPointF(rect.center().x(), rect.top() + 30))
        painter.drawLine(rect.topRight(), QPointF(rect.center().x(), rect.top() + 30))

        # Authorized identity projection if open
        if self._swing_progress > 0.4 and self._authorized_info:
            painter.setPen(QPen(QColor("#58a6ff"), 1.0))
            painter.setFont(QFont("Segoe UI", 11, QFont.Weight.Bold))
            name = self._authorized_info.get("speaker", "AUTHORIZED ACCESS")
            sid = self._authorized_info.get("student_id", "")
            painter.drawText(
                QRectF(rect.left() + 20, rect.top() + 40, rect.width() - 40, 50),
                Qt.AlignmentFlag.AlignCenter,
                f"WELCOME\n{name}\n{sid}"
            )

    def _draw_door_panel(self, painter: QPainter, rect: QRectF):
        # 2D perspective polygon transformation based on swing_progress
        # Left hinge is fixed at rect.left()
        p = self._swing_progress

        hinge_top = rect.topLeft()
        hinge_bottom = rect.bottomLeft()

        # Perspective compression: as door opens, right edge swings inward and foreshortens
        swing_angle_rad = p * (math.pi / 2.2)  # max ~82 degrees
        projected_width = rect.width() * math.cos(swing_angle_rad)
        depth_shift = rect.width() * math.sin(swing_angle_rad) * 0.18

        right_top = QPointF(rect.left() + projected_width, rect.top() + depth_shift)
        right_bottom = QPointF(rect.left() + projected_width, rect.bottom() - depth_shift)

        door_poly = QPolygonF([hinge_top, right_top, right_bottom, hinge_bottom])

        # Door surface gradient
        door_grad = QLinearGradient(hinge_top, right_top)
        if self._state == "LOCKOUT":
            door_grad.setColorAt(0.0, QColor("#2d1215"))
            door_grad.setColorAt(1.0, QColor("#441c20"))
        elif self._state == "ACCESS_GRANTED":
            door_grad.setColorAt(0.0, QColor("#122b1c"))
            door_grad.setColorAt(1.0, QColor("#1b472c"))
        else:
            door_grad.setColorAt(0.0, QColor("#161b22"))
            door_grad.setColorAt(0.5, QColor("#1c2128"))
            door_grad.setColorAt(1.0, QColor("#21262d"))

        painter.setPen(QPen(QColor("#444c56"), 2.0))
        painter.setBrush(QBrush(door_grad))
        painter.drawPolygon(door_poly)

        # Panel decorative bevels if mostly closed
        if p < 0.6:
            inset = (1.0 - p) * 12
            inner_poly = QPolygonF([
                QPointF(hinge_top.x() + inset, hinge_top.y() + inset),
                QPointF(right_top.x() - inset, right_top.y() + inset),
                QPointF(right_bottom.x() - inset, right_bottom.y() - inset),
                QPointF(hinge_bottom.x() + inset, hinge_bottom.y() - inset)
            ])
            painter.setPen(QPen(QColor("#30363d"), 1.0))
            painter.drawPolygon(inner_poly)

        # Draw Deadbolt & Electronic Lock Unit
        self._draw_electronic_lock(painter, rect, right_top, right_bottom, p)

    def _draw_electronic_lock(self, painter: QPainter, rect: QRectF, right_top: QPointF, right_bottom: QPointF, p: float):
        # Lock assembly located at ~55% height on the latch side
        lock_y = right_top.y() + (right_bottom.y() - right_top.y()) * 0.52
        lock_x = right_top.x()

        # Handle plate
        plate_w = max(6.0, 16.0 * (1.0 - p * 0.6))
        plate_h = 44.0
        plate_rect = QRectF(lock_x - plate_w - 4, lock_y - plate_h / 2, plate_w, plate_h)

        painter.fillRect(plate_rect, QColor("#30363d"))
        painter.setPen(QPen(QColor("#8b949e"), 1.5))
        painter.drawRect(plate_rect)

        # Metallic lever handle
        lever_len = max(8.0, 24.0 * (1.0 - p * 0.5))
        painter.setPen(QPen(QColor("#c9d1d9"), 4.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(lock_x - 10, lock_y), QPointF(lock_x - 10 - lever_len, lock_y))

        # Status Biometric LED on door
        led_color = QColor("#58a6ff")
        if self._state == "LOCKED":
            led_color = QColor("#da3633")
        elif self._state in ("ACCESS_GRANTED", "OPEN", "OPENING"):
            led_color = QColor("#238636")
        elif self._state in ("PROCESSING", "CLOSING"):
            led_color = QColor("#d29922")
        elif self._state == "LOCKOUT":
            led_color = QColor(218, 54, 51, self._pulse_alpha)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(led_color))
        painter.drawEllipse(QPointF(lock_x - 10, lock_y - 12), 4, 4)

        # Deadbolt Latch Bolt (Extends into frame when locked)
        if p < 0.15:
            bolt_ext = 8.0 if self._state == "LOCKED" else 2.0
            bolt_rect = QRectF(lock_x - 2, lock_y - 5, bolt_ext, 10)
            painter.fillRect(bolt_rect, QColor("#8b949e"))
            painter.setPen(QPen(QColor("#c9d1d9"), 1.0))
            painter.drawRect(bolt_rect)

        # Scanner line for PROCESSING state
        if self._state == "PROCESSING":
            scan_y = rect.top() + (rect.height() * self._scanner_pos)
            painter.setPen(QPen(QColor(88, 166, 255, 180), 2.5))
            painter.drawLine(QPointF(rect.left(), scan_y), QPointF(right_top.x(), scan_y))

    def _draw_hud_overlays(self, painter: QPainter, rect: QRectF):
        w = self.width()
        h = self.height()

        # 1. State Banner at Top of Door
        painter.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))

        state_text = "DOOR LOCKED"
        badge_bg = QColor("#da363322")
        badge_border = QColor("#da3633")
        badge_fg = QColor("#f85149")

        if self._state == "PROCESSING":
            state_text = "VERIFYING IDENTITY..."
            badge_bg = QColor("#d2992222")
            badge_border = QColor("#d29922")
            badge_fg = QColor("#e3b341")
        elif self._state == "ACCESS_GRANTED":
            state_text = "ACCESS GRANTED"
            badge_bg = QColor("#23863622")
            badge_border = QColor("#238636")
            badge_fg = QColor("#3fb950")
        elif self._state == "OPENING":
            state_text = "DOOR OPENING..."
            badge_bg = QColor("#1f6feb22")
            badge_border = QColor("#1f6feb")
            badge_fg = QColor("#58a6ff")
        elif self._state == "OPEN":
            state_text = f"DOOR OPEN ({self._countdown_val:.1f}s)"
            badge_bg = QColor("#23863622")
            badge_border = QColor("#238636")
            badge_fg = QColor("#3fb950")
        elif self._state == "CLOSING":
            state_text = "DOOR CLOSING..."
            badge_bg = QColor("#d2992222")
            badge_border = QColor("#d29922")
            badge_fg = QColor("#e3b341")
        elif self._state == "LOCKOUT":
            state_text = f"SECURITY LOCKOUT ({self._lockout_countdown}s)"
            badge_bg = QColor(218, 54, 51, int(self._pulse_alpha * 0.25))
            badge_border = QColor("#da3633")
            badge_fg = QColor("#f85149")

        badge_rect = QRectF(rect.center().x() - 110, 8, 220, 26)
        painter.setPen(QPen(badge_border, 1.5))
        painter.setBrush(QBrush(badge_bg))
        painter.drawRoundedRect(badge_rect, 6, 6)

        painter.setPen(QPen(badge_fg))
        painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, state_text)

        # 2. Prominent Security Lockout Modal Overlay
        if self._state == "LOCKOUT" and self._lockout_countdown > 0:
            overlay_rect = QRectF(rect.left() + 10, rect.top() + 40, rect.width() - 20, rect.height() - 80)
            painter.fillRect(overlay_rect, QColor(20, 10, 12, 230))
            painter.setPen(QPen(QColor("#da3633"), 2.0))
            painter.drawRoundedRect(overlay_rect, 8, 8)

            painter.setFont(QFont("Segoe UI", 13, QFont.Weight.Bold))
            painter.setPen(QPen(QColor("#f85149")))
            painter.drawText(
                QRectF(overlay_rect.left(), overlay_rect.top() + 16, overlay_rect.width(), 30),
                Qt.AlignmentFlag.AlignCenter,
                "SECURITY LOCKOUT"
            )

            painter.setFont(QFont("Segoe UI", 9, QFont.Weight.Normal))
            painter.setPen(QPen(QColor("#c9d1d9")))
            painter.drawText(
                QRectF(overlay_rect.left() + 10, overlay_rect.top() + 46, overlay_rect.width() - 20, 36),
                Qt.AlignmentFlag.AlignCenter,
                "TOO MANY FAILED AUTHENTICATION ATTEMPTS\nVOICE ACCESS SUSPENDED"
            )

            # Huge Countdown Digits
            painter.setFont(QFont("Consolas", 42, QFont.Weight.Bold))
            painter.setPen(QPen(QColor("#f85149")))
            painter.drawText(
                QRectF(overlay_rect.left(), overlay_rect.top() + 85, overlay_rect.width(), 55),
                Qt.AlignmentFlag.AlignCenter,
                f"{self._lockout_countdown:02d}"
            )

            painter.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
            painter.setPen(QPen(QColor("#8b949e")))
            painter.drawText(
                QRectF(overlay_rect.left(), overlay_rect.top() + 145, overlay_rect.width(), 20),
                Qt.AlignmentFlag.AlignCenter,
                "SECONDS REMAINING"
            )

        # 3. Subtitle note at bottom (controller-reported state note)
        painter.setFont(QFont("Segoe UI", 8))
        painter.setPen(QPen(QColor("#8b949e")))
        note_text = "Controller-Reported Servo State (115200 Baud ACK)"
        painter.drawText(
            QRectF(0, h - 24, w, 20),
            Qt.AlignmentFlag.AlignCenter,
            note_text
        )
