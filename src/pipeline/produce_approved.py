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
from src.growth.qc_engine import build_growth_engine_report
from src.integrations.seo_formatter import (
    build_seo_long_metadata,
    build_seo_short_metadata,
    pick_playlist_title,
)
from src.integrations.sheets_client import SheetsClient
from src.integrations.youtube_uploader import (
    count_today_channel_uploads,
    count_today_uploads_by_type,
    upload_video,
)
from src.models import SceneSpec, VerifiedJob, VideoPackage
from src.thumbnails.generate_thumbnails import generate_thumbnails_for_job, select_rotated_thumbnail
from src.thumbnails.logo_fetcher import fetch_org_logo_data_uri
from src.video.character_rigs import ThemeId, resolve_mascot_theme
from src.video.pdf_proof import prepare_pdf_proof_pages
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
            f"Comment your degree below, share this alert, and subscribe to LucidPrep!"
            if is_short
            else f"Found this {org_short} breakdown useful? Tap Like, comment your degree BTech, MCA, or BCA below, share with friends, and subscribe to LucidPrep!"
        ),
    )
    return list(scenes) + [outro]


async def render_and_upload_package(
    job: VerifiedJob,
    pkg: VideoPackage,
    mode: str = "APPROVED_LONG",
    upload_to_youtube: bool = True,
    theme_override: Optional[ThemeId] = None,
    slot_mode: str = "long_plus_short",
) -> dict:
    """Shared renderer + uploader for Live Jobs, Evergreen Guides, Compilations & Shorts."""
    job_dir = OUTPUT_DIR / job.job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    theme_id = resolve_mascot_theme(job, explicit_theme=theme_override)

    do_long = mode == "APPROVED_LONG" and slot_mode in ("long_only", "long_plus_short")
    do_short = slot_mode in ("short_only", "long_plus_short") or mode == "APPROVED_SHORT"

    long_scenes = _with_animated_outro(pkg.long_scenes, job, is_short=False)
    short_scenes = _with_animated_outro(pkg.short_scenes, job, is_short=True)
    final_pkg = pkg.model_copy(update={"long_scenes": long_scenes, "short_scenes": short_scenes})
    (job_dir / "video_package.json").write_text(final_pkg.model_dump_json(indent=2), encoding="utf-8")

    logo_uri = await fetch_org_logo_data_uri(job.organization, job.official_url)
    thumb_paths = (
        await generate_thumbnails_for_job(job, job_dir / "thumbnails", preset_concepts=final_pkg.thumbnail_concepts)
        if do_long
        else []
    )
    chosen_thumb = select_rotated_thumbnail(job, thumb_paths)

    long_mp4: Optional[Path] = None
    long_srt: Optional[Path] = None
    long_scene_auds = []
    if do_long:
        long_audio_dir = job_dir / "audio_long"
        pdf_proofs = await prepare_pdf_proof_pages(job, job_dir / "pdf_proof")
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
            pdf_proof_pages=pdf_proofs,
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

    short_mp4: Optional[Path] = None
    short_srt: Optional[Path] = None
    if do_short:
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

    # Master Prompt Section 9 & 12: 100-Point QC Gate + Stage-by-Stage Structured JSON
    strict_qc = get_env("STRICT_QC_GATE", "false").lower() == "true"
    qc_min_score = int(get_env("QC_MIN_SCORE", "80") or "80")
    primary_is_short = not do_long and do_short
    primary_meta_pre = short_meta if primary_is_short else long_meta
    primary_meta_pre["playlist"] = pick_playlist_title(job, is_short=primary_is_short)
    growth_report = build_growth_engine_report(
        job, final_pkg, primary_meta_pre, is_short=primary_is_short, min_score=qc_min_score
    )
    (job_dir / "growth_engine_report.json").write_text(growth_report.model_dump_json(indent=2), encoding="utf-8")

    if upload_to_youtube and strict_qc and growth_report.decision != "PUBLISH":
        logger.warning(
            "QC GATE BLOCKED %s (%s: %d/100): %s",
            job.job_id,
            growth_report.decision,
            growth_report.quality_score.total,
            growth_report.manual_review_reason,
        )
        return {
            "job_id": job.job_id,
            "mascot_theme": theme_id,
            "recommended_title": primary_meta_pre["title"],
            "pinned_comment": primary_meta_pre["pinned_comment"],
            "long_mp4": str(long_mp4) if long_mp4 else "",
            "short_mp4": str(short_mp4) if short_mp4 else "",
            "thumbnails": [str(p) for p in thumb_paths],
            "selected_thumbnail": str(chosen_thumb) if chosen_thumb else "",
            "long_url": "",
            "short_url": "",
            "upload_status": "QC_Manual_Review",
            "qc_score": growth_report.quality_score.total,
            "qc_decision": growth_report.decision,
        }

    if upload_to_youtube:
        try:
            actual_states: list[str] = []
            if do_long and long_mp4 and long_mp4.exists():
                long_url, st_long = upload_video(
                    video_path=long_mp4,
                    title=long_meta["title"],
                    description=long_meta["description"],
                    tags=long_meta["tags"],
                    thumbnail_path=chosen_thumb,
                    srt_path=long_srt,
                    comment_text=long_meta["pinned_comment"],
                    privacy_status=target_privacy,
                    playlist_title=pick_playlist_title(job, is_short=False),
                )
                actual_states.append(st_long)

            short_meta = build_seo_short_metadata(job, final_pkg, long_url=long_url)
            if do_short and short_mp4 and short_mp4.exists():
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

            if actual_states and all(s == "public" for s in actual_states) and (not do_short or short_url):
                upload_status = "Published_Public"
            elif do_long and do_short and long_url and not short_url:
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

    use_long_meta = do_long and (mode == "APPROVED_LONG" or not do_short)
    primary_meta = long_meta if use_long_meta else short_meta
    return {
        "job_id": job.job_id,
        "mascot_theme": theme_id,
        "recommended_title": primary_meta["title"],
        "pinned_comment": primary_meta["pinned_comment"],
        "long_mp4": str(long_mp4) if long_mp4 else "",
        "short_mp4": str(short_mp4) if short_mp4 else "",
        "thumbnails": [str(p) for p in thumb_paths],
        "selected_thumbnail": str(chosen_thumb) if chosen_thumb else "",
        "long_url": long_url,
        "short_url": short_url,
        "upload_status": upload_status,
    }


