"""One-time local OAuth 2.0 helper authorizing BOTH YouTube and Google Sheets, and updating .env."""

from __future__ import annotations

import json
import re
from pathlib import Path

from google_auth_oauthlib.flow import InstalledAppFlow

from src.config import ROOT_DIR
from src.integrations.google_oauth import GOOGLE_OAUTH_SCOPES


def _upsert_env(env_path: Path, updates: dict[str, str]) -> None:
    """Safely update or append key=value entries in .env without printing secrets."""
    text = env_path.read_text(encoding="utf-8") if env_path.exists() else ""
    lines = text.splitlines()
    remaining = dict(updates)
    new_lines: list[str] = []

    for line in lines:
        matched_key = None
        for key in list(remaining.keys()):
            if re.match(rf"^\s*{re.escape(key)}\s*=", line):
                matched_key = key
                break
        if matched_key:
            new_lines.append(f"{matched_key}={remaining.pop(matched_key)}")
        else:
            new_lines.append(line)

    for key, val in remaining.items():
        new_lines.append(f"{key}={val}")

    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")


def main() -> None:
    secret_path = ROOT_DIR / "client_secret.json"
    if not secret_path.exists():
        raise FileNotFoundError(
            f"Place your Google Cloud Desktop OAuth JSON at: {secret_path}"
        )

    flow = InstalledAppFlow.from_client_secrets_file(str(secret_path), GOOGLE_OAUTH_SCOPES)
    creds = flow.run_local_server(port=8765, prompt="consent", access_type="offline")

    raw = json.loads(secret_path.read_text(encoding="utf-8"))
    cfg = raw.get("installed") or raw.get("web") or {}
    client_id = cfg.get("client_id", "")
    client_secret = cfg.get("client_secret", "")
    refresh_token = creds.refresh_token or ""

    if not refresh_token:
        raise RuntimeError(
            "Google did not return a refresh_token. Revoke previous app access at "
            "https://myaccount.google.com/permissions and run again."
        )

    env_path = ROOT_DIR / ".env"
    _upsert_env(
        env_path,
        {
            "YOUTUBE_CLIENT_ID": client_id,
            "YOUTUBE_CLIENT_SECRET": client_secret,
            "YOUTUBE_REFRESH_TOKEN": refresh_token,
        },
    )
    print("SUCCESS: Saved OAuth credentials (YouTube + Captions + Google Sheets) directly into .env")


if __name__ == "__main__":
    main()
