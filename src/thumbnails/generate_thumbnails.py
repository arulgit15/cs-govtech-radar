"""Dynamic 5-Archetype Textured High-CTR Thumbnail Engine with Prominent Org Logos."""

from __future__ import annotations

import html
import json
import logging
from pathlib import Path
import re
from typing import Literal, Optional

from google import genai
from google.genai import types
from playwright.async_api import async_playwright
from pydantic import BaseModel, Field

from src.ai.gemini_pipeline import _generate_with_retry
from src.config import get_env
from src.models import ThumbnailConceptItem, VerifiedJob
from src.thumbnails.logo_fetcher import fetch_org_logo_data_uri

logger = logging.getLogger(__name__)

VALID_ARCHETYPES: tuple[str, ...] = (
    "DEGREE_MATRIX",
    "HERO_STAMP",
    "SPLIT_COMPARISON",
    "CLAUSE_ZOOM",
    "SECTOR_SCENE",
)

Archetype = Literal[
    "DEGREE_MATRIX",
    "HERO_STAMP",
    "SPLIT_COMPARISON",
    "CLAUSE_ZOOM",
    "SECTOR_SCENE",
]


class ThumbnailVariantSpec(BaseModel):
    """Art-directed specification for one 1280x720 PNG thumbnail variant."""

    archetype: Archetype
    org_badge: str
    status_pill: str
    hero_line_1: str
    hero_line_2: str = ""
    sub_callout: str
    accent_hex: str = "#10B981"
    secondary_hex: str = "#3B82F6"
    bg_hex: str = "#0B1120"
    clause_snippet: str = ""


class ThumbnailBatch(BaseModel):
    variants: list[ThumbnailVariantSpec] = Field(min_length=3, max_length=3)


SECTOR_SVGS = {
    "space": '<svg viewBox="0 0 120 120" width="140" height="140"><circle cx="60" cy="60" r="52" fill="none" stroke="currentColor" stroke-width="3" stroke-dasharray="8 6"/><path d="M60 18 L76 62 L60 54 L44 62 Z" fill="currentColor"/><circle cx="60" cy="78" r="7" fill="#F59E0B"/></svg>',
    "cyber": '<svg viewBox="0 0 120 120" width="140" height="140"><path d="M60 14 L98 30 V60 C98 84 80 100 60 108 C40 100 22 84 22 60 V30 Z" fill="none" stroke="currentColor" stroke-width="5"/><path d="M44 60 L55 71 L78 48" fill="none" stroke="#10B981" stroke-width="7" stroke-linecap="round"/></svg>',
    "bank": '<svg viewBox="0 0 120 120" width="140" height="140"><polygon points="60,16 104,38 16,38" fill="currentColor"/><rect x="26" y="44" width="12" height="44" fill="currentColor"/><rect x="54" y="44" width="12" height="44" fill="currentColor"/><rect x="82" y="44" width="12" height="44" fill="currentColor"/><rect x="16" y="92" width="88" height="10" fill="#F59E0B"/></svg>',
    "campus": '<svg viewBox="0 0 120 120" width="140" height="140"><polygon points="60,18 106,40 60,60 14,40" fill="currentColor"/><path d="M32 52 V82 C32 90 88 90 88 82 V52" fill="none" stroke="#F59E0B" stroke-width="5"/></svg>',
    "tech": '<svg viewBox="0 0 120 120" width="140" height="140"><circle cx="60" cy="60" r="46" fill="none" stroke="currentColor" stroke-width="3"/><circle cx="60" cy="60" r="28" fill="none" stroke="currentColor" stroke-width="3" stroke-dasharray="6 5"/><circle cx="60" cy="60" r="8" fill="#10B981"/><line x1="60" y1="60" x2="95" y2="32" stroke="#10B981" stroke-width="4"/></svg>',
}

