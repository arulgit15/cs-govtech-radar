"""Shared Indian/ISO date parser and strict Live-Only freshness guard."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import re
from typing import Optional

IST = timezone(timedelta(hours=5, minutes=30))

_ROLLING_RE = re.compile(r"\b(evergreen|rolling|ongoing|throughout\s+year|open\s+all\s+year)\b", re.IGNORECASE)
_NON_VACANCY_JOB_RE = re.compile(
    r"(selection[\s_-]?list|past\s+advertisement|merit[\s_-]?list|final[\s_-]?result|"
    r"wait(?:ing)?[\s_-]?list|admit[\s_-]?card|answer[\s_-]?key|corrigendum)",
    re.IGNORECASE,
)
_ORDINAL_SUFFIX_RE = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)\b", re.IGNORECASE)
_RELATIVE_DAYS_RE = re.compile(r"(\d{1,3})\s*days?\s*(?:from|of|within)\b", re.IGNORECASE)
_YEAR_RE = re.compile(r"\b(20\d{2})\b")

_DATE_FORMATS = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%d-%m-%Y",
    "%d/%m/%Y",
    "%d.%m.%Y",
    "%d-%m-%y",
    "%d/%m/%y",
    "%d %B %Y",
    "%d %b %Y",
    "%B %d, %Y",
    "%b %d, %Y",
    "%B %d %Y",
    "%b %d %Y",
)

# Extract embedded date substrings inside longer prose like "Last date: 09th December, 2026"
_EMBEDDED_DATE_RE = re.compile(
    r"(\d{4}[-/]\d{1,2}[-/]\d{1,2}|"
    r"\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}|"
    r"\d{1,2}\s+[A-Za-z]{3,9},?\s+20\d{2}|"
    r"[A-Za-z]{3,9}\s+\d{1,2},?\s+20\d{2})",
    re.IGNORECASE,
)


def today_ist() -> date:
    """Return current calendar date in Indian Standard Time (IST)."""
    return datetime.now(IST).date()


def parse_indian_date(raw_str: str) -> Optional[date]:
    """Parse ISO, DD.MM.YYYY, DD/MM/YYYY, ordinal English, or US month date strings."""
    if not raw_str:
        return None
    cleaned = _ORDINAL_SUFFIX_RE.sub(r"\1", str(raw_str).strip())
    cleaned = re.sub(r"\s+", " ", cleaned)

    candidates = [cleaned]
    for match in _EMBEDDED_DATE_RE.findall(cleaned):
        candidates.append(match.replace(",", "").strip())

    # Also test cleaned without commas or first 10 chars
    candidates.append(cleaned.replace(",", ""))
    candidates.append(cleaned[:10].strip())

    for cand in candidates:
        for fmt in _DATE_FORMATS:
            try:
                return datetime.strptime(cand, fmt).date()
            except ValueError:
                continue
    return None


def resolve_deadline(deadline_str: str, notification_date_str: str = "") -> Optional[date]:
    """Resolve explicit deadline or relative '+N days from publication' using notification_date."""
    direct = parse_indian_date(deadline_str)
    if direct:
        return direct

    rel_match = _RELATIVE_DAYS_RE.search(deadline_str or "")
    if rel_match and notification_date_str:
        notif_dt = parse_indian_date(notification_date_str)
        if notif_dt:
            return notif_dt + timedelta(days=int(rel_match.group(1)))
    return None


def normalize_iso_date(raw_str: str, notification_date_str: str = "") -> str:
    """Convert parseable date/relative deadline to YYYY-MM-DD, keeping non-date strings intact."""
    resolved = resolve_deadline(raw_str, notification_date_str) if notification_date_str else parse_indian_date(raw_str)
    return resolved.isoformat() if resolved else (raw_str or "").strip()


def is_job_live(
    deadline_str: str,
    notification_date_str: str = "",
    job_title: str = "",
    job_id: str = "",
    today: Optional[date] = None,
    max_undated_age_days: int = 45,
) -> tuple[bool, str]:
    """Strictly verify whether a job posting is currently open/live (never expired or archive)."""
    ref = today or today_ist()

    if _NON_VACANCY_JOB_RE.search(f"{job_id} {job_title}"):
        return False, "Non-vacancy selection list / result / past notice"

    if _ROLLING_RE.search(deadline_str or ""):
        return True, "Rolling"

    resolved_dl = resolve_deadline(deadline_str, notification_date_str)
    if resolved_dl:
        if resolved_dl < ref:
            return False, f"Deadline expired ({resolved_dl.isoformat()} < {ref.isoformat()})"
        return True, f"Open until {resolved_dl.isoformat()}"

    notif_dt = parse_indian_date(notification_date_str)
    if notif_dt:
        age_days = (ref - notif_dt).days
        if age_days > max_undated_age_days:
            return False, f"Stale undated notice ({age_days} days old, published {notif_dt.isoformat()})"
        return True, f"Recent undated notice ({notif_dt.isoformat()})"

    # Reject historical year tags like 2020..2024 when no future deadline was found
    years = [int(y) for y in _YEAR_RE.findall(f"{job_id} {job_title} {deadline_str} {notification_date_str}")]
    if years and max(years) < ref.year - 1:
        return False, f"Historical archive year ({max(years)})"

    return True, "Undated"
