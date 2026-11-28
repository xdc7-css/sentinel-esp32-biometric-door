import os
from pathlib import Path
from typing import List, Optional
try:
    from PySide6.QtCore import Qt, Signal
    from PySide6.QtGui import QIcon, QPixmap
    from PySide6.QtWidgets import (
        QDialog, QFileDialog, QFormLayout, QFrame, QHBoxLayout,
        QHeaderView, QLabel, QLineEdit, QMessageBox, QProgressBar,
        QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget
    )
except ImportError:
    class QWidget: pass
    class QDialog: pass
    Signal = lambda *args: None

from src.authentication.enrollment import EnrollmentSession
from src.authentication.user_manager import UserManager
from src.ui.enrollment_dialog import EnrollmentWizardDialog

class EditUserDialog(QDialog):
    """Dialog for editing full name and student ID of an existing user."""

    def __init__(self, user_name: str, student_id: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Edit User Credentials")
        self.setFixedSize(380, 200)

        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        lbl = QLabel("EDIT USER PROFILE")
        lbl.setProperty("class", "heading2")
        layout.addWidget(lbl)

        form = QFormLayout()
        self.txt_name = QLineEdit(user_name)
        self.txt_id = QLineEdit(student_id)
        form.addRow("Full Name:", self.txt_name)
        form.addRow("Student ID:", self.txt_id)
        layout.addLayout(form)

        btn_box = QHBoxLayout()
        btn_save = QPushButton("SAVE CHANGES")
        btn_save.setProperty("class", "primaryButton")
        btn_cancel = QPushButton("CANCEL")
        btn_box.addWidget(btn_save)
        btn_box.addWidget(btn_cancel)
        layout.addLayout(btn_box)

        btn_cancel.clicked.connect(self.reject)
        btn_save.clicked.connect(self.accept)

    def get_data(self):
        return self.txt_name.text().strip(), self.txt_id.text().strip()

class ReEnrollVoiceDialog(QDialog):
    """Re-records 5 voice samples for an existing user."""

    def __init__(self, user_name: str, user_id: str, user_manager: UserManager, audio_recorder, verification_engine, vad_detector, parent=None):
        super().__init__(parent)
        self.user_manager = user_manager
        self.user_id = user_id
        self.user_name = user_name
        self.recorder = audio_recorder
        self.session = EnrollmentSession(
            full_name=user_name,
            student_id="RE-ENROLL",
            verification_engine=verification_engine,
            vad_detector=vad_detector,
            target_samples=5
        )

        self.setWindowTitle(f"Re-Enroll Voice — {user_name}")
        self.setFixedSize(480, 360)
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        lbl_title = QLabel(f"RE-ENROLL VOICE: {self.user_name}")
        lbl_title.setProperty("class", "heading2")
        layout.addWidget(lbl_title)

        lbl_desc = QLabel("Record 5 fresh samples of the word 'OPEN' to update the biometric vocal profile.")
        lbl_desc.setProperty("class", "subtext")
        layout.addWidget(lbl_desc)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 5)
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("Sample %v of %m")
        layout.addWidget(self.progress_bar)

        self.lbl_feedback = QLabel("Click below to record sample 1...")
        self.lbl_feedback.setProperty("class", "badgeReady")
        layout.addWidget(self.lbl_feedback)

        self.btn_rec = QPushButton("RECORD SAMPLE (3.0s)")
        self.btn_rec.setProperty("class", "primaryButton")
        self.btn_rec.clicked.connect(self._record)
        layout.addWidget(self.btn_rec)

        btn_box = QHBoxLayout()
        self.btn_save = QPushButton("SAVE UPDATED VOICEPRINT")
        self.btn_save.setEnabled(False)
        self.btn_save.setProperty("class", "primaryButton")
        self.btn_save.clicked.connect(self._save)
        btn_cancel = QPushButton("CANCEL")
        btn_cancel.clicked.connect(self.reject)
        btn_box.addWidget(self.btn_save)
        btn_box.addWidget(btn_cancel)
        layout.addLayout(btn_box)

    def _record(self):
        self.btn_rec.setEnabled(False)
        self.lbl_feedback.setText("Recording 3.0s... Speak 'OPEN' now!")
        self.lbl_feedback.setProperty("class", "badgeWarning")
        self.lbl_feedback.style().polish(self.lbl_feedback)
        self.repaint()

        try:
            audio = self.recorder.record_seconds(3.0)
            ok, msg = self.session.add_sample(audio)
            if ok:
                cur, _ = self.session.progress
                self.progress_bar.setValue(cur)
                self.lbl_feedback.setText(msg)
                self.lbl_feedback.setProperty("class", "badgeGranted")
            else:
                self.lbl_feedback.setText(f"Rejected: {msg}")
                self.lbl_feedback.setProperty("class", "badgeDenied")
            self.lbl_feedback.style().polish(self.lbl_feedback)

            if self.session.is_complete:
                self.btn_rec.setEnabled(False)
                self.btn_save.setEnabled(True)
            else:
                self.btn_rec.setEnabled(True)
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Recording failed: {e}")
            self.btn_rec.setEnabled(True)

    def _save(self):
        ok, centroid, report = self.session.finalize()
        if ok and centroid is not None:
            updated = self.user_manager.re_enroll_user(self.user_id, centroid, 5)
            if updated:
                QMessageBox.information(self, "Success", "Voice profile successfully re-enrolled!")
                self.accept()
            else:
                QMessageBox.critical(self, "Error", "Failed to update voice profile in database.")
        else:
            QMessageBox.warning(self, "Incomplete", report)

