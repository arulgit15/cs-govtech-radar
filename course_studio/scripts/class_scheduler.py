"""Autonomous 3-Videos/Day ICAR Paper-II Class Producer & Scheduler.

Completely isolated from live job uploads (02_produce_and_upload.yml).
Uses its own daily cap counter (count_today_icar_class_uploads) and dedicated
playlist, rendering 15+ min handwritten lessons with dual-layer captions, .srt,
and high-CTR ICAR poster thumbnails.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
from pathlib import Path
import sys
from typing import Any, Optional

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from course_studio.scripts.build_class import (  # noqa: E402
    CURRICULA_DIR,
    FPS,
    RENDERS_DIR,
    generate_manifest_with_gemini_or_fallback,
    load_sources_for_subject,
    render_icar_class_thumbnail,
    render_remotion_mp4,
    synthesize_chapter_audio_and_sync,
    write_full_subject_workbook,
    write_printable_study_notes,
    write_srt_captions,
)
from src.config import get_env  # noqa: E402
from src.integrations.sheets_client import SheetsClient  # noqa: E402
from src.integrations.youtube_uploader import (  # noqa: E402
    count_today_icar_class_uploads,
    get_youtube_service,
    upload_video,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

CATALOG_PATH = CURRICULA_DIR / "icar_it_technical" / "icar_paper2_master_catalog.json"
EXAM_SLUG = "icar_it_technical"


def load_catalog(path: Path = CATALOG_PATH) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _get_existing_channel_titles() -> set[str]:
    yt = get_youtube_service()
    if not yt:
        return set()
    try:
        ch = yt.channels().list(part="contentDetails", mine=True).execute().get("items", [])
        if not ch:
            return set()
        pl_id = ch[0]["contentDetails"]["relatedPlaylists"]["uploads"]
        resp = yt.playlistItems().list(part="snippet", playlistId=pl_id, maxResults=50).execute()
        return {it["snippet"]["title"].strip().lower() for it in resp.get("items", []) if it.get("snippet", {}).get("title")}
    except Exception as exc:
        logger.warning("Could not fetch existing channel titles: %s", exc)
        return set()


def _log_class_to_sheets(entry: dict[str, Any], video_url: str, status: str) -> None:
    sheets = SheetsClient.from_env_optional()
    if not sheets:
        return
    try:
        headers = ["Video_ID", "Subject", "Chapter_Idx", "Title", "Status", "Video_URL"]
        ws = sheets._ensure_tab("ICAR_Class_Queue", headers)
        records = ws.get_all_records()
        vid = entry["video_id"]
        for r_idx, rec in enumerate(records, start=2):
            if str(rec.get("Video_ID", "")) == vid:
                ws.update_cell(r_idx, 5, status)
                ws.update_cell(r_idx, 6, video_url)
                return
        ws.append_row([vid, entry["subject"], entry["chapter_index"], entry["title"], status, video_url])
    except Exception as exc:
        logger.warning("Sheets ICAR_Class_Queue log skipped: %s", exc)


def _get_uploaded_ids_from_sheets() -> set[str]:
    sheets = SheetsClient.from_env_optional()
    if not sheets:
        return set()
    try:
        headers = ["Video_ID", "Subject", "Chapter_Idx", "Title", "Status", "Video_URL"]
        ws = sheets._ensure_tab("ICAR_Class_Queue", headers)
        return {
            str(r.get("Video_ID", ""))
            for r in ws.get_all_records()
            if str(r.get("Status", "")).upper() in ("UPLOADED", "PUBLISHED_PUBLIC") and r.get("Video_URL")
        }
    except Exception:
        return set()


def pick_next_class_entry(catalog: dict[str, Any], existing_titles: set[str], uploaded_ids: set[str]) -> Optional[dict[str, Any]]:
    for entry in catalog.get("videos", []):
        vid = entry.get("video_id", "")
        title_low = entry.get("title", "").strip().lower()
        if entry.get("status") == "UPLOADED" or vid in uploaded_ids or title_low in existing_titles:
            continue
        return entry
    return None


def _ensure_deep_manifest(entry: dict[str, Any], offline_only: bool = False) -> tuple[dict[str, Any], str]:
    subject = entry["subject"]
    ch_idx = int(entry["chapter_index"])
    source_text, _ = load_sources_for_subject(EXAM_SLUG, subject)
    write_full_subject_workbook(EXAM_SLUG, subject)

    manifest = generate_manifest_with_gemini_or_fallback(
        EXAM_SLUG,
        subject,
        source_text,
        mode="chapter",
        offline_only=offline_only,
        chapter_index=ch_idx,
    )
    manifest["examName"] = "ICAR ASRB T-3 / T-4 (IT Paper-II • 300 Marks)"
    manifest["chapterTitle"] = entry["title"].split("|", 1)[-1].split("(", 1)[0].strip()
    slug = manifest.get("chapterSlug") or f"ch_{ch_idx:02d}_{entry['video_id'].lower()}"
    return manifest, slug


def produce_and_upload_next_class(upload: bool = True, offline_only: bool = False) -> dict[str, Any]:
    max_daily = max(1, int(get_env("MAX_DAILY_CLASSES", "3") or "3"))
    if upload:
        done_today = count_today_icar_class_uploads()
        if done_today >= max_daily:
            logger.info("Daily ICAR Class cap met (%d/%d uploaded today IST); skipping.", done_today, max_daily)
            return {"status": "cap_reached", "done_today": done_today, "max_daily": max_daily}

    catalog = load_catalog()
    existing_titles = _get_existing_channel_titles() if upload else set()
    uploaded_ids = _get_uploaded_ids_from_sheets() if upload else set()

    entry = pick_next_class_entry(catalog, existing_titles, uploaded_ids)
    if not entry:
        logger.info("All ICAR Paper-II classes in catalog are already uploaded!")
        return {"status": "catalog_complete"}

    subject = entry["subject"]
    manifest, slug = _ensure_deep_manifest(entry, offline_only=offline_only)
    curr_dir = CURRICULA_DIR / EXAM_SLUG / subject / "chapters"
    curr_dir.mkdir(parents=True, exist_ok=True)
    m_path = curr_dir / f"{slug}_manifest.json"
    out_mp4 = RENDERS_DIR / EXAM_SLUG / subject / "chapters" / f"{slug}.mp4"
    srt_path = out_mp4.with_suffix(".srt")
    thumb_path = out_mp4.with_name(f"{out_mp4.stem}_thumb.png")

    write_printable_study_notes(EXAM_SLUG, subject, manifest)

    if not out_mp4.exists() or not srt_path.exists():
        manifest = synthesize_chapter_audio_and_sync(manifest, EXAM_SLUG, subject, slug)
        m_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        render_remotion_mp4(m_path, out_mp4, extract_previews=True)
        if manifest.get("captions"):
            write_srt_captions(manifest["captions"], srt_path)

    if not thumb_path.exists():
        render_icar_class_thumbnail(
            unit_badge=entry["unit_badge"],
            topic_headline=entry["topic_headline"],
            ctr_hook=entry["ctr_hook"],
            out_png=thumb_path,
        )

    if not upload:
        return {"status": "rendered_local", "video_id": entry["video_id"], "mp4": str(out_mp4), "srt": str(srt_path), "thumb": str(thumb_path)}

    desc = (
        f"{entry['title']}\n\n"
        f"Complete ICAR ASRB T-3 / T-4 Technical (Information Technology — Paper-II, 300 Marks, +3/-1) Lecture.\n"
        f"• Topic: {entry['topic_headline']}\n"
        f"• Unit: {entry['unit_badge']}\n"
        f"• Format: Student Handwritten A4 Notebook Notes + Captions + Practice MCQs\n\n"
        f"#ICAR #ASRB #ICARIT #CSGovTechRadar #GovtITExam"
    )
    pinned = (
        f"📌 {entry['unit_badge']} — {entry['topic_headline']}\n"
        f"• Exam: ICAR ASRB T-3 / T-4 (IT Paper-II: 100 Qs, 300 Marks, +3 / -1)\n"
        f"• Drop your Homework MCQ answer in the comments below!\n"
        f"• Subscribe & check the full ICAR Paper-II Playlist for every upcoming lecture."
    )
    try:
        url, privacy = upload_video(
            video_path=out_mp4,
            title=entry["title"],
            description=desc,
            tags=["ICAR", "ASRB T4", "ICAR IT", "CSGovTechRadar", "DBMS", "Computer Science"],
            thumbnail_path=thumb_path,
            srt_path=srt_path if srt_path.exists() else None,
            comment_text=pinned,
            privacy_status=get_env("DEFAULT_PRIVACY_STATUS", "public"),
            category_id="27",
            playlist_title=catalog.get("playlistTitle"),
        )
        _log_class_to_sheets(entry, url, "UPLOADED")
        logger.info("Uploaded %s cleanly -> %s (%s)", entry["video_id"], url, privacy)
        return {"status": "uploaded", "video_id": entry["video_id"], "url": url, "privacy": privacy}
    except Exception as exc:
        msg = str(exc)
        if "quotaExceeded" in msg:
            logger.warning("YouTube quotaExceeded for %s; stays queued cleanly for tomorrow.", entry["video_id"])
            return {"status": "quota_deferred", "video_id": entry["video_id"]}
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description="ICAR Paper-II 3/Day Class Scheduler")
    parser.add_argument("--upload", action="store_true", help="Render next queued class and upload to YouTube")
    parser.add_argument("--offline-only", action="store_true", help="Skip Gemini drafting fallback")
    args = parser.parse_args()
    res = produce_and_upload_next_class(upload=args.upload, offline_only=args.offline_only)
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
