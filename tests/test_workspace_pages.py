from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PySide6.QtWidgets import QApplication

from postly.library.repository import LibraryRepository
from postly.ui.main_window import MainWindow
from postly.ui.video_library_page import VideoLibraryPage


class WorkspacePageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_settings_persist_theme_privacy_default_folder_and_retry_limit(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            window = MainWindow(Path(temporary))
            self.assertIsNotNone(window.dashboard_page.logo_label.pixmap())
            self.assertFalse(window.dashboard_page.logo_label.pixmap().isNull())
            repository = window.repository
            repository.add_folder(r"C:\Videos")
            window.settings_page.refresh()
            settings = window.settings_page

            settings.theme_combo.setCurrentIndex(settings.theme_combo.findData("light"))
            settings.privacy_combo.setCurrentIndex(settings.privacy_combo.findData("Private"))
            settings.folder_combo.setCurrentIndex(settings.folder_combo.findData(r"C:\Videos"))
            settings.retry_spin.setValue(6)

            self.assertEqual(repository.get_setting("theme"), "light")
            self.assertEqual(repository.get_setting("youtube_default_privacy"), "Private")
            self.assertEqual(repository.get_setting("default_video_folder"), r"C:\Videos")
            self.assertEqual(repository.get_setting("upload_retry_limit"), "6")
            self.assertIn("background-color: #f6f3fb", window.styleSheet())
            window.close()

    def test_default_folder_is_selected_in_library(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            repository = LibraryRepository(Path(temporary) / "postly.sqlite3")
            repository.add_folder(r"C:\Videos")
            repository.set_setting("default_video_folder", r"C:\Videos")
            page = VideoLibraryPage(repository)
            self.assertEqual(page.folders_list.currentItem().text(), r"C:\Videos")
            page.close()

    def test_dashboard_reports_saved_publishing_statuses(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            window = MainWindow(Path(temporary))
            repository = window.repository
            published, _ = repository.create_publishing_job(
                r"C:\Videos\finished.mp4", "finished.mp4", "YouTube", "channel-1", {}
            )
            repository.update_publishing_job(
                published.job_id, status="published", progress=100,
                platform_job_id="video-id", published_url="https://youtube.com/watch?v=video-id",
            )
            repository.create_publishing_job(
                r"C:\Videos\waiting.mp4", "waiting.mp4", "Instagram", "ig-1", {}
            )
            window.dashboard_page.refresh()
            self.assertEqual(window.dashboard_page.metric_labels["published"].text(), "1")
            self.assertEqual(window.dashboard_page.metric_labels["waiting"].text(), "1")
            self.assertIn("finished.mp4", window.dashboard_page.recent.text())
            window.close()


if __name__ == "__main__":
    unittest.main()
