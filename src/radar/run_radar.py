"""Main Radar runner: scans all 125+ portals (PDF + 2-hop HTML), strictly filters CS/IT/Teaching/Research, and scores."""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import json
import logging
import os
import re
import time

from src.ai.gemini_pipeline import extract_verified_job
from src.config import OUTPUT_DIR, get_env, load_org_master
from src.integrations.sheets_client import SheetsClient
from src.radar.date_parser import is_job_live, normalize_iso_date, resolve_deadline
from src.radar.pdf_extractor import CS_PAGE_PATTERN, download_pdf, extract_pdf_text, sha256_bytes
from src.radar.scorer import score_opportunity
from src.radar.scraper import fetch_portal_notices, resolve_html_notice
from src.radar.third_party_discovery import fetch_verified_third_party_notices
from src.radar.verifier import compute_source_confidence

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

_NON_VACANCY_RE = re.compile(
    r"(selection[\s_-]?list|merit[\s_-]?list|final[\s_-]?result|corrigendum|"
    r"tender|admit[\s_-]?card|answer[\s_-]?key|shortlisted[\s_-]?candidates|"
    r"selected[\s_-]?candidates|wait(?:ing)?[\s_-]?list|provisional[\s_-]?list|"
    r"annual[\s_-]?report|corporate[\s_-]?plan|union[\s_-]?budget|interest[\s_-]?rate|"
    r"co[\s_-]?lending|using[\s_-]?scribe|handbook|hm[\s_-]?manual)",
    re.IGNORECASE,
)


