from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QDialog
from PySide6.QtWidgets import QApplication

from postly.assistant.models import PublishTask
from postly.library.models import VideoRecord
from postly.library.repository import LibraryRepository
from postly.ui.assistant_page import AssistantPage, _TaskDetailsDialog


class AssistantPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_review_and_confirm_stays_local_without_uploading(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            folder = root / "library"
            folder.mkdir()
            repository = LibraryRepository(root / "postly.sqlite3")
            repository.add_folder(str(folder))
            video = VideoRecord(
                path=str(folder / "clip.mp4"), name="clip.mp4", size_bytes=2048,
                duration_seconds=15.0, width=1920, height=1080, format_name="MP4",
                modified_at=1.0,
            )
            repository.save_scan(str(folder), [video])

            page = AssistantPage(repository)
            page.scope_combo.setCurrentIndex(1)
            page.command_input.setPlainText('Upload clip.mp4 to YouTube as Unlisted')
            page._analyze()

            self.assertTrue(page.plan.ready_for_review)
            self.assertEqual(page.review_table.rowCount(), 1)
            self.assertTrue(page.confirm_button.isEnabled())
            page._confirm_plan()
            self.assertTrue(page.plan.approved)
            self.assertIn("confirmed locally", page.feedback.text().lower())
            self.assertTrue(page.send_to_youtube_button.isEnabled())

            page.command_input.setPlainText(
                "Upload all videos in the library folder to Instagram"
            )
            page._analyze()
            self.assertTrue(page.plan.ready_for_review, page.plan.questions)
            self.assertEqual(page.plan.tasks[0].video.name, "clip.mp4")
            self.assertEqual(page.plan.tasks[0].platform, "Instagram")

            page.command_input.setPlainText("Upload clip.mp4 to both platforms")
            page._analyze()
            self.assertEqual(page.instruction_combo.count(), 2)
            page.instruction_combo.setCurrentIndex(1)
            self.assertEqual(page.review_table.selectionModel().selectedRows()[0].row(), 1)
            with patch("postly.ui.assistant_page._TaskDetailsDialog") as dialog_type:
                dialog_type.return_value.exec.return_value = QDialog.DialogCode.Accepted
                page._edit_selected()
                dialog_type.assert_called_once_with(page.plan.tasks[1], page)

    def test_instagram_hashtag_editor_accepts_and_saves_multiple_tags(self) -> None:
        video = VideoRecord(
            path=r"C:\videos\clip.mp4", name="clip.mp4", size_bytes=1000,
            duration_seconds=10.0, width=1280, height=720, format_name="MP4",
            modified_at=1.0,
        )
        task = PublishTask(video=video, platform="Instagram")
        dialog = _TaskDetailsDialog(task, None)
        dialog.hashtags_edit.setPlainText("#travel #reels\n#weekend")
        dialog.apply_to(task)
        self.assertEqual(task.hashtags, ["travel", "reels", "weekend"])
        dialog.close()


if __name__ == "__main__":
    unittest.main()
