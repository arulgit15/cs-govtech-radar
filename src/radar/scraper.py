"""Async official career portal crawler & notice link extractor."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import logging
from urllib.parse import urljoin

from bs4 import BeautifulSoup
import httpx

from src.radar.verifier import is_official_domain

logger = logging.getLogger(__name__)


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


async def fetch_portal_notices(org: dict, timeout_sec: float = 20.0) -> tuple[str, list[DiscoveredNotice]]:
    """Fetch official careers page and extract CS/IT-relevant links and page hash."""
    url = org["careers_url"]
    keywords = [k.lower() for k in org.get("keywords", [])]
    headers = {"User-Agent": "CSGovTechRadarBot/1.0 (+https://youtube.com/@CSGovTechRadar)"}

    try:
        async with httpx.AsyncClient(follow_redirects=True, timeout=timeout_sec) as client:
            resp = await client.get(url, headers=headers)
            resp.raise_for_status()
            html = resp.text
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
            core in combined for core in ("computer", "cse", "it ", "software", "programmer", "scientist", "recruitment")
        )

        if matches_kw or (is_pdf and any(t in combined for t in ("advt", "recruit", "vacanc", "notif"))):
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

    return page_hash, discovered[:10]
