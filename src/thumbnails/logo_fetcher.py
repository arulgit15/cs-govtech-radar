"""Official organization logo & topic emblem resolver for thumbnails ($0)."""

from __future__ import annotations

import base64
import io
import logging
from pathlib import Path
from typing import Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup
import httpx
from PIL import Image

from src.config import ROOT_DIR
from src.radar.verifier import extract_hostname

logger = logging.getLogger(__name__)

ASSETS_LOGOS_DIR = ROOT_DIR / "assets" / "logos"


def _to_png_data_uri(raw_bytes: bytes) -> Optional[str]:
    """Validate raster image bytes and convert cleanly to base64 PNG data URI."""
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            if img.width < 32 or img.height < 32:
                return None
            rgba = img.convert("RGBA")
            rgba.thumbnail((160, 160))
            buf = io.BytesIO()
            rgba.save(buf, format="PNG")
            encoded = base64.b64encode(buf.getvalue()).decode("ascii")
            return f"data:image/png;base64,{encoded}"
    except Exception:
        return None


def _find_local_logo(org_name: str, official_url: str) -> Optional[str]:
    if not ASSETS_LOGOS_DIR.exists():
        return None
    slug = org_name.lower()
    host = extract_hostname(official_url)
    for file_path in ASSETS_LOGOS_DIR.glob("*.png"):
        stem = file_path.stem.lower()
        if stem in slug or (host and stem in host):
            uri = _to_png_data_uri(file_path.read_bytes())
            if uri:
                return uri
    return None


async def fetch_org_logo_data_uri(org_name: str, official_url: str, timeout_sec: float = 6.0) -> Optional[str]:
    """Resolve local cached org logo, official portal touch-icon, or high-res favicon."""
    local = _find_local_logo(org_name, official_url)
    if local:
        return local

    host = extract_hostname(official_url)
    if not host:
        return None

    headers = {"User-Agent": "Mozilla/5.0 (compatible; CSGovTechRadar/1.0)"}
    candidates: list[str] = []

    try:
        async with httpx.AsyncClient(follow_redirects=True, timeout=timeout_sec) as client:
            if official_url:
                try:
                    page = await client.get(official_url, headers=headers)
                    if page.status_code == 200:
                        soup = BeautifulSoup(page.text, "lxml")
                        for rel in ("apple-touch-icon", "icon", "shortcut icon"):
                            tag = soup.find("link", rel=lambda r: r and rel in " ".join(r).lower() if isinstance(r, list) else (r and rel in r.lower()))
                            if tag and tag.get("href"):
                                candidates.append(urljoin(official_url, tag["href"]))
                        og = soup.find("meta", property="og:image")
                        if og and og.get("content"):
                            candidates.append(urljoin(official_url, og["content"]))
                except Exception:
                    pass

            # High-res Google S2 favicon fallback for verified domains
            candidates.append(f"https://www.google.com/s2/favicons?domain={host}&sz=128")

            for img_url in candidates:
                try:
                    resp = await client.get(img_url, headers=headers)
                    if resp.status_code == 200 and resp.content:
                        uri = _to_png_data_uri(resp.content)
                        if uri:
                            return uri
                except Exception:
                    continue
    except Exception as exc:
        logger.debug("Logo lookup skipped for %s: %s", org_name, exc)

    return None
