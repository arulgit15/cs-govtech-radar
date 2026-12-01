"""Shared OAuth 2.0 helper authorizing both YouTube Data API v3 and Google Sheets."""

from __future__ import annotations

import logging
from typing import Optional

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

from src.config import get_env

logger = logging.getLogger(__name__)

TOKEN_URI = "https://oauth2.googleapis.com/token"

GOOGLE_OAUTH_SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/youtube.force-ssl",
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]


def get_google_oauth_credentials() -> Optional[Credentials]:
    """Build and refresh OAuth 2.0 user credentials from .env / GitHub Secrets."""
    client_id = get_env("YOUTUBE_CLIENT_ID")
    client_secret = get_env("YOUTUBE_CLIENT_SECRET")
    refresh_token = get_env("YOUTUBE_REFRESH_TOKEN")

    if not all([client_id, client_secret, refresh_token]):
        return None
    if any(v.startswith("your_") for v in (client_id, client_secret, refresh_token)):
        return None

    creds = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri=TOKEN_URI,
        client_id=client_id,
        client_secret=client_secret,
    )
    try:
        creds.refresh(Request())
    except Exception as exc:
        logger.error(
            "Google OAuth refresh failed (%s). If OAuth Consent Screen is still in 'Testing' mode, "
            "switch it to 'In Production' in Google Cloud Console and refresh YOUTUBE_REFRESH_TOKEN.",
            exc,
        )
        raise
    return creds
