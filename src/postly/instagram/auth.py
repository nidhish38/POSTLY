"""Secure local storage and refresh for official Instagram user tokens."""

from __future__ import annotations

import json
import time

import keyring
import requests
from keyring.errors import KeyringError


SERVICE_NAME = "POSTLY Instagram OAuth"
USER_NAME = "instagram-account"
GRAPH_BASE = "https://graph.instagram.com/v27.0"


class InstagramAuthenticationProblem(RuntimeError):
    """Safe user-facing account connection error."""


class InstagramCredentialVault:
    def __init__(self) -> None:
        self._keyring = keyring

    def is_connected(self) -> bool:
        try:
            return self._keyring.get_password(SERVICE_NAME, USER_NAME) is not None
        except KeyringError:
            return False

    def save(self, token: str, expires_at: float, refresh_after: float | None = None) -> None:
        if not token or len(token) > 4096:
            raise InstagramAuthenticationProblem("Meta did not return a valid Instagram access token.")
        try:
            backend = self._keyring.get_keyring()
            if "null" in type(backend).__module__.lower():
                raise InstagramAuthenticationProblem(
                    "Windows Credential Locker is unavailable. POSTLY will not save this token to a file."
                )
            self._keyring.set_password(
                SERVICE_NAME, USER_NAME,
                json.dumps({
                    "access_token": token,
                    "expires_at": float(expires_at),
                    "refresh_after": float(refresh_after or time.time() + 24 * 60 * 60),
                }),
            )
        except KeyringError as exc:
            raise InstagramAuthenticationProblem(
                "POSTLY could not save the Instagram token in Windows Credential Locker."
            ) from exc

    def load(self) -> tuple[str, float, float] | None:
        try:
            raw = self._keyring.get_password(SERVICE_NAME, USER_NAME)
        except KeyringError as exc:
            raise InstagramAuthenticationProblem(
                "Windows Credential Locker is unavailable. Check Windows Credential Manager."
            ) from exc
        if not raw:
            return None
        try:
            payload = json.loads(raw)
            expires_at = float(payload["expires_at"])
            refresh_after = float(payload.get("refresh_after", time.time() + 24 * 60 * 60))
            return str(payload["access_token"]), expires_at, refresh_after
        except (ValueError, TypeError, KeyError) as exc:
            self.clear()
            raise InstagramAuthenticationProblem(
                "The saved Instagram sign-in is invalid. Connect the account again."
            ) from exc

    def clear(self) -> None:
        try:
            self._keyring.delete_password(SERVICE_NAME, USER_NAME)
        except self._keyring.errors.PasswordDeleteError:
            pass
        except KeyringError as exc:
            raise InstagramAuthenticationProblem(
                "POSTLY could not remove the Instagram token from Windows Credential Locker."
            ) from exc

    def token(self, *, refresh: bool = True) -> str:
        saved = self.load()
        if saved is None:
            raise InstagramAuthenticationProblem("Connect an Instagram professional account first.")
        token, expires_at, refresh_after = saved
        if expires_at <= time.time():
            self.clear()
            raise InstagramAuthenticationProblem("The Instagram sign-in expired. Connect the account again.")
        # Meta permits refresh after a long-lived token is at least 24 hours old.
        if refresh and time.time() < refresh_after:
            return token
        if not refresh:
            return token
        try:
            response = requests.get(
                f"{GRAPH_BASE}/refresh_access_token",
                params={"grant_type": "ig_refresh_token", "access_token": token},
                timeout=20,
            )
            response.raise_for_status()
            payload = response.json()
            fresh_token = str(payload["access_token"])
            expires_in = int(payload["expires_in"])
        except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
            raise InstagramAuthenticationProblem(
                "POSTLY could not refresh the Instagram sign-in. Check the connection or reconnect the account."
            ) from exc
        self.save(fresh_token, time.time() + expires_in, time.time() + 24 * 60 * 60)
        return fresh_token

