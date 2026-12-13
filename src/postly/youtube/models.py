"""Typed YouTube account and upload values."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class YouTubeChannel:
    channel_id: str
    title: str
    handle: str = ""


@dataclass(frozen=True)
class YouTubeCategory:
    category_id: str
    title: str


@dataclass(frozen=True)
class UploadMetadata:
    title: str
    description: str
    tags: list[str]
    category_id: str
    privacy: str
    notify_subscribers: bool = True
    made_for_kids: bool = False


@dataclass(frozen=True)
class UploadResult:
    video_id: str
    video_url: str
    processing_status: str
    channel_id: str
    processing_failure_reason: str = ""
