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
    "BLUE_WHITE_CLEAN": {
        "bg_hex": "#0A2B7A",
        "text_primary": "#FFFFFF",
        "accent_hex": "#DC2626",
        "secondary_hex": "#FACC15",
        "is_light": False,
        "mascot_theme": "BLUE_HOODIE_DOODLE",
    },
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
        "secondary_hex": "#0A2B7A",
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
    "BLUE_WHITE_CLEAN",
    "WHITE_CRIMSON",
    "YELLOW_INK",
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
    """Format salary cleanly WITHOUT ever slicing numbers mid-digit (e.g. '49,22')."""
    raw = (salary or "").strip()
    if not raw:
        return "GOVT PAY"
    lpa = re.search(r"₹?\s*(\d+(?:\.\d+)?)\s*LPA", raw, re.IGNORECASE)
    if lpa:
        return f"₹{lpa.group(1)} LPA"
    lakh = re.search(r"₹?\s*(\d+(?:\.\d+)?)\s*LAKH", raw, re.IGNORECASE)
    if lakh:
        unit = "/MO" if any(k in raw.lower() for k in ("month", "/m", "pm", "p.m")) else ""
        return f"₹{lakh.group(1)} LAKH{unit}"
    # Range e.g. "47,790 - 49,220" or "56,100-1,77,500"
    rng = re.search(r"₹?\s*([\d,]{4,})\s*[-–—to]+\s*₹?\s*([\d,]{4,})", raw, re.IGNORECASE)
    if rng:
        lo, hi = rng.group(1), rng.group(2)
        if len(f"₹{lo}–{hi}") <= 18:
            return f"₹{lo}–{hi}"
        return f"₹{lo}+/MO"
    amt = re.search(r"₹?\s*([\d,]{4,})", raw)
    if amt:
        return f"₹{amt.group(1)}/MO"
    lvl = re.search(r"Level[-\s]?\d+", raw, re.IGNORECASE)
    if lvl:
        return lvl.group(0).upper()
    return raw.split("(")[0].strip()[:18].upper()


def _org_monogram(org_badge: str) -> str:
    """Crisp 2-4 char initials badge when no verified official logo is cached."""
    clean = re.sub(r"[^A-Za-z0-9 ]+", " ", (org_badge or "CS").upper()).strip()
    words = [w for w in clean.split() if w not in ("OF", "THE", "AND", "FOR", "IN")]
    if not words:
        return "LP"
    if len(words) == 1:
        return words[0][:4]
    return "".join(w[0] for w in words[:4])


def _dynamic_font_px(text: str, tiers: list[tuple[int, int]]) -> int:
    n = len((text or "").strip())
    for max_chars, px in tiers:
        if n <= max_chars:
            return px
    return tiers[-1][1]


