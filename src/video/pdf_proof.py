"""Official Notification PDF Screenshot & Live Highlighter Proof Engine (pdfplumber + pypdfium2)."""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
import io
import logging
from pathlib import Path
import re
from typing import Optional

import httpx
import pdfplumber
from PIL import Image
import pypdfium2 as pdfium

from src.models import VerifiedJob

logger = logging.getLogger(__name__)

MAX_PDF_BYTES = 12 * 1024 * 1024  # 12 MB safety cap
HTTP_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) LucidPrepBot/1.0"
}

SCENE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "VACANCY": ("vacancy", "vacancies", "posts", "total", "no. of post", "category", "ur", "obc", "sc", "st", "ews", "computer", "it"),
    "DEGREE_MATRIX": ("qualification", "eligibility", "essential", "b.tech", "b.e.", "computer science", "cse", "mca", "m.sc", "bca", "bsc", "diploma", "60%", "first class"),
    "SALARY": ("salary", "pay", "level", "ctc", "stipend", "emoluments", "basic", "allowance", "per month", "56,100", "44,900"),
    "SELECTION": ("selection", "written", "interview", "exam", "pattern", "syllabus", "marks", "duration", "shortlist", "stage"),
    "WARNING_VERDICT": ("last date", "closing date", "deadline", "apply", "fee", "age limit", "relaxation", "how to apply", "important dates", "corrigendum"),
}


@dataclass
class PdfHighlightBox:
    """Normalized percentage rectangle over the official PDF screenshot."""

    x_pct: float
    y_pct: float
    w_pct: float
    h_pct: float
    kind: str = "highlight"  # "highlight" (yellow marker) or "circle" (red pen loop)


@dataclass
class PdfProofPage:
    """Rendered real official notification page with exact clause highlight coordinates."""

    visual_type: str
    page_num: int
    total_pages: int
    png_path: Path
    png_data_uri: str
    highlight_boxes: list[PdfHighlightBox] = field(default_factory=list)
    caption: str = ""


