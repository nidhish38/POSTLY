"""Small YouTube Data API v3 client helpers."""

from __future__ import annotations

import logging

from google.auth.exceptions import RefreshError
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from postly.youtube.auth import AuthenticationProblem, CredentialVault
from postly.youtube.models import YouTubeCategory, YouTubeChannel

logger = logging.getLogger(__name__)


class YouTubeApi:
    def __init__(self, vault: CredentialVault) -> None:
        self.vault = vault

    def service(self):
        credentials = self.vault.load()
        if credentials is None:
            raise AuthenticationProblem("Connect a Google account before using YouTube.")
        credentials = self.vault.refresh_if_needed(credentials)
        try:
            return build("youtube", "v3", credentials=credentials, cache_discovery=False)
        except RefreshError as exc:
            self.vault.clear()
            raise AuthenticationProblem("Your Google sign-in expired. Connect YouTube again.") from exc

    def channels(self) -> list[YouTubeChannel]:
        youtube = self.service()
        try:
            response = youtube.channels().list(
                part="id,snippet", mine=True, maxResults=50
            ).execute()
        except HttpError as exc:
            raise explain_api_error(exc) from exc
        return [
            YouTubeChannel(
                channel_id=item["id"],
                title=item.get("snippet", {}).get("title", "YouTube channel"),
                handle=item.get("snippet", {}).get("customUrl", ""),
            )
            for item in response.get("items", [])
        ]

    def categories(self, region_code: str = "IN") -> list[YouTubeCategory]:
        youtube = self.service()
        try:
            response = youtube.videoCategories().list(
                part="snippet", regionCode=region_code, hl="en"
            ).execute()
        except HttpError as exc:
            raise explain_api_error(exc) from exc
        return [
            YouTubeCategory(item["id"], item["snippet"]["title"])
            for item in response.get("items", [])
            if item.get("snippet", {}).get("assignable", False)
        ]

    def processing_status(self, video_id: str) -> tuple[str, str]:
        youtube = self.service()
        try:
            response = youtube.videos().list(
                part="processingDetails,status", id=video_id
            ).execute()
        except HttpError as exc:
            raise explain_api_error(exc) from exc
        items = response.get("items", [])
        if not items:
            return "unknown", "YouTube did not return this video; verify it in YouTube Studio."
        details = items[0].get("processingDetails", {})
        status = str(details.get("processingStatus", "unknown"))
        reason = str(details.get("processingFailureReason", ""))
        return status, reason


def explain_api_error(error: HttpError) -> RuntimeError:
    """Return a short API error without including request headers or credentials."""
    status = getattr(error.resp, "status", 0)
    reason = ""
    try:
        details = error.error_details
        if isinstance(details, list) and details:
            reason = details[0].get("reason", "")
        elif isinstance(details, dict):
            reason = details.get("status", "") or details.get("message", "")
    except (AttributeError, TypeError, ValueError):
        pass
    reason = str(reason)
    mapping = {
        "quotaExceeded": "YouTube API quota is exhausted for this Google Cloud project.",
        "dailyLimitExceeded": "The project's YouTube API daily quota is exhausted.",
        "youtubeSignupRequired": "This Google account does not have a YouTube channel yet.",
        "channelNotFound": "No YouTube channel is available for this Google account.",
        "insufficientPermissions": "Google did not grant the permissions POSTLY needs.",
        "forbidden": "YouTube denied this request. Check the API setup and account permissions.",
    }
    if reason in mapping:
        return RuntimeError(mapping[reason])
    if status == 401:
        return RuntimeError("Google rejected the sign-in. Reconnect your YouTube account.")
    if status == 403:
        return RuntimeError("YouTube denied access. Check API enablement, permissions, and quota.")
    if status in (500, 502, 503, 504):
        return RuntimeError("YouTube is temporarily unavailable. Try again shortly.")
    logger.warning("YouTube API request failed with HTTP status %s (reason: %s)", status, reason or "unknown")
    return RuntimeError(f"YouTube request failed (HTTP {status or 'unknown'}). Check the technical log.")
