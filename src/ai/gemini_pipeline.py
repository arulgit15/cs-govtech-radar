"""Google Gemini 2.5 Flash Free-Tier extraction, retry guard, 17-point scripts, Evergreen & Sunday Roundup."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import re
import time
from typing import Any, Optional

from google import genai
from google.genai import types

from src.config import get_env
from src.models import DegreeMatrix, SceneSpec, ThumbnailConceptItem, VerifiedJob, VideoPackage
from src.radar.date_parser import today_ist

logger = logging.getLogger(__name__)


def _get_client() -> Optional[genai.Client]:
    api_key = get_env("GEMINI_API_KEY")
    if not api_key or api_key == "your_gemini_api_key_here":
        return None
    return genai.Client(api_key=api_key, http_options=types.HttpOptions(api_version="v1beta"))


def _generate_with_retry(client: genai.Client, contents: str, schema: Any, temperature: float, retries: int = 3) -> str:
    """Call Gemini v1beta structured JSON with backoff and automatic Flash -> Flash-Lite cascade."""
    primary = get_env("GEMINI_MODEL", "gemini-3.8-flash")
    model_cascade = []
    for candidate in (primary, "gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-3.5-flash"):
        if candidate not in model_cascade:
            model_cascade.append(candidate)

    delays = (2.0, 5.0, 10.0)
    last_exc: Optional[Exception] = None

    for model_name in model_cascade:
        for attempt in range(retries):
            try:
                resp = client.models.generate_content(
                    model=model_name,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=schema,
                        temperature=temperature,
                    ),
                )
                if resp.text:
                    return resp.text
            except Exception as exc:
                last_exc = exc
                msg = str(exc)
                logger.warning("Gemini [%s] failed (attempt %d/%d): %s", model_name, attempt + 1, retries, msg[:180])
                # On daily quota exhaustion (429), immediately switch to next model in cascade
                if "429" in msg or "RESOURCE_EXHAUSTED" in msg or "404" in msg:
                    break
            if attempt < retries - 1:
                time.sleep(delays[min(attempt, len(delays) - 1)])

    raise RuntimeError(f"Gemini failed across models {model_cascade}: {last_exc}")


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
    """Extract strict CS/IT/Teaching/Research facts; reject non-CS & ignore Agri/MBA/Civil posts."""
    client = _get_client()
    if not client:
        logger.warning("GEMINI_API_KEY missing; skipping AI extraction.")
        return None

    today_str = today_ist().isoformat()
    prompt = f"""
You are a strict Indian Government & PSU Computer Science Career Analyst.
Today's IST Date: {today_str}
The document below may be a pure CS/IT notice OR a MIXED multi-department notice (e.g., Agriculture, MBA, Civil, Mechanical + IT Officer / Computer Science Assistant Professor).

HARD RULES:
1. Extract ONLY posts relevant to Computer Science / IT / Software / Data / Cyber / CS Teaching (Assistant Professor, Associate Professor, Professor, Lecturer, PGT/TGT CS, ITI COPA) / CS Research (JRF/SRF/Project Associate).
   Completely IGNORE non-CS vacancies (Agriculture, Finance, HR, Civil, Mechanical, etc.) when counting `vacancy_count` or filling `job_title`.
2. If the document has ZERO CS/IT/CS-Teaching/CS-Research roles (note: basic MS Office typing for a general clerk is NOT a CS technical role), set `has_cs_it_post=false` and `role_track="Non_CS"`.
3. Never invent vacancy counts, salaries, dates, or links. Write "Not Disclosed" if missing.
4. DATE FORMAT MANDATE: Format `notification_date` and `deadline` strictly as ISO `YYYY-MM-DD` whenever a calendar date or explicit day-window ("30 days from publication date") is present. Only use "Rolling" or "Not Disclosed" if genuinely absent.
5. Never guess degree eligibility. Only mark "Yes" if explicitly stated; capture verbatim `"or equivalent"` text in `degree_matrix.equivalence_quote`.
6. Clearly separate Permanent vs Probation-Perm vs Contract vs Project vs Deputation vs Apprenticeship.

