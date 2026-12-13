"""Resumable YouTube uploads and server-side processing checks."""

from __future__ import annotations

import json
import logging
import random
import socket
import time
from pathlib import Path
from threading import Event
from typing import Callable

import httplib2
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

from postly.library.scanner import VIDEO_EXTENSIONS
from postly.youtube.auth import AuthenticationProblem, CredentialVault
from postly.youtube.client import YouTubeApi, explain_api_error
from postly.youtube.models import UploadMetadata, UploadResult

logger = logging.getLogger(__name__)
ProgressCallback = Callable[[int, str], None]
CHUNK_SIZE = 8 * 1024 * 1024
MAX_RETRIES = 8
MAX_PROCESSING_SECONDS = 30 * 60


def validate_upload(path: str, metadata: UploadMetadata) -> None:
    video = Path(path)
    if not video.is_file():
        raise ValueError("The selected video file is no longer available.")
    if video.suffix.lower() not in VIDEO_EXTENSIONS:
        raise ValueError("The selected file does not have a recognized video extension.")
    if video.stat().st_size <= 0:
        raise ValueError("The selected video file is empty.")
    if not metadata.title.strip():
        raise ValueError("Enter a YouTube title.")
    if len(metadata.title) > 100:
        raise ValueError("YouTube titles can contain up to 100 characters.")
    if any(character in metadata.title for character in "<>"):
        raise ValueError("YouTube titles cannot contain < or >.")
    if len(metadata.description.encode("utf-8")) > 5000:
        raise ValueError("The YouTube description exceeds 5,000 UTF-8 bytes.")
    if any(character in metadata.description for character in "<>"):
        raise ValueError("YouTube descriptions cannot contain < or >.")
    tags = [tag.strip() for tag in metadata.tags if tag.strip()]
    tag_size = sum(len(tag) + (2 if " " in tag else 0) for tag in tags) + max(0, len(tags) - 1)
    if tag_size > 500:
        raise ValueError("YouTube tags exceed the 500-character total limit.")
    if metadata.privacy not in {"Public", "Private", "Unlisted"}:
        raise ValueError("Choose Public, Private, or Unlisted visibility.")
    if not metadata.category_id:
        raise ValueError("Choose a YouTube video category.")


