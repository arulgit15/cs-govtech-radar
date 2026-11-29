"""All-India Official Organization Logo Fetcher (Local Cache -> Wikimedia API -> Official Header -> Fallback)."""

from __future__ import annotations

import base64
import io
import logging
from pathlib import Path
import re
from typing import Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup
import httpx
from PIL import Image

from src.config import ROOT_DIR, load_org_master
from src.radar.verifier import extract_hostname

logger = logging.getLogger(__name__)

ASSETS_LOGOS_DIR = ROOT_DIR / "assets" / "logos"
WIKI_API = "https://en.wikipedia.org/w/api.php"
HTTP_HEADERS = {
    "User-Agent": "CSGovTechRadarBot/1.0 (https://youtube.com/@csgovtechradar; educational-career-radar)"
}

BAD_WIKI_TOKENS = (
    "flag_of_india",
    "commons-logo",
    "wikidata",
    "ambox",
    "padlock",
    "edit-clear",
    "question_book",
    "map",
    "location",
    "building",
    "headquarters",
    "campus",
)


def _to_png_data_uri(raw_bytes: bytes, save_path: Optional[Path] = None) -> Optional[str]:
    """Validate raster image bytes, keep crisp square/emblem aspect, and return PNG data URI."""
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            if img.width < 40 or img.height < 40:
                return None
            # Reject wide horizontal website banners (> 4.5:1) that shrink poorly in square badges
            ratio = max(img.width / img.height, img.height / img.width)
            if ratio > 4.5:
                return None

            rgba = img.convert("RGBA")
            rgba.thumbnail((256, 256), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            rgba.save(buf, format="PNG")
            png_bytes = buf.getvalue()
            if save_path:
                save_path.parent.mkdir(parents=True, exist_ok=True)
                save_path.write_bytes(png_bytes)
            encoded = base64.b64encode(png_bytes).decode("ascii")
            return f"data:image/png;base64,{encoded}"
    except Exception:
        return None


def _match_seed_org(org_name: str, official_url: str) -> Optional[dict]:
    """Match an organization entry from org_master_seed.json by domain or name."""
    host = extract_hostname(official_url)
    name_low = org_name.lower()
    for org in load_org_master():
        dom = org.get("domain", "").lower()
        if host and dom and (host == dom or host.endswith(f".{dom}")):
            return org
        if org.get("org_id", "").lower() in name_low or org.get("org_name", "").lower() in name_low:
            return org
    return None


def _cache_slug(org_name: str, official_url: str) -> str:
    seed = _match_seed_org(org_name, official_url)
    if seed:
        return seed["org_id"]
    clean = re.sub(r"[^A-Za-z0-9]+", "_", org_name.split("(")[0].strip()).strip("_")
    return (clean or "ORG")[:24].upper()


def _find_local_logo(slug: str, org_name: str, official_url: str) -> Optional[str]:
    if not ASSETS_LOGOS_DIR.exists():
        return None
    exact = ASSETS_LOGOS_DIR / f"{slug}.png"
    if exact.exists():
        uri = _to_png_data_uri(exact.read_bytes())
        if uri:
            return uri

    name_low = org_name.lower()
    host = extract_hostname(official_url)
    for file_path in ASSETS_LOGOS_DIR.glob("*.png"):
        stem = file_path.stem.lower()
        if len(stem) >= 3 and (stem in name_low or (host and stem in host)):
            uri = _to_png_data_uri(file_path.read_bytes())
            if uri:
                return uri
    return None


async def _fetch_from_wikimedia(
    client: httpx.AsyncClient, org_name: str, wiki_title: Optional[str]
) -> Optional[bytes]:
    """Resolve crisp official emblem/logo PNG from Wikipedia/Wikimedia Commons API."""
    title = wiki_title
    if not title:
        clean_q = re.sub(r"\([^)]*\)", "", org_name).strip()
        search_resp = await client.get(
            WIKI_API,
            params={"action": "query", "list": "search", "srsearch": f"{clean_q} India", "srlimit": 1, "format": "json"},
            headers=HTTP_HEADERS,
        )
        if search_resp.status_code == 200:
            hits = search_resp.json().get("query", {}).get("search", [])
            if hits:
                title = hits[0]["title"]
    if not title:
        return None

    img_resp = await client.get(
        WIKI_API,
        params={"action": "query", "titles": title, "prop": "images|pageimages", "imlimit": 25, "pithumbsize": 320, "format": "json"},
        headers=HTTP_HEADERS,
    )
    if img_resp.status_code != 200:
        return None

    pages = img_resp.json().get("query", {}).get("pages", {})
    page_obj = next(iter(pages.values()), {})

    # Rank explicit logo/emblem/crest filenames highest AND require token affinity when possible
    name_tokens = {
        tok
        for tok in re.split(r"[^a-z0-9]+", f"{org_name} {title}".lower())
        if len(tok) >= 3 and tok not in ("the", "and", "for", "india", "indian", "limited", "ltd", "of", "national")
    }
    candidates: list[tuple[int, str]] = []
    for im in page_obj.get("images", []):
        fname = im.get("title", "")
        low = fname.lower()
        if any(bad in low for bad in BAD_WIKI_TOKENS):
            continue
        if not low.endswith((".svg", ".png", ".jpg", ".jpeg", ".webp")):
            continue
        score = 0
        if any(k in low for k in ("logo", "emblem", "crest", "seal", "insignia")):
            score += 10
        token_hits = sum(1 for tok in name_tokens if tok in low)
        score += token_hits * 15
        if low.endswith(".svg"):
            score += 3
        elif low.endswith(".png"):
            score += 2
        if score >= 12:
            candidates.append((score, fname))

    candidates.sort(key=lambda x: x[0], reverse=True)
    # Prefer infobox primary thumbnail first if no high-affinity logo filename matched
    page_thumb = (page_obj.get("thumbnail") or {}).get("source")
    if page_thumb and (not candidates or candidates[0][0] < 25):
        dl = await client.get(page_thumb, headers=HTTP_HEADERS)
        if dl.status_code == 200 and dl.content and _to_png_data_uri(dl.content):
            return dl.content

    for _, file_title in candidates[:3]:
        info_resp = await client.get(
            WIKI_API,
            params={"action": "query", "titles": file_title, "prop": "imageinfo", "iiprop": "url", "iiurlwidth": 320, "format": "json"},
            headers=HTTP_HEADERS,
        )
        if info_resp.status_code != 200:
            continue
        ipages = info_resp.json().get("query", {}).get("pages", {})
        iobj = next(iter(ipages.values()), {})
        ii = (iobj.get("imageinfo") or [{}])[0]
        thumb_url = ii.get("thumburl") or ii.get("url")
        if thumb_url:
            dl = await client.get(thumb_url, headers=HTTP_HEADERS)
            if dl.status_code == 200 and dl.content:
                return dl.content

    # Secondary: Wikipedia infobox pageimage thumbnail
    page_thumb = (page_obj.get("thumbnail") or {}).get("source")
    if page_thumb:
        dl = await client.get(page_thumb, headers=HTTP_HEADERS)
        if dl.status_code == 200 and dl.content:
            return dl.content
    return None


async def _fetch_from_official_site(client: httpx.AsyncClient, official_url: str) -> Optional[bytes]:
    """Scrape official portal header logo, apple-touch-icon, or og:image."""
    if not official_url:
        return None
    candidate_urls: list[str] = []
    try:
        page = await client.get(official_url, headers=HTTP_HEADERS)
        if page.status_code == 200:
            soup = BeautifulSoup(page.text, "lxml")
            for img in soup.find_all("img", src=True)[:25]:
                src = img["src"].strip()
                meta = f"{src} {img.get('alt', '')} {' '.join(img.get('class', []))}".lower()
                if any(k in meta for k in ("logo", "emblem", "crest")):
                    candidate_urls.append(urljoin(official_url, src))
            for rel in ("apple-touch-icon", "icon", "shortcut icon"):
                tag = soup.find(
                    "link",
                    rel=lambda r: r and rel in (" ".join(r).lower() if isinstance(r, list) else r.lower()),
                )
                if tag and tag.get("href"):
                    candidate_urls.append(urljoin(official_url, tag["href"]))
            og = soup.find("meta", property="og:image")
            if og and og.get("content"):
                candidate_urls.append(urljoin(official_url, og["content"]))
    except Exception:
        pass

    for url in candidate_urls[:6]:
        try:
            resp = await client.get(url, headers=HTTP_HEADERS)
            if resp.status_code == 200 and resp.content and b"<svg" not in resp.content[:200].lower():
                if _to_png_data_uri(resp.content):
                    return resp.content
        except Exception:
            continue
    return None


async def fetch_org_logo_data_uri(
    org_name: str,
    official_url: str,
    timeout_sec: float = 8.0,
) -> Optional[str]:
    """Resolve crisp official logo PNG (local cache -> Wikimedia API -> official portal header)."""
    slug = _cache_slug(org_name, official_url)
    cached = _find_local_logo(slug, org_name, official_url)
    if cached:
        return cached

    seed = _match_seed_org(org_name, official_url)
    wiki_title = seed.get("wiki") if seed else None
    cache_file = ASSETS_LOGOS_DIR / f"{slug}.png"

    try:
        async with httpx.AsyncClient(follow_redirects=True, timeout=timeout_sec) as client:
            wiki_bytes = await _fetch_from_wikimedia(client, org_name, wiki_title)
            if wiki_bytes:
                uri = _to_png_data_uri(wiki_bytes, save_path=cache_file)
                if uri:
                    return uri

            site_bytes = await _fetch_from_official_site(client, official_url)
            if site_bytes:
                uri = _to_png_data_uri(site_bytes, save_path=cache_file)
                if uri:
                    return uri
    except Exception as exc:
        logger.debug("Logo lookup skipped for %s: %s", org_name, exc)

    return None
