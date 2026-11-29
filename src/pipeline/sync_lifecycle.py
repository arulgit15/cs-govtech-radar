"""Daily lifecycle check (mark expired deadlines Closed) + YouTube analytics sync."""

from __future__ import annotations

import logging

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
    logger.info("Lifecycle sync done. Expired jobs closed: %d | Videos synced: %d", closed, len(stats))


if __name__ == "__main__":
    run_lifecycle_sync()
