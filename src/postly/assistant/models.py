"""Command plans and resolved publishing instructions."""

from __future__ import annotations

from dataclasses import dataclass, field

from postly.library.models import VideoRecord


@dataclass
class PublishTask:
    video: VideoRecord
    platform: str
    visibility: str | None = None
    title: str = ""
    description: str = ""
    caption: str = ""
    hashtags: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    reels: bool = False


@dataclass
class CommandPlan:
    command: str
    tasks: list[PublishTask] = field(default_factory=list)
    questions: list[str] = field(default_factory=list)
    approved: bool = False

    @property
    def ready_for_review(self) -> bool:
        return bool(self.tasks) and not self.questions
