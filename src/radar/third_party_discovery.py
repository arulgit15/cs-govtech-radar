"""Two-stage third-party discovery: scan trusted alert feeds -> verify ONLY official govt links."""

from __future__ import annotations

import asyncio
import html
import json
import logging
import re
from typing import Any
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup
import httpx

from src.config import CONFIG_DIR
from src.radar.scraper import DiscoveredNotice, fetch_portal_notices
from src.radar.verifier import extract_hostname, is_official_domain, match_seeded_org

logger = logging.getLogger(__name__)

_THIRD_PARTY_CS_RE = re.compile(
    r"\b(computer|cse|it\s+officer|it[-/\s]engineer|information\s+technology|software|"
    r"programmer|developer|scientist|technical\s+(?:officer|assistant)|scientific\s+assistant|"
    r"system\s+analyst|cyber|data\s+(?:scientist|analyst)|assistant\s+professor|"
    r"associate\s+professor|pgt\s+cs|jrf|srf|project\s+associate|gate\b|ibps\s+so|sbi\s+so|"
    r"specialist\s+officer|isro|drdo|barc|nic\b|nielit|cdac|c-dot|cert-in|bel\b|ecil|ongc|"
    r"iocl|ntpc|pgcil|bhel|sail|cris|oicl|nabard|nabfid|stockholding|emrs|dsssb|nmrc|dmrc|"
    r"rrb\s+je|railway\s+board|btsc|bisag|aai\b|sidbi|lic\s+aao|sebi\b|mppgcl|gsssb|nsic|indian\s+ports)\b",
    re.IGNORECASE,
)
_SKIP_TITLE_RE = re.compile(
    r"(admit[\s_-]?card|answer[\s_-]?key|question[\s_-]?paper|result|cut[\s_-]?off|"
    r"syllabus|selection[\s_-]?list|merit[\s_-]?list|exam[\s_-]?city|city[\s_-]?intimation|district[\s_-]?slip)",
    re.IGNORECASE,
)
_URL_IN_TEXT_RE = re.compile(r"https?://[^\s\"'<>]+")


def load_third_party_feeds() -> list[dict[str, Any]]:
    """Load third-party discovery feed configuration."""
    path = CONFIG_DIR / "third_party_feeds.json"
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def _match_seeded_org(official_url: str, title: str, fallback_source: str) -> dict[str, Any]:
    """Resolve official domain back to Org_Master entry if seeded, else build a verified dept descriptor."""
    matched = match_seeded_org(official_url)
    if matched:
        return matched
    host = extract_hostname(official_url)
    short_org = re.split(r"[-:|(]", title)[0].strip()[:60] or host or fallback_source
    return {
        "org_id": f"DISC_{re.sub(r'[^A-Z0-9]', '', host.upper())[:10] or 'GOV'}",
        "org_name": short_org,
        "category": "Discovered Official Dept",
        "domain": host,
        "careers_url": official_url,
    }


def extract_official_urls_from_html(html_fragment: str, base_url: str = "") -> list[str]:
    """Extract only official govt/PSU URLs (PDFs first, then deep career paths above bare roots)."""
    soup = BeautifulSoup(html_fragment or "", "lxml")
    raw_candidates: list[str] = []
    for anchor in soup.find_all("a", href=True):
        href = html.unescape(anchor["href"].strip())
        if href and not href.startswith(("#", "javascript:", "mailto:")):
            raw_candidates.append(urljoin(base_url, href) if base_url else href)

    raw_candidates.extend(html.unescape(u) for u in _URL_IN_TEXT_RE.findall(html_fragment or ""))

    official_pdfs: list[str] = []
    official_pages: list[str] = []
    seen: set[str] = set()
    for candidate in raw_candidates:
        clean = candidate.split("&quot;")[0].rstrip(").,;]\"'")
        if clean in seen or not is_official_domain(clean):
            continue
        seen.add(clean)
        lower = clean.lower()
        if lower.endswith(".pdf") or ".pdf?" in lower:
            official_pdfs.append(clean)
        elif len(clean) > 12:
            official_pages.append(clean)

    def _page_rank(u: str) -> tuple[int, int, int]:
        lu = u.lower()
        has_career_kw = 0 if any(k in lu for k in ("career", "recruit", "job", "vacanc", "advt", "notif")) else 1
        has_path = 0 if urlparse(u).path.strip("/") else 1
        return (has_career_kw, has_path, -len(u))

    official_pages.sort(key=_page_rank)
    return official_pdfs + official_pages