async def produce_job_assets(
    job: VerifiedJob,
    mode: str = "APPROVED_LONG",
    upload_to_youtube: bool = True,
    slot_mode: str = "long_plus_short",
) -> dict:
    """Backward-compatible helper used by run_local_demo and direct calls."""
    pkg = generate_video_package(job)
    return await render_and_upload_package(
        job, pkg, mode=mode, upload_to_youtube=upload_to_youtube, slot_mode=slot_mode
    )


def _is_breaking_job(job: VerifiedJob, approval_mode: str, breaking_mode: bool) -> bool:
    """Return True when a live job qualifies for the Breaking emergency upload slot."""
    if approval_mode != "APPROVED_LONG":
        return False
    score = int(getattr(job, "opportunity_score", 0) or 0)
    if job.recruitment_type == "Permanent" and score >= 86:
        return True
    return breaking_mode and (score >= 82 or job.video_priority == "Immediate")


async def _try_produce_evergreen(
    sheets: SheetsClient,
    label: str,
    slot_mode: str = "long_plus_short",
) -> Optional[dict]:
    """Pop next queued Evergreen topic, render requested slot(s), upload, and mark status ONLY when uploaded."""
    for_short = slot_mode == "short_only"
    try:
        eg = sheets.get_next_evergreen_topic(for_short=for_short)
    except TypeError:
        eg = sheets.get_next_evergreen_topic()
    if not eg:
        return None
    eg_row, topic_rec = eg
    try:
        logger.info("%s (%s): producing Evergreen topic %s", label, slot_mode, topic_rec.get("Idea_ID"))
        syn_job, pkg = generate_evergreen_package(topic_rec)
        res = await render_and_upload_package(
            syn_job,
            pkg,
            mode="APPROVED_SHORT" if for_short else "APPROVED_LONG",
            upload_to_youtube=True,
            slot_mode=slot_mode,
        )
        uploaded_url = res.get("short_url") if for_short else (res.get("long_url") or res.get("short_url"))
        if uploaded_url:
            status_val = "SHORT_DONE" if for_short else res["upload_status"]
            sheets.mark_evergreen_uploaded(eg_row, uploaded_url, status_val)
            return res
        logger.warning("Evergreen %s did not upload (%s); keeping QUEUED for next retry.", topic_rec.get("Idea_ID"), res.get("upload_status"))
        return None
    except Exception as exc:
        logger.error("Evergreen item %s failed cleanly (stays QUEUED): %s", topic_rec.get("Idea_ID"), exc)
        return None


