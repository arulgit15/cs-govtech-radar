"""Google Gemini 2.5 Flash Free-Tier extraction & 17-point video package builder."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import re
from typing import Optional

from google import genai
from google.genai import types

from src.config import get_env
from src.models import DegreeMatrix, SceneSpec, ThumbnailConceptItem, VerifiedJob, VideoPackage

logger = logging.getLogger(__name__)


def _get_client() -> Optional[genai.Client]:
    api_key = get_env("GEMINI_API_KEY")
    if not api_key or api_key == "your_gemini_api_key_here":
        return None
    return genai.Client(api_key=api_key, http_options=types.HttpOptions(api_version="v1beta"))


def _slugify_id(org_name: str, advt_no: str) -> str:
    org_code = re.sub(r"[^A-Z0-9]", "", org_name.upper())[:6] or "GOV"
    advt_code = re.sub(r"[^A-Z0-9]", "", advt_no.upper())[-6:] or datetime.now(timezone.utc).strftime("%m%d%H")
    year = datetime.now(timezone.utc).year
    return f"{year}-{org_code}-{advt_code}"


def extract_verified_job(
    raw_text: str,
    org_name: str,
    org_category: str,
    official_url: str,
    pdf_url: str,
    pdf_sha256: str,
) -> Optional[VerifiedJob]:
    """Extract strict, non-hallucinated CS/IT recruitment facts from official PDF text."""
    client = _get_client()
    if not client:
        logger.warning("GEMINI_API_KEY missing; skipping AI PDF extraction.")
        return None

    model_name = get_env("GEMINI_MODEL", "gemini-2.5-flash")
    prompt = f"""
You are a strict Indian Government & PSU CS/IT Recruitment Fact Extractor.
Extract ONLY facts explicitly written in the official notification text below.

HARD RULES:
1. Never invent vacancy counts, salaries, dates, or links. If missing, write "Not Disclosed".
2. Never guess degree eligibility. Only mark "Yes" if the degree/branch is explicitly named in the text.
   If the text uses "or equivalent", record the exact phrase in degree_matrix.equivalence_quote.
3. Clearly distinguish Permanent vs Probation-Perm vs Contract vs Project vs Deputation vs Apprenticeship.
4. Set gate_required=true ONLY if a valid GATE score is mandatory for CS/IT shortlisting.
5. Set fresher_eligible=true ONLY if 0 years experience is explicitly permitted.
6. Provide concise verdict_apply_if and verdict_skip_if based strictly on facts in the PDF.

Organization: {org_name}
Category: {org_category}
Official Career URL: {official_url}
Official PDF URL: {pdf_url}

