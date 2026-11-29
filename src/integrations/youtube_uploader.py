"""YouTube Data API v3 OAuth 2.0 uploader (auto-public + native SRT CC + analytics)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Optional

from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

from src.config import get_env
from src.integrations.google_oauth import get_google_oauth_credentials

logger = logging.getLogger(__name__)


def get_youtube_service() -> Optional[Any]:
    """Authenticate via stored OAuth2 refresh token (never an API key alone)."""
    creds = get_google_oauth_credentials()
    if not creds:
        logger.warning("YouTube OAuth credentials incomplete; upload disabled.")
        return None
    return build("youtube", "v3", credentials=creds)


def upload_caption_track(yt: Any, video_id: str, srt_path: Path, language: str = "en-IN") -> bool:
    """Upload native YouTube Closed Captions (.srt) when youtube.force-ssl scope is granted."""
    if not srt_path or not srt_path.exists() or srt_path.stat().st_size == 0:
        return False
    try:
        yt.captions().insert(
            part="snippet",
            body={
                "snippet": {
                    "videoId": video_id,
                    "language": language,
                    "name": "English (India)",
                    "isDraft": False,
                }
            },
            media_body=MediaFileUpload(str(srt_path), mimetype="application/octet-stream"),
        ).execute()
        return True
    except Exception as exc:
        logger.warning("Native SRT caption upload skipped (re-run setup_youtube_oauth if scope missing): %s", exc)
        return False


def upload_video(
    video_path: Path,
    title: str,
    description: str,
    tags: list[str],
    thumbnail_path: Optional[Path] = None,
    srt_path: Optional[Path] = None,
    privacy_status: Optional[str] = None,
    category_id: str = "27",  # 27 = Education
) -> tuple[str, str]:
    """Upload MP4, attach thumbnail + optional native SRT CC, and return (url, actual_privacy)."""
    yt = get_youtube_service()
    if not yt:
        raise RuntimeError("YouTube OAuth service unavailable. Run setup_youtube_oauth.py first.")

    target_privacy = (privacy_status or get_env("DEFAULT_PRIVACY_STATUS", "public")).lower()
    if target_privacy not in ("public", "private", "unlisted"):
        target_privacy = "public"

    body = {
        "snippet": {
            "title": title[:95],
            "description": description[:4900],
            "tags": [t.lstrip("#") for t in tags][:15],
            "categoryId": category_id,
            "defaultLanguage": "en-IN",
            "defaultAudioLanguage": "en-IN",
        },
        "status": {
            "privacyStatus": target_privacy,
            "selfDeclaredMadeForKids": False,
        },
    }

    media = MediaFileUpload(str(video_path), chunksize=1024 * 1024 * 8, resumable=True)
    request = yt.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    while response is None:
        _, response = request.next_chunk()

    video_id = response["id"]
    actual_privacy = response.get("status", {}).get("privacyStatus", target_privacy)

    if thumbnail_path and thumbnail_path.exists():
        yt.thumbnails().set(
            videoId=video_id,
            media_body=MediaFileUpload(str(thumbnail_path)),
        ).execute()

    if srt_path:
        upload_caption_track(yt, video_id, srt_path)

    return f"https://youtu.be/{video_id}", actual_privacy


def upload_private_draft(
    video_path: Path,
    title: str,
    description: str,
    tags: list[str],
    thumbnail_path: Optional[Path] = None,
    category_id: str = "27",
) -> str:
    """Backward-compatible wrapper returning URL."""
    url, _ = upload_video(
        video_path=video_path,
        title=title,
        description=description,
        tags=tags,
        thumbnail_path=thumbnail_path,
        privacy_status="private",
        category_id=category_id,
    )
    return url


def fetch_recent_video_stats(max_results: int = 15) -> list[dict[str, Any]]:
    """Fetch public view/like/comment counters for recent channel uploads."""
    yt = get_youtube_service()
    if not yt:
        return []

    ch_resp = yt.channels().list(part="contentDetails", mine=True).execute()
    items = ch_resp.get("items", [])
    if not items:
        return []

    uploads_pl = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
    pl_resp = yt.playlistItems().list(part="contentDetails", playlistId=uploads_pl, maxResults=max_results).execute()
    vid_ids = [it["contentDetails"]["videoId"] for it in pl_resp.get("items", [])]
    if not vid_ids:
        return []

    vid_resp = yt.videos().list(part="snippet,statistics", id=",".join(vid_ids)).execute()
    stats: list[dict[str, Any]] = []
    for v in vid_resp.get("items", []):
        st = v.get("statistics", {})
        stats.append(
            {
                "video_id": v["id"],
                "title": v["snippet"]["title"],
                "views": int(st.get("viewCount", 0)),
                "likes": int(st.get("likeCount", 0)),
                "comments": int(st.get("commentCount", 0)),
            }
        )
    return stats
