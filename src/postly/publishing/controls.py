"""In-process pause and cancel controls for active publishing jobs."""

from __future__ import annotations

from threading import Event, Lock


class PublishingControlRegistry:
    def __init__(self) -> None:
        self._lock = Lock()
        self._controls: dict[str, tuple[Event, Event, str]] = {}

    def register(self, job_id: str, cancel: Event, pause: Event, platform: str) -> None:
        with self._lock:
            self._controls[job_id] = (cancel, pause, platform)

    def unregister(self, job_id: str) -> None:
        with self._lock:
            self._controls.pop(job_id, None)

    def pause(self, job_id: str) -> bool:
        with self._lock:
            control = self._controls.get(job_id)
            if not control or control[2] != "YouTube":
                return False
            control[1].set()
            return True

    def resume(self, job_id: str) -> bool:
        with self._lock:
            control = self._controls.get(job_id)
            if not control or control[2] != "YouTube":
                return False
            control[1].clear()
            return True

    def cancel(self, job_id: str) -> bool:
        with self._lock:
            control = self._controls.get(job_id)
            if not control:
                return False
            control[0].set()
            return True
