"""Offline end-to-end demo render (0 API keys required, zero YouTube upload)."""

from __future__ import annotations

import asyncio
import json

from src.models import DegreeMatrix, VerifiedJob
from src.pipeline.produce_approved import produce_job_assets
from src.radar.scorer import score_opportunity
from src.radar.verifier import compute_source_confidence


async def main() -> None:
    sample_job = VerifiedJob(
        job_id="DEMO-NIC-2026",
        organization="National Informatics Centre (NIC)",
        org_category="Core IT & Digital Governance",
        job_title="Scientist-B & Scientific/Technical Assistant",
        recruitment_type="Permanent",
        advt_number="NIELIT/NIC/DEMO/01",
        official_url="https://www.recruitment.nic.in/",
        notification_pdf="https://www.recruitment.nic.in/demo.pdf",
        vacancy_count="145 (Sample Demo)",
        vacancy_split="UR: 60 | OBC: 39 | EWS: 14 | SC: 22 | ST: 10",
        location="Pan-India NIC Centres",
        degree_matrix=DegreeMatrix(
            btech_cse="Yes",
            btech_it="Yes",
            btech_ai_ds="Unclear",
            ece_eee="Yes",
            mca="Yes",
            msc_cs_it="Yes",
            bca="No",
            bsc_cs_it="No",
            diploma_cs="No",
            equivalence_quote="BE/BTech in CS/IT/ECE or MCA or MSc (CS/IT) with 60% marks.",
            min_percentage="60%",
        ),
        experience_requirements="0 years (Freshers Eligible)",
        fresher_eligible=True,
        age_limit="Max 30 years (UR) + Central Govt relaxations",
        salary="Pay Level-10 (₹56,100–1,77,500) / Level-6",
        estimated_inhand="Approx ₹85,000–95,000/month in Tier-1 cities (estimate)",
        selection_process="Written CBT (120 MCQs) + Technical Interview",
        syllabus_highlight="OS, DBMS, Computer Networks, Algorithms, COA, Aptitude",
        application_fee="₹800 Gen/OBC; Exempt for SC/ST/PwD/Women",
        start_date="2026-12-01",
        deadline="2026-12-31",
        gate_required=False,
        apply_portal_url="https://www.recruitment.nic.in/",
        verdict_apply_if="You hold BTech CSE/IT, MCA, or MSc CS and want a permanent non-GATE Group-A tech role.",
        verdict_skip_if="You only hold a 3-year BCA/BSc degree without MCA or MSc.",
    )
    sample_job.source_confidence_score = compute_source_confidence(
        sample_job.official_url,
        sample_job.notification_pdf,
        sample_job.advt_number,
        True,
        False,
        True,
    )
    cs_pts, opp, prio = score_opportunity(sample_job)
    sample_job.cs_relevance_score = cs_pts
    sample_job.opportunity_score = opp
    sample_job.video_priority = prio

    result = await produce_job_assets(sample_job, mode="APPROVED_LONG", upload_to_youtube=False)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