Organization: {org_name}
Category: {org_category}
Official Career URL: {official_url}
Official PDF URL: {pdf_url or "HTML Official Notice Only"}

SOURCE TEXT:
{raw_text[:28000]}
"""
    try:
        raw_json = _generate_with_retry(client, prompt, VerifiedJob, temperature=0.1)
        data = json.loads(raw_json)
        data["organization"] = org_name
        data["org_category"] = org_category
        data["official_url"] = official_url
        data["notification_pdf"] = pdf_url
        data["pdf_sha256"] = pdf_sha256
        if not data.get("job_id"):
            data["job_id"] = _slugify_id(org_name, data.get("advt_number", ""))
        return VerifiedJob.model_validate(data)
    except Exception as exc:
        logger.error("Gemini extraction failed for %s: %s", pdf_url or official_url, exc)
        return None


def build_deterministic_video_package(job: VerifiedJob) -> VideoPackage:
    """Offline demo fallback builder (only used when STRICT_AI_ONLY=false)."""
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
                f"If your degree qualifies, hit the Like button, and comment your branch below so we prioritize matching openings for you."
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
                f"Verified official links are in the pinned comment and description. Subscribe to LucidPrep so you never miss our Sunday recruitment roundup."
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
                f"Comment your degree below and subscribe for verified CS government jobs."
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
        f"Disclaimer: Independent educational analysis by LucidPrep. Always verify the latest corrigenda on the official portal.\n\n"
        f"#LucidPrep #CSGovtJobs #PSUJobs #BTechCSE #MCAJobs"
    )

    pinned = (
        f"VERIFIED OFFICIAL DETAILS ({job.organization}):\n"
        f"• Advt No: {job.advt_number} | Type: {job.recruitment_type}\n"
        f"• Last Date: {job.deadline or 'Check Official PDF'}\n"
        f"• Official Career Portal: {job.official_url}\n"
        f"• Direct PDF: {job.notification_pdf or job.official_url}\n\n"
        f"Which degree are you applying with—BTech, MCA, BCA, or BSc? Comment below so we prioritize matching jobs!"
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
        hashtags=["#LucidPrep", "#CSGovtJobs", "#PSUJobs", "#BTechCSE", "#MCAJobs"],
        pinned_comment=pinned,
        community_post=community,
        long_scenes=long_scenes,
        short_scenes=short_scenes,
        thumbnail_concepts=concepts,
    )


def generate_video_package(job: VerifiedJob) -> VideoPackage:
    """Generate a 17-point educational script package via Gemini 2.5 Flash with strict no-fallback support."""
    strict_only = get_env("STRICT_AI_ONLY", "false").lower() == "true"
    client = _get_client()
    if not client:
        if strict_only:
            raise RuntimeError("STRICT_AI_ONLY=true but GEMINI_API_KEY is missing.")
        return build_deterministic_video_package(job)

    cur_date = today_ist().isoformat()
    cur_year = today_ist().year
    prompt = f"""
You are the lead scriptwriter and SEO strategist for "LucidPrep" (@LucidPrep), an authoritative Indian English YouTube channel for CS, IT, BTech, MCA, BCA, BSc/MSc CS, Diploma, CS Teaching, and CS Research aspirants.
Today's Date: {cur_date} (Current Year: {cur_year}).

Produce a complete VideoPackage JSON from ONLY this verified job object (never invent facts, seats, dates, or placeholder URLs like example.com):
{job.model_dump_json(indent=2)}

