"""All-India Official Organization Logo Fetcher (Strict Word-Boundary Cache -> Anti-Photo Wikimedia -> Official Header)."""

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
import numpy as np
from PIL import Image

from src.config import ROOT_DIR
from src.radar.verifier import extract_hostname, match_seeded_org

logger = logging.getLogger(__name__)

ASSETS_LOGOS_DIR = ROOT_DIR / "assets" / "logos"
WIKI_API = "https://en.wikipedia.org/w/api.php"
HTTP_HEADERS = {
    "User-Agent": "LucidPrepBot/1.0 (https://youtube.com/@LucidPrep; educational-career-radar)"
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
    "meeting",
    "conference",
    "event",
    "award",
    "ceremony",
    "director",
    "chairman",
    "minister",
    "photo",
)

STOP_TOKENS = {
    "the",
    "and",
    "for",
    "india",
    "indian",
    "limited",
    "ltd",
    "corp",
    "corporation",
    "of",
    "national",
    "institute",
    "university",
    "college",
    "ministry",
    "department",
    "recruitment",
    "board",
    "commission",
    "centre",
    "center",
    "government",
    "govt",
}


def _trim_logo_padding(rgba: Image.Image) -> Image.Image:
    """Auto-crop blank transparent or solid near-white outer padding so logos render big and crisp."""
    arr = np.asarray(rgba)
    if arr.shape[2] == 4:
        alpha = arr[:, :, 3]
        non_transparent = alpha > 18
        if non_transparent.any():
            ys, xs = np.where(non_transparent)
            # Only crop transparent border if content covers > 15px
            y0, y1 = int(ys.min()), int(ys.max()) + 1
            x0, x1 = int(xs.min()), int(xs.max()) + 1
            if (x1 - x0) >= 24 and (y1 - y0) >= 24:
                # Further trim solid near-white background only when image is opaque rectangle
                sub = arr[y0:y1, x0:x1]
                rgb = sub[:, :, :3]
                is_fg = (sub[:, :, 3] > 18) & ~((rgb[:, :, 0] > 245) & (rgb[:, :, 1] > 245) & (rgb[:, :, 2] > 245))
                if is_fg.any():
                    ys2, xs2 = np.where(is_fg)
                    ny0, ny1 = int(ys2.min()), int(ys2.max()) + 1
                    nx0, nx1 = int(xs2.min()), int(xs2.max()) + 1
                    if (nx1 - nx0) >= 24 and (ny1 - ny0) >= 24:
                        return rgba.crop((x0 + nx0, y0 + ny0, x0 + nx1, y0 + ny1))
                return rgba.crop((x0, y0, x1, y1))
    return rgba


def _looks_like_photograph(img: Image.Image) -> bool:
    """Reject photographic scenes (e.g. conference tables, buildings) masquerading as org logos."""
    small = img.convert("RGBA")
    small.thumbnail((128, 128), Image.Resampling.BILINEAR)
    arr = np.asarray(small)
    alpha = arr[:, :, 3]
    # Transparent PNGs/emblems are almost never unmasked photographs
    transparent_ratio = float((alpha < 220).mean())
    if transparent_ratio > 0.12:
        return False

    rgb = arr[:, :, :3].astype(np.int16)
    h, w, _ = rgb.shape
    # Check if outer corners share a uniform solid studio backdrop (typical of real logos on white/blue)
    corners = np.array([rgb[0, 0], rgb[0, w - 1], rgb[h - 1, 0], rgb[h - 1, w - 1]])
    corner_spread = float(np.std(corners, axis=0).mean())
    white_edge = float(
        (
            (np.concatenate([rgb[0, :], rgb[-1, :], rgb[:, 0], rgb[:, -1]]) > 235).all(axis=1)
        ).mean()
    )
    if white_edge > 0.55 or corner_spread < 10.0:
        return False

    # Opaque rectangular image with noisy borders + high color entropy => likely a photo/banner
    quant = rgb // 16
    packed = (quant[:, :, 0] << 8) | (quant[:, :, 1] << 4) | quant[:, :, 2]
    unique_buckets = int(len(np.unique(packed)))
    return unique_buckets > 280


