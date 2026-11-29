"""YouTube Data API v3 OAuth 2.0 private draft uploader & stats fetcher."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Optional

from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

from src.integrations.google_oauth import get_google_oauth_credentials

logger = logging.getLogger(__name__)


def get_youtube_service() -> Optional[Any]:
    """Authenticate via stored OAuth2 refresh token (never an API key alone)."""
    creds = get_google_oauth_credentials()
    if not creds:
        logger.warning("YouTube OAuth credentials incomplete; upload disabled.")
        return None
    return build("youtube", "v3", credentials=creds)


def upload_private_draft(
    video_path: Path,
    title: str,
    description: str,
    tags: list[str],
    thumbnail_path: Optional[Path] = None,
    category_id: str = "27",  # 27 = Education
) -> str:
    """Upload MP4 as a private draft (safe for unverified API projects) and attach thumbnail."""
    yt = get_youtube_service()
    if not yt:
        raise RuntimeError("YouTube OAuth service unavailable. Run setup_youtube_oauth.py first.")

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
            "privacyStatus": "private",
            "selfDeclaredMadeForKids": False,
        },
    }

    media = MediaFileUpload(str(video_path), chunksize=1024 * 1024 * 8, resumable=True)
    request = yt.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    while response is None:
        _, response = request.next_chunk()

    video_id = response["id"]
    if thumbnail_path and thumbnail_path.exists():
        yt.thumbnails().set(
            videoId=video_id,
            media_body=MediaFileUpload(str(thumbnail_path)),
        ).execute()

    return f"https://youtu.be/{video_id}"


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