def _image_to_data_uri(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _render_pdf_page_png(pdf_path: Path, page_index: int, out_png: Path, max_width: int = 980) -> tuple[Image.Image, str]:
    doc = pdfium.PdfDocument(str(pdf_path))
    try:
        page = doc[page_index]
        bmp = page.render(scale=1.7)
        pil_img = bmp.to_pil().convert("RGB")
    finally:
        doc.close()

    if pil_img.width > max_width:
        scale = max_width / float(pil_img.width)
        pil_img = pil_img.resize((max_width, max(1, int(round(pil_img.height * scale)))), Image.Resampling.LANCZOS)

    out_png.parent.mkdir(parents=True, exist_ok=True)
    pil_img.save(out_png, format="PNG", optimize=True)
    return pil_img, _image_to_data_uri(pil_img)


def _find_highlight_boxes(page: pdfplumber.page.Page, keywords: tuple[str, ...], max_boxes: int = 4) -> list[PdfHighlightBox]:
    """Locate exact matching text line regions on the PDF page for yellow highlighter / red circle animation."""
    pw = float(page.width or 1.0)
    ph = float(page.height or 1.0)
    try:
        words = page.extract_words(keep_blank_chars=False, use_text_flow=True) or []
    except Exception:
        return []
    if not words:
        return []

    # Group words into visual horizontal lines (top within 4pt)
    lines: list[list[dict]] = []
    for w in sorted(words, key=lambda x: (round(x["top"], 1), x["x0"])):
        if lines and abs(lines[-1][0]["top"] - w["top"]) <= 5.0:
            lines[-1].append(w)
        else:
            lines.append([w])

    scored_lines: list[tuple[int, float, float, float, float, str]] = []
    for ln in lines:
        line_text = " ".join(x["text"] for x in ln).strip()
        low = line_text.lower()
        if len(low) < 4:
            continue
        hits = sum(1 for kw in keywords if kw in low)
        if hits == 0:
            continue
        x0 = min(x["x0"] for x in ln)
        top = min(x["top"] for x in ln)
        x1 = max(x["x1"] for x in ln)
        bot = max(x["bottom"] for x in ln)
        scored_lines.append((hits, x0, top, x1, bot, low))

    scored_lines.sort(key=lambda t: (-t[0], t[2]))
    boxes: list[PdfHighlightBox] = []
    used_y: list[float] = []
    for idx, (_hits, x0, top, x1, bot, _txt) in enumerate(scored_lines):
        cy = (top + bot) / 2.0
        if any(abs(cy - py) < 18.0 for py in used_y):
            continue
        used_y.append(cy)
        pad_x = 5.0
        pad_y = 2.5
        bx = max(0.0, (x0 - pad_x) / pw * 100.0)
        by = max(0.0, (top - pad_y) / ph * 100.0)
        bw = min(100.0 - bx, (x1 - x0 + 2 * pad_x) / pw * 100.0)
        bh = min(100.0 - by, (bot - top + 2 * pad_y) / ph * 100.0)
        # Circle the strongest top match, yellow-highlight the supporting clauses
        boxes.append(
            PdfHighlightBox(
                x_pct=round(bx, 2),
                y_pct=round(by, 2),
                w_pct=round(max(8.0, bw), 2),
                h_pct=round(max(1.8, bh), 2),
                kind="circle" if idx == 0 else "highlight",
            )
        )
        if len(boxes) >= max_boxes:
            break
    return boxes


def extract_pdf_proof_pages_from_file(
    pdf_path: Path,
    out_dir: Path,
    visual_types: tuple[str, ...] = ("VACANCY", "DEGREE_MATRIX", "SALARY", "SELECTION", "WARNING_VERDICT"),
) -> dict[str, PdfProofPage]:
    """Score official PDF pages per visual_type, render PNG screenshots, and extract exact highlight boxes."""
    if not pdf_path.exists() or pdf_path.stat().st_size < 100:
        return {}
    raw_head = pdf_path.read_bytes()[:8]
    if b"%PDF" not in raw_head:
        return {}

    results: dict[str, PdfProofPage] = {}
    rendered_cache: dict[int, tuple[Path, str]] = {}

    try:
        with pdfplumber.open(str(pdf_path)) as pdf:
            total_pages = len(pdf.pages)
            if total_pages == 0:
                return {}
            # Inspect up to first 20 pages for crisp relevance
            page_texts: list[str] = []
            for p_idx in range(min(total_pages, 20)):
                try:
                    page_texts.append((pdf.pages[p_idx].extract_text() or "").lower())
                except Exception:
                    page_texts.append("")

            for vtype in visual_types:
                kws = SCENE_KEYWORDS.get(vtype, SCENE_KEYWORDS["VACANCY"])
                best_idx = 0
                best_score = -1
                for p_idx, txt in enumerate(page_texts):
                    score = sum(txt.count(kw) for kw in kws)
                    # Mild boost for computer/cs/it mentions so mixed PDFs show CS clauses!
                    if any(t in txt for t in ("computer", "cse", "it officer", "software", "mca")):
                        score += 6
                    if score > best_score:
                        best_score = score
                        best_idx = p_idx

                if best_idx not in rendered_cache:
                    png_path = out_dir / f"official_page_{best_idx + 1:02d}.png"
                    _img, data_uri = _render_pdf_page_png(pdf_path, best_idx, png_path)
                    rendered_cache[best_idx] = (png_path, data_uri)
                else:
                    png_path, data_uri = rendered_cache[best_idx]

                boxes = _find_highlight_boxes(pdf.pages[best_idx], kws, max_boxes=4)
                results[vtype] = PdfProofPage(
                    visual_type=vtype,
                    page_num=best_idx + 1,
                    total_pages=total_pages,
                    png_path=png_path,
                    png_data_uri=data_uri,
                    highlight_boxes=boxes,
                    caption=f"OFFICIAL PDF • PAGE {best_idx + 1} OF {total_pages}",
                )
    except Exception as exc:
        logger.warning("PDF proof extraction skipped for %s: %s", pdf_path.name, exc)
        return {}

    return results


async def prepare_pdf_proof_pages(
    job: VerifiedJob,
    out_dir: Path,
    timeout_sec: float = 15.0,
) -> dict[str, PdfProofPage]:
    """Download official notification PDF (if valid) and render highlighted scene proof pages."""
    pdf_url = (job.notification_pdf or "").strip()
    if not pdf_url or not pdf_url.lower().startswith("http"):
        return {}
    if not (".pdf" in pdf_url.lower()):
        return {}

    out_dir.mkdir(parents=True, exist_ok=True)
    cached_pdf = out_dir / "official_notification.pdf"

    if not cached_pdf.exists():
        try:
            async with httpx.AsyncClient(follow_redirects=True, timeout=timeout_sec) as client:
                resp = await client.get(pdf_url, headers=HTTP_HEADERS)
                if resp.status_code != 200 or not resp.content:
                    return {}
                if len(resp.content) > MAX_PDF_BYTES or b"%PDF" not in resp.content[:16]:
                    return {}
                cached_pdf.write_bytes(resp.content)
        except Exception as exc:
            logger.debug("Official PDF download skipped (%s): %s", pdf_url, exc)
            return {}

    return extract_pdf_proof_pages_from_file(cached_pdf, out_dir)


def render_pdf_proof_html(proof: PdfProofPage) -> str:
    """Render framed Official Notification PDF screenshot with animated yellow marker & red pen circle."""
    overlays: list[str] = []
    for idx, box in enumerate(proof.highlight_boxes):
        delay = 0.35 + idx * 0.45
        if box.kind == "circle":
            overlays.append(
                f'<div class="pdf-circle-mark" style="left:{max(0, box.x_pct - 1.0):.2f}%;'
                f'top:{max(0, box.y_pct - 0.6):.2f}%;width:{min(100, box.w_pct + 2.0):.2f}%;'
                f'height:{min(100, box.h_pct + 1.2):.2f}%;animation-delay:{delay:.2f}s"></div>'
            )
        else:
            overlays.append(
                f'<div class="pdf-marker-sweep" style="left:{box.x_pct:.2f}%;top:{box.y_pct:.2f}%;'
                f'width:{box.w_pct:.2f}%;height:{box.h_pct:.2f}%;animation-delay:{delay:.2f}s"></div>'
            )

    return f"""
    <div class="pdf-proof-shell pop-in" style="--d:0.12s">
      <div class="pdf-proof-bar">
        <span class="pdf-dot-red"></span>
        <span class="pdf-dot-yel"></span>
        <span class="pdf-dot-grn"></span>
        <span class="pdf-bar-label">{proof.caption}</span>
      </div>
      <div class="pdf-img-stage">
        <div class="pdf-page-wrap">
          <img class="pdf-page-img" src="{proof.png_data_uri}" alt="official pdf" />
          {"".join(overlays)}
        </div>
      </div>
    </div>
    """