def _to_png_data_uri(
    raw_bytes: bytes,
    save_path: Optional[Path] = None,
    reject_photos: bool = True,
) -> Optional[str]:
    """Validate raster image bytes, reject photos/banners, trim whitespace, and return PNG data URI."""
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            if img.width < 40 or img.height < 40:
                return None
            ratio = max(img.width / img.height, img.height / img.width)
            if ratio > 4.2:
                return None
            if reject_photos and _looks_like_photograph(img):
                return None

            rgba = _trim_logo_padding(img.convert("RGBA"))
            trim_ratio = max(rgba.width / max(1, rgba.height), rgba.height / max(1, rgba.width))
            if trim_ratio > 4.2:
                return None
            rgba.thumbnail((280, 280), Image.Resampling.LANCZOS)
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
    """Match an organization entry from org_master_seed.json using shared domain/name rules."""
    return match_seeded_org(official_url, org_name=org_name)


def _cache_slug(org_name: str, official_url: str) -> str:
    seed = _match_seed_org(org_name, official_url)
    if seed:
        return seed["org_id"]
    clean = re.sub(r"[^A-Za-z0-9]+", "_", org_name.split("(")[0].strip()).strip("_")
    return (clean or "ORG")[:24].upper()


def _find_local_logo(slug: str, org_name: str, official_url: str) -> Optional[str]:
    """Strictly match cached logo by exact org slug, whole-word acronym, or exact domain label (never substring)."""
    if not ASSETS_LOGOS_DIR.exists():
        return None
    exact = ASSETS_LOGOS_DIR / f"{slug}.png"
    if exact.exists():
        uri = _to_png_data_uri(exact.read_bytes(), reject_photos=False)
        if uri:
            return uri

    name_low = (org_name or "").lower()
    host = extract_hostname(official_url).lower()
    host_labels = set(re.split(r"[.-]", host)) if host else set()

    for file_path in ASSETS_LOGOS_DIR.glob("*.png"):
        stem = file_path.stem.lower()
        if len(stem) < 3:
            continue
        # Only exact word-boundary acronym match inside org_name or exact DNS label match
        word_hit = bool(re.search(rf"(?<![a-z0-9]){re.escape(stem)}(?![a-z0-9])", name_low))
        host_hit = len(stem) >= 3 and stem in host_labels
        if word_hit or host_hit:
            uri = _to_png_data_uri(file_path.read_bytes(), reject_photos=False)
            if uri:
                return uri
    return None


def _significant_tokens(text: str) -> set[str]:
    return {
        tok
        for tok in re.split(r"[^a-z0-9]+", (text or "").lower())
        if len(tok) >= 3 and tok not in STOP_TOKENS
    }


