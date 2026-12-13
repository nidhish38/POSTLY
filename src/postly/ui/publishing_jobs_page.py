"""Persistent publishing queue and history views."""

from __future__ import annotations

from PySide6.QtCore import QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from postly.library.models import PublishingJob
from postly.library.repository import LibraryRepository
from postly.publishing.controls import PublishingControlRegistry


class PublishingJobsPage(QWidget):
    retry_requested = Signal(object)
    queued_start_requested = Signal(object)
    processing_check_requested = Signal(object)

    def __init__(
        self,
        repository: LibraryRepository,
        controls: PublishingControlRegistry,
        *,
        history: bool = False,
    ) -> None:
        super().__init__()
        self.repository = repository
        self.controls = controls
        self.history = history
        self.jobs: list[PublishingJob] = []
        self._build_ui()
        self.refresh()
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(36, 28, 36, 30)
        root.setSpacing(14)
        eyebrow = QLabel("POSTLY  /  HISTORY" if self.history else "POSTLY  /  QUEUE")
        eyebrow.setObjectName("eyebrow")
        title = QLabel("Publishing History" if self.history else "Upload Queue")
        title.setObjectName("pageTitle")
        intro = QLabel(
            "Platform results remain separate. POSTLY reports success only after that platform confirms publication."
            if self.history else
            "Watch each platform job, pause a YouTube transfer at chunk boundaries, or review a failed or interrupted attempt before retrying."
        )
        intro.setObjectName("muted")
        intro.setWordWrap(True)
        root.addWidget(eyebrow)
        root.addWidget(title)
        root.addWidget(intro)

        card = QFrame()
        card.setObjectName("libraryPanel")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 14, 14, 14)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Video", "Platform", "Status", "Progress", "Updated"])
        self.table.setObjectName("reviewTable")
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(0, 270)
        self.table.setColumnWidth(1, 120)
        self.table.setColumnWidth(2, 150)
        self.table.setColumnWidth(3, 100)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        layout.addWidget(self.table, 1)

        self.detail = QLabel("Select a publishing job to view its status and messages.")
        self.detail.setObjectName("assistantFeedback")
        self.detail.setWordWrap(True)
        layout.addWidget(self.detail)
        buttons = QHBoxLayout()
        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.clicked.connect(self.refresh)
        buttons.addWidget(self.refresh_button)
        buttons.addStretch(1)
        self.pause_button = QPushButton("Pause YouTube")
        self.pause_button.clicked.connect(self._pause)
        self.resume_button = QPushButton("Resume")
        self.resume_button.clicked.connect(self._resume)
        self.cancel_button = QPushButton("Cancel pending / active")
        self.cancel_button.clicked.connect(self._cancel)
        self.retry_button = QPushButton("Review / Retry")
        self.retry_button.setObjectName("primaryButton")
        self.retry_button.clicked.connect(self._retry)
        self.check_button = QPushButton("Check YouTube processing")
        self.check_button.clicked.connect(self._check_processing)
        self.open_button = QPushButton("Open published link")
        self.open_button.clicked.connect(self._open_link)
        for button in (
            self.pause_button, self.resume_button, self.cancel_button,
            self.retry_button, self.check_button, self.open_button,
        ):
            buttons.addWidget(button)
        layout.addLayout(buttons)
        root.addWidget(card, 1)

    def refresh(self) -> None:
        old_id = self._selected_job().job_id if self._selected_job() else None
        self.jobs = self.repository.list_publishing_jobs(history=self.history)
        self.table.setRowCount(len(self.jobs))
        for row, job in enumerate(self.jobs):
            values = (
                job.video_name, job.platform, job.status.replace("_", " ").title(),
                f"{job.progress}%", job.updated_at,
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column == 0:
                    item.setToolTip(job.video_path)
                    item.setData(1001, job.job_id)
                self.table.setItem(row, column, item)
        self.table.resizeRowsToContents()
        selected = next((i for i, job in enumerate(self.jobs) if job.job_id == old_id), -1)
        if selected >= 0:
            self.table.selectRow(selected)
        elif self.jobs:
            self.table.selectRow(0)
        else:
            self.detail.setText(
                "No publishing history yet." if self.history else
                "No jobs in the queue. Review and start a platform upload from Connected Accounts."
            )
        self._selection_changed()

    def _selected_job(self) -> PublishingJob | None:
        selected = self.table.selectionModel().selectedRows()
        if not selected:
            return None
        row = selected[0].row()
        return self.jobs[row] if 0 <= row < len(self.jobs) else None

    def _selection_changed(self) -> None:
        job = self._selected_job()
        if job is None:
            for button in self._action_buttons():
                button.setEnabled(False)
            return
        detail_parts = [
            f"{job.video_path}",
            f"{job.stage_message or 'No status message.'}",
        ]
        if job.platform_job_id:
            detail_parts.append(f"Platform ID: {job.platform_job_id}")
        if job.container_id:
            detail_parts.append(f"Instagram container ID: {job.container_id}")
        if job.published_url:
            detail_parts.append(f"Link: {job.published_url}")
        if job.error_message:
            detail_parts.append(f"Error: {job.error_message}")
        events = self.repository.publishing_job_events(job.job_id)
        if events:
            detail_parts.append("Recent job history:")
            detail_parts.extend(f"{timestamp} · {status}: {message}" for status, message, timestamp in events[-5:])
        self.detail.setText("\n".join(detail_parts))
        self.pause_button.setEnabled(job.platform == "YouTube" and job.status == "uploading")
        can_resume = job.platform == "YouTube" and job.status == "paused"
        queued_retry = job.status == "queued" and job.attempt_count > 0
        self.resume_button.setEnabled(can_resume or queued_retry)
        self.resume_button.setText("Review / Start" if queued_retry else "Resume")
        self.cancel_button.setEnabled(job.status in {"queued", "uploading", "paused", "cancelling"})
        self.retry_button.setEnabled(job.status in {"failed", "cancelled", "needs_review"})
        can_check_youtube = job.platform == "YouTube" and job.status == "processing" and bool(job.platform_job_id)
        can_check_instagram = job.platform == "Instagram" and job.status == "needs_review" and bool(job.container_id)
        self.check_button.setEnabled(can_check_youtube or can_check_instagram)
        self.check_button.setText("Check Instagram container" if can_check_instagram else "Check YouTube processing")
        self.open_button.setEnabled(bool(job.published_url))
        if self.history:
            self.pause_button.setEnabled(False)
            self.resume_button.setEnabled(False)
            self.cancel_button.setEnabled(False)

    def _action_buttons(self):
        return (
            self.pause_button, self.resume_button, self.cancel_button,
            self.retry_button, self.check_button, self.open_button,
        )

    def _pause(self) -> None:
        job = self._selected_job()
        if job and self.controls.pause(job.job_id):
            self.repository.update_publishing_job(job.job_id, status="paused", message="Paused at a YouTube upload chunk boundary.")
            self.refresh()

    def _resume(self) -> None:
        job = self._selected_job()
        if job and job.status == "queued" and job.attempt_count > 0:
            self.queued_start_requested.emit(job)
            return
        if job and self.controls.resume(job.job_id):
            self.repository.update_publishing_job(job.job_id, status="uploading", message="YouTube upload resumed.")
            self.refresh()

    def _cancel(self) -> None:
        job = self._selected_job()
        if not job:
            return
        if job.status == "queued":
            self.repository.update_publishing_job(
                job.job_id, status="cancelled", message="Pending publishing job cancelled before starting."
            )
        elif self.controls.cancel(job.job_id):
            self.repository.update_publishing_job(
                job.job_id, status="cancelling", message="Cancellation requested. Checking the current platform step."
            )
        else:
            QMessageBox.information(
                self, "Publishing", "This job is no longer active. Refresh the queue and review its status."
            )
        self.refresh()

    def _retry(self) -> None:
        job = self._selected_job()
        if not job:
            return
        answer = QMessageBox.warning(
            self, "Review before retrying",
            f"Check {job.platform} for {job.video_name} before retrying. The previous request may have reached the platform; retrying could create a duplicate.\n\nPrepare the details for review?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        if self.repository.prepare_publishing_retry(job.job_id):
            prepared = self.repository.get_publishing_job(job.job_id)
            if prepared:
                self.retry_requested.emit(prepared)
            self.refresh()

    def _check_processing(self) -> None:
        job = self._selected_job()
        if job:
            self.processing_check_requested.emit(job)

    def _open_link(self) -> None:
        job = self._selected_job()
        if job and job.published_url:
            QDesktopServices.openUrl(QUrl(job.published_url))