SCRIPT, TTS SPEECH, RETENTION & SEO RULES:
1. Hook in first 5-8 seconds: start mid-action with organization + post + Permanent/Contractual + key degree/No-GATE hook. Zero slow channel intros or "Welcome to...".
2. WRITE FOR THE EAR (Natural Spoken TTS): Use crisp 8-15 word spoken sentences, natural commas, question marks, and exclamation pauses. Always write "Lucid Prep" with a space in narration (never "LucidPrep" mashed together). Never put markdown symbols, emojis, or raw URLs inside `narration`.
3. RETENTION DEPTH (8.0-11.5 MINUTES — Mid-Roll Eligible Notification Walkthrough): Produce 11-13 rich `long_scenes` (100-135 spoken words each) teaching every official clause clearly like a human mentor reading the notification:
   - Cold Hook & Core Opportunity (Exact org, post, vacancy count, GATE/No-GATE, Fresher eligibility)
   - Organization & Career Growth Context (Permanent vs Contract stability & career ladder)
   - Vacancy & Category Split Breakdown (only from verified notice details)
   - Exact CS/IT Degree Equivalence Matrix (BTech CSE/IT, MCA, MSc CS, BCA, BSc CS, Diploma, Final-Year & percentage rules)
   - Experience, Age Limit & Category Relaxation Clauses (OBC/SC/ST/EWS rules)
   - Official Pay Scale + Realistic X/Y/Z City In-Hand Salary, HRA, DA & Perks Math
   - Selection Stages, Paper Pattern & Weightage Breakdown
   - Subject-Wise CSE/IT Syllabus Priority Order (DBMS, OS, Networks, Coding)
   - 30-Day Focused Prep & PYQ Revision Blueprint
   - Official Application Step-by-Step & Fee Waiver Rules
   - Common Form-Rejection & Document Verification Traps (OBC-NCL FY date, equivalence letters)
   - Final Apply-vs-Skip Verdict & Deadlines Recap
4. NATURAL ENGAGEMENT CTAs:
   - Right after the Degree Matrix scene, ask viewers to Like if their degree qualifies and Comment their degree (1=BTech, 2=MCA, 3=BCA/BSc).
   - In the final scene, end with a warm Subscribe CTA for breaking Day-0 CS recruitment alerts + core syllabus marathons.
5. SHORTS SCROLL-STOPPER (3-4 punchy `short_scenes`, total 25-36s):
   - Scene 1 MUST stop thumb-scrolling in 1.5 seconds (max 12 spoken words opening directly with target degree + salary/No-GATE/Post count, NEVER slow intros or full organization names!). Keep `headline` <= 4 bold words and `highlight_badge` <= 3 words.
   - Scene 2-3 deliver Vacancy, Degree Filter & Last Date rapidly.
   - Final Short scene tells mobile viewers verbatim to check our channel's latest Long-Form breakdown video (by keyword title) + comment their degree, since Shorts links aren't clickable on mobile.
6. SEARCH-FIRST HIGH-CTR SEO & EXAM POSTER THUMBNAILS:
   - Generate `recommended_title` and 10 `seo_titles` up to 95 characters each matching high-CTR Indian Govt IT search format: `"<Org> Recruitment {cur_year} | <Post> CS/IT | <Vacancies> Posts | <Verified ₹X LPA or ₹XXK/mo> | Freshers / No GATE"`. Only include Freshers/Permanent/No GATE/salary when strictly verified. NEVER start titles with "LucidPrep:" or "CS GovTech Radar:".
   - In `description` and `pinned_comment`, put every URL on its OWN separate line with newline breaks so adjacent words never stick to URLs.
   - Provide `chapters`, 4-5 `hashtags`, `community_post`, and 3 `thumbnail_concepts` using 3 different archetypes from: DEGREE_MATRIX, HERO_STAMP, SPLIT_COMPARISON, CLAUSE_ZOOM, SECTOR_SCENE with ultra-short 2-4 word high-contrast `hero_text`.
