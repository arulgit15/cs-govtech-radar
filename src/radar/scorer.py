"""Customizable 0-100 Opportunity Score engine across IT, Teaching, Research, Data & Hybrid CS."""

from __future__ import annotations

from datetime import date
import re
from typing import Tuple

from src.config import load_scoring_config
from src.models import VerifiedJob
from src.radar.date_parser import is_job_live, resolve_deadline, today_ist


def parse_days_remaining(
    deadline_str: str,
    today: date | None = None,
    notification_date: str = "",
) -> int:
    """Parse ISO/Indian/relative date strings and return exact days remaining (0 if undated, -1 if stale)."""
    ref = today or today_ist()
    live, _ = is_job_live(deadline_str, notification_date_str=notification_date, today=ref)
    if not live:
        return -1
    resolved = resolve_deadline(deadline_str, notification_date)
    if resolved:
        return (resolved - ref).days
    return 0


def _extract_first_int(text: str) -> int:
    match = re.search(r"\d+", text.replace(",", ""))
    return int(match.group(0)) if match else 0


def _score_vacancies(vacancy_count: str) -> float:
    n = _extract_first_int(vacancy_count)
    if n >= 100:
        return 10.0
    if n >= 30:
        return 8.0
    if n >= 10:
        return 6.0
    if n >= 3:
        return 4.0
    return 2.0


def _score_degree_inclusiveness(job: VerifiedJob) -> float:
    m = job.degree_matrix
    eligible_count = sum(
        1
        for flag in (
            m.btech_cse,
            m.btech_it,
            m.mca,
            m.msc_cs_it,
            m.bca,
            m.bsc_cs_it,
            m.diploma_cs,
        )
        if flag == "Yes"
    )
    if eligible_count >= 5:
        return 10.0
    if eligible_count >= 3:
        return 7.5
    if eligible_count >= 1:
        return 5.0
    return 2.0


def _score_cs_relevance(job: VerifiedJob) -> float:
    if not job.has_cs_it_post or job.role_track == "Non_CS":
        return 0.0

    title = f"{job.job_title} {job.degree_matrix.equivalence_quote}".lower()
    if job.role_track in ("IT_Software", "Data_AI_Cyber") or any(
        k in title
        for k in (
            "computer",
            "cse",
            "software",
            "it officer",
            "programmer",
            "cyber",
            "scientist-b",
            "system analyst",
            "data scientist",
            "data analyst",
            "ai",
            "cloud",
        )
    ):
        return 10.0
    if job.role_track == "Teaching_Faculty" or any(
        k in title for k in ("assistant professor", "associate professor", "professor", "lecturer", "pgt", "tgt", "copa")
    ):
        return 9.5
    if job.role_track == "Research_JRF" or any(
        k in title for k in ("jrf", "srf", "project associate", "research engineer", "fellow")
    ):
        return 9.0
    if job.role_track == "Hybrid_CS" or any(
        k in title for k in ("technical assistant", "scientific assistant", "network", "erp", "gis", "scada")
    ):
        return 8.0
    return 6.0


def _score_org_reputation(job: VerifiedJob) -> float:
    org = job.organization.lower()
    if any(
        k in org
        for k in (
            "isro",
            "drdo",
            "nic",
            "nielit",
            "barc",
            "rbi",
            "sebi",
            "ibps",
            "ssc",
            "rrb",
            "upsc",
            "ongc",
            "iocl",
            "ntpc",
            "pgcil",
            "iit",
            "cert-in",
            "cu-chayan",
            "oicl",
            "lic",
            "nabard",
            "nabfid",
            "stockholding",
            "railway",
            "nmrc",
            "dmrc",
            "emrs",
            "btsc",
        )
    ):
        return 10.0
    if any(
        k in org
        for k in (
            "sbi",
            "kvs",
            "nvs",
            "dsssb",
            "nit",
            "csir",
            "cdac",
            "cris",
            "railtel",
            "bel",
            "ecil",
            "bhel",
            "sail",
            "aai",
            "bis",
            "hpsc",
            "bisag",
            "nsic",
            "indian ports",
            "mppgcl",
            "gsssb",
            "sidbi",
            "bob",
            "bank of baroda",
            "ippb",
            "psb",
            "bpsc",
        )
    ):
        return 8.5
    return 5.5


def _score_permanent(job: VerifiedJob) -> float:
    mapping = {
        "Permanent": 10.0,
        "Probation-Perm": 8.0,
        "Project": 4.5,
        "Contract": 3.0,
        "Apprenticeship": 3.0,
        "Deputation": 2.0,
        "Unknown": 4.0,
    }
    return mapping.get(job.recruitment_type, 4.0)