async def _try_produce_compilation(
    sheets: SheetsClient,
    ist_now: datetime,
    slot_mode: str,
) -> Optional[dict]:
    """Bundle currently active CS openings into Sunday Roundup or a 3-day Top-Active Compilation."""
    is_sunday = ist_now.weekday() == 6
    if is_sunday:
        comp_id = f"WEEKLY-{ist_now.strftime('%Y-W%W')}"
        if sheets.has_job_id(comp_id):
            return None
    else:
        recent_ids = [f"TOP-{(ist_now - timedelta(days=d)).strftime('%Y-%m-%d')}" for d in range(3)]
        if any(sheets.has_job_id(cid) for cid in recent_ids):
            return None
        comp_id = recent_ids[0]

    active_jobs = sheets.get_active_roundup_jobs() if hasattr(sheets, "get_active_roundup_jobs") else []
    if len(active_jobs) < (1 if is_sunday else 3):
        return None

    logger.info("Building %s with %d active CS jobs", comp_id, len(active_jobs))
    syn_job, pkg = generate_weekly_roundup_package(comp_id, active_jobs, compilation_mode=not is_sunday)
    res = await render_and_upload_package(
        syn_job,
        pkg,
        mode="APPROVED_LONG",
        upload_to_youtube=True,
        slot_mode=slot_mode,
    )
    if res.get("long_url") or res.get("short_url"):
        row_num = sheets.append_job(syn_job, approval_override="WEEKLY_DONE")
        if row_num > 1:
            sheets.update_job_production(
                row_num=row_num,
                title=res["recommended_title"],
                pinned_comment=res["pinned_comment"],
                long_url=res["long_url"],
                short_url=res["short_url"],
                upload_status=res["upload_status"],
            )
        return res
    return None


def _resolve_staggered_slot(
    raw_slot: str,
    ist_now: datetime,
    longs_today: int,
    shorts_today: int,
    max_long: int,
    max_short: int,
    has_breaking: bool,
) -> str:
    """Choose staggered slot ('short_only' or 'long_only') respecting independent daily caps."""
    if raw_slot in ("short_only", "long_only"):
        if raw_slot == "short_only":
            return "short_only" if (shorts_today < max_short or has_breaking) else "none"
        return "long_only" if (longs_today < max_long or (has_breaking and longs_today < max_long + 1)) else "none"

    # raw_slot == "auto": prefer Short in morning/afternoon peaks, Long in study/evening peaks
    short_open = shorts_today < max_short
    long_open = longs_today < max_long
    if ist_now.hour in (6, 7, 8, 9, 15, 16, 17) and short_open:
        return "short_only"
    if long_open:
        return "long_only"
    if short_open:
        return "short_only"
    if has_breaking and longs_today < max_long + 1:
        return "long_only"
    return "none"


