"""Offline command assistant and review-before-confirm workflow."""

from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import Qt, Signal, QSize
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame, QHBoxLayout,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit,
    QPushButton, QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from postly.assistant.models import CommandPlan, PublishTask
from postly.assistant.parser import interpret_command
from postly.library.models import VideoRecord
from postly.library.repository import LibraryRepository


class AssistantPage(QWidget):
    status_message = Signal(str)
    youtube_upload_requested = Signal(object)
    instagram_upload_requested = Signal(object)

    def __init__(self, repository: LibraryRepository) -> None:
        super().__init__()
        self.repository = repository
        self.plan: CommandPlan | None = None
        self.selected_video_paths: set[str] = set()
        self._build_ui()
        self._load_scopes()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(36, 28, 36, 30)
        root.setSpacing(14)

        eyebrow = QLabel("POSTLY  /  ASSISTANT")
        eyebrow.setObjectName("eyebrow")
        title = QLabel("Command Assistant")
        title.setObjectName("pageTitle")
        intro = QLabel(
            "Describe what you want to publish. POSTLY interprets commands locally and asks when details are unclear."
        )
        intro.setObjectName("muted")
        intro.setWordWrap(True)
        root.addWidget(eyebrow)
        root.addWidget(title)
        root.addWidget(intro)

        command_card = QFrame()
        command_card.setObjectName("libraryPanel")
        command_layout = QVBoxLayout(command_card)
        command_layout.setContentsMargins(16, 14, 16, 14)
        scope_row = QHBoxLayout()
        scope_label = QLabel("Video scope")
        self.scope_combo = QComboBox()
        self.scope_combo.setMinimumWidth(240)
        self.scope_combo.currentIndexChanged.connect(self._scope_changed)
        scope_row.addWidget(scope_label)
        scope_row.addWidget(self.scope_combo)
        self.choose_videos_button = QPushButton("Choose videos")
        self.choose_videos_button.clicked.connect(self._choose_videos)
        scope_row.addWidget(self.choose_videos_button)
        scope_row.addStretch(1)
        command_layout.addLayout(scope_row)

        self.command_input = QPlainTextEdit()
        self.command_input.setObjectName("commandInput")
        self.command_input.setPlaceholderText(
            'Examples:\n'
            'Upload GTA.mp4 to YouTube.\n'
            'Upload Funny.mp4 to both platforms.\n'
            'Upload all videos in the selected folder to YouTube.\n'
            'Upload Travel.mp4 to Instagram Reels with caption "Weekend getaway" #travel'
        )
        self.command_input.setFixedHeight(116)
        command_layout.addWidget(self.command_input)
        actions = QHBoxLayout()
        self.analyze_button = QPushButton("Review command")
        self.analyze_button.setObjectName("primaryButton")
        self.analyze_button.clicked.connect(self._analyze)
        self.clear_button = QPushButton("Clear")
        self.clear_button.clicked.connect(self._clear_command)
        actions.addStretch(1)
        actions.addWidget(self.clear_button)
        actions.addWidget(self.analyze_button)
        command_layout.addLayout(actions)
        root.addWidget(command_card)

        self.feedback = QLabel("Your publishing plan will appear here for review.")
        self.feedback.setObjectName("assistantFeedback")
        self.feedback.setWordWrap(True)
        root.addWidget(self.feedback)

        review_card = QFrame()
        review_card.setObjectName("libraryPanel")
        review_layout = QVBoxLayout(review_card)
        review_layout.setContentsMargins(16, 14, 16, 14)
        heading = QHBoxLayout()
        heading_label = QLabel("Publishing summary")
        heading_label.setObjectName("cardTitle")
        self.review_state = QLabel("No plan yet")
        self.review_state.setObjectName("muted")
        heading.addWidget(heading_label, 1)
        heading.addWidget(self.review_state)
        review_layout.addLayout(heading)

        edit_target_row = QHBoxLayout()
        edit_target_row.addWidget(QLabel("Instruction to edit"))
        self.instruction_combo = QComboBox()
        self.instruction_combo.setMinimumWidth(280)
        self.instruction_combo.currentIndexChanged.connect(self._instruction_changed)
        edit_target_row.addWidget(self.instruction_combo, 1)
        review_layout.addLayout(edit_target_row)

        content = QSplitter(Qt.Orientation.Vertical)
        self.review_table = QTableWidget(0, 5)
        self.review_table.setHorizontalHeaderLabels(
            ["Video", "Destination", "Visibility", "Title / caption", "Details"]
        )
        self.review_table.setObjectName("reviewTable")
        self.review_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.review_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.review_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.review_table.setWordWrap(True)
        self.review_table.verticalHeader().hide()
        self.review_table.verticalHeader().setDefaultSectionSize(58)
        self.review_table.horizontalHeader().setStretchLastSection(True)
        for column, width in enumerate((190, 110, 110, 240, 260)):
            self.review_table.setColumnWidth(column, width)
        self.review_table.itemSelectionChanged.connect(self._show_selected_preview)
        content.addWidget(self.review_table)

        preview_row = QWidget()
        preview_layout = QHBoxLayout(preview_row)
        preview_layout.setContentsMargins(0, 6, 0, 0)
        self.preview_image = QLabel("Select a plan item to preview its video")
        self.preview_image.setObjectName("assistantPreview")
        self.preview_image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_image.setFixedSize(220, 124)
        self.preview_details = QLabel("")
        self.preview_details.setObjectName("muted")
        self.preview_details.setWordWrap(True)
        preview_layout.addWidget(self.preview_image)
        preview_layout.addWidget(self.preview_details, 1)
        content.addWidget(preview_row)
        content.setSizes([300, 140])
        review_layout.addWidget(content, 1)

        buttons = QHBoxLayout()
        self.edit_button = QPushButton("Edit details")
        self.edit_button.setEnabled(False)
        self.edit_button.clicked.connect(self._edit_selected)
        self.cancel_plan_button = QPushButton("Cancel plan")
        self.cancel_plan_button.setEnabled(False)
        self.cancel_plan_button.clicked.connect(self._cancel_plan)
        self.confirm_button = QPushButton("Confirm plan")
        self.confirm_button.setObjectName("primaryButton")
        self.confirm_button.setEnabled(False)
        self.confirm_button.clicked.connect(self._confirm_plan)
        self.send_to_youtube_button = QPushButton("Review YouTube upload")
        self.send_to_youtube_button.setEnabled(False)
        self.send_to_youtube_button.clicked.connect(self._send_to_youtube)
        self.send_to_instagram_button = QPushButton("Review Instagram Reel")
        self.send_to_instagram_button.setEnabled(False)
        self.send_to_instagram_button.clicked.connect(self._send_to_instagram)
        buttons.addWidget(self.edit_button)
        buttons.addWidget(self.cancel_plan_button)
        buttons.addWidget(self.send_to_youtube_button)
        buttons.addWidget(self.send_to_instagram_button)
        buttons.addStretch(1)
        buttons.addWidget(self.confirm_button)
        review_layout.addLayout(buttons)
        root.addWidget(review_card, 1)

    def _load_scopes(self) -> None:
        self.scope_combo.blockSignals(True)
        self.scope_combo.clear()
        self.scope_combo.addItem("All library videos", None)
        for folder in self.repository.folders():
            self.scope_combo.addItem(folder, folder)
        self.scope_combo.blockSignals(False)

    def _scope_changed(self, _index: int) -> None:
        self._load_scopes_preserving_selection()
        available = {video.path for video in self.repository.videos(self.scope_combo.currentData())}
        self.selected_video_paths.intersection_update(available)
        self._update_selection_button()

    def _choose_videos(self) -> None:
        videos = self.repository.videos(self.scope_combo.currentData())
        if not videos:
            QMessageBox.information(self, "Choose videos", "There are no scanned videos in this scope yet.")
            return
        dialog = _VideoSelectionDialog(videos, self.selected_video_paths, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.selected_video_paths = dialog.selected_paths()
            self._update_selection_button()

    def _update_selection_button(self) -> None:
        count = len(self.selected_video_paths)
        self.choose_videos_button.setText("Choose videos" if not count else f"Choose videos ({count})")

    def _load_scopes_preserving_selection(self) -> None:
        # Folder registrations can change while the assistant remains open.
        current = self.scope_combo.currentData()
        folders = self.repository.folders()
        present = [self.scope_combo.itemData(i) for i in range(self.scope_combo.count())]
        if set(present[1:]) == set(folders):
            return
        self.scope_combo.blockSignals(True)
        self.scope_combo.clear()
        self.scope_combo.addItem("All library videos", None)
        for folder in folders:
            self.scope_combo.addItem(folder, folder)
        index = self.scope_combo.findData(current)
        self.scope_combo.setCurrentIndex(max(index, 0))
        self.scope_combo.blockSignals(False)

    def _analyze(self) -> None:
        self._load_scopes_preserving_selection()
        command = self.command_input.toPlainText()
        folder_matches = self._folder_matches(command)
        if len(folder_matches) > 1:
            self.plan = CommandPlan(
                command=command.strip(),
                questions=[
                    "That folder name matches more than one registered folder. Choose one in Video scope."
                ],
            )
            self._render_plan()
            return
        folder = folder_matches[0] if folder_matches else self.scope_combo.currentData()
        if folder_matches:
            index = self.scope_combo.findData(folder)
            if index >= 0:
                self.scope_combo.setCurrentIndex(index)
        videos = self.repository.videos(folder)
        selected_videos = [
            video for video in videos if video.path in self.selected_video_paths
        ]
        self.plan = interpret_command(
            command, videos, selected_folder=folder,
            selected_videos=selected_videos,
        )
        self.plan.approved = False
        self._render_plan()

    def _folder_matches(self, command: str) -> list[str]:
        folders = self.repository.folders()
        full_path_matches = [
            folder for folder in folders
            if re.search(re.escape(folder), command, re.IGNORECASE)
        ]
        if full_path_matches:
            longest = max(len(folder) for folder in full_path_matches)
            return [folder for folder in full_path_matches if len(folder) == longest]

        matches: list[str] = []
        for folder in folders:
            base = Path(folder).name
            named_folder_match = bool(
                base and re.search(
                    rf"\b(?:in|from)\s+(?:the\s+)?{re.escape(base)}(?:\s+folder)?\b"
                    rf"|\bfolder\s+{re.escape(base)}\b",
                    command,
                    re.IGNORECASE,
                )
            )
            if named_folder_match:
                matches.append(folder)
        return matches

    def _render_plan(self) -> None:
        if self.plan is None:
            self.review_table.setRowCount(0)
            self.instruction_combo.clear()
            self.feedback.setText("Your publishing plan will appear here for review.")
            self.review_state.setText("No plan yet")
            self.edit_button.setEnabled(False)
            self.cancel_plan_button.setEnabled(False)
            self.confirm_button.setEnabled(False)
            self.send_to_youtube_button.setEnabled(False)
            self.send_to_instagram_button.setEnabled(False)
            return

        self.review_table.setRowCount(len(self.plan.tasks))
        self.instruction_combo.blockSignals(True)
        self.instruction_combo.clear()
        for row, task in enumerate(self.plan.tasks):
            self.instruction_combo.addItem(
                f"{row + 1}. {task.video.name} — {task.platform}", row
            )
            visibility = task.visibility or ("Not specified" if task.platform == "YouTube" else "Reel")
            metadata = task.title if task.platform == "YouTube" else task.caption
            if not metadata:
                metadata = "Filename title" if task.platform == "YouTube" else "No caption"
            if task.platform == "YouTube":
                detail_parts = []
                if task.description:
                    detail_parts.append(f"Description: {task.description}")
                if task.tags:
                    detail_parts.append(f"Tags: {', '.join(task.tags)}")
            else:
                detail_parts = [f"Hashtags: {' '.join(f'#{tag}' for tag in task.hashtags)}"] if task.hashtags else []
            details = "\n".join(detail_parts) or "None"
            values = (task.video.name, task.platform, visibility, metadata, details)
            for column, value in enumerate(values):
                cell = QTableWidgetItem(value)
                if column == 0:
                    cell.setToolTip(task.video.path)
                if column in (3, 4):
                    cell.setToolTip(value)
                self.review_table.setItem(row, column, cell)
        self.instruction_combo.setCurrentIndex(0 if self.plan.tasks else -1)
        self.instruction_combo.blockSignals(False)
        if self.plan.tasks:
            self.review_table.selectRow(0)
        self.review_table.resizeRowsToContents()
        if self.plan.questions:
            self.feedback.setText("I need one more detail:\n• " + "\n• ".join(self.plan.questions))
            self.review_state.setText("Clarification needed")
        elif self.plan.approved:
            self.feedback.setText(
                "Plan confirmed locally. Select a YouTube or Instagram item and review it in Connected Accounts before starting its upload."
            )
            self.review_state.setText("Plan confirmed")
        else:
            count = len(self.plan.tasks)
            self.feedback.setText(
                f"Ready to review {count} publishing instruction(s). An approved YouTube item must still be reviewed and confirmed in Connected Accounts before it is sent."
            )
            self.review_state.setText("Ready for review")

        has_plan = bool(self.plan.tasks)
        self.edit_button.setEnabled(has_plan and not self.plan.approved)
        self.cancel_plan_button.setEnabled(has_plan or bool(self.plan.questions))
        self.confirm_button.setEnabled(self.plan.ready_for_review and not self.plan.approved)
        self._update_youtube_action()
        self._show_selected_preview()

    def _show_selected_preview(self) -> None:
        if self.plan is None or not self.plan.tasks:
            self.preview_image.setPixmap(QPixmap())
            self.preview_image.setText("Select a plan item to preview its video")
            self.preview_details.setText("")
            return
        rows = self.review_table.selectionModel().selectedRows()
        row = rows[0].row() if rows else 0
        if self.instruction_combo.currentIndex() != row:
            self.instruction_combo.blockSignals(True)
            self.instruction_combo.setCurrentIndex(row)
            self.instruction_combo.blockSignals(False)
        task = self.plan.tasks[row]
        self._update_youtube_action()
        self.preview_image.setText("")
        pixmap = QPixmap(task.video.thumbnail_path) if task.video.thumbnail_path else QPixmap()
        if pixmap.isNull():
            self.preview_image.setPixmap(QPixmap())
            self.preview_image.setText("No thumbnail")
        else:
            self.preview_image.setPixmap(
                pixmap.scaled(
                    QSize(212, 116), Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
        self.preview_details.setText(task.video.path)

    def _edit_selected(self) -> None:
        if self.plan is None or not self.plan.tasks:
            return
        rows = self.review_table.selectionModel().selectedRows()
        row = self.instruction_combo.currentIndex()
        if row < 0:
            row = rows[0].row() if rows else 0
        task = self.plan.tasks[row]
        dialog = _TaskDetailsDialog(task, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            dialog.apply_to(task)
            self.plan.approved = False
            self._render_plan()
            self.instruction_combo.setCurrentIndex(row)
            self.review_table.selectRow(row)

    def _instruction_changed(self, index: int) -> None:
        if 0 <= index < self.review_table.rowCount():
            self.review_table.selectRow(index)

    def _confirm_plan(self) -> None:
        if self.plan is None or not self.plan.ready_for_review:
            return
        self.plan.approved = True
        self._render_plan()
        self.status_message.emit("Publishing plan confirmed locally.")

    def _update_youtube_action(self) -> None:
        selected = self.instruction_combo.currentIndex()
        ready = bool(self.plan and self.plan.approved and 0 <= selected < len(self.plan.tasks))
        platform = self.plan.tasks[selected].platform if ready else ""
        self.send_to_youtube_button.setEnabled(ready and platform == "YouTube")
        self.send_to_instagram_button.setEnabled(ready and platform == "Instagram")

    def _send_to_youtube(self) -> None:
        if not self.plan or not self.plan.approved:
            return
        index = self.instruction_combo.currentIndex()
        if 0 <= index < len(self.plan.tasks):
            task = self.plan.tasks[index]
            if task.platform == "YouTube":
                self.youtube_upload_requested.emit(task)

    def _send_to_instagram(self) -> None:
        if not self.plan or not self.plan.approved:
            return
        index = self.instruction_combo.currentIndex()
        if 0 <= index < len(self.plan.tasks):
            task = self.plan.tasks[index]
            if task.platform == "Instagram":
                self.instagram_upload_requested.emit(task)

    def _cancel_plan(self) -> None:
        self.plan = None
        self._render_plan()
        self.status_message.emit("Publishing plan cleared.")

    def _clear_command(self) -> None:
        self.command_input.clear()
        self._cancel_plan()


class _TaskDetailsDialog(QDialog):
    def __init__(self, task: PublishTask, parent: QWidget) -> None:
        super().__init__(parent)
        self.task = task
        self.setWindowTitle(f"Edit {task.video.name}")
        self.setMinimumWidth(480)
        form = QFormLayout(self)
        form.setContentsMargins(22, 20, 22, 20)
        self.title_edit = QLineEdit(task.title)
        self.description_edit = QPlainTextEdit(task.description)
        self.caption_edit = QPlainTextEdit(task.caption)
        self.hashtags_edit = QPlainTextEdit(" ".join(f"#{tag}" for tag in task.hashtags))
        self.hashtags_edit.setPlaceholderText("Example: #travel #reels #weekend")
        self.hashtags_edit.setMaximumHeight(76)
        self.tags_edit = QLineEdit(", ".join(task.tags))
        self.visibility_edit = QComboBox()
        self.visibility_edit.addItems(["Not specified", "Public", "Private", "Unlisted"])
        if task.visibility:
            self.visibility_edit.setCurrentText(task.visibility)
        form.addRow(QLabel(f"{task.platform} · {task.video.name}"), QLabel(""))
        if task.platform == "YouTube":
            form.addRow("Title", self.title_edit)
            form.addRow("Description", self.description_edit)
            form.addRow("Tags", self.tags_edit)
            form.addRow("Visibility", self.visibility_edit)
        else:
            form.addRow("Reels caption", self.caption_edit)
            form.addRow("Hashtags", self.hashtags_edit)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def apply_to(self, task: PublishTask) -> None:
        if task.platform == "YouTube":
            task.title = self.title_edit.text().strip()
            task.description = self.description_edit.toPlainText().strip()
            task.tags = [tag.strip() for tag in self.tags_edit.text().split(",") if tag.strip()]
            choice = self.visibility_edit.currentText()
            task.visibility = None if choice == "Not specified" else choice
        else:
            task.caption = self.caption_edit.toPlainText().strip()
            task.hashtags = list(
                dict.fromkeys(
                    re.findall(r"#?([\w]+)", self.hashtags_edit.toPlainText(), re.UNICODE)
                )
            )


class _VideoSelectionDialog(QDialog):
    def __init__(
        self, videos: list[VideoRecord], selected_paths: set[str], parent: QWidget
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Choose videos")
        self.setMinimumSize(520, 420)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Check the exact videos that phrases like 'these two videos' refer to."))
        self.video_list = QListWidget()
        for video in videos:
            item = QListWidgetItem(video.name)
            item.setToolTip(video.path)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(
                Qt.CheckState.Checked if video.path in selected_paths else Qt.CheckState.Unchecked
            )
            self.video_list.addItem(item)
        layout.addWidget(self.video_list, 1)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def selected_paths(self) -> set[str]:
        return {
            self.video_list.item(index).toolTip()
            for index in range(self.video_list.count())
            if self.video_list.item(index).checkState() == Qt.CheckState.Checked
        }
