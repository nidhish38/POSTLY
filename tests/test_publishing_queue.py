from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PySide6.QtWidgets import QApplication, QTabWidget

from postly.library.repository import LibraryRepository
from postly.publishing.controls import PublishingControlRegistry
from postly.ui.main_window import MainWindow
from postly.ui.publishing_jobs_page import PublishingJobsPage


class PublishingQueueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_jobs_persist_separately_per_platform_and_block_duplicates(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            db_path = Path(temporary) / "postly.sqlite3"
            repository = LibraryRepository(db_path)
            yt_job, created = repository.create_publishing_job(
                r"C:\videos\clip.mp4", "clip.mp4", "YouTube", "channel-1",
                {"title": "Clip", "privacy": "Unlisted"},
            )
            self.assertTrue(created)
            duplicate, created_again = repository.create_publishing_job(
                r"C:\VIDEOS\clip.mp4", "clip.mp4", "YouTube", "channel-1",
                {"title": "Different title", "privacy": "Public"},
            )
            self.assertFalse(created_again)
            self.assertEqual(duplicate.job_id, yt_job.job_id)
            ig_job, ig_created = repository.create_publishing_job(
                r"C:\videos\clip.mp4", "clip.mp4", "Instagram", "ig-1",
                {"caption": "caption", "video_url": "https://host/clip.mp4"},
            )
            self.assertTrue(ig_created)
            self.assertNotEqual(ig_job.job_id, yt_job.job_id)

            self.assertTrue(repository.begin_publishing_attempt(yt_job.job_id))
            repository.update_publishing_job(
                yt_job.job_id, progress=48, message="Uploading chunk 4"
            )
            reopened = LibraryRepository(db_path)
            restored = reopened.get_publishing_job(yt_job.job_id)
            self.assertEqual(restored.status, "uploading")
            self.assertEqual(restored.progress, 48)
            self.assertEqual(restored.metadata["privacy"], "Unlisted")
            self.assertEqual(len(reopened.list_publishing_jobs()), 2)
            self.assertEqual(len(reopened.publishing_job_events(yt_job.job_id)), 2)

    def test_restart_marks_unconfirmed_jobs_needs_review_instead_of_retrying(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "postly.sqlite3"
            repository = LibraryRepository(path)
            job, _ = repository.create_publishing_job(
                r"C:\videos\clip.mp4", "clip.mp4", "Instagram", "ig-1", {"caption": "x"}
            )
            repository.begin_publishing_attempt(job.job_id)
            repository.update_publishing_job(job.job_id, container_id="container-1")
            restarted = LibraryRepository(path)
            self.assertEqual(restarted.recover_interrupted_publishing_jobs(), 1)
            restored = restarted.get_publishing_job(job.job_id)
            self.assertEqual(restored.status, "needs_review")
            self.assertIn("avoid duplicates", restored.error_message)
            self.assertEqual(restored.container_id, "container-1")
            self.assertTrue(restarted.prepare_publishing_retry(job.job_id))
            self.assertEqual(restarted.get_publishing_job(job.job_id).status, "queued")

    def test_control_registry_only_pauses_youtube_and_cancels_active_jobs(self) -> None:
        controls = PublishingControlRegistry()
        import threading
        cancel, pause = threading.Event(), threading.Event()
        controls.register("yt", cancel, pause, "YouTube")
        self.assertTrue(controls.pause("yt"))
        self.assertTrue(pause.is_set())
        self.assertTrue(controls.resume("yt"))
        self.assertFalse(pause.is_set())
        self.assertTrue(controls.cancel("yt"))
        self.assertTrue(cancel.is_set())
        controls.unregister("yt")
        self.assertFalse(controls.pause("yt"))

    def test_queue_and_history_pages_are_wired_into_main_window(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            window = MainWindow(Path(temporary))
            self.assertIsInstance(window.pages.widget(3), PublishingJobsPage)
            self.assertIsInstance(window.pages.widget(4), PublishingJobsPage)
            self.assertEqual(window.pages.widget(5).tabText(0), "YouTube")
            self.assertIsInstance(window.pages.widget(5), QTabWidget)
            self.assertIs(window.queue_page.repository, window.repository)
            self.assertIsNotNone(window.dashboard_page)
            self.assertIsNotNone(window.settings_page)
            window.close()


if __name__ == "__main__":
    unittest.main()
