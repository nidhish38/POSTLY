"""YouTube account connection and explicit upload form."""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path

from PySide6.QtCore import Qt, QThreadPool, Signal, QSize, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton,
    QScrollArea, QVBoxLayout, QWidget,
)

from postly.assistant.models import PublishTask
from postly.library.models import VideoRecord
from postly.library.models import PublishingJob
from postly.library.repository import LibraryRepository
from postly.publishing.controls import PublishingControlRegistry
from postly.ui.youtube_worker import YouTubeWorker, WorkerSignals
from postly.youtube.auth import AuthenticationProblem, CredentialVault, connect_google_account
from postly.youtube.client import YouTubeApi
from postly.youtube.models import UploadMetadata, UploadResult
from postly.youtube.uploader import UploadCancelled, upload_video, validate_upload

logger = logging.getLogger(__name__)
TERMS_VERSION = "2026-12-13"


class YouTubeAccountsPage(QWidget):
    status_message = Signal(str)

    def __init__(
        self, repository: LibraryRepository,
        controls: PublishingControlRegistry | None = None,
    ) -> None:
        super().__init__()
        self.repository = repository
        self.controls = controls or PublishingControlRegistry()
        self.vault = CredentialVault()
        self.thread_pool = QThreadPool.globalInstance()
        self._worker: YouTubeWorker | None = None
        self._busy = False
        self._cancel_event: threading.Event | None = None
        self._pause_event: threading.Event | None = None
        self._active_job_id: str | None = None
        self._last_result: UploadResult | None = None
        self._build_ui()
        self._restore_settings()
        self._refresh_video_choices()
        self._update_connection_state()
        self._update_controls()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(36, 28, 36, 30)
        outer.setSpacing(14)
        eyebrow = QLabel("POSTLY  /  ACCOUNTS")
        eyebrow.setObjectName("eyebrow")
        title = QLabel("Connected Accounts")
        title.setObjectName("pageTitle")
        intro = QLabel(
            "Connect your personal YouTube channel with Google's official desktop sign-in, then upload videos directly."
        )
        intro.setObjectName("muted")
        intro.setWordWrap(True)
        outer.addWidget(eyebrow)
        outer.addWidget(title)
        outer.addWidget(intro)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 8, 0)
        layout.setSpacing(14)

        self.terms_card = QFrame()
        self.terms_card.setObjectName("libraryPanel")
        terms_layout = QVBoxLayout(self.terms_card)
        terms_layout.setContentsMargins(16, 14, 16, 14)
        terms_heading = QLabel("YouTube terms and privacy")
        terms_heading.setObjectName("cardTitle")
        terms_text = QLabel(
            'POSTLY sends a selected video to Google only after you start an upload. '
            '<a href="https://www.youtube.com/t/terms">YouTube Terms of Service</a> · '
            '<a href="https://policies.google.com/privacy">Google Privacy Policy</a> · '
            '<a href="https://developers.google.com/youtube/terms/developer-policies">YouTube API policies</a>'
        )
        terms_text.setOpenExternalLinks(True)
        terms_text.setWordWrap(True)
        self.terms_check = QCheckBox(
            "I agree to the POSTLY Terms of Use and YouTube Terms of Service, and have read the Privacy Notice."
        )
        self.terms_check.setChecked(
            self.repository.get_setting("youtube_terms_version") == TERMS_VERSION
        )
        self.terms_check.toggled.connect(self._terms_changed)
        privacy_link = QLabel('<a href="postly-privacy">Open POSTLY Privacy Notice</a>')
        privacy_link.setOpenExternalLinks(False)
        privacy_link.linkActivated.connect(self._open_privacy_notice)
        terms_layout.addWidget(terms_heading)
        terms_layout.addWidget(terms_text)
        terms_layout.addWidget(privacy_link)
        terms_layout.addWidget(self.terms_check)
        layout.addWidget(self.terms_card)

        self.account_card = QFrame()
        self.account_card.setObjectName("libraryPanel")
        account_layout = QVBoxLayout(self.account_card)
        account_layout.setContentsMargins(16, 14, 16, 14)
        account_heading = QHBoxLayout()
        heading = QLabel("YouTube")
        heading.setObjectName("cardTitle")
        self.account_status = QLabel("Not connected")
        self.account_status.setObjectName("muted")
        account_heading.addWidget(heading, 1)
        account_heading.addWidget(self.account_status)
        account_layout.addLayout(account_heading)

        setup_note = QLabel(
            "Use a Google Cloud project created for your personal uploads. YouTube currently requires its project ID to start with "
            "mfk110. Enable YouTube Data API v3 and create a Desktop app OAuth client."
        )
        setup_note.setObjectName("muted")
        setup_note.setWordWrap(True)
        account_layout.addWidget(setup_note)

        client_row = QHBoxLayout()
        self.client_path = QLineEdit()
        self.client_path.setReadOnly(True)
        self.client_path.setPlaceholderText("Select the OAuth Desktop client JSON file")
        self.browse_client_button = QPushButton("Choose OAuth file")
        self.browse_client_button.clicked.connect(self._choose_client_file)
        client_row.addWidget(self.client_path, 1)
        client_row.addWidget(self.browse_client_button)
        account_layout.addLayout(client_row)

        account_actions = QHBoxLayout()
        self.connect_button = QPushButton("Connect / Reconnect YouTube")
        self.connect_button.setObjectName("primaryButton")
        self.connect_button.clicked.connect(self._connect_account)
        self.refresh_button = QPushButton("Refresh channel details")
        self.refresh_button.clicked.connect(self._refresh_account)
        self.disconnect_button = QPushButton("Disconnect")
        self.disconnect_button.clicked.connect(self._disconnect_account)
        account_actions.addWidget(self.connect_button)
        account_actions.addWidget(self.refresh_button)
        account_actions.addWidget(self.disconnect_button)
        account_layout.addLayout(account_actions)

        channel_row = QHBoxLayout()
        channel_row.addWidget(QLabel("Upload channel"))
        self.channel_combo = QComboBox()
        self.channel_combo.setMinimumWidth(260)
        self.channel_combo.currentIndexChanged.connect(self._channel_changed)
        channel_row.addWidget(self.channel_combo, 1)
        account_layout.addLayout(channel_row)
        self.channel_note = QLabel(
            "YouTube applies uploads to the channel authorized by Google. POSTLY checks the returned channel ID after each upload."
        )
        self.channel_note.setObjectName("muted")
        self.channel_note.setWordWrap(True)
        account_layout.addWidget(self.channel_note)
        layout.addWidget(self.account_card)

        self.upload_card = QFrame()
        self.upload_card.setObjectName("libraryPanel")
        upload_layout = QVBoxLayout(self.upload_card)
        upload_layout.setContentsMargins(16, 14, 16, 14)
        upload_heading = QLabel("Upload to YouTube")
        upload_heading.setObjectName("cardTitle")
        upload_layout.addWidget(upload_heading)
        form = QFormLayout()
        self.video_combo = QComboBox()
        self.video_combo.currentIndexChanged.connect(self._video_changed)
        self.title_edit = QLineEdit()
        self.title_edit.setMaxLength(100)
        self.title_edit.setPlaceholderText("Up to 100 characters")
        self.description_edit = QPlainTextEdit()
        self.description_edit.setPlaceholderText("Description (maximum 5,000 UTF-8 bytes)")
        self.description_edit.setMaximumHeight(100)
        self.tags_edit = QLineEdit()
        self.tags_edit.setPlaceholderText("Comma-separated tags; 500 characters total")
        self.category_combo = QComboBox()
        self.category_combo.addItem("Connect YouTube to load categories", "")
        self.visibility_combo = QComboBox()
        self.visibility_combo.addItem("Choose visibility…", "")
        self.visibility_combo.addItem("Unlisted", "Unlisted")
        self.visibility_combo.addItem("Private", "Private")
        self.visibility_combo.addItem("Public", "Public")
        form.addRow("Video file", self.video_combo)
        form.addRow("Title", self.title_edit)
        form.addRow("Description", self.description_edit)
        form.addRow("Tags", self.tags_edit)
        form.addRow("Category", self.category_combo)
        form.addRow("Visibility", self.visibility_combo)
        upload_layout.addLayout(form)

        options = QHBoxLayout()
        self.notify_check = QCheckBox("Notify subscribers")
        self.notify_check.setChecked(True)
        self.made_for_kids_check = QCheckBox("This video is made for kids")
        self.made_for_kids_check.setToolTip("Select only when this video is made for kids.")
        options.addWidget(self.notify_check)
        options.addWidget(self.made_for_kids_check)
        options.addStretch(1)
        upload_layout.addLayout(options)

        shorts_note = QLabel(
            "POSTLY uses YouTube's standard upload API. YouTube determines whether an uploaded video is eligible to appear as a Short."
        )
        shorts_note.setObjectName("muted")
        shorts_note.setWordWrap(True)
        upload_layout.addWidget(shorts_note)

        upload_actions = QHBoxLayout()
        self.upload_button = QPushButton("Upload to YouTube")
        self.upload_button.setObjectName("primaryButton")
        self.upload_button.clicked.connect(self._start_upload)
        self.cancel_upload_button = QPushButton("Cancel upload")
        self.cancel_upload_button.setEnabled(False)
        self.cancel_upload_button.clicked.connect(self._cancel_upload)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        upload_actions.addWidget(self.upload_button)
        upload_actions.addWidget(self.cancel_upload_button)
        upload_actions.addWidget(self.progress_bar, 1)
        upload_layout.addLayout(upload_actions)
        self.upload_status = QLabel("No upload started.")
        self.upload_status.setObjectName("muted")
        self.upload_status.setWordWrap(True)
        upload_layout.addWidget(self.upload_status)
        self.upload_link = QLabel("")
        self.upload_link.setOpenExternalLinks(True)
        self.upload_link.setWordWrap(True)
        upload_layout.addWidget(self.upload_link)
        layout.addWidget(self.upload_card)

        layout.addStretch(1)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

    def _restore_settings(self) -> None:
        self.client_path.setText(
            self.repository.get_setting("youtube_client_secrets_path", "") or ""
        )
        selected_channel = self.repository.get_setting("youtube_selected_channel_id", "")
        if selected_channel:
            self.channel_combo.setProperty("selectedChannelId", selected_channel)
        default_privacy = self.repository.get_setting("youtube_default_privacy", "") or ""
        if default_privacy:
            self.visibility_combo.setCurrentIndex(max(self.visibility_combo.findData(default_privacy), 1))

    def _terms_changed(self, accepted: bool) -> None:
        if accepted:
            self.repository.set_setting("youtube_terms_version", TERMS_VERSION)
        else:
            self.repository.delete_setting("youtube_terms_version")
        self._update_controls()

    def _open_privacy_notice(self, _link: str) -> None:
        notice = Path(__file__).resolve().parents[3] / "PRIVACY.md"
        if notice.is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(notice)))
        else:
            QMessageBox.information(
                self, "POSTLY Privacy Notice",
                "POSTLY stores library information locally, keeps OAuth tokens in Windows Credential Locker, "
                "and sends a video to Google only when you explicitly start a YouTube upload.",
            )

    def _choose_client_file(self) -> None:
        selected, _filter = QFileDialog.getOpenFileName(
            self, "Select Google OAuth Desktop client JSON", "", "JSON files (*.json)"
        )
        if not selected:
            return
        try:
            with open(selected, "r", encoding="utf-8") as source:
                data = json.load(source)
            if "installed" not in data:
                raise ValueError("not a desktop client")
        except (OSError, ValueError, TypeError):
            QMessageBox.warning(
                self, "OAuth file not recognized",
                "Choose the JSON file for a Google OAuth client whose application type is Desktop app.",
            )
            return
        self.client_path.setText(str(Path(selected).resolve()))
        self.repository.set_setting("youtube_client_secrets_path", self.client_path.text())
        self._update_controls()

    def _connect_account(self) -> None:
        if not self._require_terms():
            return
        client_path = self.client_path.text().strip()
        if not client_path:
            self._choose_client_file()
            client_path = self.client_path.text().strip()
        if not client_path:
            return
        self._set_busy(True, "Opening Google's secure sign-in in your browser…")

        def operation(signals: WorkerSignals):
            credentials = connect_google_account(client_path, self.vault)
            signals.progress.emit(15, "Google sign-in complete. Loading channel information…")
            api = YouTubeApi(self.vault)
            channels = api.channels()
            try:
                categories = api.categories()
            except Exception:
                logger.exception("Could not retrieve the YouTube category list")
                categories = []
            return channels, categories

        self._run_worker(operation, self._connected)

    def _refresh_account(self) -> None:
        if not self._require_terms():
            return
        self._set_busy(True, "Refreshing YouTube channel details…")

        def operation(_signals: WorkerSignals):
            api = YouTubeApi(self.vault)
            channels = api.channels()
            categories = api.categories()
            return channels, categories

        self._run_worker(operation, self._connected)

    def _run_worker(self, operation, on_success) -> None:
        worker = YouTubeWorker(operation)
        self._worker = worker
        worker.signals.progress.connect(self._worker_progress)
        worker.signals.finished.connect(on_success)
        worker.signals.failed.connect(self._worker_failed)
        self.thread_pool.start(worker)
        self._update_controls()

    def _worker_progress(self, percent: int, message: str) -> None:
        self.progress_bar.setValue(max(0, min(percent, 100)))
        if self._active_job_id:
            status = "paused" if self._pause_event and self._pause_event.is_set() else (
                "processing" if "processing" in message.casefold() else "uploading"
            )
            self.repository.update_publishing_job(
                self._active_job_id, status=status, progress=percent, message=message
            )
        if message:
            if self._cancel_event:
                self.upload_status.setText(message)
            else:
                self.account_status.setText(message)

    def _connected(self, result) -> None:
        self._worker = None
        self._cancel_event = None
        channels, categories = result
        self.channel_combo.blockSignals(True)
        self.channel_combo.clear()
        selected_id = self.repository.get_setting("youtube_selected_channel_id", "") or self.channel_combo.property("selectedChannelId")
        for channel in channels:
            self.channel_combo.addItem(channel.title, channel.channel_id)
        if channels:
            index = self.channel_combo.findData(selected_id) if selected_id else 0
            self.channel_combo.setCurrentIndex(max(index, 0))
            self.repository.set_setting(
                "youtube_selected_channel_id", str(self.channel_combo.currentData())
            )
            self.account_status.setText(f"Connected · {len(channels)} channel(s) available")
        else:
            self.account_status.setText("Connected, but no YouTube channel was returned")
        self.channel_combo.blockSignals(False)
        self.category_combo.clear()
        if categories:
            for category in categories:
                self.category_combo.addItem(category.title, category.category_id)
            default_index = self.category_combo.findData("22")
            if default_index >= 0:
                self.category_combo.setCurrentIndex(default_index)
        else:
            self.category_combo.addItem("Category list unavailable; refresh account", "")
        self._set_busy(False)
        self._update_controls()
        self.status_message.emit("YouTube account details refreshed.")

    def _worker_failed(self, message: str) -> None:
        is_upload = self._active_job_id is not None
        self._worker = None
        if is_upload:
            self.controls.unregister(self._active_job_id)
            self.repository.update_publishing_job(
                self._active_job_id, status="needs_review",
                message="Previous upload outcome is uncertain. Check YouTube before retrying.",
                error_message=message,
            )
            self._active_job_id = None
        if is_upload:
            self._cancel_event = None
            self._pause_event = None
        self._set_busy(False)
        if not is_upload:
            self.account_status.setText("Not connected" if not self.vault.is_connected() else "Connection needs attention")
        self.upload_status.setText(message)
        self._update_controls()
        QMessageBox.warning(self, "YouTube", message)

    def _disconnect_account(self) -> None:
        answer = QMessageBox.question(
            self,
            "Disconnect YouTube",
            "Remove the saved YouTube token from Windows Credential Locker? You can reconnect later.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self.vault.clear()
        except AuthenticationProblem as exc:
            QMessageBox.warning(self, "YouTube", str(exc))
            return
        self.channel_combo.clear()
        self.repository.delete_setting("youtube_selected_channel_id")
        self.account_status.setText("Disconnected")
        self._update_controls()
        self.status_message.emit("YouTube disconnected from POSTLY.")

    def _channel_changed(self, index: int) -> None:
        if index >= 0 and self.channel_combo.currentData():
            self.repository.set_setting(
                "youtube_selected_channel_id", str(self.channel_combo.currentData())
            )

    def _update_connection_state(self) -> None:
        if self.vault.is_connected():
            self.account_status.setText("YouTube sign-in stored securely")
        else:
            self.account_status.setText("Not connected")

    def _refresh_video_choices(self) -> None:
        selected_path = self.video_combo.currentData()
        self.video_combo.blockSignals(True)
        self.video_combo.clear()
        for video in self.repository.videos():
            self.video_combo.addItem(video.name, video.path)
            self.video_combo.setItemData(
                self.video_combo.count() - 1, video.path, Qt.ItemDataRole.ToolTipRole
            )
        index = self.video_combo.findData(selected_path) if selected_path else 0
        if self.video_combo.count():
            self.video_combo.setCurrentIndex(max(index, 0))
        self.video_combo.blockSignals(False)
        if self.video_combo.count() and not self.title_edit.text():
            self._video_changed(self.video_combo.currentIndex())
        self._update_controls()

    def _video_changed(self, index: int) -> None:
        if index < 0:
            return
        path = self.video_combo.itemData(index)
        if not path:
            return
        self.title_edit.setText(Path(path).stem[:100])
        self.description_edit.clear()
        self.tags_edit.clear()

    def _collect_metadata(self) -> UploadMetadata:
        return UploadMetadata(
            title=self.title_edit.text(),
            description=self.description_edit.toPlainText(),
            tags=[tag.strip() for tag in self.tags_edit.text().split(",") if tag.strip()],
            category_id=str(self.category_combo.currentData() or ""),
            privacy=str(self.visibility_combo.currentData() or ""),
            notify_subscribers=self.notify_check.isChecked(),
            made_for_kids=self.made_for_kids_check.isChecked(),
        )

    def _start_upload(self) -> None:
        if not self._require_terms():
            return
        if not self.vault.is_connected():
            QMessageBox.information(self, "YouTube", "Connect your YouTube account before uploading.")
            return
        path = str(self.video_combo.currentData() or "")
        if not self.visibility_combo.currentData():
            default_privacy = self.repository.get_setting("youtube_default_privacy", "") or ""
            if default_privacy:
                self.visibility_combo.setCurrentIndex(self.visibility_combo.findData(default_privacy))
        metadata = self._collect_metadata()
        try:
            validate_upload(path, metadata)
        except ValueError as exc:
            QMessageBox.warning(self, "Check upload details", str(exc))
            return
        channel = self.channel_combo.currentText() or "the connected channel"
        answer = QMessageBox.question(
            self,
            "Upload to YouTube",
            f"Upload {Path(path).name} to YouTube?\n\n"
            f"Channel: {channel}\nTitle: {metadata.title}\nVisibility: {metadata.privacy}\n\n"
            "This sends the selected video and the details shown in this form to Google.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        account_id = str(self.channel_combo.currentData() or "authorized-youtube-account")
        metadata_record = {
            "title": metadata.title, "description": metadata.description,
            "tags": metadata.tags, "category_id": metadata.category_id,
            "privacy": metadata.privacy,
            "notify_subscribers": metadata.notify_subscribers,
            "made_for_kids": metadata.made_for_kids,
        }
        job, created = self.repository.create_publishing_job(
            path, Path(path).name, "YouTube", account_id, metadata_record
        )
        if not created and not (job.status == "queued" and job.attempt_count > 0):
            detail = f"This video already has a YouTube job marked {job.status.replace('_', ' ')}."
            if job.published_url:
                detail += f"\n\nPublished link: {job.published_url}"
            detail += "\n\nReview it in Upload Queue / Publishing History before trying again."
            QMessageBox.information(self, "Duplicate publishing prevented", detail)
            return
        if not self.repository.begin_publishing_attempt(job.job_id, metadata_record):
            QMessageBox.warning(self, "Upload Queue", "This job is not ready to start. Refresh the queue and review its status.")
            return

        self._cancel_event = threading.Event()
        self._pause_event = threading.Event()
        self._active_job_id = job.job_id
        self.controls.register(job.job_id, self._cancel_event, self._pause_event, "YouTube")
        self._last_result = None
        self.upload_link.clear()
        self.progress_bar.setValue(0)
        self._set_busy(True, "Starting resumable upload…")

        def operation(signals: WorkerSignals):
            resume_uri = self.vault.load_upload_session(job.job_id)
            if resume_uri:
                signals.progress.emit(0, "Resuming the saved YouTube upload session…")
            return upload_video(
                path, metadata, self.vault,
                progress=signals.progress.emit,
                cancel_event=self._cancel_event,
                pause_event=self._pause_event,
                resume_uri=resume_uri,
                max_retries=int(self.repository.get_setting("upload_retry_limit", "4") or "4"),
                session_changed=lambda uri: (
                    self.vault.save_upload_session(job.job_id, uri)
                    if uri else self.vault.clear_upload_session(job.job_id)
                ),
            )

        self._run_worker(operation, self._upload_finished)

    def _cancel_upload(self) -> None:
        if self._cancel_event:
            self._cancel_event.set()
            if self._active_job_id:
                self.repository.update_publishing_job(
                    self._active_job_id, status="cancelling",
                    message="Cancellation requested; POSTLY will require platform review before retrying.",
                )
            self.upload_status.setText("Cancellation requested. Waiting for the current transfer chunk to finish…")

    def _upload_finished(self, result: UploadResult) -> None:
        self._worker = None
        if self._active_job_id:
            self.controls.unregister(self._active_job_id)
            if result.processing_status == "succeeded":
                self.repository.update_publishing_job(
                    self._active_job_id, status="published", progress=100,
                    message="YouTube confirmed processing is complete.",
                    platform_job_id=result.video_id, published_url=result.video_url,
                )
            else:
                self.repository.update_publishing_job(
                    self._active_job_id, status="processing", progress=90,
                    message="YouTube received the video; processing is not confirmed complete.",
                    platform_job_id=result.video_id, published_url=result.video_url,
                )
            self._active_job_id = None
        self._last_result = result
        self._cancel_event = None
        self._pause_event = None
        self._set_busy(False)
        self.progress_bar.setValue(100 if result.processing_status == "succeeded" else 90)
        expected_channel = str(self.channel_combo.currentData() or "")
        channel_note = ""
        if expected_channel and result.channel_id and result.channel_id != expected_channel:
            channel_note = " The returned channel ID differs from the selected channel; verify the target in YouTube Studio."
        if result.processing_status == "succeeded":
            self.upload_status.setText(
                "YouTube confirmed that the video finished processing." + channel_note
            )
        else:
            self.upload_status.setText(
                "YouTube received the video, but processing is still in progress. POSTLY has not marked it complete."
                + channel_note
            )
        self.upload_link.setText(f'<a href="{result.video_url}">{result.video_url}</a>')
        self.status_message.emit(self.upload_status.text())
        self._update_controls()

    def _require_terms(self) -> bool:
        if self.terms_check.isChecked():
            return True
        QMessageBox.information(
            self, "YouTube terms", "Review and accept the POSTLY and YouTube terms before connecting or uploading."
        )
        return False

    def _set_busy(self, busy: bool, message: str | None = None) -> None:
        self._busy = busy
        if message:
            self.upload_status.setText(message)
        self._update_controls()

    def _upload_ready(self) -> bool:
        return bool(
            self.terms_check.isChecked()
            and self.vault.is_connected()
            and self.video_combo.count()
            and self.video_combo.currentData()
            and self.category_combo.currentData()
            and self.visibility_combo.currentData()
            and self.title_edit.text().strip()
        )

    def _update_controls(self) -> None:
        busy = self._busy
        if busy:
            self.connect_button.setEnabled(False)
            self.refresh_button.setEnabled(False)
            self.browse_client_button.setEnabled(False)
            self.disconnect_button.setEnabled(False)
            self.upload_button.setEnabled(False)
            self.cancel_upload_button.setEnabled(self._cancel_event is not None)
        else:
            self.connect_button.setEnabled(self.terms_check.isChecked() and bool(self.client_path.text().strip()))
            self.browse_client_button.setEnabled(True)
            self.refresh_button.setEnabled(self.terms_check.isChecked() and self.vault.is_connected())
            self.disconnect_button.setEnabled(self.vault.is_connected())
            self.upload_button.setEnabled(self._upload_ready())
            self.cancel_upload_button.setEnabled(False)

    def prepare_upload(self, task: PublishTask) -> None:
        """Load an approved assistant task into the editable YouTube upload form."""
        index = self.video_combo.findData(task.video.path)
        if index < 0:
            self._refresh_video_choices()
            index = self.video_combo.findData(task.video.path)
        if index < 0:
            QMessageBox.warning(self, "Video unavailable", "The selected file is not in POSTLY's scanned library.")
            return
        self.video_combo.setCurrentIndex(index)
        self.title_edit.setText(task.title[:100] if task.title else Path(task.video.name).stem[:100])
        self.description_edit.setPlainText(task.description)
        self.tags_edit.setText(", ".join(task.tags))
        if task.visibility:
            self.visibility_combo.setCurrentText(task.visibility)
        else:
            self.visibility_combo.setCurrentIndex(1)
        self._update_controls()
        self.upload_status.setText("Approved YouTube instruction loaded. Review details, then choose Upload to YouTube.")

    def prepare_publishing_job(self, job: PublishingJob) -> None:
        channel_index = self.channel_combo.findData(job.account_id)
        if self.channel_combo.count() and channel_index < 0:
            QMessageBox.warning(
                self, "YouTube account mismatch",
                "Reconnect the YouTube account that owns this job before retrying it.",
            )
            return
        index = self.video_combo.findData(job.video_path)
        if index < 0 and Path(job.video_path).is_file():
            self.video_combo.addItem(job.video_name, job.video_path)
            index = self.video_combo.count() - 1
        if index < 0:
            QMessageBox.warning(self, "Video unavailable", "The original video file is no longer available at its saved path.")
            return
        self.video_combo.setCurrentIndex(index)
        if channel_index >= 0:
            self.channel_combo.setCurrentIndex(channel_index)
        metadata = job.metadata
        self.title_edit.setText(str(metadata.get("title", "")))
        self.description_edit.setPlainText(str(metadata.get("description", "")))
        self.tags_edit.setText(", ".join(metadata.get("tags", [])))
        self.visibility_combo.setCurrentIndex(max(self.visibility_combo.findData(metadata.get("privacy", "")), 0))
        self.upload_status.setText(
            "Retry details loaded. Check YouTube for the previous result, review these settings, and confirm before restarting."
        )
        self._update_controls()