"""
    try:
        raw_json = _generate_with_retry(client, prompt, VideoPackage, temperature=0.35)
        pkg = VideoPackage.model_validate_json(raw_json)
        if not pkg.long_scenes or not pkg.short_scenes:
            raise ValueError("Empty scenes returned by Gemini.")
        return pkg
    except Exception as exc:
        if strict_only:
            raise RuntimeError(f"STRICT_AI_ONLY blocked fallback for {job.job_id}: {exc}") from exc
        logger.warning("Gemini VideoPackage fallback triggered (%s): %s", job.job_id, exc)
        return build_deterministic_video_package(job)


def generate_evergreen_package(topic_row: dict[str, Any]) -> tuple[VerifiedJob, VideoPackage]:
    """Generate a high-retention Evergreen / GovTech-Future career guide package."""
    strict_only = get_env("STRICT_AI_ONLY", "false").lower() == "true"
    idea_id = str(topic_row.get("Idea_ID", "EG-CUSTOM"))
    topic = str(topic_row.get("Topic", "CS Government Career Guide"))
    audience = str(topic_row.get("Target_Audience", "BTech/MCA/BCA/BSc CS"))
    bucket = str(topic_row.get("Bucket", "Core Evergreen"))
    suggested_title = str(topic_row.get("Suggested_Title", topic))

    synthetic_job = VerifiedJob(
        job_id=idea_id,
        organization="LucidPrep Guide",
        org_category=bucket,
        job_title=topic,
        has_cs_it_post=True,
        role_track="IT_Software",
        recruitment_type="Permanent",
        advt_number=idea_id,
        official_url="https://www.ncs.gov.in/",
        vacancy_count="Career Roadmap",
        salary="Pay Level 6–10 / PSU",
        deadline="Evergreen Guide",
        fresher_eligible=True,
        gate_required=False,
        degree_matrix=DegreeMatrix(btech_cse="Yes", btech_it="Yes", mca="Yes", msc_cs_it="Yes", bca="Yes", bsc_cs_it="Yes", diploma_cs="Yes"),
    )

    client = _get_client()
    if not client:
        if strict_only:
            raise RuntimeError("STRICT_AI_ONLY=true but GEMINI_API_KEY is missing for Evergreen.")
        return synthetic_job, build_deterministic_video_package(synthetic_job)

    cur_date = today_ist().isoformat()
    cur_year = today_ist().year
    prompt = f"""
You are the senior CS career strategist for "LucidPrep" (@LucidPrep).
Today's Date: {cur_date} (Current Year: {cur_year}). Always reference {cur_year} (NEVER 2024 or 2025) in titles and scripts, and NEVER invent fake/placeholder URLs such as example.com.
Write a complete, deeply practical, non-generic YouTube VideoPackage JSON for this Evergreen Indian CS/IT Government Career topic:

Idea ID: {idea_id}
Category: {bucket}
Topic: {topic}
Target Audience: {audience}
Suggested Title Anchor: {suggested_title}