NOTIFICATION TEXT:
{raw_text[:28000]}
"""
    try:
        response = client.models.generate_content(
            model=model_name,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=VerifiedJob,
                temperature=0.1,
            ),
        )
        data = json.loads(response.text)
        data["organization"] = org_name
        data["org_category"] = org_category
        data["official_url"] = official_url
        data["notification_pdf"] = pdf_url
        data["pdf_sha256"] = pdf_sha256
        if not data.get("job_id"):
            data["job_id"] = _slugify_id(org_name, data.get("advt_number", ""))
        return VerifiedJob.model_validate(data)
    except Exception as exc:
        logger.error("Gemini extraction failed for %s: %s", pdf_url, exc)
        return None


def build_deterministic_video_package(job: VerifiedJob) -> VideoPackage:
    """Deterministic fallback builder so tests and offline runs never fail."""
    dm = job.degree_matrix
    nature_badge = job.recruitment_type.upper()
    gate_badge = "GATE REQUIRED" if job.gate_required else "NO GATE NEEDED"

    long_scenes = [
        SceneSpec(
            scene_id=1,
            section_label="01 | Notification Hook",
            visual_type="HOOK",
            headline=f"{job.organization}: {job.job_title}",
            highlight_badge=f"{nature_badge} • {gate_badge}",
            bullets=[
                f"Vacancies: {job.vacancy_count}",
                f"Pay: {job.salary}",
                f"Deadline: {job.deadline or 'Verify Official Portal'}",
            ],
            narration=(
                f"{job.organization} has released an official notification for {job.job_title}, "
                f"and this is a {job.recruitment_type} recruitment. Let us verify in the next few minutes "
                f"whether your Computer Science or IT degree qualifies, what the realistic pay is, "
                f"and whether this opportunity is genuinely worth your application fee."
            ),
        ),
        SceneSpec(
            scene_id=2,
            section_label="02 | Vacancies & Location",
            visual_type="VACANCY",
            headline="Vacancy Breakdown & Posting",
            highlight_badge=f"Advt: {job.advt_number}",
            bullets=[
                f"Total CS/IT Posts: {job.vacancy_count}",
                f"Category Split: {job.vacancy_split}",
                f"Posting Location: {job.location}",
            ],
            narration=(
                f"Looking at Advertisement Number {job.advt_number} on the official portal, "
                f"the announced vacancies stand at {job.vacancy_count}, with category distribution "
                f"{job.vacancy_split}. Posting locations are {job.location}."
            ),
        ),
        SceneSpec(
            scene_id=3,
            section_label="03 | CS & IT Degree Matrix",
            visual_type="DEGREE_MATRIX",
            headline="Exact Degree-Wise Eligibility",
            highlight_badge=f"Min Marks: {dm.min_percentage}",
            bullets=[
                f"BTech CSE: {dm.btech_cse} | BTech IT: {dm.btech_it} | AI/DS: {dm.btech_ai_ds}",
                f"MCA: {dm.mca} | MSc CS/IT: {dm.msc_cs_it}",
                f"BCA: {dm.bca} | BSc CS/IT: {dm.bsc_cs_it} | Diploma: {dm.diploma_cs}",
                f"Experience: {job.experience_requirements} | Age: {job.age_limit}",
            ],
            narration=(
                f"Now let us run the exact CS and IT degree filter instead of guessing. "
                f"BTech CSE is marked {dm.btech_cse}, BTech IT is {dm.btech_it}, MCA is {dm.mca}, "
                f"MSc Computer Science is {dm.msc_cs_it}, BCA is {dm.bca}, and Diploma is {dm.diploma_cs}. "
                f"Minimum marks stated are {dm.min_percentage}. Experience requirement is {job.experience_requirements}, "
                f"and upper age limit is {job.age_limit}."
            ),
        ),
        SceneSpec(
            scene_id=4,
            section_label="04 | Salary & Selection",
            visual_type="SALARY",
            headline="Compensation & Selection Stages",
            highlight_badge=gate_badge,
            bullets=[
                f"Official Scale: {job.salary}",
                f"Estimated In-Hand: {job.estimated_inhand}",
                f"Selection Process: {job.selection_process}",
                f"Exam Focus: {job.syllabus_highlight}",
            ],
            narration=(
                f"Moving to compensation, the official scale listed is {job.salary}. "
                f"Note that estimated take-home pay depends on posting city allowances: {job.estimated_inhand}. "
                f"Selection will happen through {job.selection_process}, focusing on {job.syllabus_highlight}."
            ),
        ),
        SceneSpec(
            scene_id=5,
            section_label="05 | Dates, Fee & Warnings",
            visual_type="WARNING_VERDICT",
            headline="Key Dates, Traps & Final Verdict",
            highlight_badge="VERIFIED CLAUSES",
            bullets=[
                f"Start: {job.start_date or 'Active'} | Last Date: {job.deadline or 'Check PDF'}",
                f"Application Fee: {job.application_fee}",
                f"Apply If: {job.verdict_apply_if or 'You meet exact degree and experience clauses'}",
                f"Skip If: {job.verdict_skip_if or 'Your degree lacks explicit equivalence confirmation'}",
            ],
            narration=(
                f"Before paying the application fee of {job.application_fee}, verify the deadline of "
                f"{job.deadline or 'the official closing date'}. In short, apply if "
                f"{job.verdict_apply_if or 'your exact qualification is listed and the tenure fits your goal'}, "
                f"and skip if {job.verdict_skip_if or 'you do not meet the mandatory clauses'}. "
                f"Verified official links are in the pinned comment and description. Do not guess your eligibility, verify the clause."
            ),
        ),
    ]

    short_scenes = [
        SceneSpec(
            scene_id=1,
            section_label="SHORT HOOK",
            visual_type="SHORT_CARD",
            headline=f"{job.organization}",
            highlight_badge=f"{nature_badge} • {gate_badge}",
            bullets=[f"{job.job_title}", f"Vacancies: {job.vacancy_count}"],
            narration=(
                f"{job.organization} has an official {job.recruitment_type} opening for {job.job_title} "
                f"with {job.vacancy_count} vacancies."
            ),
        ),
        SceneSpec(
            scene_id=2,
            section_label="DEGREE & PAY",
            visual_type="SHORT_CARD",
            headline="Eligibility & Pay",
            highlight_badge=job.salary,
            bullets=[
                f"BTech CSE: {dm.btech_cse} | MCA: {dm.mca}",
                f"BCA: {dm.bca} | BSc CS: {dm.bsc_cs_it}",
                f"Deadline: {job.deadline or 'Check Link'}",
            ],
            narration=(
                f"Pay is {job.salary}. BTech CSE is {dm.btech_cse}, MCA is {dm.mca}, and BCA is {dm.bca}. "
                f"Deadline is {job.deadline or 'listed in the official PDF'}. Watch the full breakdown linked below."
            ),
        ),
    ]

    titles = [
        f"{job.organization} Recruitment: {job.job_title} for CS & IT | Eligibility & Pay",
        f"{gate_badge.title()}? {job.organization} {job.job_title} Breakdown for CS/IT",
        f"Can MCA & BSc CS Apply for {job.organization} {job.job_title}? Exact Rules",
        f"{job.organization} {job.job_title} Salary, Syllabus & Selection Explained",
        f"{job.recruitment_type} Govt IT Opportunity at {job.organization}: Full Review",
    ]

    desc = (
        f"{job.organization} ({job.advt_number}) official recruitment analysis for Computer Science, IT, "
        f"BTech, MCA, BCA, and BSc CS candidates.\n\n"
        f"OFFICIAL LINKS (Verified):\n"
        f"- Career Page: {job.official_url}\n"
        f"- Notification PDF: {job.notification_pdf or job.official_url}\n"
        f"- Apply Portal: {job.apply_portal_url or job.official_url}\n\n"
        f"Disclaimer: Independent educational analysis by CS GovTech Radar. Always verify the latest corrigenda on the official portal.\n\n"
        f"#CSGovTechRadar #CSGovtJobs #PSUJobs #BTechCSE #MCAJobs"
    )

    pinned = (
        f"VERIFIED OFFICIAL DETAILS ({job.organization}):\n"
        f"• Advt No: {job.advt_number} | Type: {job.recruitment_type}\n"
        f"• Last Date: {job.deadline or 'Check Official PDF'}\n"
        f"• Official Career Portal: {job.official_url}\n"
        f"• Direct PDF: {job.notification_pdf or job.official_url}\n"
        f"Don't guess your eligibility—verify the clause!"
    )

    community = (
        f"New Verified CS/IT Radar Alert: {job.organization} — {job.job_title} ({job.recruitment_type}).\n"
        f"Which degree are you applying with?\n"
        f"A) BTech CSE / IT\nB) MCA / MSc CS\nC) BCA / BSc CS / Diploma\nD) Preparing for Non-GATE drives"
    )

    concepts = [
        ThumbnailConceptItem(archetype="DEGREE_MATRIX", hero_text="CS / IT ELIGIBILITY", sub_badge=nature_badge),
        ThumbnailConceptItem(archetype="HERO_STAMP", hero_text=gate_badge, sub_badge=job.organization[:18]),
        ThumbnailConceptItem(archetype="SECTOR_SCENE", hero_text=job.salary[:20], sub_badge=f"{job.vacancy_count} POSTS"),
    ]

    return VideoPackage(
        job_id=job.job_id,
        seo_titles=titles,
        recommended_title=titles[0],
        description=desc,
        chapters=[
            "00:00 Hook & Overview",
            "00:45 Vacancies & Location",
            "01:30 CS/IT Degree Eligibility Matrix",
            "03:00 Salary & Selection Process",
            "04:30 Dates, Traps & Final Verdict",
        ],
        hashtags=["#CSGovTechRadar", "#CSGovtJobs", "#PSUJobs", "#BTechCSE", "#MCAJobs"],
        pinned_comment=pinned,
        community_post=community,
        long_scenes=long_scenes,
        short_scenes=short_scenes,
        thumbnail_concepts=concepts,
    )


def generate_video_package(job: VerifiedJob) -> VideoPackage:
    """Generate a natural, non-robotic 17-point educational script package via Gemini 2.5 Flash."""
    client = _get_client()
    if not client:
        return build_deterministic_video_package(job)

    model_name = get_env("GEMINI_MODEL", "gemini-2.5-flash")
    prompt = f"""
