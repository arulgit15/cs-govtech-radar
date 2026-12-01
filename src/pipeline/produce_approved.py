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
from src.models import SceneSpec, VerifiedJob, VideoPackage
from src.thumbnails.generate_thumbnails import generate_thumbnails_for_job
from src.thumbnails.logo_fetcher import fetch_org_logo_data_uri
from src.video.character_rigs import ThemeId, resolve_mascot_theme
from src.video.scene_renderer import render_animated_scenes
from src.video.video_composer import compose_video

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


def _with_animated_outro(scenes: list[SceneSpec], job: VerifiedJob, is_short: bool) -> list[SceneSpec]:
    """Append a dedicated LIKE/COMMENT/SHARE/SUBSCRIBE animated end card if not already present."""
    if scenes and (scenes[-1].visual_type or "").upper() == "OUTRO_CTA":
        return scenes
    next_id = (scenes[-1].scene_id + 1) if scenes else 1
    org_short = job.organization.split("(")[0].strip()
    outro = SceneSpec(
        scene_id=next_id,
        section_label="ENGAGE & SUBSCRIBE",
        visual_type="OUTRO_CTA",
        headline="Like, Comment Your Degree & Subscribe!",
        highlight_badge="Official Links Below",
        bullets=[],
        narration=(
            f"Comment your degree below, share this alert, and subscribe to CS GovTech Radar!"
            if is_short
            else f"Found this {org_short} breakdown useful? Tap Like, comment your degree BTech, MCA, or BCA below, share with friends, and subscribe to CS GovTech Radar!"
        ),
    )
    return list(scenes) + [outro]


