"""Main Radar runner: scans official portals, extracts PDFs, scores, and logs to Sheets."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
import logging
from pathlib import Path

from src.ai.gemini_pipeline import extract_verified_job
from src.config import OUTPUT_DIR, load_org_master
from src.integrations.sheets_client import SheetsClient
from src.radar.pdf_extractor import download_pdf, extract_pdf_text, sha256_bytes
from src.radar.scorer import score_opportunity
from src.radar.scraper import fetch_portal_notices
from src.radar.verifier import compute_source_confidence

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


async def run_radar(max_orgs: int = 25, max_new_jobs: int = 5) -> list[dict]:
    """Scan official portals and push newly verified CS/IT jobs to Google Sheets."""
    orgs = load_org_master()[:max_orgs]
    sheets = SheetsClient.from_env_optional()

    existing_hashes: set[str] = set()
    if sheets:
        existing_hashes = sheets.get_existing_pdf_hashes()

    saved_jobs: list[dict] = []
    sem = asyncio.Semaphore(5)

    async def scan_one(org: dict):
        async with sem:
            return org, await fetch_portal_notices(org)

    results = await asyncio.gather(*(scan_one(o) for o in orgs))

    for org, (page_hash, notices) in results:
        if not notices:
            continue
        for notice in notices:
            if len(saved_jobs) >= max_new_jobs:
                break
            if not notice.is_pdf:
                continue
            pdf_bytes = await download_pdf(notice.target_url)
            if not pdf_bytes:
                continue
            pdf_hash = sha256_bytes(pdf_bytes)
            if pdf_hash in existing_hashes:
                continue

            raw_text = extract_pdf_text(pdf_bytes)
            if len(raw_text) < 200:
                continue

            job = extract_verified_job(
                raw_text=raw_text,
                org_name=org["org_name"],
                org_category=org["category"],
                official_url=notice.official_url,
                pdf_url=notice.target_url,
                pdf_sha256=pdf_hash,
            )
            if not job:
                continue

            job.source_confidence_score = compute_source_confidence(
                official_url=job.official_url,
                pdf_url=job.notification_pdf,
                advt_number=job.advt_number,
                apply_url_live=bool(job.apply_portal_url),
                has_conflict=bool(job.conflicts_or_warnings),
                verified_today=True,
            )
            cs_pts, opp_score, priority = score_opportunity(job)
            job.cs_relevance_score = cs_pts
            job.opportunity_score = opp_score
            job.video_priority = priority
            job.last_verified_date = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

            existing_hashes.add(pdf_hash)
            record = job.model_dump()
            saved_jobs.append(record)

            if sheets:
                sheets.append_job(job)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_file = OUTPUT_DIR / "latest_radar_scan.json"
    out_file.write_text(json.dumps(saved_jobs, indent=2), encoding="utf-8")
    logger.info("Radar completed. Newly discovered & verified jobs: %d", len(saved_jobs))
    return saved_jobs


if __name__ == "__main__":
    asyncio.run(run_radar())