async def _scan_single_feed(
    client: httpx.AsyncClient,
    feed: dict[str, Any],
    sem: asyncio.Semaphore,
) -> list[tuple[dict[str, Any], list[DiscoveredNotice]]]:
    """Fetch one third-party RSS/HTML feed and verify outbound official URLs."""
    url = feed["url"]
    kind = feed.get("kind", "html")
    max_leads = int(feed.get("max_leads", 8))
    leads: list[tuple[str, str, str]] = []  # (title, article_url, inline_html)

    async with sem:
        try:
            resp = await client.get(url)
            resp.raise_for_status()
            raw = resp.text
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 403:
                logger.info("Third-party feed blocked cloud IP (403, skipped): %s", url)
            else:
                logger.warning("Third-party feed HTTP %d (%s)", exc.response.status_code, url)
            return []
        except Exception as exc:
            logger.warning("Third-party feed fetch failed (%s): %s", url, exc)
            return []

    if kind == "rss":
        soup = BeautifulSoup(raw, "lxml-xml")
        items = soup.find_all("item") or soup.find_all("entry")
        for item in items:
            t_tag = item.find("title")
            title = t_tag.get_text(" ", strip=True) if t_tag else ""
            if not title or _SKIP_TITLE_RE.search(title) or not _THIRD_PARTY_CS_RE.search(title):
                continue
            l_tag = item.find("link")
            link = ""
            if l_tag:
                link = l_tag.get("href") or l_tag.get_text(" ", strip=True) or ""
            body_tag = item.find("encoded") or item.find("content") or item.find("description") or item.find("summary")
            inline_html = body_tag.get_text(" ", strip=False) if body_tag else ""
            leads.append((title, link.strip(), inline_html))
            if len(leads) >= max_leads:
                break
    else:
        soup = BeautifulSoup(raw, "lxml")
        seen_links: set[str] = set()
        for anchor in soup.find_all("a", href=True):
            title = " ".join(anchor.get_text(" ", strip=True).split())
            href = urljoin(url, anchor["href"].strip())
            if href in seen_links or len(title) < 15:
                continue
            if _SKIP_TITLE_RE.search(title) or _SKIP_TITLE_RE.search(href):
                continue
            if _THIRD_PARTY_CS_RE.search(f"{title} {href}"):
                seen_links.add(href)
                leads.append((title, href, ""))
                if len(leads) >= max_leads:
                    break

    verified_results: list[tuple[dict[str, Any], list[DiscoveredNotice]]] = []
    for title, article_url, inline_html in leads:
        official_urls = extract_official_urls_from_html(inline_html, base_url=article_url)
        if not official_urls and article_url:
            if is_official_domain(article_url):
                official_urls = [article_url]
            else:
                async with sem:
                    try:
                        art_resp = await client.get(article_url)
                        art_resp.raise_for_status()
                        official_urls = extract_official_urls_from_html(art_resp.text, base_url=article_url)
                    except Exception as exc:
                        logger.debug("Third-party lead hop failed (%s): %s", article_url, exc)
                        continue

        if not official_urls:
            # Google News / RSS headlines naming a seeded org route directly to its official career portal
            seeded_match = match_seeded_org("", org_name=title)
            if seeded_match and is_official_domain(seeded_match.get("careers_url", "")):
                _, official_notices = await fetch_portal_notices(seeded_match)
                for off_notice in official_notices[:3]:
                    verified_results.append((seeded_match, ("", [off_notice])))
                continue
            logger.debug("Dropped third-party lead without official URL: %s", title[:70])
            continue

        target_url = official_urls[0]
        org_meta = _match_seeded_org(target_url, title, feed.get("source_name", "Govt Discovery"))
        is_pdf = target_url.lower().endswith(".pdf") or ".pdf?" in target_url.lower()
        notice = DiscoveredNotice(
            org_id=org_meta["org_id"],
            org_name=org_meta["org_name"],
            org_category=org_meta["category"],
            official_url=org_meta["careers_url"] if is_official_domain(org_meta.get("careers_url", "")) else target_url,
            notice_title=title[:180],
            target_url=target_url,
            is_pdf=is_pdf,
        )
        verified_results.append((org_meta, ("", [notice])))

    logger.info("Third-party discovery [%s]: %d CS leads -> %d verified official URLs", feed["source_id"], len(leads), len(verified_results))
    return verified_results


async def fetch_verified_third_party_notices() -> list[tuple[dict[str, Any], tuple[str, list[DiscoveredNotice]]]]:
    """Fetch CareerPower/FreeJobAlert/IndGovtJobs/NCS CS leads and keep ONLY verified official govt links."""
    feeds = load_third_party_feeds()
    if not feeds:
        return []
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }
    sem = asyncio.Semaphore(4)
    async with httpx.AsyncClient(follow_redirects=True, timeout=15.0, headers=headers) as client:
        batches = await asyncio.gather(*(_scan_single_feed(client, f, sem) for f in feeds))
    flat: list[tuple[dict[str, Any], tuple[str, list[DiscoveredNotice]]]] = []
    for batch in batches:
        flat.extend(batch)
    return flat
