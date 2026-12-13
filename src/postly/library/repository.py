"""SQLite persistence for registered folders and discovered videos."""

from __future__ import annotations

import sqlite3
import hashlib
import json
import os
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from postly.library.models import PublishingJob, VideoRecord


class LibraryRepository:
    def __init__(self, database_path: Path) -> None:
        database_path.parent.mkdir(parents=True, exist_ok=True)
        self.database_path = database_path
        with self._connect() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS folders (
                    path TEXT PRIMARY KEY,
                    added_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS videos (
                    path TEXT PRIMARY KEY,
                    folder_path TEXT NOT NULL,
                    name TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    duration_seconds REAL,
                    width INTEGER,
                    height INTEGER,
                    format_name TEXT NOT NULL,
                    modified_at REAL NOT NULL,
                    thumbnail_path TEXT,
                    scan_error TEXT,
                    scanned_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(folder_path) REFERENCES folders(path) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_videos_folder ON videos(folder_path);
                CREATE TABLE IF NOT EXISTS app_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS publishing_jobs (
                    job_id TEXT PRIMARY KEY,
                    dedupe_key TEXT NOT NULL UNIQUE,
                    video_path TEXT NOT NULL,
                    video_name TEXT NOT NULL,
                    platform TEXT NOT NULL,
                    account_id TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    progress INTEGER NOT NULL DEFAULT 0,
                    stage_message TEXT NOT NULL DEFAULT '',
                    platform_job_id TEXT NOT NULL DEFAULT '',
                    container_id TEXT NOT NULL DEFAULT '',
                    published_url TEXT NOT NULL DEFAULT '',
                    error_message TEXT NOT NULL DEFAULT '',
                    attempt_count INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS idx_publishing_jobs_status_updated
                    ON publishing_jobs(status, updated_at DESC);
                CREATE TABLE IF NOT EXISTS publishing_job_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    message TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(job_id) REFERENCES publishing_jobs(job_id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_job_events_job ON publishing_job_events(job_id, event_id);
                """
            )
            columns = {row["name"] for row in db.execute("PRAGMA table_info(publishing_jobs)")}
            if "container_id" not in columns:
                db.execute("ALTER TABLE publishing_jobs ADD COLUMN container_id TEXT NOT NULL DEFAULT ''")

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.database_path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def folders(self) -> list[str]:
        with self._connect() as db:
            return [row[0] for row in db.execute("SELECT path FROM folders ORDER BY path")]

    def add_folder(self, path: str) -> None:
        with self._connect() as db:
            db.execute("INSERT OR IGNORE INTO folders(path) VALUES (?)", (path,))

    def get_setting(self, key: str, default: str | None = None) -> str | None:
        with self._connect() as db:
            row = db.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
        return row[0] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self._connect() as db:
            db.execute(
                "INSERT INTO app_settings(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    def delete_setting(self, key: str) -> None:
        with self._connect() as db:
            db.execute("DELETE FROM app_settings WHERE key = ?", (key,))

    def remove_folder(self, path: str) -> None:
        with self._connect() as db:
            db.execute("DELETE FROM videos WHERE folder_path = ?", (path,))
            db.execute("DELETE FROM folders WHERE path = ?", (path,))

    def save_scan(self, folder: str, records: list[VideoRecord]) -> None:
        with self._connect() as db:
            db.execute("DELETE FROM videos WHERE folder_path = ?", (folder,))
            db.executemany(
                """INSERT OR REPLACE INTO videos
                (path, folder_path, name, size_bytes, duration_seconds, width, height,
                 format_name, modified_at, thumbnail_path, scan_error)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [
                    (
                        item.path, folder, item.name, item.size_bytes,
                        item.duration_seconds, item.width, item.height,
                        item.format_name, item.modified_at, item.thumbnail_path,
                        item.scan_error,
                    )
                    for item in records
                ],
            )

    def videos(self, folder: str | None = None) -> list[VideoRecord]:
        query = """SELECT path, name, size_bytes, duration_seconds, width, height,
                   format_name, modified_at, thumbnail_path, scan_error
                   FROM videos"""
        args: tuple[str, ...] = ()
        if folder:
            query += " WHERE folder_path = ?"
            args = (folder,)
        query += " ORDER BY modified_at DESC, name COLLATE NOCASE"
        with self._connect() as db:
            rows = db.execute(query, args).fetchall()
        return [VideoRecord(**dict(row)) for row in rows]

    @staticmethod
    def publishing_dedupe_key(video_path: str, platform: str, account_id: str) -> str:
        canonical_path = os.path.normcase(os.path.abspath(video_path)).casefold()
        value = f"{canonical_path}\0{platform.casefold()}\0{account_id.casefold()}"
        return hashlib.sha256(value.encode("utf-8")).hexdigest()

    def create_publishing_job(
        self, video_path: str, video_name: str, platform: str,
        account_id: str, metadata: dict,
    ) -> tuple[PublishingJob, bool]:
        dedupe_key = self.publishing_dedupe_key(video_path, platform, account_id)
        requested_id = str(uuid.uuid4())
        with self._connect() as db:
            cursor = db.execute(
                """INSERT OR IGNORE INTO publishing_jobs
                (job_id, dedupe_key, video_path, video_name, platform, account_id,
                 metadata_json, status, stage_message)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'queued', 'Waiting to start')""",
                (requested_id, dedupe_key, video_path, video_name, platform, account_id,
                 json.dumps(metadata, ensure_ascii=False)),
            )
            created = cursor.rowcount == 1
            row = db.execute(
                "SELECT * FROM publishing_jobs WHERE dedupe_key = ?", (dedupe_key,)
            ).fetchone()
            if created:
                db.execute(
                    "INSERT INTO publishing_job_events(job_id, status, message) VALUES (?, 'queued', ?)",
                    (requested_id, "Added to the publishing queue."),
                )
        return self._publishing_job(row), created

    def begin_publishing_attempt(self, job_id: str, metadata: dict | None = None) -> bool:
        with self._connect() as db:
            row = db.execute(
                "SELECT status, attempt_count, metadata_json FROM publishing_jobs WHERE job_id = ?",
                (job_id,),
            ).fetchone()
            if not row or row["status"] != "queued":
                return False
            metadata_json = json.dumps(metadata, ensure_ascii=False) if metadata is not None else row["metadata_json"]
            db.execute(
                """UPDATE publishing_jobs SET status='uploading', progress=0,
                stage_message='Starting upload', error_message='', metadata_json=?,
                attempt_count=attempt_count+1, updated_at=CURRENT_TIMESTAMP WHERE job_id=?""",
                (metadata_json, job_id),
            )
            db.execute(
                "INSERT INTO publishing_job_events(job_id, status, message) VALUES (?, 'uploading', ?)",
                (job_id, f"Upload attempt {int(row['attempt_count']) + 1} started."),
            )
            return True

    def update_publishing_job(
        self, job_id: str, *, status: str | None = None,
        progress: int | None = None, message: str | None = None,
        platform_job_id: str | None = None, container_id: str | None = None,
        published_url: str | None = None,
        error_message: str | None = None,
    ) -> None:
        allowed_statuses = {
            "queued", "uploading", "paused", "processing", "published",
            "failed", "cancelled", "needs_review", "cancelling",
        }
        if status is not None and status not in allowed_statuses:
            raise ValueError("Unknown publishing job status.")
        fields: list[str] = []
        values: list[object] = []
        if status is not None:
            fields.append("status=?")
            values.append(status)
        if progress is not None:
            fields.append("progress=?")
            values.append(max(0, min(100, int(progress))))
        if message is not None:
            fields.append("stage_message=?")
            values.append(message[:1000])
        if platform_job_id is not None:
            fields.append("platform_job_id=?")
            values.append(platform_job_id)
        if container_id is not None:
            fields.append("container_id=?")
            values.append(container_id)
        if published_url is not None:
            fields.append("published_url=?")
            values.append(published_url)
        if error_message is not None:
            fields.append("error_message=?")
            values.append(error_message[:2000])
        if not fields:
            return
        fields.append("updated_at=CURRENT_TIMESTAMP")
        values.append(job_id)
        with self._connect() as db:
            previous = db.execute(
                "SELECT status FROM publishing_jobs WHERE job_id=?", (job_id,)
            ).fetchone()
            db.execute(
                f"UPDATE publishing_jobs SET {', '.join(fields)} WHERE job_id=?", values
            )
            row = db.execute("SELECT status FROM publishing_jobs WHERE job_id=?", (job_id,)).fetchone()
            if row and (error_message or (status is not None and (not previous or status != previous["status"]))):
                event_status = status or row["status"]
                event_message = error_message or message or f"Status changed to {event_status}."
                db.execute(
                    "INSERT INTO publishing_job_events(job_id, status, message) VALUES (?, ?, ?)",
                    (job_id, event_status, event_message[:2000]),
                )

    def recover_interrupted_publishing_jobs(self) -> int:
        with self._connect() as db:
            rows = db.execute(
                "SELECT job_id FROM publishing_jobs WHERE status IN ('uploading','paused','cancelling')"
            ).fetchall()
            db.execute(
                """UPDATE publishing_jobs SET status='needs_review',
                stage_message='POSTLY restarted before this upload was confirmed. Check the platform before retrying.',
                error_message='Previous upload outcome is unknown; automatic retry was stopped to avoid duplicates.',
                updated_at=CURRENT_TIMESTAMP WHERE status IN ('uploading','paused','cancelling')"""
            )
            db.executemany(
                "INSERT INTO publishing_job_events(job_id, status, message) VALUES (?, 'needs_review', ?)",
                [(row["job_id"], "Application restarted during publishing; verify the platform before retrying.") for row in rows],
            )
            return len(rows)

    def prepare_publishing_retry(self, job_id: str) -> bool:
        with self._connect() as db:
            cursor = db.execute(
                """UPDATE publishing_jobs SET status='queued', progress=0,
                stage_message='Retry prepared. Review the details before starting.', error_message='',
                updated_at=CURRENT_TIMESTAMP WHERE job_id=?
                AND status IN ('failed','cancelled','needs_review')""",
                (job_id,),
            )
            if cursor.rowcount:
                db.execute(
                    "INSERT INTO publishing_job_events(job_id, status, message) VALUES (?, 'queued', ?)",
                    (job_id, "User prepared a retry after reviewing the previous outcome."),
                )
            return cursor.rowcount == 1

    def get_publishing_job(self, job_id: str) -> PublishingJob | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM publishing_jobs WHERE job_id=?", (job_id,)).fetchone()
        return self._publishing_job(row) if row else None

    def list_publishing_jobs(self, *, history: bool = False) -> list[PublishingJob]:
        if history:
            where = "status IN ('published','failed','cancelled','needs_review')"
        else:
            where = "status NOT IN ('published','cancelled')"
        with self._connect() as db:
            rows = db.execute(
                f"SELECT * FROM publishing_jobs WHERE {where} ORDER BY updated_at DESC, created_at DESC"
            ).fetchall()
        return [self._publishing_job(row) for row in rows]

    def publishing_job_events(self, job_id: str) -> list[tuple[str, str, str]]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT status, message, created_at FROM publishing_job_events WHERE job_id=? ORDER BY event_id",
                (job_id,),
            ).fetchall()
        return [(row["status"], row["message"], row["created_at"]) for row in rows]

    @staticmethod
    def _publishing_job(row: sqlite3.Row) -> PublishingJob:
        return PublishingJob(
            job_id=row["job_id"], dedupe_key=row["dedupe_key"],
            video_path=row["video_path"], video_name=row["video_name"],
            platform=row["platform"], account_id=row["account_id"],
            metadata=json.loads(row["metadata_json"]), status=row["status"],
            progress=int(row["progress"]), stage_message=row["stage_message"],
            platform_job_id=row["platform_job_id"], container_id=row["container_id"],
            published_url=row["published_url"],
            error_message=row["error_message"], attempt_count=int(row["attempt_count"]),
            created_at=row["created_at"], updated_at=row["updated_at"],
        )
