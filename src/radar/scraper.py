"""Async 2-hop official career portal crawler (PDF + HTML job announcements)."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import logging
from typing import Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup
import httpx

from src.radar.verifier import is_official_domain

logger = logging.getLogger(__name__)

CORE_CS_TERMS = (
    "computer",
    "cse",
    "it ",
    "it-",
    "software",
    "programmer",
    "scientist",
    "recruitment",
    "assistant professor",
    "associate professor",
    "professor",
    "lecturer",
    "pgt",
    "tgt",
    "jrf",
    "srf",
    "project associate",
    "cyber",
    "data scientist",
    "data analyst",
    "network",
    "technical assistant",
    "scientific assistant",
    "system analyst",
    "developer",
)


@dataclass
class DiscoveredNotice:
    """Candidate notice link found on an official organization portal."""

    org_id: str
    org_name: str
    org_category: str
    official_url: str
    notice_title: str
    target_url: str
    is_pdf: bool


async def _fetch_text(url: str, timeout_sec: float = 15.0) -> Optional[str]:
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    }
    for verify in (True, False):
        try:
            async with httpx.AsyncClient(follow_redirects=True, timeout=timeout_sec, verify=verify) as client:
                resp = await client.get(url, headers=headers)
                resp.raise_for_status()
                return resp.text
        except httpx.ConnectError as exc:
            if verify and "CERTIFICATE_VERIFY_FAILED" in str(exc):
                continue
            raise
    return None


async def fetch_portal_notices(org: dict, timeout_sec: float = 15.0) -> tuple[str, list[DiscoveredNotice]]:
    """Fetch official careers page and extract CS/IT/Teaching/Research PDF & HTML links."""
    url = org["careers_url"]
    keywords = [k.lower() for k in org.get("keywords", [])]

    try:
        html = await _fetch_text(url, timeout_sec=timeout_sec)
        if not html:
            return "", []
    except Exception as exc:
        logger.warning("Portal fetch failed for %s (%s): %s", org["org_id"], url, exc)
        return "", []

    page_hash = hashlib.sha256(html.encode("utf-8", errors="ignore")).hexdigest()
    soup = BeautifulSoup(html, "lxml")

    discovered: list[DiscoveredNotice] = []
    seen_urls: set[str] = set()

    for anchor in soup.find_all("a", href=True):
        href = anchor["href"].strip()
        if not href or href.startswith(("#", "javascript:", "mailto:")):
            continue
        full_url = urljoin(url, href)
        if full_url in seen_urls or not is_official_domain(full_url):
            continue

        text = " ".join(anchor.get_text(" ", strip=True).split())
        combined = f"{text} {href}".lower()
        is_pdf = full_url.lower().endswith(".pdf") or ".pdf?" in full_url.lower()
        matches_kw = any(kw in combined for kw in keywords) or any(
            core in combined for core in CORE_CS_TERMS
        )

        if matches_kw or (is_pdf and any(t in combined for t in ("advt", "recruit", "vacanc", "notif", "career"))):
            seen_urls.add(full_url)
            discovered.append(
                DiscoveredNotice(
                    org_id=org["org_id"],
                    org_name=org["org_name"],
                    org_category=org["category"],
                    official_url=url,
                    notice_title=text[:180] or "Official Notification",
                    target_url=full_url,
                    is_pdf=is_pdf,
                )
            )

    # Prioritize PDFs first, then HTML detail pages
    discovered.sort(key=lambda n: (0 if n.is_pdf else 1))
    return page_hash, discovered[:12]


async def resolve_html_notice(
    notice: DiscoveredNotice, timeout_sec: float = 15.0
) -> tuple[Optional[str], str, str]:
    """Hop into an HTML job page: return (linked_pdf_url, clean_html_text, html_sha256)."""
    try:
        raw_html = await _fetch_text(notice.target_url, timeout_sec=timeout_sec)
        if not raw_html:
            return None, "", ""
    except Exception as exc:
        logger.debug("Hop-2 HTML fetch failed (%s): %s", notice.target_url, exc)
        return None, "", ""

    soup = BeautifulSoup(raw_html, "lxml")

    # 1. Check if this detail page links to the Master PDF notification
    for anchor in soup.find_all("a", href=True):
        href = anchor["href"].strip()
        full_url = urljoin(notice.target_url, href)
        if not is_official_domain(full_url):
            continue
        if full_url.lower().endswith(".pdf") or ".pdf?" in full_url.lower():
            label = f"{anchor.get_text(' ', strip=True)} {href}".lower()
            if any(t in label for t in ("advt", "notif", "detail", "recruit", "download", "vacanc", "pdf")):
                return full_url, "", ""

    # 2. Otherwise extract main clean text from the HTML job announcement
    for bad in soup(["script", "style", "nav", "footer", "header"]):
        bad.decompose()
    clean_text = "\n".join(
        line.strip()
        for line in soup.get_text("\n").splitlines()
        if len(line.strip()) > 3
    )
    digest = hashlib.sha256(clean_text.encode("utf-8", errors="ignore")).hexdigest()
    return None, clean_text[:28000], digest
