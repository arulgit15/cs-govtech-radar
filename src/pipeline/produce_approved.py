"""Hands-off Production Runner: Live Jobs + Sunday Weekly Radar + Evergreen Queue + Caps."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
import logging
from pathlib import Path
from typing import Optional

from src.ai.gemini_pipeline import (
    generate_evergreen_package,
    generate_video_package,
    generate_weekly_roundup_package,
)
from src.audio.tts_engine import synthesize_scenes
from src.config import OUTPUT_DIR, get_env
from src.integrations.seo_formatter import (
    build_seo_long_metadata,
    build_seo_short_metadata,
    pick_playlist_title,
)
from src.integrations.sheets_client import SheetsClient
from src.integrations.youtube_uploader import count_today_channel_uploads, upload_video
from src.models import VerifiedJob, VideoPackage
from src.thumbnails.generate_thumbnails import generate_thumbnails_for_job
from src.thumbnails.logo_fetcher import fetch_org_logo_data_uri
from src.video.scene_renderer import render_scenes_to_png
from src.video.video_composer import compose_video

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


async def render_and_upload_package(
    job: VerifiedJob,
    pkg: VideoPackage,
    mode: str = "APPROVED_LONG",
    upload_to_youtube: bool = True,
) -> dict:
    """Shared renderer + uploader for Live Jobs, Evergreen Guides, and Weekly Roundups."""
    job_dir = OUTPUT_DIR / job.job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    (job_dir / "video_package.json").write_text(pkg.model_dump_json(indent=2), encoding="utf-8")

    logo_uri = await fetch_org_logo_data_uri(job.organization, job.official_url)
    thumb_paths = await generate_thumbnails_for_job(
        job, job_dir / "thumbnails", preset_concepts=pkg.thumbnail_concepts
    )

    long_mp4: Optional[Path] = None
    long_srt: Optional[Path] = None
    long_scene_auds = []
    if mode == "APPROVED_LONG":
        long_audio_dir = job_dir / "audio_long"
        long_scene_auds, long_wav, long_srt = await synthesize_scenes(
            pkg.long_scenes, long_audio_dir, words_per_cue=8
        )
        long_pngs = await render_scenes_to_png(
            pkg.long_scenes, job, job_dir / "frames_long", is_short=False, logo_data_uri=logo_uri
        )
        long_mp4 = compose_video(
            scene_pngs=long_pngs,
            scene_audios=long_scene_auds,
            master_wav=long_wav,
            srt_path=long_srt,
            out_mp4=job_dir / f"{job.job_id}_long.mp4",
            work_dir=job_dir / "compose_long",
            is_short=False,
            burn_subtitles=False,
        )

    short_audio_dir = job_dir / "audio_short"
    short_scene_auds, short_wav, short_srt = await synthesize_scenes(
        pkg.short_scenes, short_audio_dir, words_per_cue=3
    )
    short_pngs = await render_scenes_to_png(
        pkg.short_scenes, job, job_dir / "frames_short", is_short=True, logo_data_uri=logo_uri
    )
    short_mp4 = compose_video(
        scene_pngs=short_pngs,
        scene_audios=short_scene_auds,
        master_wav=short_wav,
        srt_path=short_srt,
        out_mp4=job_dir / f"{job.job_id}_short.mp4",
        work_dir=job_dir / "compose_short",
        is_short=True,
        burn_subtitles=True,
    )

    long_meta = build_seo_long_metadata(job, pkg, long_scene_auds)
    short_meta = build_seo_short_metadata(job, pkg, long_url="")
    long_url = ""
    short_url = ""
    upload_status = "Rendered_Local"
    target_privacy = get_env("DEFAULT_PRIVACY_STATUS", "public")

    if upload_to_youtube:
        try:
            actual_states: list[str] = []
            if long_mp4 and long_mp4.exists():
                long_url, st_long = upload_video(
                    video_path=long_mp4,
                    title=long_meta["title"],
                    description=long_meta["description"],
                    tags=long_meta["tags"],
                    thumbnail_path=thumb_paths[0] if thumb_paths else None,
                    srt_path=long_srt,
                    comment_text=long_meta["pinned_comment"],
                    privacy_status=target_privacy,
                    playlist_title=pick_playlist_title(job, is_short=False),
                )
                actual_states.append(st_long)

            short_meta = build_seo_short_metadata(job, pkg, long_url=long_url)
            short_url, st_short = upload_video(
                video_path=short_mp4,
                title=short_meta["title"],
                description=short_meta["description"],
                tags=short_meta["tags"],
                thumbnail_path=None,
                srt_path=short_srt,
                comment_text=short_meta["pinned_comment"],
                privacy_status=target_privacy,
                playlist_title=pick_playlist_title(job, is_short=True),
            )
            actual_states.append(st_short)

            if all(s == "public" for s in actual_states):
                upload_status = "Published_Public"
            elif target_privacy == "public" and any(s == "private" for s in actual_states):
                upload_status = "Uploaded_Private_Audit_Required"
            else:
                upload_status = f"Uploaded_{actual_states[0].title()}"
        except Exception as exc:
            logger.warning("YouTube upload skipped/failed (%s); outputs saved locally.", exc)

    primary_meta = long_meta if mode == "APPROVED_LONG" else short_meta
    return {
        "job_id": job.job_id,
        "recommended_title": primary_meta["title"],
        "pinned_comment": primary_meta["pinned_comment"],
        "long_mp4": str(long_mp4) if long_mp4 else "",
        "short_mp4": str(short_mp4),
        "thumbnails": [str(p) for p in thumb_paths],
        "long_url": long_url,
        "short_url": short_url,
        "upload_status": upload_status,
    }


async def produce_job_assets(
    job: VerifiedJob,
    mode: str = "APPROVED_LONG",
    upload_to_youtube: bool = True,
) -> dict:
    """Backward-compatible helper used by run_local_demo and direct calls."""
    pkg = generate_video_package(job)
    return await render_and_upload_package(job, pkg, mode=mode, upload_to_youtube=upload_to_youtube)


async def run_approved_queue() -> list[dict]:
    """Run daily hands-off pipeline: Sunday Roundup -> Live Approved Jobs -> Evergreen Fill."""
    sheets = SheetsClient.from_env_optional()
    if not sheets:
        logger.info("Google Sheets not configured; queue skipped.")
        return []

    max_daily_long = max(1, int(get_env("MAX_DAILY_LONG", "1") or "1"))
    max_daily_total = max_daily_long * 2  # Each Long pairs with 1 Short; Shorts take 1 slot each
    already_uploaded_today = count_today_channel_uploads()
    remaining_slots = max(0, max_daily_total - already_uploaded_today)

    if remaining_slots <= 0:
        logger.info("Daily upload cap reached (%d/%d uploads today on YouTube); skipping run.", already_uploaded_today, max_daily_total)
        return []

    results: list[dict] = []
    ist_now = datetime.now(timezone(timedelta(hours=5, minutes=30)))

    # 1. Sunday Weekly CS Recruitment Radar (weekday() == 6)
    if ist_now.weekday() == 6 and remaining_slots >= 2:
        week_id = f"WEEKLY-{ist_now.strftime('%Y-W%W')}"
        if not sheets.has_job_id(week_id):
            active_jobs = sheets.get_active_roundup_jobs()
            if active_jobs:
                logger.info("Building Sunday Weekly CS Recruitment Radar (%s) with %d active jobs", week_id, len(active_jobs))
                syn_job, pkg = generate_weekly_roundup_package(week_id, active_jobs)
                res = await render_and_upload_package(syn_job, pkg, mode="APPROVED_LONG", upload_to_youtube=True)
                weekly_row = sheets.append_job(syn_job, approval_override="WEEKLY_DONE")
                if weekly_row > 1:
                    sheets.update_job_production(
                        row_num=weekly_row,
                        title=res["recommended_title"],
                        pinned_comment=res["pinned_comment"],
                        long_url=res["long_url"],
                        short_url=res["short_url"],
                        upload_status=res["upload_status"],
                    )
                results.append(res)
                remaining_slots -= 2

    # 2. Live Verified Approved Jobs (Always process APPROVED_LONG before APPROVED_SHORT so a 1-slot Short never strands a 2-slot Long pair)
    approved = sheets.get_approved_jobs()
    approved.sort(key=lambda item: 0 if item[2] == "APPROVED_LONG" else 1)
    for row_num, job, approval_mode in approved:
        needed_slots = 2 if approval_mode == "APPROVED_LONG" else 1
        if remaining_slots < needed_slots:
            continue
        try:
            res = await produce_job_assets(job, mode=approval_mode, upload_to_youtube=True)
            sheets.update_job_production(
                row_num=row_num,
                title=res["recommended_title"],
                pinned_comment=res["pinned_comment"],
                long_url=res["long_url"],
                short_url=res["short_url"],
                upload_status=res["upload_status"],
            )
            results.append(res)
            remaining_slots -= needed_slots
            if remaining_slots <= 0:
                break
        except Exception as exc:
            logger.error("Skipped %s due to strict AI/render error (will retry next run): %s", job.job_id, exc)

    # 3. Auto-Fill Empty Slot from Evergreen_Queue
    auto_evergreen = get_env("AUTO_FILL_EVERGREEN", "true").lower() == "true"
    if auto_evergreen and remaining_slots >= 2:
        eg = sheets.get_next_evergreen_topic()
        if eg:
            eg_row, topic_rec = eg
            try:
                syn_job, pkg = generate_evergreen_package(topic_rec)
                res = await render_and_upload_package(syn_job, pkg, mode="APPROVED_LONG", upload_to_youtube=True)
                sheets.mark_evergreen_uploaded(eg_row, res["long_url"] or res["short_url"], res["upload_status"])
                results.append(res)
                remaining_slots -= 2
            except Exception as exc:
                logger.error("Evergreen item %s failed cleanly: %s", topic_rec.get("Idea_ID"), exc)

    return results


if __name__ == "__main__":
    out = asyncio.run(run_approved_queue())
    print(json.dumps(out, indent=2))
