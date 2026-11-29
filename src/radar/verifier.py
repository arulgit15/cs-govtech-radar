"""Official-source verification and Source Confidence Score (0-100)."""

from __future__ import annotations

from urllib.parse import urlparse

from src.config import load_org_master

TRUSTED_SUFFIXES = (".gov.in", ".nic.in", ".ac.in", ".res.in", ".edu.in")
BLOCKED_AGGREGATORS = (
    "sarkariresult",
    "freejobalert",
    "freshersnow",
    "testbook",
    "adda247",
    "careerpower",
    "indgovtjobs",
    "jagranjosh",
    "shiksha",
    "linkedin.com",
)


def extract_hostname(url: str) -> str:
    """Return normalized lowercase hostname without leading www."""
    if not url:
        return ""
    host = (urlparse(url.strip()).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def is_official_domain(url: str) -> bool:
    """Verify URL belongs to an official Indian govt/edu domain or seeded PSU domain."""
    host = extract_hostname(url)
    if not host:
        return False
    if any(agg in host for agg in BLOCKED_AGGREGATORS):
        return False
    if any(host.endswith(suffix) or host == suffix.lstrip(".") for suffix in TRUSTED_SUFFIXES):
        return True
    seeded_domains = {org["domain"].lower() for org in load_org_master()}
    return any(host == d or host.endswith(f".{d}") for d in seeded_domains)


def match_seeded_org(official_url: str, org_name: str = "") -> dict | None:
    """Match official URL or name against Org_Master without confusing generic .nic.in/.gov.in state portals with NIC."""
    host = extract_hostname(official_url)
    name_low = (org_name or "").lower()
    generic_roots = {"nic.in", "gov.in", "ac.in", "res.in", "edu.in"}
    for org in load_org_master():
        dom = org.get("domain", "").lower()
        career_host = extract_hostname(org.get("careers_url", ""))
        if host and dom:
            if dom in generic_roots:
                if host == dom or (career_host and host == career_host):
                    return org
            elif host == dom or host.endswith(f".{dom}"):
                return org
        if name_low and (org.get("org_id", "").lower() in name_low or org.get("org_name", "").lower() in name_low):
            return org
    return None


def compute_source_confidence(
    official_url: str,
    pdf_url: str,
    advt_number: str,
    apply_url_live: bool,
    has_conflict: bool,
    verified_today: bool = True,
) -> int:
    """Compute 0-100 Source Confidence Score per the Zero-Hallucination SOP."""
    score = 0
    if is_official_domain(official_url):
        score += 30
    else:
        return 0  # Hard block: non-official primary source

    if pdf_url and is_official_domain(pdf_url) and advt_number and advt_number != "Not Disclosed":
        score += 30
    elif pdf_url and is_official_domain(pdf_url):
        score += 20
    else:
        score += 10

    score += 15 if apply_url_live else 5
    score += 5 if has_conflict else 15
    score += 10 if verified_today else 0
    return min(100, score)
