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
from src.config import OUTPUT_DIR, get_env
from src.models import ThumbnailConceptItem, VerifiedJob
from src.thumbnails.logo_fetcher import fetch_org_logo_data_uri
from src.video.character_rigs import render_mascot_svg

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
    color_world: str = "WHITE_CRIMSON"
    org_badge: str
    status_pill: str
    hero_line_1: str
    hero_line_2: str = ""
    sub_callout: str
    accent_hex: str = "#DC2626"
    secondary_hex: str = "#0F172A"
    bg_hex: str = "#FFFFFF"
    text_primary: str = "#0F172A"
    is_light: bool = True
    clause_snippet: str = ""


THUMB_WORLDS: dict[str, dict[str, object]] = {
    "WHITE_CRIMSON": {
        "bg_hex": "#FFFFFF",
        "text_primary": "#0F172A",
        "accent_hex": "#DC2626",
        "secondary_hex": "#0F172A",
        "is_light": True,
        "mascot_theme": "BLUE_HOODIE_DOODLE",
    },
    "YELLOW_INK": {
        "bg_hex": "#FACC15",
        "text_primary": "#090D16",
        "accent_hex": "#DC2626",
        "secondary_hex": "#090D16",
        "is_light": True,
        "mascot_theme": "BLUE_HOODIE_DOODLE",
    },
    "BLUE_WHITE_CLEAN": {
        "bg_hex": "#F8FAFC",
        "text_primary": "#0F172A",
        "accent_hex": "#1D4ED8",
        "secondary_hex": "#DC2626",
        "is_light": True,
        "mascot_theme": "BLUE_HOODIE_DOODLE",
    },
    "DARK_RED_GOLD": {
        "bg_hex": "#0F172A",
        "text_primary": "#FFFFFF",
        "accent_hex": "#EF4444",
        "secondary_hex": "#FDE047",
        "is_light": False,
        "mascot_theme": "CHALKBOARD_STICKMAN",
    },
}
THUMB_WORLD_ORDER: tuple[str, ...] = (
    "WHITE_CRIMSON",
    "YELLOW_INK",
    "BLUE_WHITE_CLEAN",
    "DARK_RED_GOLD",
)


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


def _apply_world(spec: ThumbnailVariantSpec, world_id: str) -> ThumbnailVariantSpec:
    w = THUMB_WORLDS.get(world_id, THUMB_WORLDS["WHITE_CRIMSON"])
    return spec.model_copy(
        update={
            "color_world": world_id,
            "bg_hex": str(w["bg_hex"]),
            "text_primary": str(w["text_primary"]),
            "accent_hex": str(w["accent_hex"]),
            "secondary_hex": str(w["secondary_hex"]),
            "is_light": bool(w["is_light"]),
        }
    )


def _default_variants(job: VerifiedJob) -> list[ThumbnailVariantSpec]:
    short_org = _clean_org_badge(job.organization)
    pay_badge = _clean_pay_badge(job.salary)
    is_contract = job.recruitment_type in ("Contract", "Project")
    pill = "CONTRACTUAL" if is_contract else "PERMANENT GOVT"
    gate_word = "GATE" if job.gate_required else "NO GATE"
    posts_short = f"{job.vacancy_count.split('(')[0].strip()} POSTS"

    rotated_worlds = _rotated_worlds_for_job(job)
    v1 = _apply_world(
        ThumbnailVariantSpec(
            archetype="HERO_STAMP",
            org_badge=short_org,
            status_pill=gate_word,
            hero_line_1=gate_word,
            hero_line_2=pay_badge[:14],
            sub_callout=f"LAST DATE: {job.deadline or 'OPEN'}",
        ),
        rotated_worlds[0],
    )
    v2 = _apply_world(
        ThumbnailVariantSpec(
            archetype="SPLIT_COMPARISON",
            org_badge=short_org,
            status_pill=pill,
            hero_line_1=short_org[:14],
            hero_line_2=posts_short[:14] if job.vacancy_count != "Career Roadmap" else "FULL MAP",
            sub_callout=f"PAY: {pay_badge}",
        ),
        rotated_worlds[1],
    )
    v3 = _apply_world(
        ThumbnailVariantSpec(
            archetype="DEGREE_MATRIX" if not is_contract else "CLAUSE_ZOOM",
            org_badge=short_org,
            status_pill="READ CLAUSE" if is_contract else "CS / IT",
            hero_line_1="READ THIS" if is_contract else "CS / IT",
            hero_line_2="BEFORE APPLY" if is_contract else "ELIGIBLE?",
            sub_callout=posts_short,
            clause_snippet=job.degree_matrix.equivalence_quote[:120] or f"Post: {job.job_title} ({job.recruitment_type})",
        ),
        rotated_worlds[2],
    )
    return [v1, v2, v3]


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