RULES:
1. Do NOT invent fake active job openings or fake current vacancies; teach the real structural paths, recurring organizations (ISRO, NIC, NIELIT, DRDO, BARC, IBPS SO IT, SEBI, SSC, RRB JE IT, KVS/DSSSB PGT CS, IITs, CU-Chayan, State PSCs), legal degree equivalence rules, realistic pay/cutoff context, and actionable 90-day preparation roadmaps.
2. WRITE FOR THE EAR: Crisp 8-15 word spoken Indian-English sentences with commas, question marks, and exclamation pauses; always write "Lucid Prep" with a space in narration (never "LucidPrep"). Never put markdown/emojis/raw URLs inside `narration`.
3. RETENTION MASTERCLASS (5-7 MINUTES): Produce 8-10 structured `long_scenes` (70-100 spoken words each): 5-sec cold HOOK -> Core Career Map -> Degree-by-Degree Eligibility (BTech/MCA/BCA/BSc/Diploma) -> Top Recruiting Orgs -> In-Hand Salary & Promotion Reality -> Syllabus & Exam Pattern -> Mistakes to Avoid -> 90-Day Action Plan + Like/Comment/Subscribe CTAs.
4. SHORTS SCROLL-STOPPER (3-4 punchy `short_scenes`, 25-36s total): Scene 1 opens inside 1.5 seconds (<= 12 words, shocking career fact or degree hook, NO "Welcome"); keep headlines <= 4 words and badges <= 3 words, telling viewers to search the channel for the full guide.
5. Make `recommended_title` and 10 `seo_titles` <= 65 chars starting with exact high-search keywords (NEVER starting with "LucidPrep:" or "CS GovTech Radar:"). Put every URL on its own separate newline in `description` & `pinned_comment`, plus chapters, 4-5 hashtags, community_post, and 3 distinct thumbnail concepts (2-4 word `hero_text`).
"""
    raw_json = _generate_with_retry(client, prompt, VideoPackage, temperature=0.4)
    pkg = VideoPackage.model_validate_json(raw_json)
    pkg.job_id = idea_id
    return synthetic_job, pkg


def generate_weekly_roundup_package(
    roundup_id: str,
    active_jobs: list[dict[str, Any]],
    compilation_mode: bool = False,
) -> tuple[VerifiedJob, VideoPackage]:
    """Compile active verified CS/IT jobs into a Sunday Roundup or Top-N Active Compilation."""
    strict_only = get_env("STRICT_AI_ONLY", "false").lower() == "true"
    label = "Top Active CS Govt Jobs" if compilation_mode else "Weekly CS Radar"
    synthetic_job = VerifiedJob(
        job_id=roundup_id,
        organization=label,
        org_category="Top Compilations" if compilation_mode else "Weekly Roundup",
        job_title=f"Top {min(len(active_jobs), 6)} Verified CS & IT Govt Openings Active Now",
        has_cs_it_post=True,
        role_track="IT_Software",
        recruitment_type="Permanent",
        advt_number=roundup_id,
        official_url="https://www.ncs.gov.in/",
        vacancy_count=f"{len(active_jobs)} Drives",
        salary="Level 6–10 & PSU",
        deadline="Closing Soon",
        fresher_eligible=True,
        gate_required=False,
    )

    client = _get_client()
    if not client:
        if strict_only:
            raise RuntimeError("STRICT_AI_ONLY=true but GEMINI_API_KEY is missing for Compilation/Roundup.")
        return synthetic_job, build_deterministic_video_package(synthetic_job)

    compact = [
        {
            "job_id": j.get("Job_ID"),
            "org": j.get("Organization"),
            "title": j.get("Job_Title"),
            "type": j.get("Recruitment_Type"),
            "vacancies": j.get("Vacancy_Count"),
            "salary": j.get("Salary"),
            "deadline": j.get("Deadline"),
            "url": j.get("Official_URL"),
        }
        for j in active_jobs[:8]
    ]

    cur_date = today_ist().isoformat()
    show_title = "Top Active CS & IT Govt Openings Closing Soon" if compilation_mode else 'Sunday "Weekly CS Recruitment Radar"'
    prompt = f"""
You are producing the {show_title} video for @LucidPrep (Today: {cur_date}).
Summarize ONLY these verified active CS/IT notifications (do NOT add or invent any others):
{json.dumps(compact, indent=2)}

RULES:
1. Cold hook in first 5 seconds summarizing total live CS/IT drives, No-GATE options & highlighted degrees.
2. Produce 10-12 rich `long_scenes` (95-120 spoken words each) with an Opening Opportunity Matrix + 1 dedicated deep walkthrough per top live CS/IT drive (Exact Posts, Degree Rules, Pay & Deadline) + Apply-vs-Skip Priority Order & Subscribe CTA. Write crisp 8-15 word spoken TTS sentences; always write "Lucid Prep" with a space in narration.
3. Clearly state Permanent vs Contract and exact Last Date for each.
4. Also produce 3-4 punchy `short_scenes` (25-35s total) opening inside 1.5s with top closing deadlines + Search Channel CTA.
5. Make `recommended_title` and `seo_titles` <= 65 chars starting with high-CTR searchable keywords (e.g. "Top {min(len(active_jobs), 6)} Active CS Govt Jobs Closing Soon ({today_ist().year})"), NEVER starting with "LucidPrep:" or "CS GovTech Radar:".
6. Put all real official URLs each on their OWN separate newline inside `description` and `pinned_comment` (never invent placeholder URLs like example.com and never inside `narration`).
"""
    raw_json = _generate_with_retry(client, prompt, VideoPackage, temperature=0.3)
    pkg = VideoPackage.model_validate_json(raw_json)
    pkg.job_id = roundup_id
    return synthetic_job, pkg