class UserManagementView(QWidget):
    """
    Authorized Users Identity and Access Management Interface.
    Visual directory of registered individuals with personal photographs,
    identity editing, photo modification, voice re-enrollment, and access status controls.
    """
    users_changed = Signal()

    def __init__(self, user_manager: UserManager, audio_recorder, verification_engine, vad_detector, parent=None):
        super().__init__(parent)
        self.user_manager = user_manager
        self.recorder = audio_recorder
        self.verifier = verification_engine
        self.vad = vad_detector

        self._init_ui()
        self.refresh_users()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(14)

        # Header Title
        lbl_title = QLabel("AUTHORIZED USERS DIRECTORY")
        lbl_title.setProperty("class", "heading1")
        layout.addWidget(lbl_title)

        # Action Toolbar
        action_bar = QFrame()
        action_bar.setProperty("class", "cardFrame")
        bar_layout = QHBoxLayout(action_bar)
        bar_layout.setContentsMargins(10, 8, 10, 8)
        bar_layout.setSpacing(10)

        self.btn_add_user = QPushButton("+ ADD NEW USER")
        self.btn_add_user.setProperty("class", "primaryButton")
        self.btn_add_user.clicked.connect(self._show_add_user_dialog)
        bar_layout.addWidget(self.btn_add_user)

        self.btn_edit_user = QPushButton("EDIT DETAILS")
        self.btn_edit_user.clicked.connect(self._edit_user)
        bar_layout.addWidget(self.btn_edit_user)

        self.btn_change_photo = QPushButton("CHANGE PHOTO")
        self.btn_change_photo.clicked.connect(self._change_photo)
        bar_layout.addWidget(self.btn_change_photo)

        self.btn_re_enroll = QPushButton("RE-ENROLL VOICE")
        self.btn_re_enroll.clicked.connect(self._re_enroll_voice)
        bar_layout.addWidget(self.btn_re_enroll)

        self.btn_toggle_status = QPushButton("TOGGLE ACTIVE/DISABLED")
        self.btn_toggle_status.clicked.connect(self._toggle_status)
        bar_layout.addWidget(self.btn_toggle_status)

        self.btn_delete = QPushButton("DELETE USER")
        self.btn_delete.setProperty("class", "dangerButton")
        self.btn_delete.clicked.connect(self._delete_user)
        bar_layout.addWidget(self.btn_delete)

        bar_layout.addStretch()

        self.btn_refresh = QPushButton("REFRESH")
        self.btn_refresh.clicked.connect(self.refresh_users)
        bar_layout.addWidget(self.btn_refresh)

        layout.addWidget(action_bar)

        # Users Table
        self.table = QTableWidget()
        self.table.setColumnCount(7)
        self.table.setHorizontalHeaderLabels([
            "Photo", "Full Name", "Student ID", "Status", "Voice Profile", "Enrolled Date", "Last Accessed"
        ])
        self.table.setIconSize(self.table.iconSize() * 2)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)

        layout.addWidget(self.table)

    def refresh_users(self):
        users = self.user_manager.list_all_users()
        self.table.setRowCount(len(users))

        for row, u in enumerate(users):
            # 0: Photograph Icon
            item_photo = QTableWidgetItem()
            if u.photo_path and Path(u.photo_path).exists():
                pix = QPixmap(u.photo_path)
                if not pix.isNull():
                    scaled = pix.scaled(36, 36, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                    item_photo.setIcon(QIcon(scaled))
            else:
                item_photo.setText("No Photo")
                item_photo.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            item_photo.setData(Qt.ItemDataRole.UserRole, u.user_id)
            self.table.setItem(row, 0, item_photo)

            # 1: Full Name
            item_name = QTableWidgetItem(u.full_name)
            item_name.setData(Qt.ItemDataRole.UserRole, u.user_id)
            self.table.setItem(row, 1, item_name)

            # 2: Student ID
            self.table.setItem(row, 2, QTableWidgetItem(u.student_id))

            # 3: Status
            item_status = QTableWidgetItem(u.status)
            item_status.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, 3, item_status)

            # 4: Voice Profile
            item_voice = QTableWidgetItem(f"{u.sample_count} Samples (ECAPA)")
            item_voice.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, 4, item_voice)

            # 5: Enrolled Date
            date_str = u.enrolled_at.split("T")[0] if "T" in u.enrolled_at else u.enrolled_at
            self.table.setItem(row, 5, QTableWidgetItem(date_str))

            # 6: Last Accessed
            last_acc = u.last_accessed_at or "Never"
            if "T" in last_acc:
                last_acc = last_acc.replace("T", " ")[:19]
            self.table.setItem(row, 6, QTableWidgetItem(last_acc))

        self.users_changed.emit()

    def _get_selected_user(self):
        selected_rows = self.table.selectionModel().selectedRows()
        if not selected_rows:
            return None
        row = selected_rows[0].row()
        user_id = self.table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        return self.user_manager.get_user_by_id(user_id)

    def _show_add_user_dialog(self):
        wiz = EnrollmentWizardDialog(
            self.user_manager, self.recorder, self.verifier, self.vad, self
        )
        if wiz.exec() == QDialog.DialogCode.Accepted:
            self.refresh_users()

    def _edit_user(self):
        user = self._get_selected_user()
        if not user:
            QMessageBox.information(self, "Selection Required", "Please select a user to edit.")
            return

        dialog = EditUserDialog(user.full_name, user.student_id, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            new_name, new_id = dialog.get_data()
            if new_name and new_id:
                ok = self.user_manager.update_user_details(user.user_id, new_name, new_id)
                if ok:
                    QMessageBox.information(self, "Updated", "User details updated successfully.")
                    self.refresh_users()
                else:
                    QMessageBox.warning(self, "Error", "Failed to update user details.")

    def _change_photo(self):
        user = self._get_selected_user()
        if not user:
            QMessageBox.information(self, "Selection Required", "Please select a user first.")
            return

        file_path, _ = QFileDialog.getOpenFileName(
            self,
            f"Select New Photograph for {user.full_name}",
            str(Path.home()),
            "Images (*.png *.jpg *.jpeg *.webp)"
        )
        if file_path:
            ok, target_path, msg = self.user_manager.change_user_photo(user.user_id, file_path)
            if ok:
                QMessageBox.information(self, "Photo Updated", msg)
                self.refresh_users()
            else:
                QMessageBox.critical(self, "Photo Error", msg)

    def _re_enroll_voice(self):
        user = self._get_selected_user()
        if not user:
            QMessageBox.information(self, "Selection Required", "Please select a user first.")
            return

        dlg = ReEnrollVoiceDialog(
            user.full_name, user.user_id, self.user_manager, self.recorder, self.verifier, self.vad, self
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh_users()

    def _toggle_status(self):
        user = self._get_selected_user()
        if not user:
            QMessageBox.information(self, "Selection Required", "Please select a user row first.")
            return

        reply = QMessageBox.question(
            self,
            "Confirm Status Change",
            f"Are you sure you want to change the status of '{user.full_name}' from {user.status} to {'DISABLED' if user.status == 'ACTIVE' else 'ACTIVE'}?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            success, new_status = self.user_manager.toggle_user_status(user.user_id)
            if success:
                self.refresh_users()
            else:
                QMessageBox.warning(self, "Update Failed", new_status)

    def _delete_user(self):
        user = self._get_selected_user()
        if not user:
            QMessageBox.information(self, "Selection Required", "Please select a user row to delete.")
            return

        reply = QMessageBox.question(
            self,
            "Confirm Deletion",
            f"Are you sure you want to delete '{user.full_name}' ({user.student_id})?\n"
            "This will permanently purge their biometric embeddings and profile photograph.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.user_manager.delete_user(user.user_id)
            self.refresh_users()
