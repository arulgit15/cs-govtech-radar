"""Daily lifecycle check (mark expired deadlines Closed) + YouTube analytics sync."""

from __future__ import annotations

import logging

from src.growth.analytics_learner import run_analytics_learning
from src.growth.phase2_engine import run_phase2_analytics
from src.growth.phase3_optimizer import run_phase3_optimization
from src.integrations.sheets_client import SheetsClient
from src.integrations.youtube_uploader import fetch_recent_video_stats

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


def run_lifecycle_sync() -> None:
    sheets = SheetsClient.from_env_optional()
    if not sheets:
        logger.warning("Google Sheets not configured; lifecycle sync skipped.")
        return

    closed = sheets.close_expired_jobs()
    stats = fetch_recent_video_stats(max_results=15)
    if stats:
        sheets.append_analytics_rows(stats)
    try:
        rep = run_analytics_learning()
        logger.info("Analytics learning updated: %d videos analyzed.", rep.get("total_videos_analyzed", 0))
    except Exception as exc:
        logger.warning("Analytics learning skipped cleanly: %s", exc)
    try:
        p2 = run_phase2_analytics()
        logger.info(
            "Phase 2 analytics DB updated: %d videos, %d snapshots, %d flagged.",
            p2.get("total_videos", 0),
            p2.get("db_snapshot_count", 0),
            p2.get("flagged_videos_count", 0),
        )
    except Exception as exc:
        logger.warning("Phase 2 analytics skipped cleanly: %s", exc)
    try:
        p3 = run_phase3_optimization(refresh_phase2=False)
        logger.info(
            "Phase 3 weekly optimizer updated: oauth_ready=%s | videos=%d | experiments=%d",
            p3.get("oauth_scope_audit", {}).get("oauth_ready"),
            p3.get("total_videos", 0),
            len(p3.get("experiments", [])),
        )
    except Exception as exc:
        logger.warning("Phase 3 optimizer skipped cleanly: %s", exc)
    logger.info("Lifecycle sync done. Expired jobs closed: %d | Videos synced: %d", closed, len(stats))


if __name__ == "__main__":
    run_lifecycle_sync()
