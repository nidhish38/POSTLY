"""Video library page with folder registration, scanning, and preview."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QStandardPaths, QSize, Qt, QUrl, QThreadPool, QTimer, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (
    QFileDialog, QFrame, QHBoxLayout, QLabel, QListWidget, QMessageBox,
    QPushButton, QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout,
    QWidget, QCheckBox,
)
from PySide6.QtGui import QPixmap

from postly.library.models import VideoRecord
from postly.library.repository import LibraryRepository
from postly.library.scanner import FolderScanTask


class VideoLibraryPage(QWidget):
    status_message = Signal(str)

    def __init__(self, repository: LibraryRepository) -> None:
        super().__init__()
        self.repository = repository
        self.thread_pool = QThreadPool.globalInstance()
        self.thumbnail_dir = Path(
            QStandardPaths.writableLocation(QStandardPaths.StandardLocation.CacheLocation)
        ) / "thumbnails"
        self.pending: set[str] = set()
        self.current_records: list[VideoRecord] = []
        self.monitor_timer = QTimer(self)
        self.monitor_timer.setInterval(120_000)
        self.monitor_timer.timeout.connect(self._scan_folders)
        self._build_ui()
        self.monitor_check.setChecked(
            self.repository.get_setting("monitor_folders", "false") == "true"
        )
        self._load_folders()
        self._load_videos()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(36, 28, 36, 30)
        root.setSpacing(14)

        heading_row = QHBoxLayout()
        titles = QVBoxLayout()
        eyebrow = QLabel("POSTLY  /  LIBRARY")
        eyebrow.setObjectName("eyebrow")
        heading = QLabel("Video Library")
        heading.setObjectName("pageTitle")
        self.summary = QLabel("Add a folder to discover your videos.")
        self.summary.setObjectName("muted")
        titles.addWidget(eyebrow)
        titles.addWidget(heading)
        titles.addWidget(self.summary)
        heading_row.addLayout(titles, 1)

        self.add_button = QPushButton("Add folder")
        self.add_button.setObjectName("primaryButton")
        self.remove_button = QPushButton("Remove")
        self.scan_button = QPushButton("Scan folders")
        for button in (self.add_button, self.remove_button, self.scan_button):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            heading_row.addWidget(button)
        self.add_button.clicked.connect(self._add_folder)
        self.remove_button.clicked.connect(self._remove_folder)
        self.scan_button.clicked.connect(self._scan_folders)
        self.monitor_check = QCheckBox("Monitor every 2 min")
        self.monitor_check.setToolTip(
            "Periodically discover files in registered folders. This only scans; it never uploads."
        )
        self.monitor_check.toggled.connect(self._set_monitoring)
        heading_row.addWidget(self.monitor_check)
        root.addLayout(heading_row)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        folders_panel = QFrame()
        folders_panel.setObjectName("libraryPanel")
        folders_layout = QVBoxLayout(folders_panel)
        folders_layout.setContentsMargins(14, 14, 14, 14)
        folders_title = QLabel("Selected folders")
        folders_title.setObjectName("cardTitle")
        self.folders_list = QListWidget()
        self.folders_list.setObjectName("folderList")
        self.folders_list.currentTextChanged.connect(self._load_videos)
        folders_layout.addWidget(folders_title)
        folders_layout.addWidget(self.folders_list, 1)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(12)
        self.video_table = QTableWidget(0, 8)
        self.video_table.setHorizontalHeaderLabels(
            ["Thumbnail", "Video", "Size", "Duration", "Resolution", "Format", "Modified", "Library status"]
        )
        self.video_table.setObjectName("videoTable")
        self.video_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.video_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.video_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.video_table.setAlternatingRowColors(True)
        self.video_table.verticalHeader().hide()
        self.video_table.verticalHeader().setDefaultSectionSize(70)
        self.video_table.horizontalHeader().setStretchLastSection(False)
        for column, width in enumerate((124, 280, 86, 86, 100, 76, 126, 126)):
            self.video_table.setColumnWidth(column, width)
        self.video_table.itemSelectionChanged.connect(self._selection_changed)

        preview_panel = QFrame()
        preview_panel.setObjectName("libraryPanel")
        preview_layout = QVBoxLayout(preview_panel)
        preview_layout.setContentsMargins(14, 12, 14, 12)
        preview_header = QHBoxLayout()
        self.preview_title = QLabel("Video preview")
        self.preview_title.setObjectName("cardTitle")
        self.play_button = QPushButton("Play")
        self.play_button.setEnabled(False)
        self.play_button.clicked.connect(self._toggle_play)
        preview_header.addWidget(self.preview_title, 1)
        preview_header.addWidget(self.play_button)
        self.video_widget = QVideoWidget()
        self.video_widget.setMinimumHeight(165)
        self.video_widget.setMaximumHeight(260)
        self.video_widget.setObjectName("videoPreview")
        self.preview_message = QLabel("Select a video to preview it.")
        self.preview_message.setObjectName("muted")
        self.preview_message.setWordWrap(True)
        preview_layout.addLayout(preview_header)
        preview_layout.addWidget(self.video_widget)
        preview_layout.addWidget(self.preview_message)

        self.player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.audio_output.setVolume(0.5)
        self.player.setAudioOutput(self.audio_output)
        self.player.setVideoOutput(self.video_widget)
        self.player.errorOccurred.connect(self._preview_error)
        self.player.playbackStateChanged.connect(self._playback_state_changed)
        right_layout.addWidget(self.video_table, 1)
        right_layout.addWidget(preview_panel)

        splitter.addWidget(folders_panel)
        splitter.addWidget(right)
        splitter.setSizes([220, 760])
        root.addWidget(splitter, 1)
        self.progress = QLabel("")
        self.progress.setObjectName("muted")
        root.addWidget(self.progress)

    def _load_folders(self) -> None:
        selected = self.folders_list.currentItem().text() if self.folders_list.currentItem() else ""
        self.folders_list.clear()
        for folder in self.repository.folders():
            self.folders_list.addItem(folder)
        registered = self.repository.folders()
        preferred = self.repository.get_setting("default_video_folder", "") or ""
        requested = selected if selected in registered else preferred
        matches = self.folders_list.findItems(requested, Qt.MatchFlag.MatchExactly) if requested else []
        if matches:
            self.folders_list.setCurrentItem(matches[0])
        self._update_summary()

    def _load_videos(self, folder: str = "") -> None:
        selected_folder = folder or None
        records = self.repository.videos(selected_folder)
        self.current_records = records
        self.video_table.setRowCount(len(records))
        for row, record in enumerate(records):
            values = (
                "",
                record.name,
                _format_size(record.size_bytes),
                _format_duration(record.duration_seconds),
                f"{record.width} × {record.height}" if record.width and record.height else "—",
                record.format_name,
                datetime.fromtimestamp(record.modified_at).strftime("%Y-%m-%d %H:%M"),
                "Metadata incomplete" if record.scan_error else "Discovered",
            )
            thumbnail = QLabel()
            thumbnail.setObjectName("thumbnailCell")
            thumbnail.setAlignment(Qt.AlignmentFlag.AlignCenter)
            thumbnail.setFixedSize(116, 66)
            pixmap = QPixmap(record.thumbnail_path) if record.thumbnail_path else QPixmap()
            if not pixmap.isNull():
                thumbnail.setPixmap(
                    pixmap.scaled(
                        QSize(108, 60), Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
            else:
                thumbnail.setText("No thumbnail")
                thumbnail.setToolTip(record.scan_error or "Rescan this folder to try again.")
            self.video_table.setCellWidget(row, 0, thumbnail)
            for column, value in enumerate(values[1:], start=1):
                item = QTableWidgetItem(value)
                if column == 1:
                    item.setToolTip(record.path)
                elif column == 7 and record.scan_error:
                    item.setToolTip(record.scan_error)
                self.video_table.setItem(row, column, item)
        self.video_table.resizeColumnsToContents()
        self._update_summary()

    def _add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select a video folder")
        if not folder:
            return
        normalized = str(Path(folder).resolve())
        self.repository.add_folder(normalized)
        self._load_folders()
        matches = self.folders_list.findItems(normalized, Qt.MatchFlag.MatchExactly)
        if matches:
            self.folders_list.setCurrentItem(matches[0])
        self.status_message.emit(f"Added folder: {normalized}")

    def _remove_folder(self) -> None:
        item = self.folders_list.currentItem()
        if item is None:
            self._message("Select a folder to remove from the library.")
            return
        folder = item.text()
        answer = QMessageBox.question(
            self, "Remove folder", "Remove this folder and its library records from POSTLY?\n\n"
            f"{folder}\n\nYour original files will not be changed."
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.player.stop()
        self.repository.remove_folder(folder)
        self._load_folders()
        self._load_videos()
        self.status_message.emit("Folder removed from POSTLY; source files were left untouched.")

    def _scan_folders(self) -> None:
        folders = self.repository.folders()
        if not folders:
            self._message("Add one or more folders before scanning.")
            return
        started = 0
        for folder in folders:
            if folder in self.pending:
                continue
            if not Path(folder).is_dir():
                self.progress.setText(f"Folder is unavailable: {folder}")
                continue
            task = FolderScanTask(folder, self.thumbnail_dir)
            task.signals.progress.connect(lambda text, f=folder: self.progress.setText(f"{f}: {text}"))
            task.signals.completed.connect(self._scan_completed)
            task.signals.failed.connect(self._scan_failed)
            self.pending.add(folder)
            self.thread_pool.start(task)
            started += 1
        if started:
            self.progress.setText(f"Scanning {started} folder(s)…")

    def _scan_completed(self, folder: str, records: list[VideoRecord]) -> None:
        self.pending.discard(folder)
        if folder not in self.repository.folders():
            return
        self.repository.save_scan(folder, records)
        self._load_videos(self.folders_list.currentItem().text() if self.folders_list.currentItem() else "")
        self.progress.setText(f"Found {len(records)} video file(s) in {folder}")
        self.status_message.emit(f"Scan complete: {len(records)} video file(s) found.")

    def _scan_failed(self, folder: str, error: str) -> None:
        self.pending.discard(folder)
        self.progress.setText(f"Could not scan {folder}: {error}")
        self.status_message.emit("A folder could not be scanned. See the library message for details.")

    def _selection_changed(self) -> None:
        rows = self.video_table.selectionModel().selectedRows()
        if not rows:
            return
        record = self.current_records[rows[0].row()]
        self.player.stop()
        self.preview_title.setText(record.name)
        if record.scan_error:
            self.preview_message.setText(record.scan_error)
        else:
            self.preview_message.setText(record.path)
        self.player.setSource(QUrl.fromLocalFile(record.path))
        self.play_button.setEnabled(True)
        self.play_button.setText("Play")

    def _toggle_play(self) -> None:
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
            self.play_button.setText("Play")
        else:
            self.player.play()
            self.play_button.setText("Pause")

    def _preview_error(self, _error: QMediaPlayer.Error, description: str) -> None:
        self.preview_message.setText(
            "Windows could not preview this file with the installed media codecs. "
            "The library record is still available. " + (description or "")
        )
        self.play_button.setEnabled(False)

    def _playback_state_changed(self, state: QMediaPlayer.PlaybackState) -> None:
        self.play_button.setText(
            "Pause" if state == QMediaPlayer.PlaybackState.PlayingState else "Play"
        )

    def _set_monitoring(self, enabled: bool) -> None:
        self.repository.set_setting("monitor_folders", "true" if enabled else "false")
        if enabled:
            self.monitor_timer.start()
            self.progress.setText("Folder monitoring is on. New files are discovered, never uploaded automatically.")
            if self.repository.folders():
                self._scan_folders()
        else:
            self.monitor_timer.stop()
            self.progress.setText("Folder monitoring is off.")

    def _update_summary(self) -> None:
        self.summary.setText(
            f"{len(self.repository.folders())} folder(s) · "
            f"{len(self.repository.videos())} discovered video(s)"
        )

    def _message(self, text: str) -> None:
        QMessageBox.information(self, "Video Library", text)


def _format_size(byte_count: int) -> str:
    size = float(byte_count)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def _format_duration(seconds: float | None) -> str:
    if seconds is None:
        return "Unavailable"
    total = int(seconds)
    hours, remainder = divmod(total, 3600)
    minutes, seconds_part = divmod(remainder, 60)
    return f"{hours}:{minutes:02}:{seconds_part:02}" if hours else f"{minutes}:{seconds_part:02}"
