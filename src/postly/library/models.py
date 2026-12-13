"""Small data objects shared by the video library."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class VideoRecord:
    path: str
    name: str
    size_bytes: int
    duration_seconds: float | None
    width: int | None
    height: int | None
    format_name: str
    modified_at: float
    thumbnail_path: str | None = None
    scan_error: str | None = None


@dataclass(frozen=True)
class PublishingJob:
    job_id: str
    dedupe_key: str
    video_path: str
    video_name: str
    platform: str
    account_id: str
    metadata: dict
    status: str
    progress: int
    stage_message: str
    platform_job_id: str
    container_id: str
    published_url: str
    error_message: str
    attempt_count: int
    created_at: str
    updated_at: str
