"""Qt worker wrapper for OAuth, YouTube metadata, and uploads."""

from __future__ import annotations

import logging
from collections.abc import Callable

from PySide6.QtCore import QObject, QRunnable, Signal

from postly.youtube.auth import AuthenticationProblem
from postly.youtube.uploader import UploadCancelled

logger = logging.getLogger(__name__)


class WorkerSignals(QObject):
    progress = Signal(int, str)
    finished = Signal(object)
    failed = Signal(str)


class YouTubeWorker(QRunnable):
    def __init__(self, operation: Callable[[WorkerSignals], object]) -> None:
        super().__init__()
        self.operation = operation
        self.signals = WorkerSignals()

    def run(self) -> None:
        try:
            self.signals.finished.emit(self.operation(self.signals))
        except (AuthenticationProblem, UploadCancelled, ValueError, RuntimeError) as exc:
            self.signals.failed.emit(str(exc))
        except Exception as exc:
            logger.error("YouTube background operation failed (%s)", type(exc).__name__)
            self.signals.failed.emit(
                "The YouTube operation failed unexpectedly. Check the account setup and try again."
            )
