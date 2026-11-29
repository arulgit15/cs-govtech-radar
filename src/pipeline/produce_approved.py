"""Produce long-form MP4 (clean + native CC), Short MP4 (WordBoundary captions), 3 logo thumbnails, and auto-publish."""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path

from src.ai.gemini_pipeline import generate_video_package
from src.audio.tts_engine import synthesize_scenes
from src.config import OUTPUT_DIR, get_env
from src.integrations.sheets_client import SheetsClient
from src.integrations.youtube_uploader import upload_video
from src.models import VerifiedJob
from src.thumbnails.generate_thumbnails import generate_thumbnails_for_job
from src.video.scene_renderer import render_scenes_to_png
from src.video.video_composer import compose_video

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


async def produce_job_assets(
    job: VerifiedJob,
    mode: str = "APPROVED_LONG",
    upload_to_youtube: bool = True,
) -> dict:
    """Build complete audio, video, Short, 3 logo thumbnails, and publish per DEFAULT_PRIVACY_STATUS."""
    job_dir = OUTPUT_DIR / job.job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    pkg = generate_video_package(job)
    (job_dir / "video_package.json").write_text(pkg.model_dump_json(indent=2), encoding="utf-8")

    # 1. Generate 3 distinct 1280x720 thumbnails with official org logo/emblem
    thumb_paths = await generate_thumbnails_for_job(job, job_dir / "thumbnails")

    long_mp4: Path | None = None
    long_srt: Path | None = None
    if mode == "APPROVED_LONG":
        long_audio_dir = job_dir / "audio_long"
        long_scene_auds, long_wav, long_srt = await synthesize_scenes(
            pkg.long_scenes, long_audio_dir, words_per_cue=8
        )
        long_pngs = await render_scenes_to_png(pkg.long_scenes, job, job_dir / "frames_long", is_short=False)
        # Keep 16:9 visuals unobstructed; upload SRT as native YouTube Closed Captions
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

    # 2. Companion 9:16 Short with millisecond-synced 4-word WordBoundary captions
    short_audio_dir = job_dir / "audio_short"
    short_scene_auds, short_wav, short_srt = await synthesize_scenes(
        pkg.short_scenes, short_audio_dir, words_per_cue=4
    )
    short_pngs = await render_scenes_to_png(pkg.short_scenes, job, job_dir / "frames_short", is_short=True)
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
                    title=pkg.recommended_title,
                    description=pkg.description,
                    tags=pkg.hashtags,
                    thumbnail_path=thumb_paths[0] if thumb_paths else None,
                    srt_path=long_srt,
                    privacy_status=target_privacy,
                )
                actual_states.append(st_long)
            short_title = f"{job.organization.split('(')[0].strip()}: {job.job_title} #Shorts"
            short_url, st_short = upload_video(
                video_path=short_mp4,
                title=short_title[:95],
                description=pkg.description,
                tags=pkg.hashtags + ["Shorts"],
                thumbnail_path=None,
                srt_path=short_srt,
                privacy_status=target_privacy,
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

    return {
        "job_id": job.job_id,
        "recommended_title": pkg.recommended_title,
        "pinned_comment": pkg.pinned_comment,
        "long_mp4": str(long_mp4) if long_mp4 else "",
        "short_mp4": str(short_mp4),
        "thumbnails": [str(p) for p in thumb_paths],
        "long_url": long_url,
        "short_url": short_url,
        "upload_status": upload_status,
    }


async def run_approved_queue(max_per_run: int = 2) -> list[dict]:
    """Process approved rows from Google Sheets and update status after render/upload."""
    sheets = SheetsClient.from_env_optional()
    if not sheets:
        logger.info("Google Sheets not configured; nothing to pull from approval queue.")
        return []

    approved = sheets.get_approved_jobs()[:max_per_run]
    results: list[dict] = []
    for row_num, job, approval_mode in approved:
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
    return results


if __name__ == "__main__":
    out = asyncio.run(run_approved_queue())
    print(json.dumps(out, indent=2))