def upload_video(
    path: str,
    metadata: UploadMetadata,
    vault: CredentialVault,
    *,
    progress: ProgressCallback | None = None,
    cancel_event: Event | None = None,
    pause_event: Event | None = None,
    resume_uri: str = "",
    session_changed: Callable[[str], None] | None = None,
    max_retries: int = MAX_RETRIES,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> UploadResult:
    """Upload a file in resumable chunks, then verify YouTube processing status."""
    validate_upload(path, metadata)
    if cancel_event is None:
        cancel_event = Event()
    if pause_event is None:
        pause_event = Event()
    if progress is None:
        progress = lambda _percent, _message: None
    if session_changed is None:
        session_changed = lambda _uri: None

    api = YouTubeApi(vault)
    youtube = api.service()
    tags = list(dict.fromkeys(tag.strip() for tag in metadata.tags if tag.strip()))
    snippet = {
        "title": metadata.title.strip(),
        "description": metadata.description,
        "categoryId": metadata.category_id,
    }
    if tags:
        snippet["tags"] = tags
    status = {"privacyStatus": metadata.privacy.lower()}
    if metadata.made_for_kids:
        status["selfDeclaredMadeForKids"] = True

    mime_type = "video/mp4" if Path(path).suffix.lower() == ".mp4" else "application/octet-stream"
    media = MediaFileUpload(
        path, mimetype=mime_type, chunksize=CHUNK_SIZE, resumable=True
    )
    try:
        request = youtube.videos().insert(
            part="snippet,status",
            body={"snippet": snippet, "status": status},
            notifySubscribers=metadata.notify_subscribers,
            media_body=media,
        )
        if resume_uri:
            request.resumable_uri = resume_uri
            request._in_error_state = True
        response = None
        retry = 0
        last_percent = -1
        while response is None:
            while pause_event.is_set():
                progress(last_percent if last_percent >= 0 else 0, "Upload paused. Resume it from the publishing queue.")
                if cancel_event.wait(0.25):
                    raise UploadCancelled("Upload cancelled. Check YouTube before retrying.")
            if cancel_event.is_set():
                raise UploadCancelled("Upload cancelled. Check YouTube before retrying.")
            try:
                upload_status, response = request.next_chunk(num_retries=0)
                if request.resumable_uri:
                    session_changed(request.resumable_uri)
                if upload_status is not None:
                    percent = int(upload_status.progress() * 90)
                    if percent != last_percent:
                        progress(percent, "Uploading to YouTube…")
                        last_percent = percent
                retry = 0
            except HttpError as exc:
                if request.resumable_uri:
                    session_changed(request.resumable_uri)
                if not _is_retriable_http_error(exc):
                    if resume_uri and int(getattr(exc.resp, "status", 0) or 0) in (404, 410):
                        session_changed("")
                        raise RuntimeError(
                            "The saved YouTube resumable session expired. Check YouTube for the video, then prepare a fresh retry from the queue."
                        ) from exc
                    raise explain_api_error(exc) from exc
                retry += 1
                if retry > max_retries:
                    raise RuntimeError("Upload paused after repeated network errors. Try again.") from exc
                delay = min((2**retry) + random.random(), 60)
                progress(last_percent if last_percent >= 0 else 0, f"Connection interrupted; retrying in {int(delay)} seconds…")
                sleep(delay)
            except (httplib2.HttpLib2Error, OSError, socket.timeout, TimeoutError) as exc:
                if request.resumable_uri:
                    session_changed(request.resumable_uri)
                retry += 1
                if retry > max_retries:
                    raise RuntimeError("Upload paused after repeated network errors. Try again.") from exc
                delay = min((2**retry) + random.random(), 60)
                progress(last_percent if last_percent >= 0 else 0, f"Connection interrupted; retrying in {int(delay)} seconds…")
                sleep(delay)
        video_id = response.get("id")
        if not video_id:
            raise RuntimeError("YouTube did not return a video ID after the upload.")
        channel_id = response.get("snippet", {}).get("channelId", "")
        url = f"https://www.youtube.com/watch?v={video_id}"
    except AuthenticationProblem:
        raise
    except HttpError as exc:
        if resume_uri and int(getattr(exc.resp, "status", 0) or 0) in (404, 410):
            session_changed("")
            raise RuntimeError(
                "The saved YouTube resumable session expired. Check YouTube for the video, then prepare a fresh retry from the queue."
            ) from exc
        raise explain_api_error(exc) from exc

    progress(90, "Upload received by YouTube. Waiting for video processing…")
    started = clock()
    while clock() - started < MAX_PROCESSING_SECONDS:
        if cancel_event.is_set():
            return UploadResult(video_id, url, "processing", channel_id)
        while pause_event.is_set():
            progress(90, "Processing check paused. Resume it from the publishing queue.")
            if cancel_event.wait(0.25):
                return UploadResult(video_id, url, "processing", channel_id)
        try:
            items = youtube.videos().list(
                part="processingDetails,status", id=video_id
            ).execute().get("items", [])
        except HttpError as exc:
            raise explain_api_error(exc) from exc
        if not items:
            raise RuntimeError(
                "The upload finished, but YouTube did not return processing details. The video is not marked complete."
            )
        details = items[0].get("processingDetails", {})
        state = details.get("processingStatus", "")
        if state == "succeeded":
            progress(100, "YouTube confirmed video processing is complete.")
            session_changed("")
            return UploadResult(video_id, url, state, channel_id)
        if state in {"failed", "terminated"}:
            reason = details.get("processingFailureReason", "")
            raise RuntimeError(
                "YouTube could not process this video" + (f" ({reason})." if reason else ".")
            )
        processed = details.get("processingProgress", {})
        total = int(processed.get("partsTotal", 0) or 0)
        done = int(processed.get("partsProcessed", 0) or 0)
        percent = min(99, 90 + int(done / total * 9)) if total else 90
        progress(percent, "YouTube is processing the video…")
        if pause_event.is_set():
            continue
        if cancel_event.wait(15):
            return UploadResult(video_id, url, "processing", channel_id)

    return UploadResult(video_id, url, "processing", channel_id)


class UploadCancelled(RuntimeError):
    pass


def _is_retriable_http_error(error: HttpError) -> bool:
    return int(getattr(error.resp, "status", 0) or 0) in (500, 502, 503, 504, 429)
