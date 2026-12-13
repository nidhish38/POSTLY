"""Functional dashboard and local application settings pages."""

from __future__ import annotations

from pathlib import Path
import sys

from PySide6.QtCore import QTimer, Signal, QSize, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFrame, QFormLayout, QHBoxLayout, QLabel, QPushButton,
    QSpinBox, QVBoxLayout, QWidget,
)

from postly.instagram.auth import InstagramCredentialVault
from postly.library.repository import LibraryRepository
from postly.youtube.auth import CredentialVault


class DashboardPage(QWidget):
    navigate_requested = Signal(int)

    def __init__(self, repository: LibraryRepository) -> None:
        super().__init__()
        self.repository = repository
        root = QVBoxLayout(self)
        root.setContentsMargins(36, 28, 36, 30)
        root.setSpacing(16)
        eyebrow = QLabel("POSTLY  /  OVERVIEW")
        eyebrow.setObjectName("eyebrow")
        title = QLabel("Dashboard")
        title.setObjectName("pageTitle")
        heading = QHBoxLayout()
        title_group = QVBoxLayout()
        title_group.addWidget(eyebrow)
        title_group.addWidget(title)
        heading.addLayout(title_group, 1)
        logo = QLabel()
        logo.setObjectName("dashboardBrand")
        bundle_root = getattr(sys, "_MEIPASS", None)
        logo_path = (
            Path(bundle_root) / "assets" / "postly_logo.png"
            if bundle_root else Path(__file__).resolve().parents[3] / "assets" / "postly_logo.png"
        )
        pixmap = QPixmap(str(logo_path))
        if not pixmap.isNull():
            logo.setPixmap(pixmap.scaled(QSize(360, 240), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        self.logo_label = logo
        heading.addWidget(logo, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        root.addLayout(heading)

        self.metric_labels: dict[str, QLabel] = {}
        metric_row = QHBoxLayout()
        metric_row.setSpacing(12)
        for key, label in (
            ("videos", "Discovered videos"), ("published", "Published"),
            ("waiting", "Waiting for review"), ("active", "Active uploads"),
            ("failed", "Needs attention"),
        ):
            card = QFrame()
            card.setObjectName("welcomeCard")
            card_layout = QVBoxLayout(card)
            number = QLabel("0")
            number.setObjectName("metricValue")
            caption = QLabel(label)
            caption.setObjectName("muted")
            card_layout.addWidget(number)
            card_layout.addWidget(caption)
            metric_row.addWidget(card, 1)
            self.metric_labels[key] = number
        root.addLayout(metric_row)

        status_card = QFrame()
        status_card.setObjectName("libraryPanel")
        status_layout = QVBoxLayout(status_card)
        status_layout.addWidget(self._section_title("Connected accounts"))
        self.youtube_status = QLabel("YouTube: checking")
        self.instagram_status = QLabel("Instagram: checking")
        self.youtube_status.setObjectName("bodyText")
        self.instagram_status.setObjectName("bodyText")
        status_layout.addWidget(self.youtube_status)
        status_layout.addWidget(self.instagram_status)
        root.addWidget(status_card)

        recent_card = QFrame()
        recent_card.setObjectName("libraryPanel")
        recent_layout = QVBoxLayout(recent_card)
        recent_layout.addWidget(self._section_title("Recently published"))
        self.recent = QLabel("No videos have been confirmed published yet.")
        self.recent.setObjectName("bodyText")
        self.recent.setWordWrap(True)
        recent_layout.addWidget(self.recent)
        root.addWidget(recent_card)

        shortcuts = QHBoxLayout()
        for label, page in (("Open Video Library", 1), ("Open AI Assistant", 2), ("Open Upload Queue", 3)):
            button = QPushButton(label)
            button.setObjectName("primaryButton" if page == 2 else "")
            button.clicked.connect(lambda _checked=False, target=page: self.navigate_requested.emit(target))
            shortcuts.addWidget(button)
        root.addLayout(shortcuts)
        root.addStretch(1)
        self.refresh_timer = QTimer(self)
        self.refresh_timer.setInterval(5000)
        self.refresh_timer.timeout.connect(self.refresh)
        self.refresh_timer.start()
        self.refresh()

    @staticmethod
    def _section_title(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("cardTitle")
        return label

    def refresh(self) -> None:
        jobs = self.repository.list_publishing_jobs()
        history = self.repository.list_publishing_jobs(history=True)
        published = [job for job in history if job.status == "published"]
        self.metric_labels["videos"].setText(str(len(self.repository.videos())))
        self.metric_labels["published"].setText(str(len(published)))
        self.metric_labels["waiting"].setText(str(sum(job.status in {"queued", "needs_review", "paused"} for job in jobs)))
        self.metric_labels["active"].setText(str(sum(job.status in {"uploading", "processing", "cancelling"} for job in jobs)))
        self.metric_labels["failed"].setText(str(sum(job.status == "failed" for job in history)))
        self.youtube_status.setText(
            "YouTube: Connected" if CredentialVault().is_connected() else "YouTube: Not connected"
        )
        self.instagram_status.setText(
            "Instagram: Connected" if InstagramCredentialVault().is_connected() else "Instagram: Not connected"
        )
        recent = sorted(published, key=lambda job: job.updated_at, reverse=True)[:5]
        self.recent.setText("\n".join(f"{job.video_name} · {job.platform} · {job.published_url or job.platform_job_id}" for job in recent)
                            if recent else "No videos have been confirmed published yet.")


class SettingsPage(QWidget):
    theme_changed = Signal(str)
    monitoring_changed = Signal(bool)

    def __init__(self, repository: LibraryRepository) -> None:
        super().__init__()
        self.repository = repository
        root = QVBoxLayout(self)
        root.setContentsMargins(36, 28, 36, 30)
        root.setSpacing(16)
        eyebrow = QLabel("POSTLY  /  PREFERENCES")
        eyebrow.setObjectName("eyebrow")
        title = QLabel("Settings")
        title.setObjectName("pageTitle")
        root.addWidget(eyebrow)
        root.addWidget(title)

        card = QFrame()
        card.setObjectName("libraryPanel")
        form = QFormLayout(card)
        form.setContentsMargins(20, 18, 20, 18)
        form.setSpacing(14)

        self.theme_combo = QComboBox()
        self.theme_combo.addItem("Dark", "dark")
        self.theme_combo.addItem("Light", "light")
        self.theme_combo.currentIndexChanged.connect(self._save_theme)
        form.addRow("Application theme", self.theme_combo)

        self.privacy_combo = QComboBox()
        self.privacy_combo.addItem("Unlisted", "Unlisted")
        self.privacy_combo.addItem("Private", "Private")
        self.privacy_combo.addItem("Public", "Public")
        self.privacy_combo.currentIndexChanged.connect(self._save_privacy)
        form.addRow("Default YouTube visibility", self.privacy_combo)

        self.folder_combo = QComboBox()
        self.folder_combo.currentIndexChanged.connect(self._save_folder)
        form.addRow("Default video folder", self.folder_combo)

        self.retry_spin = QSpinBox()
        self.retry_spin.setRange(1, 8)
        self.retry_spin.setSuffix(" retries")
        self.retry_spin.valueChanged.connect(self._save_retries)
        form.addRow("Network retry limit", self.retry_spin)

        self.monitor_checkbox = QCheckBox("Monitor registered folders every 2 minutes")
        self.monitor_checkbox.toggled.connect(self._save_monitoring)
        form.addRow("Folder monitoring", self.monitor_checkbox)
        root.addWidget(card)

        safe_card = QFrame()
        safe_card.setObjectName("welcomeCard")
        safe_layout = QVBoxLayout(safe_card)
        safe_title = QLabel("Publishing safety")
        safe_title.setObjectName("cardTitle")
        safe_text = QLabel(
            "Review before publishing is always enabled. Automatic publishing is not available in this build. "
            "New files found by folder monitoring are never queued automatically. Instagram hosting is not configured; "
            "Meta must be able to fetch the public HTTPS URL you provide."
        )
        safe_text.setObjectName("bodyText")
        safe_text.setWordWrap(True)
        safe_layout.addWidget(safe_title)
        safe_layout.addWidget(safe_text)
        root.addWidget(safe_card)
        local_ai = QLabel(
            "Assistant: local rule-based processing only; no external AI provider is configured. "
            "Notifications appear inside POSTLY. Secure Instagram media hosting is not configured; POSTLY never sends a local file to a host."
        )
        local_ai.setObjectName("muted")
        local_ai.setWordWrap(True)
        root.addWidget(local_ai)
        root.addStretch(1)
        self.refresh()

    def refresh(self) -> None:
        theme = self.repository.get_setting("theme", "dark") or "dark"
        self.theme_combo.blockSignals(True)
        self.theme_combo.setCurrentIndex(max(0, self.theme_combo.findData(theme)))
        self.theme_combo.blockSignals(False)
        privacy = self.repository.get_setting("youtube_default_privacy", "Unlisted") or "Unlisted"
        self.privacy_combo.blockSignals(True)
        self.privacy_combo.setCurrentIndex(max(0, self.privacy_combo.findData(privacy)))
        self.privacy_combo.blockSignals(False)
        preferred = self.repository.get_setting("default_video_folder", "") or ""
        self.folder_combo.blockSignals(True)
        self.folder_combo.clear()
        self.folder_combo.addItem("No default folder", "")
        for folder in self.repository.folders():
            self.folder_combo.addItem(folder, folder)
        self.folder_combo.setCurrentIndex(max(0, self.folder_combo.findData(preferred)))
        self.folder_combo.blockSignals(False)
        self.retry_spin.blockSignals(True)
        self.retry_spin.setValue(int(self.repository.get_setting("upload_retry_limit", "4") or "4"))
        self.retry_spin.blockSignals(False)
        self.monitor_checkbox.blockSignals(True)
        self.monitor_checkbox.setChecked(self.repository.get_setting("monitor_folders", "false") == "true")
        self.monitor_checkbox.blockSignals(False)

    def _save_theme(self, _index: int) -> None:
        theme = str(self.theme_combo.currentData() or "dark")
        self.repository.set_setting("theme", theme)
        self.theme_changed.emit(theme)

    def _save_privacy(self, _index: int) -> None:
        self.repository.set_setting("youtube_default_privacy", str(self.privacy_combo.currentData() or "Unlisted"))

    def _save_folder(self, _index: int) -> None:
        self.repository.set_setting("default_video_folder", str(self.folder_combo.currentData() or ""))

    def _save_retries(self, value: int) -> None:
        self.repository.set_setting("upload_retry_limit", str(value))

    def _save_monitoring(self, enabled: bool) -> None:
        self.repository.set_setting("monitor_folders", "true" if enabled else "false")
        self.monitoring_changed.emit(enabled)