TEXTURE_CSS = {
    "DEGREE_MATRIX": (
        "background-image: radial-gradient(rgba(16,185,129,0.22) 1.5px, transparent 1.5px), "
        "linear-gradient(125deg, rgba(59,130,246,0.16) 0%, transparent 55%); "
        "background-size: 26px 26px, 100% 100%;"
    ),
    "HERO_STAMP": (
        "background-image: repeating-linear-gradient(-45deg, rgba(245,158,11,0.08) 0px, "
        "rgba(245,158,11,0.08) 14px, transparent 14px, transparent 34px), "
        "radial-gradient(circle at 78% 50%, rgba(56,189,248,0.22), transparent 55%);"
    ),
    "SPLIT_COMPARISON": (
        "background-image: linear-gradient(112deg, rgba(16,185,129,0.18) 0%, rgba(16,185,129,0.05) 52%, "
        "rgba(239,68,68,0.16) 52.2%, rgba(15,23,42,0.92) 100%), "
        "linear-gradient(rgba(255,255,255,0.05) 1px, transparent 1px), "
        "linear-gradient(90deg, rgba(255,255,255,0.05) 1px, transparent 1px); "
        "background-size: 100% 100%, 36px 36px, 36px 36px;"
    ),
    "CLAUSE_ZOOM": (
        "background-image: linear-gradient(rgba(56,189,248,0.12) 1px, transparent 1px), "
        "linear-gradient(90deg, rgba(56,189,248,0.12) 1px, transparent 1px), "
        "linear-gradient(rgba(56,189,248,0.04) 1px, transparent 1px), "
        "linear-gradient(90deg, rgba(56,189,248,0.04) 1px, transparent 1px); "
        "background-size: 100px 100px, 100px 100px, 20px 20px, 20px 20px;"
    ),
    "SECTOR_SCENE": (
        "background-image: repeating-linear-gradient(60deg, rgba(16,185,129,0.08) 0 1px, transparent 1px 32px), "
        "repeating-linear-gradient(-60deg, rgba(59,130,246,0.08) 0 1px, transparent 1px 32px), "
        "radial-gradient(circle at 75% 45%, rgba(16,185,129,0.24), transparent 52%);"
    ),
}


def _pick_sector_svg(job: VerifiedJob) -> str:
    txt = f"{job.organization} {job.org_category}".lower()
    if any(k in txt for k in ("isro", "space", "nrsc", "sac")):
        return SECTOR_SVGS["space"]
    if any(k in txt for k in ("cert", "drdo", "cyber", "defen")):
        return SECTOR_SVGS["cyber"]
    if any(k in txt for k in ("bank", "ibps", "sbi", "rbi", "sebi", "nabard")):
        return SECTOR_SVGS["bank"]
    if any(k in txt for k in ("iit", "nit", "univ", "kvs", "nvs", "teaching")):
        return SECTOR_SVGS["campus"]
    return SECTOR_SVGS["tech"]


def _clean_org_badge(org_name: str) -> str:
    paren = re.search(r"\(([^)]+)\)", org_name)
    if paren and len(paren.group(1).strip()) <= 14:
        return paren.group(1).strip().upper()
    words = org_name.split("(")[0].strip().split()
    out = ""
    for w in words:
        cand = f"{out} {w}".strip()
        if len(cand) > 18:
            break
        out = cand
    return (out or org_name[:18]).upper()


def _clean_pay_badge(salary: str) -> str:
    lvl = re.search(r"Level[-\s]?\d+", salary, re.IGNORECASE)
    if lvl:
        return lvl.group(0).upper()
    amt = re.search(r"₹\s*[0-9,]+", salary)
    if amt:
        return amt.group(0)
    return salary.split("(")[0].strip()[:18].upper()