def _score_salary(salary: str) -> float:
    s = salary.lower()
    if any(k in s for k in ("level-10", "level 10", "level 11", "level 12", "56,100", "56100", "57,700", "e2", "e-2", "grade a", "grade b")):
        return 10.0
    if any(k in s for k in ("level-7", "level 7", "level-8", "level 8", "level-6", "level 6", "35,400", "44,900", "47,600")):
        return 7.5
    amt = _extract_first_int(salary)
    if amt >= 75000:
        return 9.0
    if amt >= 45000:
        return 6.5
    if amt >= 25000:
        return 4.0
    return 5.0


def _is_narrow_long_fit(job: VerifiedJob) -> bool:
    """Route PhD-only faculty & tiny 1-4 post contract/JRF/walk-in notices to Shorts/Roundups instead of solo Long videos."""
    m = job.degree_matrix
    no_grad_cs = m.btech_cse != "Yes" and m.btech_it != "Yes" and m.mca != "Yes" and m.bca != "Yes"
    txt = f"{job.job_title} {m.equivalence_quote}".lower()
    if no_grad_cs and any(k in txt for k in ("ph.d", "phd", "doctorate")):
        return True
    vac = _extract_first_int(job.vacancy_count)
    is_micro_role = any(k in txt for k in ("jrf", "srf", "project associate", "project research", "post-doc", "postdoc", "fellowship", "apprentice", "clerk", "consultant", "walk-in", "walkin"))
    if job.recruitment_type in ("Contract", "Project", "Apprenticeship") and 0 < vac <= 4 and _score_org_reputation(job) < 9.5:
        return True
    if is_micro_role and 0 < vac <= 5 and job.recruitment_type != "Permanent":
        return True
    return False


def score_opportunity(job: VerifiedJob, today: date | None = None) -> Tuple[float, int, str]:
    """Return (cs_relevance_points, opportunity_score_0_100, video_priority)."""
    if not job.has_cs_it_post or job.role_track == "Non_CS":
        return 0.0, 0, "Skip_Non_CS"

    cfg = load_scoring_config()
    w = cfg["weights"]
    th = cfg["thresholds"]

    live, _ = is_job_live(
        job.deadline,
        notification_date_str=job.notification_date,
        job_title=job.job_title,
        job_id=job.job_id,
        today=today,
    )
    days_left = parse_days_remaining(job.deadline, today=today, notification_date=job.notification_date) if live else -1
    urgency = 10.0 if days_left >= 14 else (7.0 if days_left >= 7 else (4.0 if days_left >= 3 else 0.0))

    cs_sub = _score_cs_relevance(job)
    sub_scores = {
        "cs_relevance": cs_sub,
        "vacancy_count": _score_vacancies(job.vacancy_count),
        "fresher_eligibility": 10.0 if job.fresher_eligible else 3.5,
        "degree_inclusiveness": _score_degree_inclusiveness(job),
        "salary_attractiveness": _score_salary(job.salary),
        "org_reputation": _score_org_reputation(job),
        "permanent_vs_contract": _score_permanent(job),
        "deadline_urgency": urgency,
        "audience_demand": 9.0 if (not job.gate_required and job.fresher_eligible) else 6.5,
        "search_potential": 9.0 if _score_org_reputation(job) >= 7.5 else 6.0,
        "low_competition": 9.0 if any(t in job.org_category.lower() for t in ("university", "iit", "teaching", "judiciary")) else 6.0,
        "uniqueness": 8.5 if job.degree_matrix.bca == "Yes" or not job.gate_required else 5.5,
    }

    total = round(sum(w[k] * sub_scores[k] for k in w))
    total = max(0, min(100, total))
    cs_points = round(w["cs_relevance"] * cs_sub, 1)

    if job.source_confidence_score < th["min_source_confidence"] or days_left < 0:
        priority = "Blocked_Verify"
    elif days_left < th["min_days_for_long_video"]:
        priority = "Short_Only" if total >= th["standard_short_roundup"] else "Skip"
    elif total >= th["immediate_long"]:
        priority = "Immediate"
    elif total >= th["high_priority_long"]:
        priority = "High"
    elif total >= th["standard_short_roundup"]:
        priority = "Standard"
    else:
        priority = "Roundup_Only"

    if priority in ("Immediate", "High", "Standard") and _is_narrow_long_fit(job):
        priority = "Short_Only"

    return cs_points, total, priority
