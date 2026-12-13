from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from PySide6.QtWidgets import QApplication, QTabWidget

from postly.instagram.client import InstagramApi, InstagramApiProblem
from postly.instagram.publisher import validate_reel
from postly.library.models import VideoRecord
from postly.library.repository import LibraryRepository
from postly.ui.instagram_accounts_page import InstagramAccountsPage
from postly.ui.main_window import MainWindow


class _Response:
    def __init__(self, payload: dict, status_code: int = 200) -> None:
        self.payload = payload
        self.status_code = status_code
        self.ok = 200 <= status_code < 300

    def json(self):
        return self.payload


class InstagramPhaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_professional_profile_check_uses_official_me_fields(self) -> None:
        session = Mock()
        session.headers = {}
        session.request.return_value = _Response({
            "data": [{"user_id": "ig-123", "username": "creator", "account_type": "Media_Creator"}]
        })
        profile = InstagramApi("temporary-token", session=session).profile()
        self.assertEqual((profile.user_id, profile.username, profile.account_type), (
            "ig-123", "creator", "Media_Creator"
        ))
        self.assertTrue(session.headers["Authorization"].startswith("Bearer "))
        self.assertIn("/me", session.request.call_args.args[1])

    def test_meta_permission_error_is_sanitized(self) -> None:
        session = Mock()
        session.headers = {}
        session.request.return_value = _Response({"error": {"code": 200}}, 403)
        with self.assertRaisesRegex(InstagramApiProblem, "denied access"):
            InstagramApi("temporary-token", session=session).profile()

    def test_reel_validation_requires_public_https_video_url(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            video = Path(temporary) / "clip.mp4"
            video.write_bytes(b"metadata validation stops before decoding")
            with self.assertRaisesRegex(ValueError, "publicly reachable HTTPS"):
                validate_reel(str(video), "http://127.0.0.1/clip.mp4", "caption")
            with self.assertRaisesRegex(ValueError, "publicly reachable HTTPS"):
                validate_reel(str(video), "https://localhost/clip.mp4", "caption")

    def test_reel_validation_accepts_documented_mp4_constraints(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            video = Path(temporary) / "clip.mp4"
            video.write_bytes(b"fixture")
            stream = SimpleNamespace(
                type="video",
                codec_context=SimpleNamespace(name="h264", width=1080, height=1920, pix_fmt="yuv420p"),
                average_rate=30,
                duration=None,
                time_base=None,
            )
            media = Mock()
            media.streams = [stream]
            media.duration = 10 * 1_000_000
            media.__enter__ = Mock(return_value=media)
            media.__exit__ = Mock(return_value=False)
            with unittest.mock.patch("postly.instagram.publisher.av.open", return_value=media):
                validate_reel(str(video), "https://cdn.example/clip.mp4", "caption #reel")

    def test_approved_assistant_instagram_task_opens_reel_review_form(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            folder = root / "videos"
            folder.mkdir()
            video_path = folder / "clip.mp4"
            video_path.write_bytes(b"mocked video fixture")
            window = MainWindow(root / "app")
            repository = window.repository
            repository.add_folder(str(folder))
            repository.save_scan(str(folder), [VideoRecord(
                path=str(video_path), name="clip.mp4", size_bytes=20,
                duration_seconds=12.0, width=1080, height=1920,
                format_name="MP4", modified_at=1.0,
            )])
            assistant = window.assistant_page
            assistant.command_input.setPlainText(
                'Upload clip.mp4 to Instagram with caption "Weekend trip" #travel'
            )
            assistant._analyze()
            self.assertTrue(assistant.plan.ready_for_review, assistant.plan.questions)
            assistant._confirm_plan()
            self.assertTrue(assistant.send_to_instagram_button.isEnabled())
            assistant.send_to_instagram_button.click()
            self.assertEqual(window.pages.currentIndex(), 5)
            tabs = window.pages.currentWidget()
            self.assertIsInstance(tabs, QTabWidget)
            self.assertEqual(tabs.currentWidget(), window.instagram_page)
            self.assertEqual(window.instagram_page.video_combo.currentData(), str(video_path))
            self.assertIn("#travel", window.instagram_page.caption_edit.toPlainText())
            self.assertEqual(window.instagram_page.video_url_edit.text(), "")
            window.close()

    def test_instagram_account_page_and_main_window_are_ready_without_login(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            repository = LibraryRepository(Path(temporary) / "postly.sqlite3")
            page = InstagramAccountsPage(repository)
            self.assertFalse(page.publish_button.isEnabled())
            self.assertFalse(page.vault.is_connected())
            window = MainWindow(Path(temporary) / "app")
            tabs = window.pages.widget(5)
            self.assertIsInstance(tabs, QTabWidget)
            self.assertEqual(tabs.widget(1), window.instagram_page)
            self.assertEqual(tabs.tabText(1), "Instagram Reels")
            page.close()
            window.close()


if __name__ == "__main__":
    unittest.main()