async def run_approved_queue() -> list[dict]:
    """Run staggered 2-Long + 2-Short daily hands-off pipeline (or legacy pair mode when SLOT_MODE unset)."""
    sheets = SheetsClient.from_env_optional()
    if not sheets:
        logger.info("Google Sheets not configured; queue skipped.")
        return []

    raw_slot = get_env("SLOT_MODE", "").strip().lower()
    breaking_mode = get_env("BREAKING_MODE", "false").lower() == "true"
    ist_now = datetime.now(timezone(timedelta(hours=5, minutes=30)))
    auto_evergreen = get_env("AUTO_FILL_EVERGREEN", "true").lower() == "true"

    approved = sheets.get_approved_jobs()
    approved.sort(
        key=lambda item: (
            0 if item[2] == "APPROVED_LONG" else 1,
            -int(getattr(item[1], "opportunity_score", 0) or 0),
        )
    )
    has_breaking_job = any(_is_breaking_job(job, mode, breaking_mode) for _, job, mode in approved)

    # Staggered 2-Long + 2-Short mode (used in 02_produce_and_upload.yml & Apps Script triggers)
    if raw_slot in ("auto", "short_only", "long_only") and not (
        raw_slot == "auto" and breaking_mode and has_breaking_job
    ):
        max_long = max(1, int(get_env("MAX_DAILY_LONG", "2") or "2"))
        max_short = max(1, int(get_env("MAX_DAILY_SHORT", "2") or "2"))
        longs_today, shorts_today = count_today_uploads_by_type()
        active_slot = _resolve_staggered_slot(
            raw_slot, ist_now, longs_today, shorts_today, max_long, max_short, has_breaking_job
        )
        if active_slot == "none":
            logger.info(
                "Daily staggered caps met (Longs: %d/%d, Shorts: %d/%d); skipping run.",
                longs_today, max_long, shorts_today, max_short,
            )
            return []

        results: list[dict] = []
        if active_slot == "short_only":
            # 1. Live APPROVED_SHORT alerts first
            for row_num, job, approval_mode in approved:
                if approval_mode != "APPROVED_SHORT":
                    continue
                try:
                    res = await produce_job_assets(job, mode="APPROVED_SHORT", upload_to_youtube=True, slot_mode="short_only")
                    sheets.update_job_production(
                        row_num=row_num,
                        title=res["recommended_title"],
                        pinned_comment=res["pinned_comment"],
                        long_url=res["long_url"],
                        short_url=res["short_url"],
                        upload_status=res["upload_status"],
                    )
                    if res.get("short_url"):
                        return [res]
                except Exception as exc:
                    logger.error("Skipped Short %s cleanly: %s", job.job_id, exc)
            # 2. Otherwise high-engagement Prep Bite / Career / Salary Short from Evergreen_Queue
            if auto_evergreen:
                eg_res = await _try_produce_evergreen(sheets, "Staggered Short Slot", slot_mode="short_only")
                if eg_res:
                    return [eg_res]
            return results

        # active_slot == "long_only"
        # Live breaking/high-value CS recruitments ALWAYS take top priority over filler essays
        for row_num, job, approval_mode in approved:
            if approval_mode != "APPROVED_LONG":
                continue
            try:
                res = await produce_job_assets(job, mode="APPROVED_LONG", upload_to_youtube=True, slot_mode="long_only")
                sheets.update_job_production(
                    row_num=row_num,
                    title=res["recommended_title"],
                    pinned_comment=res["pinned_comment"],
                    long_url=res["long_url"],
                    short_url=res["short_url"],
                    upload_status=res["upload_status"],
                )
                if res.get("long_url"):
                    return [res]
            except Exception as exc:
                logger.error("Skipped Long %s cleanly: %s", job.job_id, exc)

        # Sunday Weekly Radar or 3-day Active CS Compilation when daily live queue is empty
        comp_res = await _try_produce_compilation(sheets, ist_now, slot_mode="long_only")
        if comp_res:
            return [comp_res]

        if auto_evergreen:
            eg_res = await _try_produce_evergreen(sheets, "Staggered Evergreen Long", slot_mode="long_only")
            if eg_res:
                return [eg_res]
        return results

    # Legacy pair mode (used by direct CLI/local runs & unit tests when SLOT_MODE is unset)
    max_daily_long = max(1, int(get_env("MAX_DAILY_LONG", "1") or "1"))
    max_daily_total = max_daily_long * 2
    already_uploaded_today = count_today_channel_uploads()
    remaining_slots = max(0, max_daily_total - already_uploaded_today)

    if remaining_slots < 2 and has_breaking_job and already_uploaded_today < max_daily_total + 2:
        remaining_slots = 2

    if remaining_slots <= 0:
        logger.info("Daily upload cap reached (%d/%d uploads today on YouTube); skipping run.", already_uploaded_today, max_daily_total)
        return []

    results = []
    if ist_now.weekday() == 6 and remaining_slots >= 2:
        comp_res = await _try_produce_compilation(sheets, ist_now, slot_mode="long_plus_short")
        if comp_res:
            results.append(comp_res)
            remaining_slots -= 2

    is_scheduled_eg_day = ist_now.weekday() in (2, 5)
    if auto_evergreen and is_scheduled_eg_day and not has_breaking_job and already_uploaded_today == 0 and remaining_slots >= 2:
        eg_res = await _try_produce_evergreen(sheets, "Scheduled Search-Magnet Evergreen Day", slot_mode="long_plus_short")
        if eg_res:
            results.append(eg_res)
            remaining_slots -= 2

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

    if auto_evergreen and remaining_slots >= 2:
        eg_res = await _try_produce_evergreen(sheets, "Evergreen Fallback Slot", slot_mode="long_plus_short")
        if eg_res:
            results.append(eg_res)
            remaining_slots -= 2

    return results


if __name__ == "__main__":
    out = asyncio.run(run_approved_queue())
    print(json.dumps(out, indent=2))