def _sanitize_poster_role_line(role_line: str, job: VerifiedJob) -> str:
    """Never show anti-CTR negative copy, stale years (2024/2025), or redundant salary strings in the hero role box."""
    clean = " ".join((role_line or "").split()).upper()
    banned_hero = ("EXPERIENCE REQUIRED", "EXP REQUIRED", "GATE REQUIRED", "SKIP", "CHECK ELIGIBILITY", "READ THIS")
    has_stale_year = bool(re.search(r"\b202[0-5]\b", clean))
    is_redundant_salary = bool(re.search(r"\b(?:LAKH|LPA|RS\.?|₹)\b", clean)) and len(clean.split()) <= 5
    if (
        not clean
        or has_stale_year
        or is_redundant_salary
        or any(b == clean or clean.startswith(b) for b in banned_hero)
    ):
        jt = re.sub(r"\([^)]*\)", "", (job.job_title or "CS / IT POST")).strip().upper()
        words = jt.split()
        out = ""
        for w in words:
            cand = f"{out} {w}".strip()
            if len(cand) > 26:
                break
            out = cand
        return out or "CS / IT OFFICER"
    # Word-safe trim (never mid-word)
    if len(clean) > 28 and " " in clean[:29]:
        return clean[:28].rsplit(" ", 1)[0].strip()
    return clean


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
Act as a high-CTR YouTube Thumbnail Art Director for Indian CS/IT students (@LucidPrep).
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
    """Render full-bleed high-CTR Exam Poster thumbnail (zero contradictions, zero truncation, timestamp safe-zone)."""
    dm = job.degree_matrix
    svg_art = _pick_sector_svg(job)
    is_light = spec.is_light
    world_cfg = THUMB_WORLDS.get(spec.color_world, THUMB_WORLDS["BLUE_WHITE_CLEAN"])

    monogram = _org_monogram(spec.org_badge)
    logo_block = (
        f'<img class="org-logo-poster" src="{logo_data_uri}" alt="org" />'
        if logo_data_uri
        else f'<div class="org-monogram">{html.escape(monogram)}</div>'
    )

    degree_banner = "COMPUTER SCIENCE & IT"
    if (job.role_track or "") == "Teaching_Faculty":
        degree_banner = "CS / IT FACULTY • TEACHING"
    elif dm.btech_cse == "Yes" and dm.mca == "Yes" and dm.bca == "Yes":
        degree_banner = "BTech • MCA • BCA • BSc CS"
    elif dm.btech_cse == "Yes" and dm.mca == "Yes":
        degree_banner = "COMPUTER SCIENCE • BTech & MCA"

    red_ribbon = "NOTIFICATION OUT!"
    if spec.archetype == "DEGREE_MATRIX":
        red_ribbon = "ELIGIBILITY & SYLLABUS OUT!"
    elif spec.archetype == "CLAUSE_ZOOM":
        red_ribbon = "OFFICIAL NOTICE BREAKDOWN"
    elif spec.archetype == "SPLIT_COMPARISON":
        red_ribbon = "SELECTION & PAY OUT!"

    raw_role = f"{spec.hero_line_1} {spec.hero_line_2}".strip() or (job.job_title or "IT OFFICER").upper()
    role_line = _sanitize_poster_role_line(raw_role, job)

    posts_raw = (job.vacancy_count or "").split("(")[0].strip()
    has_real_posts = posts_raw and posts_raw.lower() not in ("career roadmap", "check pdf", "not disclosed", "unknown")
    posts_txt = f"{posts_raw} POSTS" if (has_real_posts and "post" not in posts_raw.lower() and "drive" not in posts_raw.lower()) else (posts_raw.upper() if has_real_posts else "CHECK PDF")
    pay_txt = _clean_pay_badge(job.salary or "GOVT PAY")

    # Strictly truthful, ZERO contradiction verified chips
    fresher_tag = "FRESHER ELIGIBLE" if job.fresher_eligible else "EXP REQUIRED"
    gate_tag = "NO GATE" if not job.gate_required else "GATE REQ"
    tenure_tag = "PERMANENT" if job.recruitment_type == "Permanent" else job.recruitment_type.upper()
    crest_top = tenure_tag
    crest_sub = gate_tag
    bottom_hook = f"{fresher_tag}  •  {gate_tag}  •  {tenure_tag}"

    # Center giant metric focal point (inspired by 20K–127K exam posters, safe from bottom-right timestamp!)
    metric_primary = pay_txt
    metric_secondary = posts_txt if has_real_posts else (f"LAST: {job.deadline}" if job.deadline else "APPLY ONLINE")
    # Put huge vacancy count first when massive (>= 25 posts)
    vac_num_m = re.search(r"\d+", posts_raw.replace(",", ""))
    if vac_num_m and int(vac_num_m.group(0)) >= 25:
        metric_primary, metric_secondary = posts_txt, pay_txt

    org_display = _clean_org_badge(job.organization)
    org_font = _dynamic_font_px(org_display, [(8, 78), (13, 62), (18, 50), (26, 40)])
    role_font = _dynamic_font_px(role_line, [(16, 48), (22, 42), (30, 36)])
    metric_font = _dynamic_font_px(metric_primary, [(10, 58), (14, 48), (19, 40)])

    mascot_pose = "point" if spec.archetype != "CLAUSE_ZOOM" else "checklist"
    thumb_mascot = render_mascot_svg(
        str(world_cfg["mascot_theme"]),  # type: ignore[arg-type]
        mascot_pose,
        width=82,
        height=96,
    )

    megaphone_svg = (
        '<svg width="52" height="52" viewBox="0 0 64 64" style="flex-shrink:0">'
        '<path d="M12 24 H24 L48 10 V54 L24 40 H12 Z" fill="#FACC15" stroke="#090D16" stroke-width="3.5" stroke-linejoin="round"/>'
        '<path d="M52 22 C58 26 58 38 52 42" fill="none" stroke="#FFFFFF" stroke-width="4" stroke-linecap="round"/>'
        '</svg>'
    )

    header_text_fg = "#090D16" if spec.color_world in ("WHITE_CRIMSON", "YELLOW_INK") else "#FFFFFF"
    stripe_border = "#090D16" if is_light else "#FFFFFF"
    card_shadow = "0 12px 26px rgba(0,0,0,0.32)"
    band_red_bg = "#DC2626" if spec.color_world != "DARK_RED_GOLD" else "#E11D48"

    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    position: relative;
    width: 1280px; height: 720px; overflow: hidden;
    background: {spec.bg_hex};
    background-image:
      repeating-linear-gradient(118deg, rgba(255,255,255,0.05) 0 22px, transparent 22px 52px),
      radial-gradient(circle at 86% 14%, rgba(250,204,21,0.26), transparent 44%),
      radial-gradient(circle at 12% 88%, rgba(220,38,38,0.20), transparent 45%);
    font-family: 'Segoe UI', 'Impact', 'DejaVu Sans', sans-serif;
    padding: 20px 26px 18px 26px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    gap: 10px;
  }}
  /* Row 1: Big crisp logo + responsive Org Name (zero ellipsis!) + Verified Tenure/GATE Crest */
  .poster-top {{
    display: flex; align-items: center; justify-content: space-between; gap: 18px;
    height: 146px;
  }}
  .org-hero-group {{
    display: flex; align-items: center; gap: 18px; flex: 1; min-width: 0;
  }}
  .org-logo-box {{
    width: 138px; height: 138px; background: #FFFFFF; border-radius: 22px;
    border: 5px solid {stripe_border};
    display: flex; align-items: center; justify-content: center; padding: 8px;
    box-shadow: {card_shadow}; flex-shrink: 0;
  }}
  .org-logo-poster {{ width: 118px; height: 118px; object-fit: contain; display: block; }}
  .org-monogram {{
    width: 118px; height: 118px; border-radius: 14px;
    background: linear-gradient(135deg, #0A2B7A 0%, #1D4ED8 100%);
    color: #FACC15; font-size: 42px; font-weight: 900; letter-spacing: 0.02em;
    display: flex; align-items: center; justify-content: center;
  }}
  .org-name-giant {{
    font-size: {org_font}px; font-weight: 900; line-height: 1.0; letter-spacing: -0.02em;
    color: {header_text_fg};
    text-shadow: {"none" if is_light else "0 5px 16px rgba(0,0,0,0.42)"};
    word-break: break-word;
  }}
  .sector-crest {{
    background: #FFFFFF; border: 5px solid #FACC15; border-radius: 18px;
    padding: 10px 18px; display: flex; align-items: center; gap: 12px;
    box-shadow: {card_shadow}; flex-shrink: 0;
  }}
  .sector-crest-svg svg {{ width: 68px; height: 68px; color: #0A2B7A; display: block; }}
  .sector-badge-txt {{
    font-size: 25px; font-weight: 900; color: #DC2626; line-height: 1.12; text-transform: uppercase;
  }}
  /* Row 2: Full-width Bright Yellow CS/IT Strip */
  .band-yellow {{
    width: 100%; background: #FACC15; color: #090D16;
    border: 5px solid #090D16; border-radius: 16px;
    padding: 9px 20px; text-align: center;
    font-size: 48px; font-weight: 900; letter-spacing: 0.01em; line-height: 1.05;
    box-shadow: {card_shadow};
    transform: rotate(-0.6deg);
  }}
  /* Row 3: Giant Urgent Red Ribbon */
  .band-red {{
    width: 100%; background: {band_red_bg}; color: #FFFFFF;
    border: 5px solid #FFFFFF; border-radius: 16px;
    padding: 11px 22px; display: flex; align-items: center; justify-content: center; gap: 16px;
    font-size: 56px; font-weight: 900; letter-spacing: 0.015em; line-height: 1.04;
    box-shadow: 0 14px 30px rgba(220,38,38,0.48);
    transform: rotate(0.4deg);
  }}
  /* Row 4: Split High-CTR Pay / Vacancy Focal Point + Role Title */
  .center-hero {{
    display: grid; grid-template-columns: 1.18fr 0.82fr; gap: 16px; align-items: stretch;
  }}
  .band-white {{
    background: #FFFFFF; color: #0A2B7A;
    border: 5px solid #0A2B7A; border-radius: 16px;
    padding: 14px 20px; display: flex; flex-direction: column; justify-content: center; align-items: center; text-align: center;
    box-shadow: {card_shadow};
  }}
  .role-txt {{
    font-size: {role_font}px; font-weight: 900; line-height: 1.06; text-transform: uppercase; color: #0A2B7A;
  }}
  .role-sub {{
    margin-top: 6px; font-size: 24px; font-weight: 800; color: #059669; letter-spacing: 0.02em;
  }}
  .metric-hero {{
    background: linear-gradient(135deg, #090D16 0%, #1E293B 100%);
    border: 5px solid #FACC15; border-radius: 16px;
    padding: 10px 18px; display: flex; flex-direction: column; justify-content: center; align-items: center; text-align: center;
    box-shadow: {card_shadow};
  }}
  .metric-main {{
    font-size: {metric_font}px; font-weight: 900; color: #FDE047; line-height: 1.02; letter-spacing: -0.01em;
  }}
  .metric-sub {{
    margin-top: 6px; font-size: 26px; font-weight: 900; color: #FFFFFF;
    background: #DC2626; padding: 3px 16px; border-radius: 999px;
  }}
  /* Row 5: Bottom Strip with PROTECTED YouTube Timestamp Safe-Zone (right >= 230px empty of critical info!) */
  .poster-bottom {{
    display: flex; align-items: center; justify-content: space-between; gap: 14px;
    padding-right: 220px;
  }}
  .bottom-left {{
    flex: 1; display: flex; align-items: center; gap: 12px;
  }}
  .sub-yellow-strip {{
    flex: 1; background: #FDE047; color: #090D16; border: 4px solid #090D16;
    border-radius: 12px; padding: 8px 16px;
    font-size: 26px; font-weight: 900; text-align: center;
  }}
  .brand-tag {{
    background: #090D16; color: #FFFFFF; border: 3px solid #FACC15;
    padding: 8px 14px; border-radius: 12px;
    font-size: 18px; font-weight: 900; letter-spacing: 0.05em; white-space: nowrap;
  }}
  /* Subtle corner mascot kept small so bottom-right timestamp (10:45) never covers pay/posts */
  .thumb-mascot {{
    position: absolute; right: 112px; bottom: 12px; z-index: 4; opacity: 0.94;
    filter: drop-shadow(0 6px 12px rgba(0,0,0,0.35));
  }}
</style>
</head>
<body>
  <div class="poster-top">
    <div class="org-hero-group">
      <div class="org-logo-box">{logo_block}</div>
      <div class="org-name-giant">{html.escape(org_display)}</div>
    </div>
    <div class="sector-crest">
      <div class="sector-crest-svg">{svg_art}</div>
      <div class="sector-badge-txt">{html.escape(crest_top)}<br/><span style="color:#0A2B7A">{html.escape(crest_sub)}</span></div>
    </div>
  </div>

  <div class="band-yellow">{html.escape(degree_banner)}</div>

  <div class="band-red">
    {megaphone_svg}
    <span>{html.escape(red_ribbon)}</span>
  </div>

  <div class="center-hero">
    <div class="band-white">
      <div class="role-txt">{html.escape(role_line)}</div>
      <div class="role-sub">{html.escape(f"LAST DATE: {job.deadline}" if job.deadline else "OFFICIAL PDF BREAKDOWN")}</div>
    </div>
    <div class="metric-hero">
      <div class="metric-main">{html.escape(metric_primary)}</div>
      <div class="metric-sub">{html.escape(metric_secondary)}</div>
    </div>
  </div>

  <div class="poster-bottom">
    <div class="bottom-left">
      <div class="sub-yellow-strip">{html.escape(bottom_hook)}</div>
      <div class="brand-tag">LUCIDPREP</div>
    </div>
  </div>

  <div class="thumb-mascot">{thumb_mascot}</div>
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