def _default_variants(job: VerifiedJob) -> list[ThumbnailVariantSpec]:
    short_org = _clean_org_badge(job.organization)
    pay_badge = _clean_pay_badge(job.salary)
    is_contract = job.recruitment_type in ("Contract", "Project")
    pill = "CONTRACTUAL" if is_contract else "PERMANENT GOVT"
    accent = "#EF4444" if is_contract else "#10B981"
    gate_word = "GATE" if job.gate_required else "NO GATE"

    return [
        ThumbnailVariantSpec(
            archetype="DEGREE_MATRIX",
            org_badge=short_org,
            status_pill=pill,
            hero_line_1="CS / IT",
            hero_line_2="WHO QUALIFIES?",
            sub_callout=f"{job.vacancy_count} POSTS",
            accent_hex=accent,
            secondary_hex="#3B82F6",
            bg_hex="#0B1120",
        ),
        ThumbnailVariantSpec(
            archetype="HERO_STAMP",
            org_badge=short_org,
            status_pill=gate_word,
            hero_line_1=gate_word,
            hero_line_2=pay_badge,
            sub_callout=f"DEADLINE: {job.deadline or 'OPEN'}",
            accent_hex="#F59E0B",
            secondary_hex="#38BDF8",
            bg_hex="#090D24",
        ),
        ThumbnailVariantSpec(
            archetype="CLAUSE_ZOOM" if is_contract else "SECTOR_SCENE",
            org_badge=short_org,
            status_pill="READ CLAUSE" if is_contract else "VERIFIED PDF",
            hero_line_1="READ THIS" if is_contract else f"{job.vacancy_count.split('(')[0].strip()} POSTS",
            hero_line_2="BEFORE APPLY" if is_contract else "CS / IT JOBS",
            sub_callout=pay_badge if not is_contract else "OFFICIAL CLAUSE",
            accent_hex="#EF4444" if is_contract else "#10B981",
            secondary_hex="#F59E0B",
            bg_hex="#130B14" if is_contract else "#0A1412",
            clause_snippet=job.degree_matrix.equivalence_quote[:120] or f"Post: {job.job_title} ({job.recruitment_type})",
        ),
    ]


