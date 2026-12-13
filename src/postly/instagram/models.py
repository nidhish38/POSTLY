"""Instagram publishing values."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class InstagramProfile:
    user_id: str
    username: str
    account_type: str


@dataclass(frozen=True)
class ReelPublishResult:
    container_id: str
    media_id: str
    permalink: str
    status: str
