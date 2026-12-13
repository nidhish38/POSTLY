"""Instagram Reel validation and confirmed publishing workflow."""

from __future__ import annotations

import ipaddress
import time
from pathlib import Path
from threading import Event
from typing import Callable
from urllib.parse import urlsplit

import av

from postly.instagram.client import InstagramApi
from postly.instagram.models import ReelPublishResult

MAX_REEL_BYTES = 300 * 1024 * 1024
MAX_CAPTION_CHARS = 2200
MAX_PROCESSING_SECONDS = 5 * 60
ProgressCallback = Callable[[int, str], None]


def validate_reel(path: str, video_url: str, caption: str) -> None:
    video = Path(path)
    if not video.is_file():
        raise ValueError("The selected video file is no longer available.")
    if video.suffix.lower() not in {".mp4", ".mov"}:
        raise ValueError("Instagram Reels accepts MP4 or MOV video containers.")
    size = video.stat().st_size
    if size <= 0:
        raise ValueError("The selected video file is empty.")
    if size > MAX_REEL_BYTES:
        raise ValueError("Instagram Reels videos must be no larger than 300 MB.")
    if len(caption) > MAX_CAPTION_CHARS:
        raise ValueError("Instagram captions can contain up to 2,200 characters.")
    _validate_public_https_url(video_url)
    try:
        with av.open(str(video)) as media:
            stream = next((item for item in media.streams if item.type == "video"), None)
            if stream is None:
                raise ValueError("The selected file does not contain a video stream.")
            codec = str(stream.codec_context.name or "").lower()
            if codec not in {"h264", "hevc"}:
                raise ValueError("Instagram Reels supports H.264 or HEVC video encoding.")
            pixel_format = str(getattr(stream.codec_context, "pix_fmt", "") or "").lower()
            if pixel_format and "420" not in pixel_format:
                raise ValueError("Instagram Reels requires 4:2:0 video chroma subsampling.")
            width, height = int(stream.codec_context.width), int(stream.codec_context.height)
            if not width or not height or width > 1920:
                raise ValueError("Instagram Reel video width must be between 1 and 1,920 pixels.")
            ratio = width / height
            if not 0.01 <= ratio <= 10:
                raise ValueError("Instagram does not support this video's aspect ratio.")
            fps = float(stream.average_rate or 0)
            if not 23 <= fps <= 60:
                raise ValueError("Instagram Reels supports frame rates from 23 to 60 FPS.")
            bitrate = int(getattr(stream, "bit_rate", 0) or 0)
            if bitrate > 25_000_000:
                raise ValueError("Instagram Reels video bitrate must not exceed 25 Mbps.")
            audio_streams = [item for item in media.streams if item.type == "audio"]
            for audio in audio_streams:
                audio_codec = str(audio.codec_context.name or "").lower()
                sample_rate = int(getattr(audio.codec_context, "sample_rate", 0) or 0)
                layout = getattr(audio.codec_context, "layout", None)
                channels = int(getattr(layout, "nb_channels", 0) or 0)
                if audio_codec != "aac":
                    raise ValueError("Instagram Reels supports AAC audio.")
                if sample_rate <= 0 or sample_rate > 48_000:
                    raise ValueError("Instagram Reels audio sample rate must be 48 kHz or lower.")
                if channels not in {1, 2}:
                    raise ValueError("Instagram Reels audio must use one or two channels.")
            duration = float(media.duration / av.time_base) if media.duration else 0.0
            if not duration and stream.duration and stream.time_base:
                duration = float(stream.duration * stream.time_base)
            if not 3 <= duration <= 900:
                raise ValueError("Instagram Reel duration must be between 3 seconds and 15 minutes.")
    except av.FFmpegError as exc:
        raise ValueError("POSTLY could not read this video. Check that it is a valid MP4 or MOV file.") from exc