You are the lead scriptwriter and SEO strategist for "CS GovTech Radar" (@CSGovTechRadar), an authoritative Indian English YouTube channel for CS, IT, BTech, MCA, BCA, BSc/MSc CS, and Diploma students.

Produce a complete VideoPackage JSON from ONLY this verified job object (never invent facts, seats, or dates):
{job.model_dump_json(indent=2)}

SCRIPT & STYLE RULES:
1. Hook in first 8 seconds: organization + post + Permanent/Contractual + key degree/No-GATE hook. No generic intro like "Welcome back to my channel".
2. Conversational, crisp Indian English sentences optimized for Text-to-Speech narration (no markdown symbols, no emojis, no raw URLs in `narration` fields).
3. Produce 6-8 `long_scenes` covering all 17 points: Overview, Vacancies, Exact Degree Matrix (BTech CSE/IT/AI-DS, MCA, MSc, BCA, BSc, Diploma), Fresher/Experience/Age, Official Salary + clearly labeled realistic estimate, Selection & Syllabus, Important Dates & Fee, Rejection Traps, and Honest Who Should Apply / Skip Verdict.
4. Produce 2-3 punchy `short_scenes` for a 40-second YouTube Short.
5. Generate 10 curiosity-without-clickbait `seo_titles` (under 75 chars each), `recommended_title`, structured `description` with verified links, `chapters`, 3-5 `hashtags`, `pinned_comment`, `community_post`, and 3 `thumbnail_concepts` using 3 different archetypes from: DEGREE_MATRIX, HERO_STAMP, SPLIT_COMPARISON, CLAUSE_ZOOM, SECTOR_SCENE.
"""
    try:
        response = client.models.generate_content(
            model=model_name,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=VideoPackage,
                temperature=0.35,
            ),
        )
        pkg = VideoPackage.model_validate_json(response.text)
        if not pkg.long_scenes or not pkg.short_scenes:
            return build_deterministic_video_package(job)
        return pkg
    except Exception as exc:
        logger.warning("Gemini VideoPackage fallback triggered (%s): %s", job.job_id, exc)
        return build_deterministic_video_package(job)