async def render_and_upload_package(
    job: VerifiedJob,
    pkg: VideoPackage,
    mode: str = "APPROVED_LONG",
    upload_to_youtube: bool = True,
    theme_override: Optional[ThemeId] = None,
) -> dict:
    """Shared renderer + uploader for Live Jobs, Evergreen Guides, and Weekly Roundups."""
    job_dir = OUTPUT_DIR / job.job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    theme_id = resolve_mascot_theme(job, explicit_theme=theme_override)

    long_scenes = _with_animated_outro(pkg.long_scenes, job, is_short=False)
    short_scenes = _with_animated_outro(pkg.short_scenes, job, is_short=True)
    final_pkg = pkg.model_copy(update={"long_scenes": long_scenes, "short_scenes": short_scenes})
    (job_dir / "video_package.json").write_text(final_pkg.model_dump_json(indent=2), encoding="utf-8")

    logo_uri = await fetch_org_logo_data_uri(job.organization, job.official_url)
    thumb_paths = await generate_thumbnails_for_job(
        job, job_dir / "thumbnails", preset_concepts=final_pkg.thumbnail_concepts
    )

    long_mp4: Optional[Path] = None
    long_srt: Optional[Path] = None
    long_scene_auds = []
    if mode == "APPROVED_LONG":
        long_audio_dir = job_dir / "audio_long"
        long_scene_auds, long_wav, long_srt = await synthesize_scenes(
            long_scenes, long_audio_dir, words_per_cue=8
        )
        long_clips = await render_animated_scenes(
            long_scenes,
            job,
            job_dir / "frames_long",
            is_short=False,
            logo_data_uri=logo_uri,
            theme_id=theme_id,
        )
        long_mp4 = compose_video(
            scene_pngs=long_clips,
            scene_audios=long_scene_auds,
            master_wav=long_wav,
            srt_path=long_srt,
            out_mp4=job_dir / f"{job.job_id}_long.mp4",
            work_dir=job_dir / "compose_long",
            is_short=False,
            burn_subtitles=False,
            add_sfx=True,
        )

    short_audio_dir = job_dir / "audio_short"
    short_scene_auds, short_wav, short_srt = await synthesize_scenes(
        short_scenes, short_audio_dir, words_per_cue=3
    )
    short_clips = await render_animated_scenes(
        short_scenes,
        job,
        job_dir / "frames_short",
        is_short=True,
        logo_data_uri=logo_uri,
        theme_id=theme_id,
    )
    short_mp4 = compose_video(
        scene_pngs=short_clips,
        scene_audios=short_scene_auds,
        master_wav=short_wav,
        srt_path=short_srt,
        out_mp4=job_dir / f"{job.job_id}_short.mp4",
        work_dir=job_dir / "compose_short",
        is_short=True,
        burn_subtitles=True,
        add_sfx=True,
    )

    long_meta = build_seo_long_metadata(job, final_pkg, long_scene_auds)
    short_meta = build_seo_short_metadata(job, final_pkg, long_url="")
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

            short_meta = build_seo_short_metadata(job, final_pkg, long_url=long_url)
            try:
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
            except Exception as short_exc:
                if long_url:
                    logger.warning("Short upload failed after Long succeeded (%s): %s", job.job_id, short_exc)
                else:
                    raise

            if actual_states and all(s == "public" for s in actual_states) and (short_url or mode != "APPROVED_LONG"):
                upload_status = "Published_Public"
            elif long_url and not short_url:
                upload_status = "Partial_Long_Only"
            elif target_privacy == "public" and any(s == "private" for s in actual_states):
                upload_status = "Uploaded_Private_Audit_Required"
            elif actual_states:
                upload_status = f"Uploaded_{actual_states[0].title()}"
            else:
                upload_status = "Upload_Failed_Retry"
        except Exception as exc:
            logger.warning("YouTube upload skipped/failed (%s); marked for automatic retry.", exc)
            upload_status = "Upload_Failed_Retry"

    primary_meta = long_meta if mode == "APPROVED_LONG" else short_meta
    return {
        "job_id": job.job_id,
        "mascot_theme": theme_id,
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


def _is_breaking_job(job: VerifiedJob, approval_mode: str, breaking_mode: bool) -> bool:
    """Return True when a live job qualifies for the Breaking emergency upload slot."""
    if approval_mode != "APPROVED_LONG":
        return False
    score = int(getattr(job, "opportunity_score", 0) or 0)
    if job.recruitment_type == "Permanent" and score >= 86:
        return True
    return breaking_mode and (score >= 82 or job.video_priority == "Immediate")


async def _try_produce_evergreen(sheets: SheetsClient, label: str) -> Optional[dict]:
    """Pop next queued Evergreen topic, render Long+Short, upload, and mark done ONLY when uploaded."""
    eg = sheets.get_next_evergreen_topic()
    if not eg:
        return None
    eg_row, topic_rec = eg
    try:
        logger.info("%s: producing Evergreen topic %s", label, topic_rec.get("Idea_ID"))
        syn_job, pkg = generate_evergreen_package(topic_rec)
        res = await render_and_upload_package(syn_job, pkg, mode="APPROVED_LONG", upload_to_youtube=True)
        uploaded_url = res.get("long_url") or res.get("short_url")
        if uploaded_url:
            sheets.mark_evergreen_uploaded(eg_row, uploaded_url, res["upload_status"])
            return res
        logger.warning("Evergreen %s did not upload (%s); keeping QUEUED for next retry.", topic_rec.get("Idea_ID"), res.get("upload_status"))
        return None
    except Exception as exc:
        logger.error("Evergreen item %s failed cleanly (stays QUEUED): %s", topic_rec.get("Idea_ID"), exc)
        return None


async def run_approved_queue() -> list[dict]:
    """Run daily hands-off pipeline: Sunday Roundup -> Breaking / Wed-Sat Evergreen -> Live Approved -> Evergreen Fill."""
    sheets = SheetsClient.from_env_optional()
    if not sheets:
        logger.info("Google Sheets not configured; queue skipped.")
        return []

    max_daily_long = max(1, int(get_env("MAX_DAILY_LONG", "1") or "1"))
    max_daily_total = max_daily_long * 2  # Each Long pairs with 1 Short; Shorts take 1 slot each
    breaking_mode = get_env("BREAKING_MODE", "false").lower() == "true"
    already_uploaded_today = count_today_channel_uploads()
    remaining_slots = max(0, max_daily_total - already_uploaded_today)

    approved = sheets.get_approved_jobs()
    approved.sort(
        key=lambda item: (
            0 if item[2] == "APPROVED_LONG" else 1,
            -int(getattr(item[1], "opportunity_score", 0) or 0),
        )
    )
    has_breaking_job = any(_is_breaking_job(job, mode, breaking_mode) for _, job, mode in approved)

    # Allow at most +1 emergency Breaking pair (2 slots) per day above base cap so afternoon Tier-1 releases never wait
    if remaining_slots < 2 and has_breaking_job and already_uploaded_today < max_daily_total + 2:
        logger.info(
            "Opening emergency Breaking Alert slot (uploaded_today=%d, base_cap=%d).",
            already_uploaded_today,
            max_daily_total,
        )
        remaining_slots = 2

    if remaining_slots <= 0:
        logger.info("Daily upload cap reached (%d/%d uploads today on YouTube); skipping run.", already_uploaded_today, max_daily_total)
        return []

    results: list[dict] = []
    ist_now = datetime.now(timezone(timedelta(hours=5, minutes=30)))
    auto_evergreen = get_env("AUTO_FILL_EVERGREEN", "true").lower() == "true"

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

    # 1b. Scheduled Evergreen Search-Magnet Days (Wed=2, Sat=5) when no breaking Tier-1 job is waiting & today is fresh
    is_scheduled_eg_day = ist_now.weekday() in (2, 5)
    if auto_evergreen and is_scheduled_eg_day and not has_breaking_job and already_uploaded_today == 0 and remaining_slots >= 2:
        eg_res = await _try_produce_evergreen(sheets, "Scheduled Search-Magnet Evergreen Day")
        if eg_res:
            results.append(eg_res)
            remaining_slots -= 2

    # 2. Live Verified Approved Jobs (Always process APPROVED_LONG before APPROVED_SHORT so a 1-slot Short never strands a 2-slot Long pair)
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
            if res.get("long_url") or res.get("short_url"):
                results.append(res)
                remaining_slots -= needed_slots
            if remaining_slots <= 0:
                break
        except Exception as exc:
            logger.error("Skipped %s due to strict AI/render error (will retry next run): %s", job.job_id, exc)

    # 3. Auto-Fill Empty Slot from Evergreen_Queue
    if auto_evergreen and remaining_slots >= 2:
        eg_res = await _try_produce_evergreen(sheets, "Evergreen Fallback Slot")
        if eg_res:
            results.append(eg_res)
            remaining_slots -= 2

    return results


if __name__ == "__main__":
    out = asyncio.run(run_approved_queue())
    print(json.dumps(out, indent=2))