def _validate_public_https_url(value: str) -> None:
    try:
        parsed = urlsplit(value.strip())
        host = parsed.hostname or ""
        if parsed.scheme != "https" or not host or parsed.username or parsed.password:
            raise ValueError
        if host.lower() in {"localhost", "localhost.localdomain"} or host.lower().endswith(".local"):
            raise ValueError
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            address = None
        if address is not None and not address.is_global:
            raise ValueError
        if any(character.isspace() for character in value):
            raise ValueError
    except ValueError as exc:
        raise ValueError(
            "Enter a publicly reachable HTTPS URL for this video. POSTLY will not host or upload the file for you."
        ) from exc


def publish_reel(
    path: str,
    video_url: str,
    caption: str,
    user_id: str,
    access_token: str,
    *,
    progress: ProgressCallback | None = None,
    cancel_event: Event | None = None,
    container_created: Callable[[str], None] | None = None,
    resume_container_id: str = "",
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> ReelPublishResult:
    validate_reel(path, video_url, caption)
    if not user_id or not access_token:
        raise ValueError("Connect an eligible Instagram professional account before publishing.")
    progress = progress or (lambda _percent, _message: None)
    cancel_event = cancel_event or Event()
    api = InstagramApi(access_token)
    if cancel_event.is_set():
        raise ReelPublishCancelled("Reel publishing cancelled before contacting Instagram.")
    if resume_container_id:
        container_id = resume_container_id
        status = api.container_status(container_id)
        if status == "PUBLISHED":
            raise RuntimeError("Instagram reports this Reel container is already published. Check status in the queue before retrying.")
        if status in {"ERROR", "EXPIRED"}:
            raise RuntimeError("Instagram's previous Reel container failed or expired. Review status before retrying.")
    else:
        progress(5, "Asking Instagram to fetch the selected public video URL…")
        container_id = api.create_reel(user_id, video_url, caption)
        if container_created:
            container_created(container_id)
        status = ""
    if status != "FINISHED":
        status = _poll_container(api, container_id, progress, cancel_event, sleep, clock, publishing=False)
    if status != "FINISHED":
        raise RuntimeError("Instagram did not finish preparing this Reel. It was not published.")
    if cancel_event.is_set():
        raise ReelPublishCancelled("Reel publishing cancelled. Instagram's unpublished container may expire after 24 hours.")
    progress(70, "Instagram prepared the Reel. Publishing it now…")
    media_id = api.publish_container(user_id, container_id)
    status = _poll_container(api, container_id, progress, cancel_event, sleep, clock, publishing=True)
    if status != "PUBLISHED":
        raise RuntimeError("Instagram returned a media ID but has not confirmed publication yet.")
    details = api.media_details(media_id)
    permalink = str(details.get("permalink") or "")
    progress(100, "Instagram confirmed the Reel is published.")
    return ReelPublishResult(container_id, media_id, permalink, status)


def _poll_container(api, container_id, progress, cancel_event, sleep, clock, *, publishing: bool) -> str:
    started = clock()
    while clock() - started <= MAX_PROCESSING_SECONDS:
        if cancel_event.is_set():
            raise ReelPublishCancelled("Reel publishing cancelled. Check Instagram before retrying.")
        status = api.container_status(container_id)
        if status in {"ERROR", "EXPIRED"}:
            raise RuntimeError("Instagram could not process this Reel. Check the video URL and try again.")
        if publishing and status == "PUBLISHED":
            return status
        if not publishing and status == "FINISHED":
            return status
        percentage = min(68, 15 + int((clock() - started) / MAX_PROCESSING_SECONDS * 50))
        progress(percentage, "Instagram is processing the Reel…")
        if sleep is time.sleep:
            if cancel_event.wait(60):
                raise ReelPublishCancelled("Reel publishing cancelled. Check Instagram before retrying.")
        else:
            sleep(60)
    raise RuntimeError("Instagram processing is taking longer than expected. Check the account before retrying.")


class ReelPublishCancelled(RuntimeError):
    pass
