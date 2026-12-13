"""Instagram professional-account connection and Reel publishing UI."""

from __future__ import annotations

import threading
import time
from pathlib import Path

from PySide6.QtCore import Qt, QThreadPool, QUrl, Signal, QSize
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFormLayout, QFrame, QHBoxLayout, QLabel,
    QLineEdit, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton,
    QScrollArea, QVBoxLayout, QWidget,
)

from postly.assistant.models import PublishTask
from postly.instagram.auth import InstagramAuthenticationProblem, InstagramCredentialVault
from postly.instagram.client import InstagramApi
from postly.instagram.models import InstagramProfile, ReelPublishResult
from postly.instagram.publisher import publish_reel, validate_reel
from postly.library.models import PublishingJob
from postly.library.repository import LibraryRepository
from postly.publishing.controls import PublishingControlRegistry
from postly.ui.instagram_worker import InstagramWorker, InstagramWorkerSignals

TERMS_VERSION = "2026-12-13"
META_LOGIN_URL = "https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login"
META_BUSINESS_LOGIN_URL = "https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/business-login"


class InstagramAccountsPage(QWidget):
    status_message = Signal(str)

    def __init__(
        self, repository: LibraryRepository,
        controls: PublishingControlRegistry | None = None,
    ) -> None:
        super().__init__()
        self.repository = repository
        self.controls = controls or PublishingControlRegistry()
        self.vault = InstagramCredentialVault()
        self.thread_pool = QThreadPool.globalInstance()
        self._worker: InstagramWorker | None = None
        self._busy = False
        self._cancel_event: threading.Event | None = None
        self._active_job_id: str | None = None
        self.profile: InstagramProfile | None = None
        self._build_ui()
        self._restore_settings()
        self._refresh_video_choices()
        self._update_connection_state()
        self._update_controls()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(30, 24, 30, 26)
        outer.setSpacing(12)
        eyebrow = QLabel("POSTLY  /  INSTAGRAM")
        eyebrow.setObjectName("eyebrow")
        title = QLabel("Instagram Reels")
        title.setObjectName("pageTitle")
        intro = QLabel(
            "Connect an eligible professional account, review a Reel, and publish through Meta's official Instagram API."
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
        layout.setSpacing(12)

        setup_card = QFrame()
        setup_card.setObjectName("libraryPanel")
        setup = QVBoxLayout(setup_card)
        setup.setContentsMargins(16, 14, 16, 14)
        heading = QLabel("Meta app and account setup")
        heading.setObjectName("cardTitle")
        setup.addWidget(heading)
        explanation = QLabel(
            "Publishing is available to Instagram professional accounts: Business or Creator. Personal accounts are not eligible. "
            "Create a Meta Business app, add Instagram API with Instagram Login, and enable instagram_business_basic plus "
            "instagram_business_content_publish. Standard Access is for accounts you manage and have added to your app; "
            "Advanced Access and App Review are needed to serve other people's accounts."
        )
        explanation.setObjectName("muted")
        explanation.setWordWrap(True)
        setup.addWidget(explanation)
        setup_links = QHBoxLayout()
        self.setup_button = QPushButton("Open Meta setup guide")
        self.setup_button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(META_LOGIN_URL)))
        self.login_docs_button = QPushButton("Open Business Login docs")
        self.login_docs_button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(META_BUSINESS_LOGIN_URL)))
        setup_links.addWidget(self.setup_button)
        setup_links.addWidget(self.login_docs_button)
        setup_links.addStretch(1)
        setup.addLayout(setup_links)
        self.terms_check = QCheckBox(
            "I have reviewed Meta's Platform Terms and confirm this is my account or an account I am authorized to manage."
        )
        self.terms_check.setChecked(self.repository.get_setting("instagram_terms_version") == TERMS_VERSION)
        self.terms_check.toggled.connect(self._terms_changed)
        terms_links = QLabel(
            '<a href="https://developers.facebook.com/terms/">Meta Platform Terms</a> · '
            '<a href="https://www.facebook.com/privacy/policy/">Meta Privacy Policy</a> · '
            '<a href="postly-terms">POSTLY Terms of Use</a>'
        )
        terms_links.setOpenExternalLinks(False)
        terms_links.linkActivated.connect(self._open_terms_link)
        setup.addWidget(self.terms_check)
        setup.addWidget(terms_links)
        layout.addWidget(setup_card)

        account_card = QFrame()
        account_card.setObjectName("libraryPanel")
        account = QVBoxLayout(account_card)
        account.setContentsMargins(16, 14, 16, 14)
        status_row = QHBoxLayout()
        account_heading = QLabel("Instagram account")
        account_heading.setObjectName("cardTitle")
        self.account_status = QLabel("Not connected")
        self.account_status.setObjectName("muted")
        status_row.addWidget(account_heading, 1)
        status_row.addWidget(self.account_status)
        account.addLayout(status_row)
        token_note = QLabel(
            "In Meta App Dashboard, open Instagram → API setup with Instagram login and use Generate token for your own account. "
            "Paste the long-lived user token below. POSTLY verifies the professional account and publishing permission, then "
            "stores the token only in Windows Credential Locker. POSTLY never asks for your Instagram password or Meta app secret."
        )
        token_note.setObjectName("muted")
        token_note.setWordWrap(True)
        account.addWidget(token_note)
        token_row = QHBoxLayout()
        self.token_edit = QLineEdit()
        self.token_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.token_edit.setPlaceholderText("Paste the long-lived Instagram user token from Meta App Dashboard")
        self.token_edit.textChanged.connect(self._update_controls)
        self.connect_button = QPushButton("Connect / Verify token")
        self.connect_button.setObjectName("primaryButton")
        self.connect_button.clicked.connect(self._connect_account)
        token_row.addWidget(self.token_edit, 1)
        token_row.addWidget(self.connect_button)
        account.addLayout(token_row)
        actions = QHBoxLayout()
        self.refresh_button = QPushButton("Refresh account status")
        self.refresh_button.clicked.connect(self._refresh_account)
        self.disconnect_button = QPushButton("Disconnect")
        self.disconnect_button.clicked.connect(self._disconnect_account)
        actions.addWidget(self.refresh_button)
        actions.addWidget(self.disconnect_button)
        actions.addStretch(1)
        account.addLayout(actions)
        self.account_detail = QLabel("")
        self.account_detail.setObjectName("muted")
        self.account_detail.setWordWrap(True)
        account.addWidget(self.account_detail)
        layout.addWidget(account_card)

        publish_card = QFrame()
        publish_card.setObjectName("libraryPanel")
        publish = QVBoxLayout(publish_card)
        publish.setContentsMargins(16, 14, 16, 14)
        publish_heading = QLabel("Prepare a Reel")
        publish_heading.setObjectName("cardTitle")
        publish.addWidget(publish_heading)
        form = QFormLayout()
        self.video_combo = QComboBox()
        self.video_combo.currentIndexChanged.connect(self._video_changed)
        self.video_preview = QLabel("Select a library video to preview")
        self.video_preview.setObjectName("assistantPreview")
        self.video_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.video_preview.setFixedSize(260, 150)
        self.video_url_edit = QLineEdit()
        self.video_url_edit.setPlaceholderText("https://your-host.example/video.mp4")
        self.video_url_edit.textChanged.connect(self._update_controls)
        self.caption_edit = QPlainTextEdit()
        self.caption_edit.setPlaceholderText("Caption and hashtags (up to 2,200 characters)")
        self.caption_edit.setMaximumHeight(100)
        form.addRow("Video file", self.video_combo)
        publish.addWidget(self.video_preview, 0, Qt.AlignmentFlag.AlignLeft)
        form.addRow("Public video URL", self.video_url_edit)
        form.addRow("Reel caption", self.caption_edit)
        publish.addLayout(form)
        hosting_note = QLabel(
            "Instagram Login requires a publicly reachable HTTPS video URL. POSTLY does not upload your file to a host. "
            "Configure and use storage you control, then paste the URL for this exact video here. The API asks Instagram to fetch that URL."
        )
        hosting_note.setObjectName("muted")
        hosting_note.setWordWrap(True)
        publish.addWidget(hosting_note)
        reel_note = QLabel(
            "Current Reel checks: MP4/MOV, H.264/HEVC, 3 seconds–15 minutes, up to 300 MB and 1,920 pixels wide. "
            "Meta recommends 9:16. Instagram makes the final eligibility decision."
        )
        reel_note.setObjectName("muted")
        reel_note.setWordWrap(True)
        publish.addWidget(reel_note)
        action_row = QHBoxLayout()
        self.publish_button = QPushButton("Publish Reel")
        self.publish_button.setObjectName("primaryButton")
        self.publish_button.clicked.connect(self._start_publish)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setEnabled(False)
        self.cancel_button.clicked.connect(self._cancel_publish)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        action_row.addWidget(self.publish_button)
        action_row.addWidget(self.cancel_button)
        action_row.addWidget(self.progress, 1)
        publish.addLayout(action_row)
        self.publish_status = QLabel("Review the video URL and caption before publishing.")
        self.publish_status.setObjectName("muted")
        self.publish_status.setWordWrap(True)
        publish.addWidget(self.publish_status)
        self.published_link = QLabel("")
        self.published_link.setOpenExternalLinks(True)
        self.published_link.setWordWrap(True)
        publish.addWidget(self.published_link)
        layout.addWidget(publish_card)
        layout.addStretch(1)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

    def _restore_settings(self) -> None:
        self.profile = None
        username = self.repository.get_setting("instagram_username", "") or ""
        user_id = self.repository.get_setting("instagram_user_id", "") or ""
        if username and user_id:
            self.account_detail.setText(f"Last verified account: @{username} ({user_id})")

    def _terms_changed(self, accepted: bool) -> None:
        if accepted:
            self.repository.set_setting("instagram_terms_version", TERMS_VERSION)
        else:
            self.repository.delete_setting("instagram_terms_version")
        self._update_controls()

    def _open_terms_link(self, link: str) -> None:
        if link == "postly-terms":
            file_path = Path(__file__).resolve().parents[3] / "TERMS.md"
            if file_path.is_file():
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(file_path)))
            return
        QDesktopServices.openUrl(QUrl(link))

    def _refresh_video_choices(self) -> None:
        selected = self.video_combo.currentData()
        self.video_combo.clear()
        for video in self.repository.videos():
            self.video_combo.addItem(video.name, video.path)
        index = self.video_combo.findData(selected) if selected else 0
        if self.video_combo.count():
            self.video_combo.setCurrentIndex(max(index, 0))

    def _video_changed(self, index: int) -> None:
        if index < 0:
            self.video_preview.setPixmap(QPixmap())
            self.video_preview.setText("Select a library video to preview")
            return
        path = self.video_combo.itemData(index)
        record = next((item for item in self.repository.videos() if item.path == path), None)
        pixmap = QPixmap(record.thumbnail_path) if record and record.thumbnail_path else QPixmap()
        if pixmap.isNull():
            self.video_preview.setPixmap(QPixmap())
            self.video_preview.setText("No thumbnail available")
        else:
            self.video_preview.setText("")
            self.video_preview.setPixmap(pixmap.scaled(
                QSize(250, 140), Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            ))
        if path and not self.caption_edit.toPlainText().strip():
            self.caption_edit.setPlainText(Path(path).stem)

    def _connect_account(self) -> None:
        if not self._require_terms():
            return
        token = self.token_edit.text().strip()
        if not token:
            QMessageBox.information(self, "Instagram", "Paste the long-lived token generated in Meta App Dashboard.")
            return
        self.token_edit.clear()

        def operation(_signals: InstagramWorkerSignals):
            api = InstagramApi(token)
            profile = api.profile()
            if profile.account_type.lower() not in {"business", "media_creator", "creator"}:
                raise RuntimeError(
                    "This account is not eligible for publishing. Switch it to an Instagram Business or Creator account, then generate a new token."
                )
            limit = api.publishing_limit(profile.user_id)
            return token, profile, limit

        self._set_busy(True, "Checking account type and Instagram publishing permission…")
        self._run_worker(operation, self._connected)

    def _connected(self, result) -> None:
        self._worker = None
        self._set_busy(False)
        token, profile, limit = result
        try:
            self.vault.save(token, time.time() + 60 * 24 * 60 * 60)
        except InstagramAuthenticationProblem as exc:
            QMessageBox.warning(self, "Instagram", str(exc))
            return
        self.profile = profile
        self.repository.set_setting("instagram_user_id", profile.user_id)
        self.repository.set_setting("instagram_username", profile.username)
        usage = int(limit.get("quota_usage", 0) or 0)
        maximum = int(limit.get("config", {}).get("quota_total", 50) or 50)
        self.account_status.setText(f"Connected · @{profile.username}")
        self.account_detail.setText(
            f"Eligible professional account: {profile.account_type}. Publishing quota currently used: {usage} of {maximum} containers."
        )
        self._update_controls()
        self.status_message.emit(f"Instagram account @{profile.username} is connected.")

    def _refresh_account(self) -> None:
        def operation(_signals: InstagramWorkerSignals):
            api = InstagramApi(self.vault.token())
            profile = api.profile()
            limit = api.publishing_limit(profile.user_id)
            return profile, limit

        self._set_busy(True, "Refreshing Instagram account status…")
        self._run_worker(operation, self._account_refreshed)

    def _account_refreshed(self, result) -> None:
        self._worker = None
        self._set_busy(False)
        profile, limit = result
        self.profile = profile
        self.repository.set_setting("instagram_user_id", profile.user_id)
        self.repository.set_setting("instagram_username", profile.username)
        used = int(limit.get("quota_usage", 0) or 0)
        maximum = int(limit.get("config", {}).get("quota_total", 50) or 50)
        self.account_status.setText(f"Connected · @{profile.username}")
        self.account_detail.setText(f"{profile.account_type}; publishing quota used: {used} of {maximum} containers.")
        self._update_controls()

    def _disconnect_account(self) -> None:
        answer = QMessageBox.question(
            self, "Disconnect Instagram",
            "Remove the saved Instagram access token from Windows Credential Locker?",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self.vault.clear()
        except InstagramAuthenticationProblem as exc:
            QMessageBox.warning(self, "Instagram", str(exc))
            return
        self.profile = None
        self.repository.delete_setting("instagram_user_id")
        self.repository.delete_setting("instagram_username")
        self.account_status.setText("Disconnected")
        self.account_detail.clear()
        self._update_controls()
        self.status_message.emit("Instagram disconnected from POSTLY.")

    def prepare_upload(self, task: PublishTask) -> None:
        index = self.video_combo.findData(task.video.path)
        if index < 0:
            self._refresh_video_choices()
            index = self.video_combo.findData(task.video.path)
        if index < 0:
            QMessageBox.warning(self, "Video unavailable", "The selected file is not in POSTLY's scanned library.")
            return
        self.video_combo.setCurrentIndex(index)
        caption = task.caption
        if task.hashtags:
            hashtags = " ".join(f"#{tag.lstrip('#')}" for tag in task.hashtags)
            caption = f"{caption.rstrip()} {hashtags}".strip()
        self.caption_edit.setPlainText(caption or Path(task.video.name).stem)
        self.publish_status.setText(
            "Approved Instagram instruction loaded. Add the public HTTPS video URL, review the caption, then publish."
        )

    def prepare_publishing_job(self, job: PublishingJob) -> None:
        current_account = self.repository.get_setting("instagram_user_id", "") or ""
        if current_account and current_account != job.account_id:
            QMessageBox.warning(
                self, "Instagram account mismatch",
                "Reconnect the Instagram account that owns this job before retrying it.",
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
        self.video_url_edit.setText(str(job.metadata.get("video_url", "")))
        self.caption_edit.setPlainText(str(job.metadata.get("caption", "")))
        self.publish_status.setText(
            "Retry details loaded. Check Instagram for the previous result, verify the video URL, and confirm before restarting."
        )

    def _start_publish(self) -> None:
        if not self._require_terms():
            return
        if not self.vault.is_connected():
            QMessageBox.information(self, "Instagram", "Connect an eligible professional account before publishing.")
            return
        path = str(self.video_combo.currentData() or "")
        video_url = self.video_url_edit.text().strip()
        caption = self.caption_edit.toPlainText().strip()
        try:
            validate_reel(path, video_url, caption)
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, "Check Reel details", str(exc))
            return
        answer = QMessageBox.question(
            self, "Publish Instagram Reel",
            f"Publish {Path(path).name} as a Reel on @{self.repository.get_setting('instagram_username', 'Instagram account')}?\n\n"
            f"Instagram will fetch this public URL:\n{video_url}\n\n"
            "Confirm that this URL serves the selected video. POSTLY will send the URL and caption to Meta, but will not upload the local video file to hosting.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        account_id = self.repository.get_setting("instagram_user_id", "") or "connected-instagram-account"
        job_metadata = {"video_url": video_url, "caption": caption}
        job, created = self.repository.create_publishing_job(
            path, Path(path).name, "Instagram", account_id, job_metadata
        )
        if not created and not (job.status == "queued" and job.attempt_count > 0):
            detail = f"This video already has an Instagram job marked {job.status.replace('_', ' ')}."
            if job.published_url:
                detail += f"\n\nPublished link: {job.published_url}"
            detail += "\n\nReview it in Upload Queue / Publishing History before trying again."
            QMessageBox.information(self, "Duplicate publishing prevented", detail)
            return
        if not self.repository.begin_publishing_attempt(job.job_id, job_metadata):
            QMessageBox.warning(self, "Upload Queue", "This job is not ready to start. Refresh the queue and review its status.")
            return
        self._cancel_event = threading.Event()
        self._active_job_id = job.job_id
        self.controls.register(job.job_id, self._cancel_event, threading.Event(), "Instagram")
        self.progress.setValue(0)
        self.published_link.clear()
        user_id = self.repository.get_setting("instagram_user_id", "") or ""

        def operation(signals: InstagramWorkerSignals):
            token = self.vault.token()
            return publish_reel(
                path, video_url, caption, user_id, token,
                progress=signals.progress.emit,
                cancel_event=self._cancel_event,
                container_created=lambda container: self.repository.update_publishing_job(
                    job.job_id, container_id=container,
                    message="Instagram created a Reel container and is processing the video.",
                ),
                resume_container_id=job.container_id,
            )

        self._set_busy(True, "Starting Instagram Reel publishing…")
        self._run_worker(operation, self._published)

    def _published(self, result: ReelPublishResult) -> None:
        self._worker = None
        if self._active_job_id:
            self.controls.unregister(self._active_job_id)
            self.repository.update_publishing_job(
                self._active_job_id, status="published", progress=100,
                message="Instagram confirmed the Reel is published.",
                platform_job_id=result.media_id, container_id=result.container_id,
                published_url=result.permalink,
            )
            self._active_job_id = None
        self._cancel_event = None
        self._set_busy(False)
        self.progress.setValue(100)
        self.publish_status.setText("Instagram confirmed the Reel was published.")
        if result.permalink:
            self.published_link.setText(f'<a href="{result.permalink}">{result.permalink}</a>')
        else:
            self.published_link.setText(f"Published Reel ID: {result.media_id}")
        self.status_message.emit("Instagram confirmed Reel publication.")

    def _run_worker(self, operation, on_success) -> None:
        worker = InstagramWorker(operation)
        self._worker = worker
        worker.signals.progress.connect(self._progress_update)
        worker.signals.finished.connect(on_success)
        worker.signals.failed.connect(self._worker_failed)
        self.thread_pool.start(worker)

    def _progress_update(self, percent: int, message: str) -> None:
        self.progress.setValue(max(0, min(100, percent)))
        self.publish_status.setText(message)
        if self._active_job_id:
            status = "processing" if "processing" in message.casefold() else "uploading"
            job = self.repository.get_publishing_job(self._active_job_id)
            if job and job.container_id:
                status = "processing"
            self.repository.update_publishing_job(
                self._active_job_id, status=status, progress=percent, message=message
            )

    def _worker_failed(self, message: str) -> None:
        self._worker = None
        if self._active_job_id:
            self.controls.unregister(self._active_job_id)
            self.repository.update_publishing_job(
                self._active_job_id, status="needs_review",
                message="Previous Instagram result is uncertain. Check Instagram before retrying.",
                error_message=message,
            )
            self._active_job_id = None
        self._cancel_event = None
        self._set_busy(False)
        self.publish_status.setText(message)
        self._update_controls()
        QMessageBox.warning(self, "Instagram", message)

    def _cancel_publish(self) -> None:
        if self._cancel_event:
            self._cancel_event.set()
            if self._active_job_id:
                self.repository.update_publishing_job(
                    self._active_job_id, status="cancelling",
                    message="Cancellation requested; POSTLY will verify the job before any retry.",
                )
            self.publish_status.setText("Cancellation requested. Checking the current Instagram step…")

    def _require_terms(self) -> bool:
        if self.terms_check.isChecked():
            return True
        QMessageBox.information(self, "Instagram terms", "Review and accept the Meta terms acknowledgement first.")
        return False

    def _set_busy(self, busy: bool, message: str = "") -> None:
        self._busy = busy
        if message:
            self.publish_status.setText(message)
        self._update_controls()

    def _update_connection_state(self) -> None:
        if self.vault.is_connected():
            self.account_status.setText("Instagram token stored securely")
        else:
            self.account_status.setText("Not connected")

    def _update_controls(self, *_args) -> None:
        busy = self._busy
        self.connect_button.setEnabled(not busy and self.terms_check.isChecked() and bool(self.token_edit.text().strip()))
        self.refresh_button.setEnabled(not busy and self.vault.is_connected())
        self.disconnect_button.setEnabled(not busy and self.vault.is_connected())
        self.publish_button.setEnabled(
            not busy and self.terms_check.isChecked() and self.vault.is_connected()
            and self.video_combo.count() > 0 and bool(self.video_url_edit.text().strip())
        )
        self.cancel_button.setEnabled(busy and self._cancel_event is not None)
        self.token_edit.setEnabled(not busy)
        self.setup_button.setEnabled(not busy)
        self.login_docs_button.setEnabled(not busy)

