"""Modular 2D Stickman / Doodle Mascot SVG Rigs, Rotating Visual Worlds & Doodle Props."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import md5
import json
from pathlib import Path
from typing import Literal, Optional

from src.config import OUTPUT_DIR
from src.models import VerifiedJob

ThemeId = Literal["CHALKBOARD_STICKMAN", "BLUE_HOODIE_DOODLE", "DARK_BLUEPRINT_VECTOR"]
MascotPose = Literal["shock", "point", "checklist", "happy", "walk", "warning", "celebrate"]

THEMES_ORDER: tuple[ThemeId, ...] = (
    "CHALKBOARD_STICKMAN",
    "BLUE_HOODIE_DOODLE",
    "DARK_BLUEPRINT_VECTOR",
)


@dataclass(frozen=True)
class ThemePalette:
    """Complete visual world palette so every video looks distinct on YouTube."""

    theme_id: ThemeId
    label: str
    is_light: bool
    bg_hex: str
    card_bg: str
    card_border: str
    text_primary: str
    text_secondary: str
    accent_primary: str
    accent_secondary: str
    accent_warn: str
    grid_css: str
    limb_stroke: str


PALETTES: dict[ThemeId, ThemePalette] = {
    "CHALKBOARD_STICKMAN": ThemePalette(
        theme_id="CHALKBOARD_STICKMAN",
        label="CHALKBOARD EXPLAINER",
        is_light=False,
        bg_hex="#102019",
        card_bg="rgba(12, 28, 22, 0.88)",
        card_border="rgba(167, 243, 208, 0.28)",
        text_primary="#F8FAFC",
        text_secondary="#D1FAE5",
        accent_primary="#34D399",
        accent_secondary="#FBBF24",
        accent_warn="#F87171",
        grid_css=(
            "radial-gradient(circle at 80% 15%, rgba(251,191,36,0.12), transparent 42%),"
            "radial-gradient(circle at 20% 85%, rgba(52,211,153,0.14), transparent 45%),"
            "repeating-linear-gradient(0deg, rgba(255,255,255,0.022) 0 2px, transparent 2px 52px),"
            "repeating-linear-gradient(90deg, rgba(255,255,255,0.022) 0 2px, transparent 2px 52px)"
        ),
        limb_stroke="#F8FAFC",
    ),
    "BLUE_HOODIE_DOODLE": ThemePalette(
        theme_id="BLUE_HOODIE_DOODLE",
        label="STUDIO DOODLE WHITEBOARD",
        is_light=True,
        bg_hex="#F8FAFC",
        card_bg="rgba(255, 255, 255, 0.96)",
        card_border="rgba(37, 99, 235, 0.22)",
        text_primary="#0F172A",
        text_secondary="#334155",
        accent_primary="#2563EB",
        accent_secondary="#059669",
        accent_warn="#DC2626",
        grid_css=(
            "radial-gradient(circle at 85% 15%, rgba(37,99,235,0.09), transparent 42%),"
            "radial-gradient(circle, rgba(148,163,184,0.38) 1.5px, transparent 1.5px)"
        ),
        limb_stroke="#0F172A",
    ),
    "DARK_BLUEPRINT_VECTOR": ThemePalette(
        theme_id="DARK_BLUEPRINT_VECTOR",
        label="GOVTECH BLUEPRINT",
        is_light=False,
        bg_hex="#081022",
        card_bg="rgba(13, 24, 48, 0.90)",
        card_border="rgba(56, 189, 248, 0.28)",
        text_primary="#FFFFFF",
        text_secondary="#E2E8F0",
        accent_primary="#38BDF8",
        accent_secondary="#F59E0B",
        accent_warn="#EF4444",
        grid_css=(
            "radial-gradient(circle at 85% 18%, rgba(245,158,11,0.14), transparent 40%),"
            "radial-gradient(circle at 15% 85%, rgba(56,189,248,0.16), transparent 45%),"
            "linear-gradient(rgba(56,189,248,0.07) 1px, transparent 1px),"
            "linear-gradient(90deg, rgba(56,189,248,0.07) 1px, transparent 1px)"
        ),
        limb_stroke="#E0F2FE",
    ),
}


def resolve_mascot_theme(
    job: VerifiedJob,
    explicit_theme: Optional[ThemeId] = None,
    state_path: Optional[Path] = None,
) -> ThemeId:
    """Pick suitable mascot world while rotating across consecutive videos to prevent repetition."""
    if explicit_theme and explicit_theme in PALETTES:
        return explicit_theme

    # Suitability bias: default job walkthroughs to bright clean studio UI (high readability & trust!)
    jid = (job.job_id or "").upper()
    org_cat = f"{job.organization} {job.org_category}".lower()
    if jid.startswith("EG-") or any(k in org_cat for k in ("career", "evergreen", "intern", "qualification")):
        preferred: ThemeId = "BLUE_HOODIE_DOODLE"
    elif any(k in org_cat for k in ("cyber", "defence", "drdo", "isro", "nic", "psu", "bank", "rail", "atom")):
        preferred = "BLUE_HOODIE_DOODLE"
    else:
        preferred = "CHALKBOARD_STICKMAN"

    tracker = state_path or (OUTPUT_DIR / ".mascot_rotation.json")
    last_theme: Optional[str] = None
    last_job: Optional[str] = None
    if tracker.exists():
        try:
            data = json.loads(tracker.read_text(encoding="utf-8"))
            last_theme = data.get("last_theme")
            last_job = data.get("last_job")
        except Exception:
            pass

    if last_job == job.job_id and last_theme in PALETTES:
        chosen: ThemeId = last_theme  # Keep Long + Short of the same job consistent
    elif last_theme in THEMES_ORDER and preferred == last_theme:
        idx = THEMES_ORDER.index(last_theme)
        chosen = THEMES_ORDER[(idx + 1) % len(THEMES_ORDER)]
    elif last_theme in THEMES_ORDER:
        chosen = preferred
    else:
        # Deterministic spread across job IDs if no state file yet
        digest = int(md5((job.job_id or "seed").encode("utf-8")).hexdigest()[:6], 16)
        chosen = THEMES_ORDER[digest % len(THEMES_ORDER)] if digest % 3 == 0 else preferred

    try:
        tracker.parent.mkdir(parents=True, exist_ok=True)
        tracker.write_text(json.dumps({"last_job": job.job_id, "last_theme": chosen}), encoding="utf-8")
    except Exception:
        pass
    return chosen


def pose_for_visual_type(visual_type: str) -> MascotPose:
    """Map scene visual_type to mascot expression & gesture pose."""
    mapping: dict[str, MascotPose] = {
        "HOOK": "shock",
        "VACANCY": "point",
        "DEGREE_MATRIX": "checklist",
        "SALARY": "happy",
        "SELECTION": "walk",
        "WARNING_VERDICT": "warning",
        "SHORT_CARD": "point",
        "OUTRO_CTA": "celebrate",
    }
    return mapping.get((visual_type or "").upper(), "point")


def render_mascot_svg(theme_id: ThemeId, pose: MascotPose, width: int = 280, height: int = 330) -> str:
    """Render articulated CSS-animated 2D Stickman / Tech Doodle SVG rig."""
    pal = PALETTES[theme_id]
    stroke = pal.limb_stroke
    face_ink = "#0F172A"

    # Expressive eyebrows & mouth by pose
    if pose == "shock":
        brows = (
            f'<path d="M98,64 Q108,56 118,64" fill="none" stroke="{face_ink}" stroke-width="4" stroke-linecap="round"/>'
            f'<path d="M132,64 Q142,56 152,64" fill="none" stroke="{face_ink}" stroke-width="4" stroke-linecap="round"/>'
        )
        mouth = f'<ellipse cx="125" cy="96" rx="10" ry="12" fill="{face_ink}"/>'
    elif pose == "warning":
        brows = (
            f'<path d="M98,66 L118,74" fill="none" stroke="{face_ink}" stroke-width="4.5" stroke-linecap="round"/>'
            f'<path d="M152,66 L132,74" fill="none" stroke="{face_ink}" stroke-width="4.5" stroke-linecap="round"/>'
        )
        mouth = f'<path d="M110,98 Q125,88 140,98" fill="none" stroke="{face_ink}" stroke-width="4.5" stroke-linecap="round"/>'
    elif pose in ("happy", "celebrate"):
        brows = ""
        mouth = f'<path d="M107,89 Q125,107 143,89" fill="none" stroke="{face_ink}" stroke-width="4.5" stroke-linecap="round"/>'
    else:
        brows = ""
        mouth = f'<path d="M112,92 Q125,101 139,92" fill="none" stroke="{face_ink}" stroke-width="4" stroke-linecap="round"/>'

    # Torso & outfit differences across the 3 rotating character aesthetics
    if theme_id == "BLUE_HOODIE_DOODLE":
        head_extra = (
            f'<rect x="97" y="69" width="22" height="16" rx="4" fill="none" stroke="{face_ink}" stroke-width="3.5"/>'
            f'<rect x="131" y="69" width="22" height="16" rx="4" fill="none" stroke="{face_ink}" stroke-width="3.5"/>'
            f'<line x1="119" y1="77" x2="131" y2="77" stroke="{face_ink}" stroke-width="3.5"/>'
        )
        torso_svg = (
            f'<path d="M95,122 C95,112 155,112 155,122 L162,212 C162,220 88,220 88,212 Z" '
            f'fill="#2563EB" stroke="{face_ink}" stroke-width="5" stroke-linejoin="round"/>'
            f'<path d="M106,120 Q125,138 144,120" fill="none" stroke="#DBEAFE" stroke-width="4" stroke-linecap="round"/>'
            f'<line x1="118" y1="132" x2="118" y2="152" stroke="#DBEAFE" stroke-width="3" stroke-linecap="round"/>'
            f'<line x1="132" y1="132" x2="132" y2="152" stroke="#DBEAFE" stroke-width="3" stroke-linecap="round"/>'
        )
    elif theme_id == "DARK_BLUEPRINT_VECTOR":
        head_extra = (
            f'<rect x="96" y="67" width="58" height="19" rx="9" fill="#0F172A" stroke="#38BDF8" stroke-width="3.5"/>'
            f'<circle cx="111" cy="76" r="4" fill="#38BDF8"/><circle cx="139" cy="76" r="4" fill="#38BDF8"/>'
        )
        torso_svg = (
            f'<path d="M98,120 L152,120 L160,210 L90,210 Z" fill="#1E293B" stroke="#38BDF8" stroke-width="4.5" stroke-linejoin="round"/>'
            f'<polygon points="125,122 132,165 125,182 118,165" fill="#F59E0B"/>'
            f'<rect x="134" y="142" width="14" height="9" rx="2" fill="#38BDF8"/>'
        )
    else:
        # Clean White Chalkboard Stickman (bold hand-drawn chalk stick body + bright head)
        head_extra = ""
        torso_svg = (
            f'<line x1="125" y1="116" x2="125" y2="216" stroke="{stroke}" stroke-width="8" stroke-linecap="round"/>'
        )

    # Articulated arms + contextual doodle props
    prop_svg = ""
    if pose == "celebrate":
        left_arm = f'<path class="arm-wave-l" d="M104,138 Q74,108 60,72" fill="none" stroke="{stroke}" stroke-width="7.5" stroke-linecap="round"/>'
        right_arm = f'<path class="arm-wave-r" d="M146,138 Q182,108 196,72" fill="none" stroke="{stroke}" stroke-width="7.5" stroke-linecap="round"/>'
        prop_svg = (
            f'<circle cx="52" cy="54" r="6" fill="{pal.accent_secondary}" class="sparkle"/>'
            f'<circle cx="204" cy="54" r="6" fill="{pal.accent_primary}" class="sparkle"/>'
        )
    elif pose == "warning":
        left_arm = f'<path d="M104,142 Q76,162 66,184" fill="none" stroke="{stroke}" stroke-width="7.5" stroke-linecap="round"/>'
        right_arm = f'<path class="arm-wave-r" d="M146,142 Q182,138 206,122" fill="none" stroke="{stroke}" stroke-width="7.5" stroke-linecap="round"/>'
        prop_svg = (
            '<g class="doodle-bounce">'
            f'<polygon points="212,68 242,120 182,120" fill="{pal.accent_warn}" stroke="#FFFFFF" stroke-width="3.5" stroke-linejoin="round"/>'
            '<text x="212" y="112" text-anchor="middle" font-size="30" font-weight="900" fill="#FFFFFF">!</text>'
            "</g>"
        )
    elif pose == "happy":
        left_arm = f'<path d="M104,142 Q78,166 72,190" fill="none" stroke="{stroke}" stroke-width="7.5" stroke-linecap="round"/>'
        right_arm = f'<path class="arm-wave-r" d="M146,140 Q186,125 204,98" fill="none" stroke="{stroke}" stroke-width="7.5" stroke-linecap="round"/>'
        prop_svg = (
            '<g class="doodle-bounce">'
            f'<circle cx="208" cy="72" r="22" fill="{pal.accent_secondary}" stroke="#FFFFFF" stroke-width="3"/>'
            '<text x="208" y="81" text-anchor="middle" font-size="26" font-weight="900" fill="#0F172A">&#8377;</text>'
            "</g>"
        )
    elif pose == "shock":
        left_arm = f'<path class="arm-wave-l" d="M104,140 Q68,125 56,96" fill="none" stroke="{stroke}" stroke-width="7.5" stroke-linecap="round"/>'
        right_arm = f'<path class="arm-wave-r" d="M146,140 Q184,122 204,88" fill="none" stroke="{stroke}" stroke-width="7.5" stroke-linecap="round"/>'
        prop_svg = (
            f'<path class="doodle-draw" d="M188,42 L198,68 M212,48 L206,72 M172,58 L190,74" '
            f'stroke="{pal.accent_secondary}" stroke-width="5" stroke-linecap="round"/>'
        )
    else:
        # Default "point" / "checklist" / "walk": pointing toward slide content
        left_arm = f'<path d="M104,142 Q78,170 72,196" fill="none" stroke="{stroke}" stroke-width="7.5" stroke-linecap="round"/>'
        right_arm = (
            f'<g class="arm-point">'
            f'<path d="M146,140 Q184,132 214,112" fill="none" stroke="{stroke}" stroke-width="7.5" stroke-linecap="round"/>'
            f'<line x1="214" y1="112" x2="252" y2="86" stroke="{pal.accent_secondary}" stroke-width="5" stroke-linecap="round"/>'
            f'</g>'
        )

    legs_cls = "legs-walk" if pose in ("walk", "celebrate") else ""
    legs_svg = (
        f'<g class="{legs_cls}">'
        f'<path d="M112,214 L92,292 L76,294" fill="none" stroke="{stroke}" stroke-width="8" stroke-linecap="round" stroke-linejoin="round"/>'
        f'<path d="M138,214 L158,292 L176,294" fill="none" stroke="{stroke}" stroke-width="8" stroke-linecap="round" stroke-linejoin="round"/>'
        "</g>"
    )

    # Dark blueprint mascot already renders glowing cyan visor eyes inside head_extra
    eyes_svg = (
        ""
        if theme_id == "DARK_BLUEPRINT_VECTOR"
        else (
            f'<g class="eyes-blink">'
            f'<circle cx="108" cy="77" r="5" fill="{face_ink}"/>'
            f'<circle cx="142" cy="77" r="5" fill="{face_ink}"/>'
            f"</g>"
        )
    )

    return f"""
    <svg class="mascot-svg" viewBox="0 0 265 315" width="{width}" height="{height}" xmlns="http://www.w3.org/2000/svg">
      <ellipse cx="125" cy="300" rx="54" ry="8" fill="rgba(0,0,0,0.28)"/>
      <g class="mascot-body">
        {legs_svg}
        {torso_svg}
        {left_arm}
        {right_arm}
        <g class="head-bob">
          <circle cx="125" cy="76" r="40" fill="#FFFFFF" stroke="{stroke}" stroke-width="5.5"/>
          {eyes_svg}
          {brows}
          {head_extra}
          {mouth}
        </g>
        {prop_svg}
      </g>
    </svg>"""


def render_doodle_circle_svg(stroke_hex: str) -> str:
    """Hand-drawn animated SVG doodle oval highlight drawn around important deadlines/badges."""
    return (
        f'<svg class="doodle-ring" viewBox="0 0 320 96" preserveAspectRatio="none">'
        f'<path class="doodle-draw-path" d="M22,52 C20,18 96,8 168,10 C248,12 304,26 300,52 '
        f'C296,80 228,88 152,86 C72,84 18,74 28,44" '
        f'fill="none" stroke="{stroke_hex}" stroke-width="5.5" stroke-linecap="round"/>'
        f"</svg>"
    )


def render_outro_cta_widget(pal: ThemePalette, job: VerifiedJob, is_short: bool) -> str:
    """Animated LIKE -> COMMENT -> SHARE -> SUBSCRIBE + End-Screen CTA stage."""
    layout_cls = "cta-stack-short" if is_short else "cta-grid-long"
    poll_text = "Comment: 1) BTech   2) MCA   3) BCA / BSc"
    return f"""
    <div class="outro-wrap">
      <div class="{layout_cls}">
        <div class="cta-pill cta-like">
          <span class="cta-ico">&#128077;</span>
          <span class="cta-lbl">LIKE</span>
        </div>
        <div class="cta-pill cta-comment">
          <span class="cta-ico">&#128172;</span>
          <span class="cta-lbl">COMMENT</span>
        </div>
        <div class="cta-pill cta-share">
          <span class="cta-ico">&#8599;</span>
          <span class="cta-lbl">SHARE</span>
        </div>
        <div class="cta-pill cta-sub">
          <span class="cta-ico">&#128276;</span>
          <span class="cta-lbl">SUBSCRIBE</span>
        </div>
      </div>
      <div class="cta-poll-box">{poll_text} | {job.organization.split("(")[0].strip()}</div>
    </div>"""