def _split_hero_lines(hero_text: str) -> tuple[str, str]:
    clean = " ".join((hero_text or "").strip().split()).upper()
    for filler in ("RECRUITMENT", "NOTIFICATION", "VACANCIES", "IN INDIA", "OPPORTUNITY"):
        clean = clean.replace(filler, "").strip()
    clean = " ".join(clean.split())
    if not clean:
        return "CS / IT", "GOVT JOBS"
    words = clean.split()[:5]
    if len(words) == 1:
        return words[0][:14], "VERIFIED"
    mid = max(1, min(3, len(words) // 2))
    return " ".join(words[:mid])[:14], " ".join(words[mid : mid + 3])[:14]


def _variants_from_concepts(
    job: VerifiedJob,
    concepts: Optional[list[ThumbnailConceptItem]],
) -> Optional[list[ThumbnailVariantSpec]]:
    """Convert VideoPackage thumbnail_concepts into 3 specs without an extra Gemini call."""
    if not concepts or len(concepts) < 3:
        return None

    short_org = _clean_org_badge(job.organization)
    pay_badge = _clean_pay_badge(job.salary)
    is_contract = job.recruitment_type in ("Contract", "Project")
    pill = "CONTRACTUAL" if is_contract else "PERMANENT GOVT"
    palettes: dict[str, tuple[str, str, str]] = {
        "DEGREE_MATRIX": ("#EF4444" if is_contract else "#10B981", "#3B82F6", "#0B1120"),
        "HERO_STAMP": ("#F59E0B", "#38BDF8", "#090D24"),
        "SPLIT_COMPARISON": ("#38BDF8", "#F59E0B", "#0B1325"),
        "CLAUSE_ZOOM": ("#EF4444", "#F59E0B", "#130B14"),
        "SECTOR_SCENE": ("#10B981", "#38BDF8", "#0A1412"),
    }

    specs: list[ThumbnailVariantSpec] = []
    seen: set[str] = set()
    for item in concepts:
        arch = (item.archetype or "").strip().upper().replace("-", "_").replace(" ", "_")
        if arch not in VALID_ARCHETYPES or arch in seen:
            continue
        seen.add(arch)
        h1, h2 = _split_hero_lines(item.hero_text)
        accent, sec, bg = palettes[arch]
        specs.append(
            ThumbnailVariantSpec(
                archetype=arch,  # type: ignore[arg-type]
                org_badge=short_org,
                status_pill=pill if arch != "CLAUSE_ZOOM" else "READ CLAUSE",
                hero_line_1=h1,
                hero_line_2=h2,
                sub_callout=(item.sub_badge or pay_badge).strip().upper()[:26],
                accent_hex=accent,
                secondary_hex=sec,
                bg_hex=bg,
                clause_snippet=job.degree_matrix.equivalence_quote[:120]
                or f"Post: {job.job_title} ({job.recruitment_type})",
            )
        )
        if len(specs) == 3:
            return specs
    return None


def plan_thumbnail_variants(
    job: VerifiedJob,
    preset_concepts: Optional[list[ThumbnailConceptItem]] = None,
) -> list[ThumbnailVariantSpec]:
    """Use preset VideoPackage concepts if distinct, else Gemini Art Director for 3 variants."""
    reused = _variants_from_concepts(job, preset_concepts)
    if reused:
        logger.info("Reused 3 distinct thumbnail concepts from VideoPackage (0 extra Gemini calls).")
        return reused

    api_key = get_env("GEMINI_API_KEY")
    if not api_key or api_key == "your_gemini_api_key_here":
        return _default_variants(job)

    try:
        client = genai.Client(api_key=api_key, http_options=types.HttpOptions(api_version="v1beta"))
        prompt = f"""
Act as a high-CTR YouTube Thumbnail Art Director for Indian CS/IT students (@CSGovTechRadar).
Design 3 VISUALLY DIFFERENT thumbnail concepts for this verified recruitment (NEVER repeat 2 identical archetypes):
Job: {job.organization} | {job.job_title} | Type: {job.recruitment_type} | Vacancies: {job.vacancy_count} | Pay: {job.salary} | GATE: {job.gate_required} | BTech: {job.degree_matrix.btech_cse} | MCA: {job.degree_matrix.mca} | BCA: {job.degree_matrix.bca}

RULES:
- Pick 3 DIFFERENT archetypes from: DEGREE_MATRIX, HERO_STAMP, SPLIT_COMPARISON, CLAUSE_ZOOM, SECTOR_SCENE.
- Max 2-4 words in hero_line_1 + hero_line_2. Never copy the video title.
- Keep org_badge crisp (e.g. 'NIC', 'ISRO', 'IIT BOMBAY').
- Never fake Permanent if Type is Contract/Project.
- Choose rich high-contrast dark background hexes (#0B1120, #090D24, #0A1412, #160B0E) + vivid accent hexes (#10B981, #F59E0B, #38BDF8, #EF4444).
"""
        raw_json = _generate_with_retry(client, prompt, ThumbnailBatch, temperature=0.6)
        batch = ThumbnailBatch.model_validate_json(raw_json)
        if len({v.archetype for v in batch.variants}) == 3:
            return batch.variants
    except Exception as exc:
        logger.warning("Gemini thumbnail art-director fallback triggered: %s", exc)
    return _default_variants(job)


def build_thumbnail_html(
    spec: ThumbnailVariantSpec,
    job: VerifiedJob,
    logo_data_uri: Optional[str] = None,
) -> str:
    """Render one of 5 textured, non-static 1280x720 thumbnail archetypes with prominent org logo."""
    dm = job.degree_matrix
    svg_art = _pick_sector_svg(job)
    texture_css = TEXTURE_CSS.get(spec.archetype, TEXTURE_CSS["DEGREE_MATRIX"])

    logo_chip = (
        f'<img class="org-logo-sm" src="{logo_data_uri}" alt="org" />'
        if logo_data_uri
        else f'<span class="org-svg-sm">{svg_art}</span>'
    )
    logo_hero = (
        f'<div class="hero-logo-wrap"><img class="org-logo-lg" src="{logo_data_uri}" alt="org" /></div>'
        if logo_data_uri
        else f'<div class="hero-logo-wrap svg-fallback">{svg_art}</div>'
    )
    logo_corner_badge = (
        f'<div class="corner-medallion"><img class="org-logo-md" src="{logo_data_uri}" alt="org" /></div>'
        if logo_data_uri
        else f'<div class="corner-medallion svg-md">{svg_art}</div>'
    )

    right_panel = ""
    if spec.archetype == "DEGREE_MATRIX":
        rows = [
            ("BTech CSE / IT", dm.btech_cse),
            ("MCA", dm.mca),
            ("MSc CS", dm.msc_cs_it),
            ("BCA / BSc", dm.bca),
        ]
        row_html = "".join(
            f'<div class="m-row"><span>{html.escape(k)}</span>'
            f'<span class="{"ok" if v == "Yes" else "no"}">{"YES" if v == "Yes" else ("NO" if v == "No" else "CHECK")}</span></div>'
            for k, v in rows
        )
        right_panel = (
            f'<div class="matrix-stage">'
            f'{logo_corner_badge}'
            f'<div class="matrix-card">{row_html}</div>'
            f'</div>'
        )
    elif spec.archetype == "HERO_STAMP":
        right_panel = (
            f'<div class="stamp-box">'
            f'<div class="radar-rings"></div>'
            f'{logo_hero}'
            f'<div class="stamp">{html.escape(spec.status_pill)}</div>'
            f'</div>'
        )
    elif spec.archetype == "SPLIT_COMPARISON":
        right_panel = (
            f'<div class="split-stage">'
            f'{logo_corner_badge}'
            f'<div class="split-card">'
            f'<div class="sp-top">PAY: {html.escape(_clean_pay_badge(job.salary))}</div>'
            f'<div class="sp-bot">EXP: {"0 YRS" if job.fresher_eligible else "EXP REQ"}</div>'
            f'</div></div>'
        )
    elif spec.archetype == "CLAUSE_ZOOM":
        snippet = spec.clause_snippet or f"Recruitment Type: {job.recruitment_type} | Min: {dm.min_percentage}"
        right_panel = (
            f'<div class="clause-stage">'
            f'{logo_corner_badge}'
            f'<div class="clause-card">'
            f'<div class="clause-hdr">OFFICIAL PDF CLAUSE</div>'
            f'<div class="clause-body"><mark>{html.escape(snippet[:130])}</mark></div>'
            f'</div></div>'
        )
    else:  # SECTOR_SCENE
        right_panel = (
            f'<div class="sector-card">'
            f'{logo_hero}'
            f'<div class="sector-sub">{html.escape("FRESHER ELIGIBLE" if job.fresher_eligible else "EXP REQUIRED")}</div>'
            f'</div>'
        )

    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    position: relative;
    width: 1280px; height: 720px; overflow: hidden;
    background-color: {spec.bg_hex};
    font-family: 'Segoe UI', 'Inter', 'DejaVu Sans', sans-serif;
    color: #FFFFFF;
    padding: 42px 54px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }}
  .texture-layer {{
    position: absolute; inset: 0; z-index: 0;
    {texture_css}
  }}
  .vignette {{
    position: absolute; inset: 0; z-index: 1;
    background: radial-gradient(circle at 30% 50%, transparent 30%, rgba(2,6,23,0.72) 100%);
  }}
  .top, .mid, .bottom {{ position: relative; z-index: 3; }}
  .top {{ display: flex; gap: 16px; align-items: center; }}
  .org-pill {{
    background: #FFFFFF; color: #0B1120; font-size: 30px; font-weight: 900;
    padding: 8px 24px 8px 12px; border-radius: 16px; letter-spacing: 0.03em;
    display: flex; align-items: center; gap: 14px;
    box-shadow: 0 10px 25px rgba(0,0,0,0.45);
  }}
  .org-logo-sm {{
    width: 52px; height: 52px; object-fit: contain; border-radius: 10px;
  }}
  .org-svg-sm svg {{ width: 44px; height: 44px; color: #0B1120; display: block; }}
  .status-pill {{
    background: {spec.accent_hex}; color: #0B1120; font-size: 28px; font-weight: 900;
    padding: 13px 26px; border-radius: 16px;
    box-shadow: 0 10px 25px {spec.accent_hex}44;
  }}
  .mid {{
    display: grid; grid-template-columns: 1.12fr 0.88fr; gap: 38px; align-items: center;
    margin: 8px 0;
  }}
  .hero h1 {{
    font-size: 92px; line-height: 0.96; font-weight: 900; text-transform: uppercase;
    text-shadow: 0 12px 30px rgba(0,0,0,0.85);
  }}
  .hero h2 {{
    font-size: 64px; line-height: 1.04; font-weight: 900; text-transform: uppercase;
    color: {spec.accent_hex}; margin-top: 12px;
    text-shadow: 0 10px 26px rgba(0,0,0,0.85);
  }}
  .sub-bar {{
    margin-top: 22px; display: inline-block;
    background: rgba(15,23,42,0.92); border: 2px solid {spec.secondary_hex};
    padding: 12px 26px; border-radius: 14px; font-size: 32px; font-weight: 800; color: #F1F5F9;
    box-shadow: 0 10px 24px rgba(0,0,0,0.5);
  }}
  .matrix-stage, .split-stage, .clause-stage {{ position: relative; padding-top: 54px; }}
  .corner-medallion {{
    position: absolute; top: -12px; right: 20px; z-index: 6;
    width: 96px; height: 96px; border-radius: 24px;
    background: #FFFFFF; border: 4px solid {spec.accent_hex};
    display: flex; align-items: center; justify-content: center; padding: 10px;
    box-shadow: 0 14px 32px rgba(0,0,0,0.65);
  }}
  .org-logo-md {{ width: 74px; height: 74px; object-fit: contain; display: block; }}
  .svg-md svg {{ width: 70px; height: 70px; color: #0B1120; display: block; }}
  .hero-logo-wrap {{
    background: #FFFFFF; border-radius: 30px; padding: 18px;
    border: 4px solid {spec.accent_hex};
    box-shadow: 0 0 42px {spec.accent_hex}55, 0 16px 36px rgba(0,0,0,0.55);
  }}
  .org-logo-lg {{ width: 152px; height: 152px; object-fit: contain; display: block; }}
  .svg-fallback svg {{ width: 144px; height: 144px; color: #0B1120; display: block; }}
  .matrix-card, .split-card, .clause-card, .sector-card, .stamp-box {{
    position: relative;
    background: rgba(15,23,42,0.90); backdrop-filter: blur(8px);
    border: 3px solid {spec.accent_hex};
    border-radius: 26px; padding: 30px;
    box-shadow: 0 26px 52px rgba(0,0,0,0.65);
  }}
  .matrix-card {{ padding-top: 52px; }}
  .m-row {{
    display: flex; justify-content: space-between; align-items: center;
    padding: 13px 0; border-bottom: 1px solid rgba(148,163,184,0.22);
    font-size: 32px; font-weight: 800;
  }}
  .m-row:last-child {{ border-bottom: none; }}
  .ok {{ background: #10B981; color: #052E16; padding: 4px 16px; border-radius: 8px; }}
  .no {{ background: #EF4444; color: #FFFFFF; padding: 4px 16px; border-radius: 8px; }}
  .stamp-box {{
    display: flex; flex-direction: column; align-items: center; gap: 20px; overflow: hidden;
  }}
  .radar-rings {{
    position: absolute; width: 360px; height: 360px; border-radius: 50%;
    border: 2px dashed {spec.secondary_hex}44; pointer-events: none;
  }}
  .stamp {{
    position: relative; z-index: 2;
    font-size: 40px; font-weight: 900; border: 5px solid {spec.accent_hex};
    color: {spec.accent_hex}; padding: 8px 26px; border-radius: 14px; transform: rotate(-4deg);
    background: rgba(9,13,36,0.9);
  }}
  .split-card {{ display: flex; flex-direction: column; gap: 22px; text-align: center; padding-top: 52px; }}
  .sp-top {{ background: {spec.accent_hex}; color: #0B1120; padding: 22px; border-radius: 14px; font-size: 34px; font-weight: 900; }}
  .sp-bot {{ background: {spec.secondary_hex}; color: #FFFFFF; padding: 22px; border-radius: 14px; font-size: 34px; font-weight: 900; }}
  .clause-card {{ background: #F8FAFC; color: #0F172A; border-color: #F59E0B; transform: rotate(1.2deg); padding-top: 36px; }}
  .clause-hdr {{ font-size: 22px; font-weight: 900; color: #DC2626; margin-bottom: 12px; }}
  .clause-body {{ font-size: 30px; line-height: 1.3; font-weight: 700; }}
  .clause-body mark {{ background: #FDE047; padding: 2px 6px; }}
  .sector-card {{ display: flex; flex-direction: column; align-items: center; gap: 20px; }}
  .sector-sub {{ font-size: 34px; font-weight: 900; color: #FFFFFF; text-align: center; }}
  /* Keep bottom-right 220x80 clear for YouTube timestamp badge */
  .bottom {{ display: flex; justify-content: flex-start; align-items: center; }}
  .brand-tag {{
    font-size: 23px; font-weight: 800; color: #CBD5E1; letter-spacing: 0.08em;
    background: rgba(15,23,42,0.72); padding: 6px 16px; border-radius: 8px;
  }}
</style>
</head>
<body>
  <div class="texture-layer"></div>
  <div class="vignette"></div>
  <div class="top">
    <div class="org-pill">{logo_chip}<span>{html.escape(spec.org_badge)}</span></div>
    <div class="status-pill">{html.escape(spec.status_pill)}</div>
  </div>
  <div class="mid">
    <div class="hero">
      <h1>{html.escape(spec.hero_line_1)}</h1>
      <h2>{html.escape(spec.hero_line_2)}</h2>
      <div class="sub-bar">{html.escape(spec.sub_callout)}</div>
    </div>
    <div>{right_panel}</div>
  </div>
  <div class="bottom">
    <div class="brand-tag">CS GOVTECH RADAR • VERIFIED</div>
  </div>
</body>
</html>"""


async def generate_thumbnails_for_job(
    job: VerifiedJob,
    out_dir: Path,
    preset_concepts: Optional[list[ThumbnailConceptItem]] = None,
) -> list[Path]:
    """Generate 3 distinct, textured 1280x720 high-CTR PNG thumbnails with org logo."""
    out_dir.mkdir(parents=True, exist_ok=True)
    variants = plan_thumbnail_variants(job, preset_concepts=preset_concepts)
    logo_uri = await fetch_org_logo_data_uri(job.organization, job.official_url)
    paths: list[Path] = []

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": 1280, "height": 720}, device_scale_factor=1)
        page = await context.new_page()

        for idx, spec in enumerate(variants, start=1):
            html_str = build_thumbnail_html(spec, job, logo_data_uri=logo_uri)
            await page.set_content(html_str, wait_until="load")
            out_png = out_dir / f"thumb_{idx}_{spec.archetype.lower()}.png"
            await page.screenshot(path=str(out_png), type="png")
            paths.append(out_png)

        await browser.close()

    meta_path = out_dir / "thumbnail_variants.json"
    meta_path.write_text(json.dumps([v.model_dump() for v in variants], indent=2), encoding="utf-8")
    return paths
