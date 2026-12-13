from __future__ import annotations

import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

import av
from PIL import Image
from PySide6.QtWidgets import QApplication, QLabel

from postly.library.repository import LibraryRepository
from postly.library.scanner import FolderScanTask
from postly.ui.assistant_page import AssistantPage
from postly.ui.main_window import MainWindow
from postly.ui.video_library_page import VideoLibraryPage


def make_test_video(path: Path) -> None:
    """Encode a tiny local MP4 fixture; this does not contact a platform."""
    output = av.open(str(path), mode="w")
    stream = output.add_stream("mpeg4", rate=2)
    stream.codec_context.width = 64
    stream.codec_context.height = 48
    stream.codec_context.pix_fmt = "yuv420p"
    for frame_index in range(2):
        image = Image.new("RGB", (64, 48), (80 + frame_index * 20, 50, 120))
        frame = av.VideoFrame.from_image(image)
        frame.pts = frame_index
        frame.time_base = Fraction(1, 2)
        for packet in stream.encode(frame):
            output.mux(packet)
    for packet in stream.encode():
        output.mux(packet)
    output.close()


class Phase2LibraryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_scan_metadata_thumbnail_and_database_persistence(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            folder = root / "videos"
            folder.mkdir()
            video_path = folder / "sample.mp4"
            make_test_video(video_path)

            captured: list[tuple[str, object]] = []
            task = FolderScanTask(str(folder), root / "cache")
            task.signals.completed.connect(lambda scanned, records: captured.append((scanned, records)))
            task.run()

            self.assertEqual(len(captured), 1)
            scanned_folder, records = captured[0]
            self.assertEqual(scanned_folder, str(folder))
            self.assertEqual(len(records), 1)
            record = records[0]
            self.assertEqual((record.width, record.height), (64, 48))
            self.assertGreater(record.size_bytes, 0)
            self.assertIsNotNone(record.duration_seconds)
            self.assertTrue(Path(record.thumbnail_path).is_file())

            repository = LibraryRepository(root / "postly.sqlite3")
            repository.add_folder(str(folder))
            repository.save_scan(str(folder), records)
            reopened_repository = LibraryRepository(root / "postly.sqlite3")
            persisted = reopened_repository.videos(str(folder))
            self.assertEqual(len(persisted), 1)
            self.assertEqual(persisted[0].path, str(video_path))
            self.assertEqual(reopened_repository.folders(), [str(folder)])
            page = VideoLibraryPage(reopened_repository)
            page._load_videos(str(folder))
            thumbnail_cell = page.video_table.cellWidget(0, 0)
            self.assertIsInstance(thumbnail_cell, QLabel)
            self.assertIsNotNone(thumbnail_cell.pixmap())
            self.assertFalse(thumbnail_cell.pixmap().isNull())
            reopened_repository.remove_folder(str(folder))
            self.assertTrue(video_path.is_file(), "Removing a folder must leave source videos untouched")
            self.assertEqual(reopened_repository.videos(), [])

    def test_main_window_builds_with_library_page_and_local_database(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            window = MainWindow(Path(temporary))
            self.assertEqual(window.windowTitle().split(" — ")[0], "POSTLY")
            self.assertEqual(window.pages.count(), 7)
            self.assertTrue((Path(temporary) / "postly.sqlite3").is_file())
            self.assertIsInstance(window.pages.widget(2), AssistantPage)
            window.close()


if __name__ == "__main__":
    unittest.main()
