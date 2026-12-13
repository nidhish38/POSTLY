"""Qt background worker for Instagram account checks and publishing."""

from __future__ import annotations

import logging
from collections.abc import Callable

from PySide6.QtCore import QObject, QRunnable, Signal

from postly.instagram.auth import InstagramAuthenticationProblem
from postly.instagram.client import InstagramApiProblem
from postly.instagram.publisher import ReelPublishCancelled

logger = logging.getLogger(__name__)


class InstagramWorkerSignals(QObject):
    progress = Signal(int, str)
    finished = Signal(object)
    failed = Signal(str)


class InstagramWorker(QRunnable):
    def __init__(self, operation: Callable[[InstagramWorkerSignals], object]) -> None:
        super().__init__()
        self.operation = operation
        self.signals = InstagramWorkerSignals()

    def run(self) -> None:
        try:
            self.signals.finished.emit(self.operation(self.signals))
        except (InstagramAuthenticationProblem, InstagramApiProblem, ReelPublishCancelled, ValueError, RuntimeError) as exc:
            self.signals.failed.emit(str(exc))
        except Exception as exc:
            logger.error("Instagram background operation failed (%s)", type(exc).__name__)
            self.signals.failed.emit("The Instagram operation failed unexpectedly. Check account setup and try again.")
