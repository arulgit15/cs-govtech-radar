"""Download and extract text/tables cleanly from official recruitment PDFs."""

from __future__ import annotations

import hashlib
import io
import logging
from typing import Optional

import httpx
import pdfplumber

logger = logging.getLogger(__name__)


def sha256_bytes(data: bytes) -> str:
    """Compute SHA-256 hex digest for duplicate and revision detection."""
    return hashlib.sha256(data).hexdigest()


async def download_pdf(url: str, timeout_sec: float = 30.0) -> Optional[bytes]:
    """Download an official PDF safely with a polite user-agent."""
    headers = {
        "User-Agent": "CSGovTechRadarBot/1.0 (+https://youtube.com/@CSGovTechRadar)"
    }
    try:
        async with httpx.AsyncClient(follow_redirects=True, timeout=timeout_sec) as client:
            resp = await client.get(url, headers=headers)
            resp.raise_for_status()
            if b"%PDF" not in resp.content[:1024] and "pdf" not in resp.headers.get("content-type", "").lower():
                logger.warning("URL did not return PDF bytes: %s", url)
                return None
            return resp.content
    except Exception as exc:
        logger.warning("Failed to download PDF %s: %s", url, exc)
        return None


def extract_pdf_text(pdf_bytes: bytes, max_pages: int = 12) -> str:
    """Extract readable text and structured tables from PDF bytes using pdfplumber."""
    chunks: list[str] = []
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for idx, page in enumerate(pdf.pages[:max_pages], start=1):
            text = (page.extract_text() or "").strip()
            if text:
                chunks.append(f"--- PAGE {idx} ---\n{text}")
            tables = page.extract_tables() or []
            for t_idx, table in enumerate(tables, start=1):
                rows = [
                    " | ".join((cell or "").replace("\n", " ").strip() for cell in row)
                    for row in table
                    if any(row)
                ]
                if rows:
                    chunks.append(f"[TABLE P{idx}.{t_idx}]\n" + "\n".join(rows))
    return "\n\n".join(chunks)