def _rotated_worlds_for_job(job: VerifiedJob) -> tuple[str, ...]:
    """Rotate 4 visual color worlds across uploads so adjacent YouTube thumbnails never look the same."""
    seed = sum((i + 1) * ord(ch) for i, ch in enumerate(job.job_id or "CS")) % len(THUMB_WORLD_ORDER)
    return tuple(THUMB_WORLD_ORDER[(seed + off) % len(THUMB_WORLD_ORDER)] for off in range(len(THUMB_WORLD_ORDER)))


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
    world_cycle = _rotated_worlds_for_job(job)
    for item in concepts:
        arch = (item.archetype or "").strip().upper().replace("-", "_").replace(" ", "_")
        if arch not in VALID_ARCHETYPES or arch in seen:
            continue
        seen.add(arch)
        h1, h2 = _split_hero_lines(item.hero_text)
        world_id = world_cycle[len(specs) % len(world_cycle)]
        base_spec = ThumbnailVariantSpec(
            archetype=arch,  # type: ignore[arg-type]
            org_badge=short_org,
            status_pill=pill if arch != "CLAUSE_ZOOM" else "READ CLAUSE",
            hero_line_1=h1,
            hero_line_2=h2,
            sub_callout=(item.sub_badge or pay_badge).strip().upper()[:26],
            clause_snippet=job.degree_matrix.equivalence_quote[:120]
            or f"Post: {job.job_title} ({job.recruitment_type})",
        )
        specs.append(_apply_world(base_spec, world_id))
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
- Choose 3 DIFFERENT high-contrast color schemes mixing bright studio backgrounds (#FFFFFF + #DC2626 Red, #FACC15 Yellow + #090D16 Ink, #F8FAFC + #1D4ED8 Blue) and dark high-contrast (#0F172A + #EF4444/#FDE047).
"""
        raw_json = _generate_with_retry(client, prompt, ThumbnailBatch, temperature=0.6)
        batch = ThumbnailBatch.model_validate_json(raw_json)
        if len({v.archetype for v in batch.variants}) == 3:
            worlds = _rotated_worlds_for_job(job)
            return [_apply_world(v, worlds[i % len(worlds)]) for i, v in enumerate(batch.variants)]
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

    is_light = spec.is_light
    world_cfg = THUMB_WORLDS.get(spec.color_world, THUMB_WORLDS["WHITE_CRIMSON"])
    mascot_pose = "warning" if spec.archetype == "CLAUSE_ZOOM" else ("shock" if spec.archetype == "HERO_STAMP" else "point")
    thumb_mascot = render_mascot_svg(
        str(world_cfg["mascot_theme"]),  # type: ignore[arg-type]
        mascot_pose,
        width=185,
        height=218,
    )
    vignette_css = (
        f"radial-gradient(circle at 82% 20%, {spec.accent_hex}1E, transparent 60%)"
        if is_light
        else "radial-gradient(circle at 30% 50%, transparent 30%, rgba(2,6,23,0.72) 100%)"
    )
    if is_light:
        texture_css = (
            f"background-image: radial-gradient({spec.accent_hex}26 2px, transparent 2px), "
            f"linear-gradient(125deg, {spec.accent_hex}18 0%, transparent 48%); "
            f"background-size: 28px 28px, 100% 100%;"
        )
    org_bg = "#0F172A" if is_light else "#FFFFFF"
    org_fg = "#FFFFFF" if is_light else "#0B1120"
    pill_fg = "#FFFFFF"
    sub_bg = spec.secondary_hex if is_light else "rgba(15,23,42,0.92)"
    sub_fg = "#FFFFFF"
    card_bg = "#FFFFFF" if is_light else "rgba(15,23,42,0.90)"
    card_fg = "#0F172A" if is_light else "#FFFFFF"
    row_border = "rgba(15,23,42,0.14)" if is_light else "rgba(148,163,184,0.22)"
    h1_shadow = "0 4px 0 rgba(15,23,42,0.08)" if is_light else "0 12px 30px rgba(0,0,0,0.85)"
    h2_shadow = "none" if is_light else "0 10px 26px rgba(0,0,0,0.85)"
    stamp_bg = "#FEF2F2" if is_light else "rgba(9,13,36,0.9)"
    sector_fg = "#0F172A" if is_light else "#FFFFFF"
    brand_bg = "#0F172A" if is_light else "rgba(15,23,42,0.78)"
    brand_fg = "#FFFFFF" if is_light else "#CBD5E1"
    card_shadow = "0 20px 44px rgba(15,23,42,0.18)" if is_light else "0 26px 52px rgba(0,0,0,0.65)"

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
    color: {spec.text_primary};
    padding: 38px 50px;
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
    background: {vignette_css};
  }}
  .top, .mid, .bottom {{ position: relative; z-index: 3; }}
  .top {{ display: flex; gap: 16px; align-items: center; }}
  .org-pill {{
    background: {org_bg}; color: {org_fg}; font-size: 29px; font-weight: 900;
    padding: 8px 24px 8px 12px; border-radius: 16px; letter-spacing: 0.03em;
    display: flex; align-items: center; gap: 14px;
    box-shadow: 0 10px 24px rgba(0,0,0,0.22);
  }}
  .org-logo-sm {{
    width: 50px; height: 50px; object-fit: contain; border-radius: 10px; background: #FFFFFF; padding: 2px;
  }}
  .org-svg-sm svg {{ width: 42px; height: 42px; color: {org_fg}; display: block; }}
  .status-pill {{
    background: {spec.accent_hex}; color: {pill_fg}; font-size: 28px; font-weight: 900;
    padding: 13px 26px; border-radius: 16px;
    box-shadow: 0 10px 25px {spec.accent_hex}44;
  }}
  .mid {{
    display: grid; grid-template-columns: 1.08fr 0.92fr; gap: 28px; align-items: center;
    margin: 4px 0;
  }}
  .hero h1 {{
    font-size: 94px; line-height: 0.94; font-weight: 900; text-transform: uppercase;
    color: {spec.text_primary};
    text-shadow: {h1_shadow};
  }}
  .hero h2 {{
    font-size: 66px; line-height: 1.02; font-weight: 900; text-transform: uppercase;
    color: {spec.accent_hex}; margin-top: 10px;
    text-shadow: {h2_shadow};
  }}
  .hero-foot {{
    margin-top: 18px; display: flex; align-items: flex-end; justify-content: space-between; gap: 16px;
  }}
  .sub-bar {{
    display: inline-block;
    background: {sub_bg}; border: 3px solid {spec.accent_hex};
    padding: 12px 24px; border-radius: 14px; font-size: 30px; font-weight: 900; color: {sub_fg};
    box-shadow: 0 10px 22px rgba(0,0,0,0.22);
  }}
  .thumb-mascot {{
    margin-bottom: -18px; filter: drop-shadow(0 8px 14px rgba(0,0,0,0.22)); flex-shrink: 0;
  }}
  .matrix-stage, .split-stage, .clause-stage {{ position: relative; padding-top: 54px; }}
  .corner-medallion {{
    position: absolute; top: -12px; right: 20px; z-index: 6;
    width: 96px; height: 96px; border-radius: 24px;
    background: #FFFFFF; border: 4px solid {spec.accent_hex};
    display: flex; align-items: center; justify-content: center; padding: 10px;
    box-shadow: 0 14px 32px rgba(0,0,0,0.32);
  }}
  .org-logo-md {{ width: 74px; height: 74px; object-fit: contain; display: block; }}
  .svg-md svg {{ width: 70px; height: 70px; color: #0B1120; display: block; }}
  .hero-logo-wrap {{
    background: #FFFFFF; border-radius: 30px; padding: 18px;
    border: 4px solid {spec.accent_hex};
    box-shadow: 0 0 36px {spec.accent_hex}44, 0 16px 32px rgba(0,0,0,0.24);
  }}
  .org-logo-lg {{ width: 152px; height: 152px; object-fit: contain; display: block; }}
  .svg-fallback svg {{ width: 144px; height: 144px; color: #0B1120; display: block; }}
  .matrix-card, .split-card, .clause-card, .sector-card, .stamp-box {{
    position: relative;
    background: {card_bg}; color: {card_fg};
    border: 4px solid {spec.accent_hex};
    border-radius: 26px; padding: 28px;
    box-shadow: {card_shadow};
  }}
  .matrix-card {{ padding-top: 52px; }}
  .m-row {{
    display: flex; justify-content: space-between; align-items: center;
    padding: 13px 0; border-bottom: 1.5px solid {row_border};
    font-size: 32px; font-weight: 800; color: {card_fg};
  }}
  .m-row:last-child {{ border-bottom: none; }}
  .ok {{ background: #10B981; color: #052E16; padding: 4px 16px; border-radius: 8px; }}
  .no {{ background: #DC2626; color: #FFFFFF; padding: 4px 16px; border-radius: 8px; }}
  .stamp-box {{
    display: flex; flex-direction: column; align-items: center; gap: 20px; overflow: hidden;
  }}
  .radar-rings {{
    position: absolute; width: 360px; height: 360px; border-radius: 50%;
    border: 2px dashed {spec.accent_hex}44; pointer-events: none;
  }}
  .stamp {{
    position: relative; z-index: 2;
    font-size: 40px; font-weight: 900; border: 5px solid {spec.accent_hex};
    color: {spec.accent_hex}; padding: 8px 26px; border-radius: 14px; transform: rotate(-4deg);
    background: {stamp_bg};
  }}
  .split-card {{ display: flex; flex-direction: column; gap: 22px; text-align: center; padding-top: 52px; }}
  .sp-top {{ background: {spec.accent_hex}; color: #FFFFFF; padding: 22px; border-radius: 14px; font-size: 34px; font-weight: 900; }}
  .sp-bot {{ background: {spec.secondary_hex}; color: #FFFFFF; padding: 22px; border-radius: 14px; font-size: 34px; font-weight: 900; }}
  .clause-card {{ background: #FFFFFF; color: #0F172A; border-color: #DC2626; transform: rotate(1.2deg); padding-top: 36px; }}
  .clause-hdr {{ font-size: 22px; font-weight: 900; color: #DC2626; margin-bottom: 12px; }}
  .clause-body {{ font-size: 30px; line-height: 1.3; font-weight: 700; }}
  .clause-body mark {{ background: #FDE047; padding: 2px 6px; }}
  .sector-card {{ display: flex; flex-direction: column; align-items: center; gap: 20px; }}
  .sector-sub {{ font-size: 34px; font-weight: 900; color: {sector_fg}; text-align: center; }}
  /* Keep bottom-right 220x80 clear for YouTube timestamp badge */
  .bottom {{ display: flex; justify-content: flex-start; align-items: center; }}
  .brand-tag {{
    font-size: 23px; font-weight: 800; color: {brand_fg}; letter-spacing: 0.08em;
    background: {brand_bg}; padding: 6px 16px; border-radius: 8px;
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
      <div class="hero-foot">
        <div class="sub-bar">{html.escape(spec.sub_callout)}</div>
        <div class="thumb-mascot">{thumb_mascot}</div>
      </div>
    </div>
    <div>{right_panel}</div>
  </div>
  <div class="bottom">
    <div class="brand-tag">CS GOVTECH RADAR • VERIFIED</div>
  </div>
</body>
</html>"""


def select_rotated_thumbnail(
    job: VerifiedJob,
    thumb_paths: list[Path],
    state_path: Optional[Path] = None,
) -> Optional[Path]:
    """Rotate across the 3 generated thumbnail archetypes/color worlds on every upload."""
    if not thumb_paths:
        return None
    rot_file = state_path or (OUTPUT_DIR / ".thumb_rotation.json")
    last_idx = -1
    if rot_file.exists():
        try:
            last_idx = int(json.loads(rot_file.read_text(encoding="utf-8")).get("last_idx", -1))
        except Exception:
            last_idx = -1
    seed = sum((i + 1) * ord(ch) for i, ch in enumerate(job.job_id or "CS")) % len(thumb_paths)
    pick_idx = (last_idx + 1) % len(thumb_paths) if last_idx >= 0 else seed
    try:
        rot_file.parent.mkdir(parents=True, exist_ok=True)
        rot_file.write_text(json.dumps({"last_idx": pick_idx, "last_job": job.job_id}), encoding="utf-8")
    except Exception:
        pass
    return thumb_paths[pick_idx]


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