async def _fetch_from_wikimedia(
    client: httpx.AsyncClient, org_name: str, wiki_title: Optional[str]
) -> Optional[bytes]:
    """Resolve crisp official emblem/logo PNG from Wikipedia/Wikimedia Commons API with strict token verification."""
    title = wiki_title
    org_tokens = _significant_tokens(org_name)
    if not title:
        clean_q = re.sub(r"\([^)]*\)", "", org_name).strip()
        search_resp = await client.get(
            WIKI_API,
            params={"action": "query", "list": "search", "srsearch": f"{clean_q} India", "srlimit": 2, "format": "json"},
            headers=HTTP_HEADERS,
        )
        if search_resp.status_code == 200:
            hits = search_resp.json().get("query", {}).get("search", [])
            for hit in hits:
                cand_title = hit.get("title", "")
                cand_tokens = _significant_tokens(cand_title)
                # Prevent unrelated Wikipedia hits (e.g. RGNAU -> random org)
                if org_tokens and (org_tokens & cand_tokens):
                    title = cand_title
                    break
    if not title:
        return None

    img_resp = await client.get(
        WIKI_API,
        params={"action": "query", "titles": title, "prop": "images|pageimages", "imlimit": 25, "pithumbsize": 360, "format": "json"},
        headers=HTTP_HEADERS,
    )
    if img_resp.status_code != 200:
        return None

    pages = img_resp.json().get("query", {}).get("pages", {})
    page_obj = next(iter(pages.values()), {})
    name_tokens = _significant_tokens(f"{org_name} {title}")

    candidates: list[tuple[int, str]] = []
    for im in page_obj.get("images", []):
        fname = im.get("title", "")
        low = fname.lower()
        if any(bad in low for bad in BAD_WIKI_TOKENS):
            continue
        if not low.endswith((".svg", ".png", ".jpg", ".jpeg", ".webp")):
            continue
        has_logo_kw = any(k in low for k in ("logo", "emblem", "crest", "seal", "insignia"))
        token_hits = sum(1 for tok in name_tokens if tok in low)
        if not has_logo_kw or token_hits == 0:
            continue
        score = 15 + token_hits * 15 + (4 if low.endswith(".svg") else 2 if low.endswith(".png") else 0)
        candidates.append((score, fname))

    candidates.sort(key=lambda x: x[0], reverse=True)
    for _, file_title in candidates[:3]:
        info_resp = await client.get(
            WIKI_API,
            params={"action": "query", "titles": file_title, "prop": "imageinfo", "iiprop": "url", "iiurlwidth": 360, "format": "json"},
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
            if dl.status_code == 200 and dl.content and _to_png_data_uri(dl.content, reject_photos=True):
                return dl.content

    # Only fall back to infobox thumbnail when wiki_title was explicitly seeded and passes anti-photo check
    if wiki_title:
        page_thumb = (page_obj.get("thumbnail") or {}).get("source")
        if page_thumb:
            dl = await client.get(page_thumb, headers=HTTP_HEADERS)
            if dl.status_code == 200 and dl.content and _to_png_data_uri(dl.content, reject_photos=True):
                return dl.content
    return None


async def _fetch_from_official_site(client: httpx.AsyncClient, official_url: str) -> Optional[bytes]:
    """Scrape strictly logo/emblem/apple-touch-icon from official portal (never arbitrary og:image photos)."""
    if not official_url:
        return None
    candidate_urls: list[str] = []
    try:
        page = await client.get(official_url, headers=HTTP_HEADERS)
        if page.status_code == 200:
            soup = BeautifulSoup(page.text, "lxml")
            for img in soup.find_all("img", src=True)[:20]:
                src = img["src"].strip()
                meta = f"{src} {img.get('alt', '')} {' '.join(img.get('class', []))}".lower()
                if any(bad in meta for bad in ("banner", "slider", "hero", "event", "meeting", "photo", "director", "news", "gallery")):
                    continue
                if any(k in meta for k in ("logo", "emblem", "crest", "seal")):
                    candidate_urls.append(urljoin(official_url, src))
            for rel in ("apple-touch-icon", "icon", "shortcut icon"):
                tag = soup.find(
                    "link",
                    rel=lambda r: r and rel in (" ".join(r).lower() if isinstance(r, list) else r.lower()),
                )
                if tag and tag.get("href"):
                    candidate_urls.append(urljoin(official_url, tag["href"]))
    except Exception:
        pass

    for url in candidate_urls[:5]:
        try:
            resp = await client.get(url, headers=HTTP_HEADERS)
            if resp.status_code == 200 and resp.content and b"<svg" not in resp.content[:200].lower():
                if _to_png_data_uri(resp.content, reject_photos=True):
                    return resp.content
        except Exception:
            continue
    return None


async def fetch_org_logo_data_uri(
    org_name: str,
    official_url: str,
    timeout_sec: float = 8.0,
) -> Optional[str]:
    """Resolve crisp verified logo PNG (strict local cache -> anti-photo Wikimedia -> official header logo)."""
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
                uri = _to_png_data_uri(wiki_bytes, save_path=cache_file, reject_photos=True)
                if uri:
                    return uri

            site_bytes = await _fetch_from_official_site(client, official_url)
            if site_bytes:
                uri = _to_png_data_uri(site_bytes, save_path=cache_file, reject_photos=True)
                if uri:
                    return uri
    except Exception as exc:
        logger.debug("Logo lookup skipped for %s: %s", org_name, exc)

    return None
