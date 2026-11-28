import os
from pathlib import Path
from typing import Optional
try:
    from PySide6.QtCore import Qt, Signal
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import (
        QDialog, QFileDialog, QFormLayout, QFrame, QHBoxLayout,
        QLabel, QLineEdit, QMessageBox, QProgressBar, QPushButton,
        QVBoxLayout, QWidget
    )
except ImportError:
    class QDialog: pass
    Signal = lambda *args: None

from src.authentication.enrollment import EnrollmentSession
from src.authentication.user_manager import UserManager
from src.users.profile_image_manager import SUPPORTED_EXTENSIONS

class EnrollmentWizardDialog(QDialog):
    """
    Comprehensive User Registration Wizard.
    Enrolls authorized identity with Full Name, Student ID, Personal Photograph
    (PNG/JPG/WEBP), and five validated voice recording samples.
    """

    def __init__(
        self,
        user_manager: UserManager,
        audio_recorder,
        verification_engine,
        vad_detector,
        parent=None
    ):
        super().__init__(parent)
        self.user_manager = user_manager
        self.recorder = audio_recorder
        self.verifier = verification_engine
        self.vad = vad_detector

        self.selected_photo_path: Optional[str] = None
        self.session: Optional[EnrollmentSession] = None

        self.setWindowTitle("Authorized User Registration — Biometric & Photo Enrollment")
        self.setFixedSize(620, 560)
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        layout.setContentsMargins(20, 20, 20, 20)

        lbl_title = QLabel("NEW USER REGISTRATION")
        lbl_title.setProperty("class", "heading1")
        layout.addWidget(lbl_title)

        # Upper section: Form (Left) + Photograph Preview (Right)
        upper_frame = QFrame()
        upper_frame.setProperty("class", "cardFrame")
        upper_layout = QHBoxLayout(upper_frame)
        upper_layout.setSpacing(16)

        # Left: Credentials Form
        form_layout = QFormLayout()
        form_layout.setSpacing(10)

        self.txt_name = QLineEdit()
        self.txt_name.setPlaceholderText("e.g. Hussein Ali")
        form_layout.addRow("Full Name:", self.txt_name)

        self.txt_student_id = QLineEdit()
        self.txt_student_id.setPlaceholderText("e.g. 28 / U20210045")
        form_layout.addRow("Student / User ID:", self.txt_student_id)

        upper_layout.addLayout(form_layout, 2)

        # Right: Photo Selector & Preview
        photo_box = QVBoxLayout()
        photo_box.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.lbl_photo_preview = QLabel("NO PHOTO\nSELECTED")
        self.lbl_photo_preview.setFixedSize(120, 140)
        self.lbl_photo_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_photo_preview.setStyleSheet(
            "border: 2px dashed #444c56; background-color: #0d1117; color: #8b949e; border-radius: 6px; font-size: 11px;"
        )
        photo_box.addWidget(self.lbl_photo_preview)

        btn_photo_row = QHBoxLayout()
        self.btn_select_photo = QPushButton("SELECT PHOTO")
        self.btn_select_photo.clicked.connect(self._choose_photo)
        btn_photo_row.addWidget(self.btn_select_photo)

        self.btn_remove_photo = QPushButton("REMOVE")
        self.btn_remove_photo.setEnabled(False)
        self.btn_remove_photo.clicked.connect(self._remove_photo)
        btn_photo_row.addWidget(self.btn_remove_photo)

        photo_box.addLayout(btn_photo_row)
        upper_layout.addLayout(photo_box, 1)

        layout.addWidget(upper_frame)

        # Lower section: 5-Sample Voice Recorder
        voice_frame = QFrame()
        voice_frame.setProperty("class", "highlightCard")
        voice_layout = QVBoxLayout(voice_frame)
        voice_layout.setSpacing(10)

        lbl_voice_title = QLabel("VOICE BIOMETRIC ENROLLMENT (5 SAMPLES REQUIRED)")
        lbl_voice_title.setProperty("class", "heading2")
        voice_layout.addWidget(lbl_voice_title)

        self.lbl_voice_instructions = QLabel(
            "Enter details above, then click 'RECORD SAMPLE' and speak 'OPEN' clearly 5 times."
        )
        self.lbl_voice_instructions.setProperty("class", "subtext")
        voice_layout.addWidget(self.lbl_voice_instructions)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 5)
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("Sample %v of %m")
        voice_layout.addWidget(self.progress_bar)

        self.lbl_feedback = QLabel("Awaiting voice samples...")
        self.lbl_feedback.setProperty("class", "badgeReady")
        voice_layout.addWidget(self.lbl_feedback)

        self.btn_record_sample = QPushButton("RECORD VOICE SAMPLE (3.0s)")
        self.btn_record_sample.setProperty("class", "primaryButton")
        self.btn_record_sample.clicked.connect(self._on_record_sample)
        voice_layout.addWidget(self.btn_record_sample)

        layout.addWidget(voice_frame)

        # Bottom Button Bar
        btn_bar = QHBoxLayout()
        btn_bar.addStretch()

        self.btn_save = QPushButton("COMPLETE REGISTRATION")
        self.btn_save.setEnabled(False)
        self.btn_save.setProperty("class", "primaryButton")
        self.btn_save.clicked.connect(self._on_save_clicked)
        btn_bar.addWidget(self.btn_save)

        self.btn_cancel = QPushButton("CANCEL")
        self.btn_cancel.clicked.connect(self.reject)
        btn_bar.addWidget(self.btn_cancel)

        layout.addLayout(btn_bar)

    def _choose_photo(self):
        ext_filter = "Images (*.png *.jpg *.jpeg *.webp)"
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Personal Photograph",
            str(Path.home()),
            ext_filter
        )
        if file_path:
            self._set_photo(file_path)

    def _set_photo(self, file_path: str):
        pix = QPixmap(file_path)
        if pix.isNull():
            QMessageBox.warning(self, "Image Error", "Selected file could not be decoded as an image.")
            return

        self.selected_photo_path = file_path
        scaled = pix.scaled(
            120, 140,
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation
        )
        self.lbl_photo_preview.setPixmap(scaled)
        self.lbl_photo_preview.setStyleSheet("border: 2px solid #238636; border-radius: 6px;")
        self.btn_remove_photo.setEnabled(True)

    def _remove_photo(self):
        self.selected_photo_path = None
        self.lbl_photo_preview.clear()
        self.lbl_photo_preview.setText("NO PHOTO\nSELECTED")
        self.lbl_photo_preview.setStyleSheet(
            "border: 2px dashed #444c56; background-color: #0d1117; color: #8b949e; border-radius: 6px;"
        )
        self.btn_remove_photo.setEnabled(False)

    def _on_record_sample(self):
        name = self.txt_name.text().strip()
        sid = self.txt_student_id.text().strip()
        if not name or not sid:
            QMessageBox.warning(self, "Missing Credentials", "Please enter Full Name and Student ID first.")
            return

        if self.session is None:
            self.session = EnrollmentSession(
                full_name=name,
                student_id=sid,
                verification_engine=self.verifier,
                vad_detector=self.vad,
                target_samples=5
            )
            # Freeze credentials to avoid changing name halfway through samples
            self.txt_name.setEnabled(False)
            self.txt_student_id.setEnabled(False)

        self.btn_record_sample.setEnabled(False)
        self.lbl_feedback.setText("Recording 3.0s... Speak 'OPEN' now!")
        self.lbl_feedback.setProperty("class", "badgeWarning")
        self.lbl_feedback.style().polish(self.lbl_feedback)
        self.repaint()

        try:
            audio = self.recorder.record_seconds(3.0)
            valid, msg = self.session.add_sample(audio)

            if valid:
                cur, total = self.session.progress
                self.progress_bar.setValue(cur)
                self.lbl_feedback.setText(msg)
                self.lbl_feedback.setProperty("class", "badgeGranted")
            else:
                self.lbl_feedback.setText(f"Rejected: {msg}")
                self.lbl_feedback.setProperty("class", "badgeDenied")

            self.lbl_feedback.style().polish(self.lbl_feedback)

            if self.session.is_complete:
                self.btn_record_sample.setEnabled(False)
                self.btn_save.setEnabled(True)
                self.lbl_voice_instructions.setText(
                    "All 5 voice samples successfully verified! Click 'Complete Registration'."
                )
            else:
                self.btn_record_sample.setEnabled(True)
        except Exception as e:
            QMessageBox.critical(self, "Recording Error", f"Failed to capture audio: {e}")
            self.btn_record_sample.setEnabled(True)

    def _on_save_clicked(self):
        if not self.session or not self.session.is_complete:
            QMessageBox.warning(self, "Incomplete", "Please complete voice recording before saving.")
            return

        ok, centroid, report = self.session.finalize()
        if not ok or centroid is None:
            QMessageBox.critical(self, "Enrollment Error", report)
            return

        success, user, msg = self.user_manager.register_user(
            full_name=self.session.full_name,
            student_id=self.session.student_id,
            embedding=centroid,
            sample_count=5,
            photo_source_path=self.selected_photo_path
        )

        if success and user:
            QMessageBox.information(
                self,
                "Registration Successful",
                f"User '{user.full_name}' ({user.student_id}) successfully enrolled!\n"
                f"Photo: {'Attached' if user.photo_path else 'None'}\n"
                f"{report}"
            )
            self.accept()
        else:
            QMessageBox.critical(self, "Database Error", msg)
