"""Main POSTLY window and initial navigation shell."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtCore import QStandardPaths
from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from postly.library.repository import LibraryRepository
from postly.ui.assistant_page import AssistantPage
from postly.ui.video_library_page import VideoLibraryPage
from postly.ui.youtube_accounts_page import YouTubeAccountsPage
from postly.ui.instagram_accounts_page import InstagramAccountsPage
from postly.ui.publishing_jobs_page import PublishingJobsPage
from postly.ui.workspace_pages import DashboardPage, SettingsPage
from postly.publishing.controls import PublishingControlRegistry
from postly.ui.youtube_worker import YouTubeWorker
from postly.youtube.client import YouTubeApi
from postly.instagram.client import InstagramApi


PAGES = (
    ("Dashboard", "Overview"),
    ("Video Library", "Your video library"),
    ("AI Assistant", "Publishing assistant"),
    ("Upload Queue", "Publishing queue"),
    ("Publishing History", "Publishing history"),
    ("Connected Accounts", "Connected accounts"),
    ("Settings", "Application settings"),
)


class MainWindow(QMainWindow):
    """Responsive, dark application shell for POSTLY."""

    def __init__(self, data_directory: Path | None = None) -> None:
        super().__init__()
        self.setWindowTitle("POSTLY — Publish Smarter. Post Everywhere.")
        self.resize(1180, 760)
        self.setMinimumSize(760, 520)
        if data_directory is None:
            data_directory = Path(
                QStandardPaths.writableLocation(
                    QStandardPaths.StandardLocation.AppLocalDataLocation
                )
            )
        self.repository = LibraryRepository(data_directory / "postly.sqlite3")
        self.apply_theme(self.repository.get_setting("theme", "dark") or "dark")
        self.repository.recover_interrupted_publishing_jobs()
        self.publishing_controls = PublishingControlRegistry()
        self.youtube_page: YouTubeAccountsPage | None = None
        self.instagram_page: InstagramAccountsPage | None = None
        self.assistant_page: AssistantPage | None = None
        self.queue_page: PublishingJobsPage | None = None
        self.history_page: PublishingJobsPage | None = None
        self.dashboard_page: DashboardPage | None = None
        self.settings_page: SettingsPage | None = None
        self.library_page: VideoLibraryPage | None = None
        self._processing_workers: dict[str, YouTubeWorker] = {}

        root = QWidget()
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.sidebar = self._create_sidebar()
        self.pages = QStackedWidget()
        for name, subtitle in PAGES:
            if name == "Dashboard":
                self.dashboard_page = DashboardPage(self.repository)
                self.dashboard_page.navigate_requested.connect(self._select_page)
                self.pages.addWidget(self.dashboard_page)
            elif name == "Video Library":
                library_page = VideoLibraryPage(self.repository)
                self.library_page = library_page
                library_page.status_message.connect(self.statusBar().showMessage)
                self.pages.addWidget(library_page)
            elif name == "AI Assistant":
                assistant_page = AssistantPage(self.repository)
                self.assistant_page = assistant_page
                assistant_page.status_message.connect(self.statusBar().showMessage)
                self.pages.addWidget(assistant_page)
            elif name == "Upload Queue":
                self.queue_page = PublishingJobsPage(
                    self.repository, self.publishing_controls, history=False
                )
                self.pages.addWidget(self.queue_page)
            elif name == "Publishing History":
                self.history_page = PublishingJobsPage(
                    self.repository, self.publishing_controls, history=True
                )
                self.pages.addWidget(self.history_page)
            elif name == "Connected Accounts":
                self.youtube_page = YouTubeAccountsPage(self.repository, self.publishing_controls)
                self.instagram_page = InstagramAccountsPage(self.repository, self.publishing_controls)
                self.youtube_page.status_message.connect(self.statusBar().showMessage)
                self.instagram_page.status_message.connect(self.statusBar().showMessage)
                account_tabs = QTabWidget()
                account_tabs.addTab(self.youtube_page, "YouTube")
                account_tabs.addTab(self.instagram_page, "Instagram Reels")
                account_tabs.setObjectName("accountTabs")
                self.pages.addWidget(account_tabs)
            elif name == "Settings":
                self.settings_page = SettingsPage(self.repository)
                self.settings_page.theme_changed.connect(self.apply_theme)
                if self.library_page:
                    self.settings_page.monitoring_changed.connect(
                        lambda enabled: self.library_page.monitor_check.setChecked(enabled)
                    )
                self.pages.addWidget(self.settings_page)
            else:
                self.pages.addWidget(self._create_page(name, subtitle))

        if self.assistant_page and self.youtube_page:
            self.assistant_page.youtube_upload_requested.connect(self._prepare_youtube_upload)
        if self.assistant_page and self.instagram_page:
            self.assistant_page.instagram_upload_requested.connect(self._prepare_instagram_upload)
        for jobs_page in (self.queue_page, self.history_page):
            if jobs_page:
                jobs_page.retry_requested.connect(self._prepare_publishing_job)
                jobs_page.queued_start_requested.connect(self._prepare_publishing_job)
                jobs_page.processing_check_requested.connect(self._check_publishing_job)

        layout.addWidget(self.sidebar)
        layout.addWidget(self.pages, 1)
        self.setCentralWidget(root)
        self.statusBar().showMessage("Ready")
        self._select_page(0)

    def _create_sidebar(self) -> QWidget:
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(238)
        column = QVBoxLayout(sidebar)
        column.setContentsMargins(18, 24, 18, 20)
        column.setSpacing(8)

        brand = QLabel("POSTLY")
        brand.setObjectName("brand")
        column.addWidget(brand)
        tagline = QLabel("Publish Smarter.\nPost Everywhere.")
        tagline.setObjectName("tagline")
        column.addWidget(tagline)
        column.addSpacing(24)

        self.nav_buttons: list[QPushButton] = []
        for index, (name, _subtitle) in enumerate(PAGES):
            button = QPushButton(name)
            button.setObjectName("navButton")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda checked=False, i=index: self._select_page(i))
            column.addWidget(button)
            self.nav_buttons.append(button)

        column.addStretch(1)
        version = QLabel("Publish Smarter. Post Everywhere.")
        version.setObjectName("muted")
        column.addWidget(version)
        return sidebar

    @staticmethod
    def _create_page(title: str, subtitle: str) -> QWidget:
        page = QWidget()
        column = QVBoxLayout(page)
        column.setContentsMargins(40, 34, 40, 40)
        column.setSpacing(14)

        eyebrow = QLabel("POSTLY  /  WORKSPACE")
        eyebrow.setObjectName("eyebrow")
        heading = QLabel(title)
        heading.setObjectName("pageTitle")
        description = QLabel(subtitle)
        description.setObjectName("muted")

        card = QFrame()
        card.setObjectName("welcomeCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(24, 22, 24, 22)
        card_layout.setSpacing(10)
        card_title = QLabel("Your publishing workspace starts here")
        card_title.setObjectName("cardTitle")
        message = QLabel(
            "This workspace is being built in phases. The video library is available now; "
            "other features will appear as their phases are completed."
        )
        message.setObjectName("bodyText")
        message.setWordWrap(True)
        card_layout.addWidget(card_title)
        card_layout.addWidget(message)

        column.addWidget(eyebrow)
        column.addWidget(heading)
        column.addWidget(description)
        column.addSpacing(12)
        column.addWidget(card)
        column.addStretch(1)
        return page

    def _select_page(self, index: int) -> None:
        self.pages.setCurrentIndex(index)
        if self.settings_page and index == PAGES.index(("Settings", "Application settings")):
            self.settings_page.refresh()
        if self.dashboard_page and index == PAGES.index(("Dashboard", "Overview")):
            self.dashboard_page.refresh()
        for button_index, button in enumerate(self.nav_buttons):
            button.setChecked(button_index == index)

    def apply_theme(self, theme: str) -> None:
        self.setStyleSheet(_LIGHT_THEME if theme == "light" else _DARK_THEME)

    def _prepare_youtube_upload(self, task) -> None:
        if not self.youtube_page:
            return
        self.youtube_page.prepare_upload(task)
        self._select_page(PAGES.index(("Connected Accounts", "Connected accounts")))

    def _prepare_instagram_upload(self, task) -> None:
        if not self.instagram_page:
            return
        self.instagram_page.prepare_upload(task)
        self._select_page(PAGES.index(("Connected Accounts", "Connected accounts")))
        account_tabs = self.pages.currentWidget()
        if isinstance(account_tabs, QTabWidget):
            account_tabs.setCurrentWidget(self.instagram_page)

    def _prepare_publishing_job(self, job) -> None:
        account_tabs = self.pages.widget(PAGES.index(("Connected Accounts", "Connected accounts")))
        if not isinstance(account_tabs, QTabWidget):
            return
        if job.platform == "YouTube" and self.youtube_page:
            self.youtube_page.prepare_publishing_job(job)
            account_tabs.setCurrentWidget(self.youtube_page)
        elif job.platform == "Instagram" and self.instagram_page:
            self.instagram_page.prepare_publishing_job(job)
            account_tabs.setCurrentWidget(self.instagram_page)
        self._select_page(PAGES.index(("Connected Accounts", "Connected accounts")))

    def _check_publishing_job(self, job) -> None:
        if job.job_id in self._processing_workers:
            return

        def operation(_signals):
            if job.platform == "YouTube":
                if not self.youtube_page or not job.platform_job_id:
                    raise RuntimeError("The stored YouTube video ID is missing.")
                status, reason = YouTubeApi(self.youtube_page.vault).processing_status(job.platform_job_id)
                return {"platform": "YouTube", "status": status, "reason": reason}
            if job.platform == "Instagram":
                if not self.instagram_page or not job.container_id:
                    raise RuntimeError("The stored Instagram container ID is missing.")
                token = self.instagram_page.vault.token()
                status = InstagramApi(token).container_status(job.container_id)
                return {"platform": "Instagram", "status": status, "reason": ""}
            raise RuntimeError("This platform cannot be checked here.")

        worker = YouTubeWorker(operation)
        self._processing_workers[job.job_id] = worker
        worker.signals.finished.connect(lambda result, job_id=job.job_id: self._processing_check_finished(job_id, result))
        worker.signals.failed.connect(lambda message, job_id=job.job_id: self._processing_check_failed(job_id, message))
        QThreadPool.globalInstance().start(worker)

    def _processing_check_finished(self, job_id: str, result: dict) -> None:
        self._processing_workers.pop(job_id, None)
        status = result["status"]
        platform = result["platform"]
        if status == "succeeded" or status == "PUBLISHED":
            job = self.repository.get_publishing_job(job_id)
            self.repository.update_publishing_job(
                job_id, status="published", progress=100,
                message=f"{platform} confirmed publication/processing.",
                platform_job_id=job.platform_job_id if job else None,
            )
        elif status in {"failed", "terminated", "ERROR", "EXPIRED"}:
            self.repository.update_publishing_job(
                job_id, status="failed", message=f"{platform} reported a processing failure.",
                error_message=result.get("reason") or f"Processing status: {status}",
            )
        elif platform == "Instagram":
            self.repository.update_publishing_job(
                job_id, status="needs_review",
                message=f"Instagram container status is {status}; no publish confirmation was received. Review before retrying.",
            )
        else:
            self.repository.update_publishing_job(
                job_id, status="processing", message=f"{platform} is still processing ({status})."
            )
        self.statusBar().showMessage(f"Checked publishing status: {status}.")

    def _processing_check_failed(self, job_id: str, message: str) -> None:
        self._processing_workers.pop(job_id, None)
        self.repository.update_publishing_job(
            job_id, message="Could not refresh the platform processing status.", error_message=message
        )
        self.statusBar().showMessage("Could not refresh publishing status. Check the selected platform account.")


_DARK_THEME = """
QMainWindow, QWidget {
    background-color: #0e0c13;
    color: #f3effb;
    font-family: "Segoe UI";
    font-size: 14px;
}
#sidebar { background-color: #14111c; border-right: 1px solid #292333; }
#brand { color: #ffffff; font-size: 25px; font-weight: 800; letter-spacing: 2px; }
#tagline { color: #aaa2b9; font-size: 12px; line-height: 1.3; }
#navButton {
    text-align: left; padding: 11px 12px; border: 0; border-radius: 8px;
    color: #bcb5c9; background: transparent;
}
#navButton:hover { background: #211b2c; color: #ffffff; }
#navButton:checked { background: #382458; color: #ffffff; font-weight: 600; }
#muted { color: #938ba1; }
#eyebrow { color: #a888e8; font-size: 11px; font-weight: 700; letter-spacing: 1.4px; }
#pageTitle { color: #ffffff; font-size: 30px; font-weight: 700; }
#welcomeCard { background: #17131f; border: 1px solid #2d2638; border-radius: 14px; }
#cardTitle { color: #f7f3ff; font-size: 17px; font-weight: 650; }
#bodyText { color: #b6afc2; font-size: 14px; }
#metricValue { color: #ffffff; font-size: 25px; font-weight: 750; }
#primaryButton { background: #7546bb; color: white; border: 0; border-radius: 8px; padding: 9px 14px; font-weight: 600; }
#primaryButton:hover { background: #8859cf; }
QPushButton { background: #211b2c; color: #ddd6e8; border: 1px solid #342c41; border-radius: 7px; padding: 8px 12px; }
QPushButton:hover { background: #30243f; color: white; }
QPushButton:disabled { color: #746d7d; }
#libraryPanel { background: #17131f; border: 1px solid #2d2638; border-radius: 12px; }
#folderList, #videoTable { background: #14111c; alternate-background-color: #191520; border: 1px solid #2d2638; border-radius: 8px; gridline-color: #292333; }
#videoTable::item { padding: 4px; }
#videoTable::item:selected { background: #382458; color: #ffffff; }
#thumbnailCell { background: #09080d; border-radius: 5px; color: #938ba1; }
#commandInput { background: #14111c; border: 1px solid #342c41; border-radius: 8px; padding: 9px; }
#assistantFeedback { background: #201a2a; border: 1px solid #342c41; border-radius: 8px; padding: 10px; color: #ddd6e8; }
#reviewTable { background: #14111c; alternate-background-color: #191520; border: 1px solid #2d2638; border-radius: 8px; gridline-color: #292333; }
#reviewTable::item:selected { background: #382458; color: #ffffff; }
#assistantPreview { background: #09080d; border: 1px solid #342c41; border-radius: 7px; color: #938ba1; }
QComboBox, QLineEdit, QPlainTextEdit { selection-background-color: #7546bb; }
QHeaderView::section { background: #211b2c; color: #bcb5c9; border: 0; padding: 8px; }
#accountTabs::pane { border: 1px solid #2d2638; border-radius: 10px; top: -1px; }
QTabBar::tab { background: #17131f; color: #aaa2b9; padding: 10px 16px; border: 1px solid #2d2638; border-top-left-radius: 7px; border-top-right-radius: 7px; }
QTabBar::tab:selected { background: #382458; color: #ffffff; }
#videoPreview { background: #08070a; border-radius: 8px; }
QStatusBar { color: #aaa2b9; background: #14111c; }
"""

_LIGHT_THEME = """
QMainWindow, QWidget { background-color: #f6f3fb; color: #211b2c; font-family: "Segoe UI"; font-size: 14px; }
#sidebar { background-color: #ffffff; border-right: 1px solid #ded7e8; }
#brand { color: #241a32; font-size: 25px; font-weight: 800; letter-spacing: 2px; }
#tagline, #muted { color: #655d70; }
#navButton { text-align: left; padding: 11px 12px; border: 0; border-radius: 8px; color: #51485e; background: transparent; }
#navButton:hover { background: #eee8f6; color: #241a32; }
#navButton:checked { background: #e2d5f5; color: #382458; font-weight: 600; }
#pageTitle { color: #211b2c; font-size: 30px; font-weight: 700; }
#welcomeCard, #libraryPanel { background: #ffffff; border: 1px solid #ded7e8; border-radius: 12px; }
#cardTitle, #metricValue { color: #211b2c; font-size: 18px; font-weight: 650; }
#bodyText { color: #51485e; }
#primaryButton { background: #7546bb; color: white; border: 0; border-radius: 8px; padding: 9px 14px; font-weight: 600; }
QPushButton { background: #eee8f6; color: #342a42; border: 1px solid #d9cfe5; border-radius: 7px; padding: 8px 12px; }
QPushButton:disabled { color: #8b8491; }
#folderList, #videoTable, #reviewTable { background: #ffffff; alternate-background-color: #f5f2f8; border: 1px solid #ded7e8; border-radius: 8px; gridline-color: #ded7e8; }
#videoTable::item:selected, #reviewTable::item:selected { background: #e2d5f5; color: #211b2c; }
#assistantFeedback { background: #f0eaf8; border: 1px solid #ded7e8; border-radius: 8px; padding: 10px; color: #342a42; }
#assistantPreview, #videoPreview { background: #201a29; border-radius: 8px; }
QComboBox, QLineEdit, QPlainTextEdit { selection-background-color: #7546bb; background: #ffffff; color: #211b2c; }
QHeaderView::section { background: #eee8f6; color: #342a42; border: 0; padding: 8px; }
QTabBar::tab { background: #eee8f6; color: #51485e; padding: 10px 16px; border: 1px solid #ded7e8; }
QTabBar::tab:selected { background: #e2d5f5; color: #382458; }
QStatusBar { color: #51485e; background: #ffffff; }
"""
