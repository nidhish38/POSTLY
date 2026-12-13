"""Application entry point for POSTLY."""

from __future__ import annotations

import sys
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtCore import QStandardPaths
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from postly.ui.main_window import MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("POSTLY")
    app.setOrganizationName("POSTLY")
    app.setStyle("Fusion")

    app_data = Path(
        QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    )
    app_data.mkdir(parents=True, exist_ok=True)
    log_handler = RotatingFileHandler(
        app_data / "postly.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8"
    )
    log_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[log_handler], force=True)

    icon_path = _resource_path("assets/postly.ico")
    if icon_path.is_file():
        app.setWindowIcon(QIcon(str(icon_path)))

    window = MainWindow()
    if icon_path.is_file():
        window.setWindowIcon(QIcon(str(icon_path)))
    window.show()
    return app.exec()


def _resource_path(relative_path: str) -> Path:
    """Resolve bundled assets or source-tree assets without writing into the bundle."""
    bundle_root = getattr(sys, "_MEIPASS", None)
    if bundle_root:
        return Path(bundle_root) / relative_path
    return Path(__file__).resolve().parents[2] / relative_path


if __name__ == "__main__":
    raise SystemExit(main())
