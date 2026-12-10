"""YouTube Data API v3 OAuth 2.0 uploader (auto-public + native SRT CC + auto-comment + analytics)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
from pathlib import Path
import re
import time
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
        logger.warning("Native SRT caption upload skipped: %s", exc)
        return False


def post_top_comment(yt: Any, video_id: str, comment_text: str) -> bool:
    """Auto-post verified official links & degree question comment (requires youtube.force-ssl)."""
    if not comment_text or not comment_text.strip():
        return False
    try:
        yt.commentThreads().insert(
            part="snippet",
            body={
                "snippet": {
                    "videoId": video_id,
                    "topLevelComment": {
                        "snippet": {
                            "textOriginal": comment_text[:9500],
                        }
                    },
                }
            },
        ).execute()
        return True
    except Exception as exc:
        logger.warning("Auto-comment post skipped for %s: %s", video_id, exc)
        return False


def ensure_and_add_to_playlist(
    yt: Any,
    video_id: str,
    playlist_title: str,
    retry_delay_sec: float = 2.5,
) -> bool:
    """Create playlist if needed and append uploaded video with retry on 409/503 propagation lag."""
    if not playlist_title or not video_id:
        return False
    try:
        resp = yt.playlists().list(part="snippet", mine=True, maxResults=50).execute()
        target_id: Optional[str] = None
        for item in resp.get("items", []):
            if item.get("snippet", {}).get("title", "").strip().lower() == playlist_title.strip().lower():
                target_id = item["id"]
                break

        created_new = False
        if not target_id:
            created = yt.playlists().insert(
                part="snippet,status",
                body={
                    "snippet": {
                        "title": playlist_title[:140],
                        "description": f"Verified Indian CS & IT Govt Jobs curated by CS GovTech Radar: {playlist_title}",
                    },
                    "status": {"privacyStatus": "public"},
                },
            ).execute()
            target_id = created["id"]
            created_new = True

        if created_new and retry_delay_sec > 0:
            time.sleep(retry_delay_sec)

        last_exc: Optional[Exception] = None
        for attempt in range(3):
            try:
                yt.playlistItems().insert(
                    part="snippet",
                    body={
                        "snippet": {
                            "playlistId": target_id,
                            "resourceId": {"kind": "youtube#video", "videoId": video_id},
                        }
                    },
                ).execute()
                return True
            except Exception as exc:
                last_exc = exc
                msg = str(exc)
                if attempt < 2 and any(code in msg for code in ("409", "503", "500", "SERVICE_UNAVAILABLE", "aborted")):
                    if retry_delay_sec > 0:
                        time.sleep(retry_delay_sec * (attempt + 1))
                    continue
                raise
        if last_exc:
            raise last_exc
        return False
    except Exception as exc:
        logger.warning("Playlist routing skipped for %s -> %s: %s", video_id, playlist_title, exc)
        return False


def upload_video(
    video_path: Path,
    title: str,
    description: str,
    tags: list[str],
    thumbnail_path: Optional[Path] = None,
    srt_path: Optional[Path] = None,
    comment_text: Optional[str] = None,
    privacy_status: Optional[str] = None,
    category_id: str = "27",  # 27 = Education
    playlist_title: Optional[str] = None,
) -> tuple[str, str]:
    """Upload MP4, attach thumbnail + native SRT CC + auto-comment, and return (url, actual_privacy)."""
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

    if comment_text and actual_privacy in ("public", "unlisted"):
        post_top_comment(yt, video_id, comment_text)

    if playlist_title and actual_privacy in ("public", "unlisted"):
        ensure_and_add_to_playlist(yt, video_id, playlist_title)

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


def fetch_recent_video_stats(
    max_results: int = 15,
    min_published_after: str = "2026-11-28T00:00:00Z",
) -> list[dict[str, Any]]:
    """Fetch public view/like/comment counters for active CS GovTech Radar channel uploads."""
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
        pub = str(v.get("snippet", {}).get("publishedAt", ""))
        if min_published_after and pub and pub < min_published_after:
            continue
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


def _iso_duration_sec(dur: str) -> int:
    m = re.match(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$", dur or "")
    if not m:
        return 0
    return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + int(m.group(3) or 0)


_CLASS_SERIES_PREFIXES = ("icar t4 it", "icar asrb it", "icar paper-ii")


def count_today_uploads_by_type(exclude_class_series: bool = True) -> tuple[int, int]:
    """Return (longs_today, shorts_today) uploaded today (IST) for live job slots."""
    yt = get_youtube_service()
    if not yt:
        return 0, 0
    try:
        ch_resp = yt.channels().list(part="contentDetails", mine=True).execute()
        items = ch_resp.get("items", [])
        if not items:
            return 0, 0
        uploads_pl = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
        pl_resp = yt.playlistItems().list(part="snippet,contentDetails", playlistId=uploads_pl, maxResults=25).execute()
        ist_today = datetime.now(timezone(timedelta(hours=5, minutes=30))).date()
        today_ids: list[str] = []
        for it in pl_resp.get("items", []):
            pub = it["snippet"].get("publishedAt", "")
            if pub:
                dt_ist = datetime.fromisoformat(pub.replace("Z", "+00:00")).astimezone(timezone(timedelta(hours=5, minutes=30))).date()
                if dt_ist == ist_today:
                    vid = it.get("contentDetails", {}).get("videoId") or it["snippet"].get("resourceId", {}).get("videoId")
                    if vid:
                        today_ids.append(vid)
        if not today_ids:
            return 0, 0
        v_resp = yt.videos().list(part="snippet,contentDetails", id=",".join(today_ids)).execute()
        longs = 0
        shorts = 0
        for v in v_resp.get("items", []):
            title = str(v.get("snippet", {}).get("title", "")).lower().strip()
            if exclude_class_series and any(title.startswith(p) for p in _CLASS_SERIES_PREFIXES):
                continue
            dur_s = _iso_duration_sec(str(v.get("contentDetails", {}).get("duration", "")))
            if "#shorts" in title or (0 < dur_s <= 65):
                shorts += 1
            else:
                longs += 1
        return longs, shorts
    except Exception as exc:
        logger.warning("Could not check today's upload breakdown: %s", exc)
        return 0, 0


def count_today_icar_class_uploads() -> int:
    """Count ICAR IT class videos uploaded today (IST) independently of live job uploads."""
    yt = get_youtube_service()
    if not yt:
        return 0
    try:
        ch_resp = yt.channels().list(part="contentDetails", mine=True).execute()
        items = ch_resp.get("items", [])
        if not items:
            return 0
        uploads_pl = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
        pl_resp = yt.playlistItems().list(part="snippet,contentDetails", playlistId=uploads_pl, maxResults=25).execute()
        ist_today = datetime.now(timezone(timedelta(hours=5, minutes=30))).date()
        count = 0
        for it in pl_resp.get("items", []):
            pub = it["snippet"].get("publishedAt", "")
            title = str(it["snippet"].get("title", "")).lower().strip()
            if pub and any(title.startswith(p) for p in _CLASS_SERIES_PREFIXES):
                dt_ist = datetime.fromisoformat(pub.replace("Z", "+00:00")).astimezone(timezone(timedelta(hours=5, minutes=30))).date()
                if dt_ist == ist_today:
                    count += 1
        return count
    except Exception as exc:
        logger.warning("Could not check today's ICAR class count: %s", exc)
        return 0


def count_today_channel_uploads() -> int:
    """Count total uploads made today (IST) directly from channel uploads playlist."""
    longs, shorts = count_today_uploads_by_type()
    return longs + shorts
