"""Google desktop OAuth and Windows Credential Locker storage."""

from __future__ import annotations

import json
from pathlib import Path

import keyring
from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from keyring.errors import KeyringError


SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]
_SERVICE_NAME = "POSTLY YouTube OAuth"
_USER_NAME = "youtube-account"
_UPLOAD_SESSION_PREFIX = "youtube-upload-session-"


class AuthenticationProblem(RuntimeError):
    """A safe, user-readable OAuth or credential-store error."""


class CredentialVault:
    """Keep OAuth tokens in the operating system credential store, never SQLite."""

    def __init__(self) -> None:
        self._keyring = keyring

    def is_connected(self) -> bool:
        try:
            return self._keyring.get_password(_SERVICE_NAME, _USER_NAME) is not None
        except KeyringError:
            return False

    def load(self) -> Credentials | None:
        try:
            serialized = self._keyring.get_password(_SERVICE_NAME, _USER_NAME)
        except KeyringError as exc:
            raise AuthenticationProblem(
                "Windows Credential Locker is unavailable. Check that Windows sign-in and Credential Manager are working."
            ) from exc
        if not serialized:
            return None
        try:
            info = json.loads(serialized)
            credentials = Credentials.from_authorized_user_info(info, scopes=SCOPES)
        except (ValueError, TypeError, KeyError) as exc:
            self.clear()
            raise AuthenticationProblem(
                "The saved YouTube sign-in is invalid. Connect the account again."
            ) from exc
        if not credentials.has_scopes(SCOPES):
            raise AuthenticationProblem(
                "The saved YouTube permission is incomplete. Reconnect and approve both requested permissions."
            )
        return credentials

    def save(self, credentials: Credentials) -> None:
        if not credentials.refresh_token:
            raise AuthenticationProblem(
                "Google did not return a refresh token. Reconnect and approve the requested access."
            )
        try:
            backend = self._keyring.get_keyring()
            if "null" in type(backend).__module__.lower():
                raise AuthenticationProblem(
                    "No secure Windows credential store is available; POSTLY will not save this token to a file."
                )
            self._keyring.set_password(_SERVICE_NAME, _USER_NAME, credentials.to_json())
        except KeyringError as exc:
            raise AuthenticationProblem(
                "POSTLY could not save the token in Windows Credential Locker."
            ) from exc

    def clear(self) -> None:
        try:
            self._keyring.delete_password(_SERVICE_NAME, _USER_NAME)
        except self._keyring.errors.PasswordDeleteError:
            pass
        except KeyringError as exc:
            raise AuthenticationProblem(
                "POSTLY could not remove the token from Windows Credential Locker."
            ) from exc

    def save_upload_session(self, job_id: str, session_uri: str) -> None:
        if not session_uri:
            self.clear_upload_session(job_id)
            return
        try:
            backend = self._keyring.get_keyring()
            if "null" in type(backend).__module__.lower():
                raise AuthenticationProblem(
                    "No secure Windows credential store is available; POSTLY will not save this upload session to a file."
                )
            self._keyring.set_password(_SERVICE_NAME, _UPLOAD_SESSION_PREFIX + job_id, session_uri)
        except AuthenticationProblem:
            raise
        except KeyringError as exc:
            raise AuthenticationProblem(
                "POSTLY could not securely store the resumable YouTube upload session."
            ) from exc

    def load_upload_session(self, job_id: str) -> str:
        try:
            return self._keyring.get_password(_SERVICE_NAME, _UPLOAD_SESSION_PREFIX + job_id) or ""
        except KeyringError as exc:
            raise AuthenticationProblem(
                "Windows Credential Locker is unavailable; POSTLY cannot resume this YouTube upload."
            ) from exc

    def clear_upload_session(self, job_id: str) -> None:
        try:
            self._keyring.delete_password(_SERVICE_NAME, _UPLOAD_SESSION_PREFIX + job_id)
        except self._keyring.errors.PasswordDeleteError:
            pass
        except KeyringError as exc:
            raise AuthenticationProblem(
                "POSTLY could not remove the completed YouTube upload session."
            ) from exc

    def refresh_if_needed(self, credentials: Credentials) -> Credentials:
        if credentials.valid:
            return credentials
        if not credentials.refresh_token:
            self.clear()
            raise AuthenticationProblem("Your Google sign-in expired. Connect YouTube again.")
        try:
            credentials.refresh(Request())
        except RefreshError as exc:
            self.clear()
            raise AuthenticationProblem(
                "Google rejected or expired the saved sign-in. Reconnect your YouTube account."
            ) from exc
        self.save(credentials)
        return credentials


def connect_google_account(client_secrets_path: str, vault: CredentialVault) -> Credentials:
    path = Path(client_secrets_path)
    if not path.is_file():
        raise AuthenticationProblem("Choose the OAuth client JSON file downloaded from Google Cloud.")
    try:
        with path.open("r", encoding="utf-8") as source:
            client_config = json.load(source)
        if "installed" not in client_config:
            raise AuthenticationProblem(
                "This is not a Desktop app OAuth client. Create an OAuth client with application type Desktop app."
            )
        flow = InstalledAppFlow.from_client_secrets_file(
            str(path),
            scopes=SCOPES,
            autogenerate_code_verifier=True,
        )
        credentials = flow.run_local_server(
            host="127.0.0.1",
            port=0,
            open_browser=True,
            access_type="offline",
            prompt="consent",
            success_message="POSTLY is connected to Google. You can close this browser tab.",
        )
    except AuthenticationProblem:
        raise
    except (OSError, ValueError, KeyError) as exc:
        raise AuthenticationProblem(
            "POSTLY could not read the OAuth client file. Re-download the Desktop app JSON from Google Cloud."
        ) from exc
    vault.save(credentials)
    return credentials
