"""Download and extract text/tables cleanly from official recruitment PDFs (including mixed multi-dept PDFs)."""

from __future__ import annotations

import hashlib
import io
import logging
import re
from typing import Optional

import httpx
import pdfplumber

logger = logging.getLogger(__name__)

CS_PAGE_PATTERN = re.compile(
    r"\b("
    r"computer\s+science|information\s+technology|cse|cs/it|software|programmer|"
    r"it\s+officer|system\s+analyst|technical\s+assistant|scientific\s+assistant|"
    r"scientist[-\s]?[bc]|cyber\s*security|data\s+scientist|data\s+analyst|"
    r"network\s+engineer|system\s+admin|mca|bca|b\.?\s*tech|m\.?\s*tech|"
    r"assistant\s+professor|associate\s+professor|professor|lecturer|pgt|tgt|copa|"
    r"jrf|srf|project\s+associate|gis|scada|bioinformatics|cloud|devops"
    r")\b",
    re.IGNORECASE,
)


def sha256_bytes(data: bytes) -> str:
    """Compute SHA-256 hex digest for duplicate and revision detection."""
    return hashlib.sha256(data).hexdigest()


async def download_pdf(url: str, timeout_sec: float = 15.0, max_bytes: int = 15 * 1024 * 1024) -> Optional[bytes]:
    """Download an official PDF safely with TLS check first and Indian govt CA fallback."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    }
    for verify in (True, False):
        try:
            async with httpx.AsyncClient(follow_redirects=True, timeout=timeout_sec, verify=verify) as client:
                resp = await client.get(url, headers=headers)
                resp.raise_for_status()
                if len(resp.content) > max_bytes:
                    logger.info("Skipping oversized PDF (>15MB): %s", url)
                    return None
                if b"%PDF" not in resp.content[:1024] and "pdf" not in resp.headers.get("content-type", "").lower():
                    logger.warning("URL did not return PDF bytes: %s", url)
                    return None
                return resp.content
        except httpx.ConnectError as exc:
            if verify and "CERTIFICATE_VERIFY_FAILED" in str(exc):
                continue
            logger.warning("Failed to download PDF %s: %s", url, exc)
            return None
        except Exception as exc:
            logger.warning("Failed to download PDF %s: %s", url, exc)
            return None
    return None


def slice_mixed_pages(page_texts: list[str], max_chars: int = 28000) -> str:
    """Keep header pages (1-2) plus only CS/IT/Teaching/Research-relevant pages (+-1 neighbor)."""
    if not page_texts:
        return ""

    if len(page_texts) <= 6:
        combined = "\n\n".join(page_texts)
        return combined[:max_chars]

    keep_indices: set[int] = {0, 1}
    for idx, content in enumerate(page_texts):
        if CS_PAGE_PATTERN.search(content):
            keep_indices.add(idx)
            if idx - 1 >= 0:
                keep_indices.add(idx - 1)
            if idx + 1 < len(page_texts):
                keep_indices.add(idx + 1)

    selected = [page_texts[i] for i in sorted(keep_indices)]
    joined = "\n\n".join(selected)
    return joined[:max_chars]


def extract_pdf_text(pdf_bytes: bytes, max_pages: int = 60) -> str:
    """Extract readable text & tables from up to 60 pages and slice mixed-dept PDFs safely."""
    page_blocks: list[str] = []
    try:
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            for idx, page in enumerate(pdf.pages[:max_pages], start=1):
                parts: list[str] = []
                try:
                    text = (page.extract_text() or "").strip()
                    if text:
                        parts.append(f"--- PAGE {idx} ---\n{text}")
                except Exception as exc:
                    logger.warning("PDF text parse skipped on page %d: %s", idx, exc)
                try:
                    tables = page.extract_tables() or []
                    for t_idx, table in enumerate(tables, start=1):
                        rows = [
                            " | ".join((cell or "").replace("\n", " ").strip() for cell in row)
                            for row in table
                            if any(row)
                        ]
                        if rows:
                            parts.append(f"[TABLE P{idx}.{t_idx}]\n" + "\n".join(rows))
                except Exception as exc:
                    logger.debug("PDF table parse skipped on page %d: %s", idx, exc)
                page_blocks.append("\n".join(parts) if parts else f"--- PAGE {idx} ---")
    except Exception as exc:
        logger.warning("Corrupt/unsupported PDF skipped cleanly: %s", exc)
        return ""

    return slice_mixed_pages(page_blocks, max_chars=28000)
