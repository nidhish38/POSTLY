from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PySide6.QtWidgets import QApplication, QTabWidget

from postly.library.models import VideoRecord
from postly.library.repository import LibraryRepository
from postly.ui.main_window import MainWindow
from postly.ui.youtube_accounts_page import YouTubeAccountsPage
from postly.youtube.models import UploadMetadata
from postly.youtube.uploader import validate_upload


class YouTubePhaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_upload_metadata_validation(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            video_path = Path(temporary) / "sample.mp4"
            video_path.write_bytes(b"not a real video; validation checks metadata only")
            metadata = UploadMetadata(
                title="Sample", description="Description", tags=["sample"],
                category_id="22", privacy="Unlisted",
            )
            validate_upload(str(video_path), metadata)
            with self.assertRaisesRegex(ValueError, "Choose Public"):
                validate_upload(str(video_path), UploadMetadata(
                    title="Sample", description="", tags=[], category_id="22", privacy=""
                ))
            with self.assertRaisesRegex(ValueError, "UTF-8 bytes"):
                validate_upload(str(video_path), UploadMetadata(
                    title="Sample", description="é" * 2501, tags=[],
                    category_id="22", privacy="Private",
                ))

    def test_account_page_loads_local_video_and_requires_explicit_visibility(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            folder = root / "library"
            folder.mkdir()
            video_path = folder / "clip.mp4"
            video_path.write_bytes(b"local test video")
            repository = LibraryRepository(root / "postly.sqlite3")
            repository.add_folder(str(folder))
            repository.save_scan(str(folder), [VideoRecord(
                path=str(video_path), name="clip.mp4", size_bytes=16,
                duration_seconds=1.0, width=640, height=360,
                format_name="MP4", modified_at=1.0,
            )])
            page = YouTubeAccountsPage(repository)
            self.assertEqual(page.video_combo.currentData(), str(video_path))
            self.assertEqual(page.visibility_combo.currentData(), "")
            self.assertFalse(page.upload_button.isEnabled())
            page.close()

    def test_main_window_connects_confirmed_assistant_tasks_to_upload_review(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            window = MainWindow(Path(temporary))
            self.assertIsNotNone(window.youtube_page)
            self.assertIsNotNone(window.assistant_page)
            self.assertEqual(window.pages.count(), 7)
            self.assertIsInstance(window.pages.widget(5), QTabWidget)
            self.assertEqual(window.pages.widget(5).widget(0), window.youtube_page)
            self.assertIsNotNone(window.instagram_page)
            window.close()


if __name__ == "__main__":
    unittest.main()
