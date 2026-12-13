"""Background folder scanning and video metadata extraction."""

from __future__ import annotations

import hashlib
import os
import logging
from pathlib import Path

import av
from PIL import Image, ImageStat
from PySide6.QtCore import QObject, QRunnable, Signal

from postly.library.models import VideoRecord

logger = logging.getLogger(__name__)


def _raise_walk_error(error: OSError) -> None:
    raise error


VIDEO_EXTENSIONS = {
    ".3g2", ".3gp", ".asf", ".avi", ".flv", ".m2ts", ".m4v", ".mkv",
    ".mov", ".mp4", ".mpeg", ".mpg", ".mts", ".ts", ".vob", ".webm",
    ".wmv",
}


class ScanSignals(QObject):
    progress = Signal(str)
    completed = Signal(str, object)
    failed = Signal(str, str)


class FolderScanTask(QRunnable):
    def __init__(self, folder: str, thumbnail_dir: Path) -> None:
        super().__init__()
        self.folder = folder
        self.thumbnail_dir = thumbnail_dir
        self.signals = ScanSignals()

    def run(self) -> None:
        try:
            records: list[VideoRecord] = []
            for directory, subdirs, filenames in os.walk(self.folder, onerror=_raise_walk_error):
                subdirs.sort(key=str.casefold)
                for filename in filenames:
                    if Path(filename).suffix.lower() not in VIDEO_EXTENSIONS:
                        continue
                    path = Path(directory) / filename
                    try:
                        record = self._inspect(path)
                        records.append(record)
                        self.signals.progress.emit(f"Scanned {filename}")
                    except (OSError, av.error.FFmpegError, ValueError) as exc:
                        logger.info("Could not read media details for %s: %s", path.name, exc)
                        try:
                            stat = path.stat()
                            records.append(
                                VideoRecord(
                                    path=str(path), name=path.name,
                                    size_bytes=stat.st_size, duration_seconds=None,
                                    width=None, height=None,
                                    format_name=path.suffix.lstrip(".").upper(),
                                    modified_at=stat.st_mtime,
                                    scan_error=f"Media details unavailable: {exc}",
                                )
                            )
                        except OSError:
                            continue
            self.signals.completed.emit(self.folder, records)
        except OSError as exc:
            self.signals.failed.emit(self.folder, str(exc))

    def _inspect(self, path: Path) -> VideoRecord:
        stat = path.stat()
        duration: float | None = None
        width: int | None = None
        height: int | None = None
        thumbnail_path: str | None = None
        format_name = path.suffix.lstrip(".").upper()

        with av.open(str(path), mode="r") as container:
            video_streams = [stream for stream in container.streams if stream.type == "video"]
            if not video_streams:
                raise ValueError("No video stream was found")
            stream = video_streams[0]
            width, height = stream.codec_context.width, stream.codec_context.height
            if container.duration is not None:
                duration = container.duration / av.time_base
            identity = f"{path}|{stat.st_size}|{stat.st_mtime_ns}|thumbnail-v2"
            digest = hashlib.sha256(identity.encode("utf-8", errors="replace")).hexdigest()[:24]
            thumb = self.thumbnail_dir / f"{digest}.jpg"
            if not thumb.exists():
                try:
                    first_image: Image.Image | None = None
                    selected_image: Image.Image | None = None
                    for frame_number, frame in enumerate(container.decode(video=0)):
                        candidate = frame.to_image()
                        if first_image is None:
                            first_image = candidate
                        brightness = ImageStat.Stat(candidate.convert("L")).mean[0]
                        if brightness >= 18:
                            selected_image = candidate
                            break
                        if frame_number >= 23:
                            break
                    image = selected_image or first_image
                    if image is not None:
                        image.thumbnail((320, 180), Image.Resampling.LANCZOS)
                        self.thumbnail_dir.mkdir(parents=True, exist_ok=True)
                        image.convert("RGB").save(thumb, "JPEG", quality=82, optimize=True)
                except (av.error.FFmpegError, OSError, ValueError) as exc:
                    logger.info("Could not make thumbnail for %s: %s", path.name, exc)
            if thumb.exists():
                thumbnail_path = str(thumb)

        return VideoRecord(
            path=str(path), name=path.name, size_bytes=stat.st_size,
            duration_seconds=duration, width=width, height=height,
            format_name=format_name, modified_at=stat.st_mtime,
            thumbnail_path=thumbnail_path,
        )