async def run_radar(
    max_orgs: int = 150,
    max_new_jobs: int = 12,
    max_runtime_sec: int = 660,
    vip_only: bool = False,
) -> list[dict]:
    """Scan seeded official portals + verified third-party leads under a safe runtime budget."""
    started = time.monotonic()
    vip_mode = vip_only or get_env("VIP_ONLY", "false").lower() == "true"
    effective_orgs = min(max_orgs, 25) if vip_mode else max_orgs
    effective_max_jobs = min(max_new_jobs, 8) if vip_mode else max_new_jobs
    effective_runtime = min(max_runtime_sec, 240) if vip_mode else max_runtime_sec

    orgs = load_org_master()[:effective_orgs]
    sheets = SheetsClient.from_env_optional()

    existing_hashes: set[str] = set()
    existing_sigs: set[tuple[str, str]] = set()
    existing_ids: set[str] = set()
    if sheets:
        existing_hashes = sheets.get_existing_pdf_hashes()
        existing_sigs = sheets.get_existing_job_signatures()
        existing_ids = sheets.get_existing_job_ids()

    auto_min = int(get_env("AUTO_APPROVE_MIN_SCORE", "58") or "0")
    saved_jobs: list[dict] = []
    breaking_count = 0
    sem = asyncio.Semaphore(8)

    async def scan_one(org: dict):
        async with sem:
            return org, await fetch_portal_notices(org)

    portal_results, third_party_leads = await asyncio.gather(
        asyncio.gather(*(scan_one(o) for o in orgs)),
        fetch_verified_third_party_notices(),
    )
    if vip_mode:
        # In fast VIP mode, prioritize high-velocity breaking feeds first, then Tier-1 CS portals
        results = list(third_party_leads) + list(portal_results)
    else:
        # Full sweep: breaking third-party official leads + flagship portals first, then long-tail portals
        results = list(third_party_leads) + list(portal_results[:30]) + list(portal_results[30:])

    seen_pdf_urls: set[str] = set()
    for org, notice_payload in results:
        notices = notice_payload[1] if isinstance(notice_payload, tuple) and len(notice_payload) == 2 else notice_payload
        if time.monotonic() - started >= effective_runtime:
            logger.warning("Radar soft timeout (%ds) reached cleanly; saving progress.", effective_runtime)
            break
        if not notices or len(saved_jobs) >= effective_max_jobs:
            continue

        html_hops = 0
        for notice in notices:
            if len(saved_jobs) >= effective_max_jobs:
                break

            if _NON_VACANCY_RE.search(f"{notice.notice_title} {notice.target_url}"):
                logger.info("Skipping non-vacancy notice: %s (%s)", notice.notice_title, notice.target_url)
                continue

            pdf_url = notice.target_url if notice.is_pdf else ""
            raw_text = ""
            content_hash = ""

            if notice.is_pdf:
                if notice.target_url in seen_pdf_urls:
                    continue
                seen_pdf_urls.add(notice.target_url)
                pdf_bytes = await download_pdf(notice.target_url)
                if not pdf_bytes:
                    continue
                content_hash = sha256_bytes(pdf_bytes)
                if content_hash in existing_hashes:
                    continue
                raw_text = extract_pdf_text(pdf_bytes, max_pages=60)
            else:
                if html_hops >= 3:
                    continue
                html_hops += 1
                linked_pdf, html_text, html_hash = await resolve_html_notice(notice)
                if linked_pdf:
                    if linked_pdf in seen_pdf_urls or _NON_VACANCY_RE.search(linked_pdf):
                        logger.info("Skipping duplicate/non-vacancy linked PDF: %s", linked_pdf)
                        continue
                    seen_pdf_urls.add(linked_pdf)
                    pdf_bytes = await download_pdf(linked_pdf)
                    if pdf_bytes:
                        pdf_url = linked_pdf
                        content_hash = sha256_bytes(pdf_bytes)
                        if content_hash in existing_hashes:
                            continue
                        raw_text = extract_pdf_text(pdf_bytes, max_pages=60)
                elif html_text:
                    content_hash = html_hash
                    if content_hash in existing_hashes:
                        continue
                    raw_text = html_text

            if len(raw_text) < 250:
                continue

            if len(CS_PAGE_PATTERN.findall(raw_text)) < 2:
                logger.info("Skipping low CS/IT density notice before Gemini extraction: %s", notice.notice_title)
                continue

            job = extract_verified_job(
                raw_text=raw_text,
                org_name=org["org_name"],
                org_category=org["category"],
                official_url=notice.official_url,
                pdf_url=pdf_url,
                pdf_sha256=content_hash,
            )
            if not job:
                continue

            # Strict CS/IT/Teaching/Research filter — hard reject unrelated non-CS jobs
            if not job.has_cs_it_post or job.role_track == "Non_CS":
                logger.info("Skipped Non-CS notice from %s: %s", org["org_id"], notice.notice_title[:80])
                existing_hashes.add(content_hash)
                continue

            # Normalize dates into ISO YYYY-MM-DD and reject expired/stale notices BEFORE logging
            job.notification_date = normalize_iso_date(job.notification_date)
            job.deadline = normalize_iso_date(job.deadline, job.notification_date)
            live, live_reason = is_job_live(
                job.deadline,
                notification_date_str=job.notification_date,
                job_title=job.job_title,
                job_id=job.job_id,
            )
            if not live:
                logger.info("Rejected expired/stale notice from %s (%s): %s", org["org_id"], job.job_id, live_reason)
                existing_hashes.add(content_hash)
                continue

            sig = SheetsClient.normalize_job_signature(job.organization, job.job_title)
            has_real_id = bool(job.job_id and job.job_id.strip().lower() != "not disclosed")
            if sig in existing_sigs or (has_real_id and job.job_id in existing_ids):
                logger.info("Skipped duplicate active job: %s (%s)", job.job_id, job.job_title)
                existing_hashes.add(content_hash)
                continue

            job.source_confidence_score = compute_source_confidence(
                official_url=job.official_url,
                pdf_url=job.notification_pdf or notice.target_url,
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

            existing_hashes.add(content_hash)
            existing_sigs.add(sig)
            if has_real_id:
                existing_ids.add(job.job_id)
            record = job.model_dump()
            saved_jobs.append(record)

            if sheets:
                approval_override = None
                resolved_dl = resolve_deadline(job.deadline, job.notification_date)
                is_rolling_perm = job.recruitment_type == "Permanent" and (job.deadline or "").lower() in ("rolling", "not disclosed")
                if (resolved_dl is not None or is_rolling_perm) and auto_min > 0 and job.source_confidence_score >= 85:
                    if opp_score >= auto_min and priority in ("Immediate", "High"):
                        approval_override = "APPROVED_LONG"
                    elif opp_score >= 52 and priority in ("Standard", "Short_Only"):
                        approval_override = "APPROVED_SHORT"
                sheets.append_job(job, approval_override=approval_override)
                if approval_override in ("APPROVED_LONG", "APPROVED_SHORT") and (
                    opp_score >= 82 or priority == "Immediate"
                ):
                    breaking_count += 1

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_file = OUTPUT_DIR / "latest_radar_scan.json"
    out_file.write_text(json.dumps(saved_jobs, indent=2), encoding="utf-8")

    gh_out = os.environ.get("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a", encoding="utf-8") as fh:
            fh.write(f"breaking_alert_ready={'true' if breaking_count > 0 else 'false'}\n")
            fh.write(f"breaking_count={breaking_count}\n")

    logger.info(
        "Radar completed (%s). Verified CS/IT/Teaching jobs logged: %d | Breaking alerts: %d",
        "VIP-FAST" if vip_mode else "FULL",
        len(saved_jobs),
        breaking_count,
    )
    return saved_jobs


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="CS GovTech Radar Scanner")
    parser.add_argument("--vip-only", action="store_true", help="Fast scan top 25 Tier-1 portals + breaking feeds")
    args = parser.parse_args()
    asyncio.run(run_radar(vip_only=args.vip_only))
