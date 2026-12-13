"""Small official Instagram Login API client for Reels publishing."""

from __future__ import annotations

import logging

import requests

from postly.instagram.auth import GRAPH_BASE
from postly.instagram.models import InstagramProfile

logger = logging.getLogger(__name__)


class InstagramApiProblem(RuntimeError):
    """Safe Instagram API error suitable for display in POSTLY."""


class InstagramApi:
    def __init__(self, access_token: str, session: requests.Session | None = None) -> None:
        if not access_token:
            raise InstagramApiProblem("Connect an Instagram professional account first.")
        self.session = session or requests.Session()
        self.session.headers.update({
            "Authorization": f"Bearer {access_token}",
            "User-Agent": "POSTLY/0.1 Instagram publishing client",
        })

    def profile(self) -> InstagramProfile:
        payload = self._get("/me", params={"fields": "user_id,username,account_type"})
        if isinstance(payload.get("data"), list) and payload["data"]:
            payload = payload["data"][0]
        return InstagramProfile(
            user_id=str(payload.get("user_id") or payload.get("id") or ""),
            username=str(payload.get("username") or ""),
            account_type=str(payload.get("account_type") or ""),
        )

    def publishing_limit(self, user_id: str) -> dict:
        payload = self._get(f"/{user_id}/content_publishing_limit", params={})
        entries = payload.get("data", [])
        if not entries or not isinstance(entries[0], dict):
            raise InstagramApiProblem(
                "Meta did not return publishing access. Check instagram_business_content_publish access for this app."
            )
        return entries[0]

    def create_reel(self, user_id: str, video_url: str, caption: str) -> str:
        payload = self._post(f"/{user_id}/media", data={
            "media_type": "REELS",
            "video_url": video_url,
            "caption": caption,
        })
        container_id = str(payload.get("id") or "")
        if not container_id:
            raise InstagramApiProblem("Meta did not return a Reel media container ID.")
        return container_id

    def container_status(self, container_id: str) -> str:
        payload = self._get(f"/{container_id}", params={"fields": "status_code,status"})
        return str(payload.get("status_code") or "")

    def publish_container(self, user_id: str, container_id: str) -> str:
        payload = self._post(f"/{user_id}/media_publish", data={"creation_id": container_id})
        media_id = str(payload.get("id") or "")
        if not media_id:
            raise InstagramApiProblem("Meta did not confirm publication with an Instagram media ID.")
        return media_id

    def media_details(self, media_id: str) -> dict:
        return self._get(f"/{media_id}", params={"fields": "id,permalink,media_type"})

    def _get(self, path: str, *, params: dict) -> dict:
        return self._request("GET", path, params=params)

    def _post(self, path: str, *, data: dict) -> dict:
        return self._request("POST", path, data=data)

    def _request(self, method: str, path: str, **kwargs) -> dict:
        try:
            response = self.session.request(
                method, f"{GRAPH_BASE}{path}", timeout=(10, 60), **kwargs
            )
        except requests.Timeout as exc:
            raise InstagramApiProblem(
                "Meta did not respond in time. Check the Instagram account before retrying."
            ) from exc
        except requests.RequestException as exc:
            raise InstagramApiProblem("Could not reach Meta. Check your internet connection.") from exc
        try:
            payload = response.json()
        except ValueError:
            payload = {}
        if not response.ok:
            error = payload.get("error", {}) if isinstance(payload, dict) else {}
            code = str(error.get("code", "")) if isinstance(error, dict) else ""
            subcode = str(error.get("error_subcode", "")) if isinstance(error, dict) else ""
            message = {
                "190": "Instagram sign-in expired or was revoked. Reconnect the account.",
                "200": "Meta denied access. Confirm the app has Instagram publishing permission.",
                "352": "Instagram does not support this video format.",
                "36003": "Instagram does not support this video's aspect ratio.",
                "36004": "The caption is too long for Instagram.",
                "80002": "Instagram rate limited this account. Wait before trying again.",
                "9007": "Instagram's media container is not ready or has expired.",
            }.get(code)
            if message is None:
                logger.warning("Instagram Graph API returned HTTP %s, code %s, subcode %s", response.status_code, code or "unknown", subcode or "unknown")
                message = "Meta rejected the Instagram request. Check account eligibility, permissions, and video URL."
            raise InstagramApiProblem(message)
        if not isinstance(payload, dict):
            raise InstagramApiProblem("Meta returned an unexpected response.")
        return payload
