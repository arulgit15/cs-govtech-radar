"""Animated 2D Stickman / Doodle SVG Scene Renderer (16:9 Long-Form & 9:16 Shorts) via Playwright."""

from __future__ import annotations

from dataclasses import dataclass
import html
from pathlib import Path
from typing import Optional

from playwright.async_api import async_playwright

from src.models import SceneSpec, VerifiedJob
from src.thumbnails.logo_fetcher import fetch_org_logo_data_uri
from src.video.pdf_proof import PdfProofPage, render_pdf_proof_html
from src.video.character_rigs import (
    PALETTES,
    ThemeId,
    ThemePalette,
    pose_for_visual_type,
    render_doodle_circle_svg,
    render_mascot_svg,
    render_outro_cta_widget,
    resolve_mascot_theme,
)


@dataclass
class RenderedSceneClip:
    """Rendered intro + seamless gesture-loop frame directories for one scene."""

    scene_id: int
    visual_type: str
    single_png: Path
    intro_frames_dir: Path
    loop_frames_dir: Optional[Path]
    fps: int
    intro_dur: float
    loop_dur: float


def _render_degree_grid_html(job: VerifiedJob) -> str:
    dm = job.degree_matrix
    items = [
        ("BTech CSE", dm.btech_cse),
        ("BTech IT", dm.btech_it),
        ("BTech AI/DS", dm.btech_ai_ds),
        ("MCA", dm.mca),
        ("MSc CS/IT", dm.msc_cs_it),
        ("BCA", dm.bca),
        ("BSc CS/IT", dm.bsc_cs_it),
        ("3-Yr Diploma", dm.diploma_cs),
        ("ECE / EEE", dm.ece_eee),
    ]
    cards = []
    for idx, (label, status) in enumerate(items):
        if status == "Yes":
            cls, icon = "pill-yes", "ELIGIBLE"
        elif status == "No":
            cls, icon = "pill-no", "NOT ELIGIBLE"
        else:
            cls, icon = "pill-warn", "CHECK PDF"
        delay = 0.15 + idx * 0.08
        cards.append(
            f'<div class="deg-card {cls} pop-in" style="--d:{delay:.2f}s">'
            f'<span class="deg-name">{html.escape(label)}</span>'
            f'<span class="deg-status">{icon}</span>'
            f"</div>"
        )
    return '<div class="deg-grid">' + "".join(cards) + "</div>"


def _render_infographic_widget(
    scene: SceneSpec,
    job: VerifiedJob,
    pal: ThemePalette,
    is_short: bool,
) -> str:
    """Render visual_type-specific animated widgets + dedicated OUTRO_CTA bar."""
    vt = (scene.visual_type or "").upper()
    if vt == "OUTRO_CTA":
        return render_outro_cta_widget(pal, job, is_short=is_short)
    if is_short:
        return ""
    if vt == "DEGREE_MATRIX":
        return _render_degree_grid_html(job)
    if vt == "WARNING_VERDICT":
        return f"""
        <div class="verdict-grid">
          <div class="verdict-box v-apply pop-in" style="--d:0.20s">
            <div class="v-title">APPLY IF</div>
            <div class="v-text">{html.escape(job.verdict_apply_if or "Your exact CS/IT degree matches the PDF clause.")}</div>
          </div>
          <div class="verdict-box v-skip pop-in" style="--d:0.42s">
            <div class="v-title">SKIP / CAUTION IF</div>
            <div class="v-text">{html.escape(job.verdict_skip_if or "You require permanent tenure and this is short-term contract.")}</div>
          </div>
        </div>
        """
    if vt in ("HOOK", "VACANCY", "SALARY"):
        kpis = [
            ("POSTS / VACANCY", job.vacancy_count or "Check PDF"),
            ("OFFICIAL PAY", job.salary or "Level / PSU"),
            ("LAST DATE", job.deadline or "Check Portal"),
        ]
        if vt == "SALARY":
            kpis = [
                ("OFFICIAL SCALE", job.salary or "Check PDF"),
                ("REALISTIC IN-HAND", job.estimated_inhand or "City Dependent"),
                ("TENURE TYPE", job.recruitment_type),
            ]
        tiles = "".join(
            f'<div class="kpi-tile pop-in" style="--d:{0.18 + i * 0.14:.2f}s">'
            f'<div class="kpi-k">{html.escape(k)}</div>'
            f'<div class="kpi-v">{html.escape(v if len(v) <= 44 else v[:44].rsplit(" ", 1)[0])}</div></div>'
            for i, (k, v) in enumerate(kpis)
        )
        return f'<div class="kpi-row">{tiles}</div>'
    if vt == "SELECTION" and scene.bullets:
        steps = "".join(
            f'<div class="step-chip pop-in" style="--d:{0.18 + i * 0.16:.2f}s">'
            f'<span class="step-num">0{i + 1}</span>'
            f'<span class="step-txt">{html.escape(b[:68])}</span></div>'
            for i, b in enumerate(scene.bullets[:3])
        )
        return f'<div class="step-row">{steps}</div>'
    return ""


def build_scene_html(
    scene: SceneSpec,
    job: VerifiedJob,
    total_scenes: int,
    is_short: bool = False,
    logo_data_uri: Optional[str] = None,
    theme_id: Optional[ThemeId] = None,
    pdf_proof: Optional[PdfProofPage] = None,
) -> str:
    """Build bright clean briefing UI with real Official PDF proof split-screen & animated highlighter."""
    active_theme = resolve_mascot_theme(job, explicit_theme=theme_id)
    pal = PALETTES[active_theme]
    # Always keep bright clean white briefing canvas on Long-Form job walkthroughs unless caller explicitly forces another theme
    use_bright_exec = (not is_short) and (theme_id is None)
    if use_bright_exec:
        pal = PALETTES["BLUE_HOODIE_DOODLE"]
    pose = pose_for_visual_type(scene.visual_type)
    vt = (scene.visual_type or "").upper()
    show_large_mascot = is_short or vt == "OUTRO_CTA"
    mascot_svg = render_mascot_svg(
        pal.theme_id,
        pose,
        width=185 if is_short else (210 if show_large_mascot else 120),
        height=220 if is_short else (255 if show_large_mascot else 142),
    )
    doodle_ring = render_doodle_circle_svg(pal.accent_warn if vt == "WARNING_VERDICT" else pal.accent_secondary)

    width, height = (1080, 1920) if is_short else (1920, 1080)
    progress_pct = round((scene.scene_id / max(1, total_scenes)) * 100)
    nature_cls = "badge-warn" if job.recruitment_type in ("Contract", "Project") else "badge-perm"

    bullets_html = "".join(
        f'<li class="li-stagger" style="--d:{0.20 + i * 0.24:.2f}s">'
        f'<span class="bullet-dot"></span><span>{html.escape(b)}</span></li>'
        for i, b in enumerate(scene.bullets[:4])
    )
    body_widget = _render_infographic_widget(scene, job, pal=pal, is_short=is_short)
    logo_html = (
        f'<img class="org-logo" src="{logo_data_uri}" alt="logo" />'
        if logo_data_uri and logo_data_uri.startswith("data:image/")
        else '<span class="brand-dot"></span>'
    )

    bg_size = "32px 32px" if pal.theme_id == "BLUE_HOODIE_DOODLE" else "48px 48px"
    pad = "100px 140px 655px 54px" if is_short else "36px 56px 28px 56px"
    h1_size = "54px" if is_short else ("46px" if pdf_proof else "54px")
    li_size = "37px" if is_short else ("26px" if pdf_proof else "30px")
    pill_bg = "#EFF6FF" if pal.is_light else "rgba(30,41,59,0.9)"
    pill_border = "rgba(37,99,235,0.28)" if pal.is_light else "rgba(148,163,184,0.3)"
    perm_style = (
        "background: rgba(5,150,105,0.12); border-color: #059669; color: #047857;"
        if pal.is_light
        else "background: rgba(16,185,129,0.18); border-color: #10B981; color: #6EE7B7;"
    )
    warn_style = (
        "background: rgba(220,38,38,0.10); border-color: #DC2626; color: #B91C1C;"
        if pal.is_light
        else "background: rgba(239,68,68,0.18); border-color: #EF4444; color: #FCA5A5;"
    )
    card_shadow = "0 14px 36px rgba(15,23,42,0.09)" if pal.is_light else "0 24px 48px rgba(0,0,0,0.45)"

    highlight_html = (
        f'<div class="highlight-wrap pop-in" style="--d:0.12s">'
        f'<div class="highlight-pill">{html.escape(scene.highlight_badge)}</div>'
        f'{doodle_ring}'
        f'</div>'
        if scene.highlight_badge
        else ""
    )

    # Keep PDF split-screen uncluttered: suppress redundant bullets on DEGREE_MATRIX (already shown visually)
    hide_bullets_for_pdf = pdf_proof is not None and vt == "DEGREE_MATRIX"
    card_block = (
        f'<div class="card pop-in" style="--d:0.18s"><ul>{bullets_html}</ul></div>'
        if (scene.bullets and vt != "OUTRO_CTA" and not hide_bullets_for_pdf)
        else ""
    )

    if is_short:
        stage_inner = f"""
        <div class="short-stage">
          {highlight_html}
          {body_widget}
          {card_block}
          <div class="mascot-dock-short">{mascot_svg}</div>
        </div>
        """
    elif pdf_proof is not None and vt != "OUTRO_CTA":
        proof_html = render_pdf_proof_html(pdf_proof)
        stage_inner = f"""
        <div class="pdf-split-stage">
          <div class="pdf-split-left">{proof_html}</div>
          <div class="pdf-split-right">
            {highlight_html}
            {body_widget}
            {card_block}
          </div>
        </div>
        """
    else:
        # Clean full-width executive layout; compact mascot ONLY on HOOK & OUTRO_CTA
        dock = f'<div class="mascot-dock-long">{mascot_svg}</div>' if (show_large_mascot or vt == "HOOK") else ""
        stage_inner = f"""
        <div class="long-stage">
          <div class="stage-left">
            {highlight_html}
            {body_widget}
            {card_block}
          </div>
          {dock}
        </div>
        """

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: {width}px;
    height: {height}px;
    overflow: hidden;
    background: {pal.grid_css}, {pal.bg_hex};
    background-size: 100% 100%, {bg_size};
    color: {pal.text_primary};
    font-family: 'Segoe UI', 'Inter', 'DejaVu Sans', sans-serif;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    padding: {pad};
  }}
  .topbar {{
    position: relative; z-index: 2;
    display: flex; justify-content: space-between; align-items: center;
    border-bottom: 2px solid {pal.card_border};
    padding-bottom: 18px;
  }}
  .brand {{
    display: flex; align-items: center; gap: 14px;
    font-size: 24px; font-weight: 800; letter-spacing: 0.04em; color: {pal.text_primary};
  }}
  .brand-dot {{
    width: 16px; height: 16px; border-radius: 50%;
    background: {pal.accent_primary}; box-shadow: 0 0 18px {pal.accent_primary};
  }}
  .org-logo {{
    width: 46px; height: 46px; border-radius: 10px; object-fit: contain;
    background: #FFFFFF; padding: 4px; box-shadow: 0 4px 12px rgba(0,0,0,0.18);
  }}
  .pills {{ display: flex; gap: 12px; align-items: center; }}
  .pill {{
    padding: 8px 18px; border-radius: 999px; font-size: 20px; font-weight: 800;
    background: {pill_bg}; border: 1.5px solid {pill_border}; color: {pal.text_primary};
  }}
  .badge-perm {{ {perm_style} }}
  .badge-warn {{ {warn_style} }}
  .main {{
    position: relative; z-index: 2;
    flex: 1; min-height: 0; display: flex; flex-direction: column; justify-content: center; gap: 14px;
    padding: 12px 0; overflow: hidden;
  }}
  .sec-label {{
    font-size: 22px; font-weight: 800; letter-spacing: 0.1em;
    color: {pal.accent_primary}; text-transform: uppercase;
  }}
  h1 {{
    font-size: {h1_size}; line-height: 1.1; font-weight: 900;
    color: {pal.text_primary}; max-width: 98%;
  }}
  .long-stage {{
    display: flex; align-items: center; gap: 36px; width: 100%;
  }}
  .stage-left {{
    flex: 1; display: flex; flex-direction: column; gap: 20px; min-width: 0;
  }}
  .mascot-dock-long {{
    width: {"220px" if show_large_mascot else "148px"}; display: flex; justify-content: center; align-items: flex-end; flex-shrink: 0;
  }}
  /* Official Notification PDF Split-Screen Proof + Live Yellow Highlighter / Red Circle */
  .pdf-split-stage {{
    display: grid; grid-template-columns: 0.96fr 1.04fr; gap: 26px; align-items: stretch;
    width: 100%; flex: 1; min-height: 0; max-height: 675px; overflow: hidden;
  }}
  .pdf-split-left {{ min-width: 0; min-height: 0; display: flex; flex-direction: column; }}
  .pdf-split-right {{ min-width: 0; min-height: 0; display: flex; flex-direction: column; justify-content: center; gap: 14px; overflow: hidden; }}
  .pdf-proof-shell {{
    flex: 1; display: flex; flex-direction: column;
    background: #FFFFFF; border: 3px solid #0A2B7A; border-radius: 18px;
    overflow: hidden; box-shadow: 0 18px 40px rgba(15,23,42,0.16);
  }}
  .pdf-proof-bar {{
    background: #0A2B7A; color: #FFFFFF; padding: 10px 16px;
    display: flex; align-items: center; gap: 8px; flex-shrink: 0;
  }}
  .pdf-dot-red, .pdf-dot-yel, .pdf-dot-grn {{ width: 12px; height: 12px; border-radius: 50%; display: inline-block; }}
  .pdf-dot-red {{ background: #EF4444; }}
  .pdf-dot-yel {{ background: #FACC15; }}
  .pdf-dot-grn {{ background: #22C55E; }}
  .pdf-bar-label {{
    margin-left: 8px; font-size: 16px; font-weight: 900; letter-spacing: 0.06em; color: #FDE047;
  }}
  .pdf-img-stage {{
    position: relative; flex: 1; min-height: 0; background: #F1F5F9; overflow: hidden;
    display: flex; align-items: center; justify-content: center; padding: 6px;
  }}
  .pdf-page-wrap {{
    position: relative; height: 100%; max-width: 100%; display: inline-flex;
  }}
  .pdf-page-img {{ height: 100%; width: auto; max-width: 100%; display: block; box-shadow: 0 4px 14px rgba(15,23,42,0.12); }}
  .pdf-marker-sweep {{
    position: absolute; background: rgba(250, 204, 21, 0.44); border-radius: 4px;
    transform-origin: left center; transform: scaleX(0);
    animation: markerSweep 0.65s cubic-bezier(0.22,1,0.36,1) forwards;
    mix-blend-mode: multiply; pointer-events: none;
  }}
  .pdf-circle-mark {{
    position: absolute; border: 4.5px solid #DC2626; border-radius: 14px;
    box-shadow: 0 0 0 3px rgba(250,204,21,0.45);
    opacity: 0; transform: scale(1.12);
    animation: circleSnap 0.55s cubic-bezier(0.22,1,0.36,1) forwards;
    pointer-events: none;
  }}
  @keyframes markerSweep {{ to {{ transform: scaleX(1); }} }}
  @keyframes circleSnap {{ to {{ opacity: 1; transform: scale(1); }} }}
  .short-stage {{
    display: flex; flex-direction: column; gap: 18px; position: relative;
  }}
  .mascot-dock-short {{
    align-self: flex-end; margin-top: 6px;
  }}
  .highlight-wrap {{
    position: relative; align-self: flex-start; display: inline-flex; align-items: center;
  }}
  .highlight-pill {{
    position: relative; z-index: 1;
    padding: 10px 26px; border-radius: 14px;
    background: {pal.accent_secondary}22; border: 2px solid {pal.accent_secondary};
    color: {pal.text_primary}; font-size: 26px; font-weight: 800;
  }}
  .doodle-ring {{
    position: absolute; inset: -10px -22px; width: calc(100% + 44px); height: calc(100% + 20px);
    pointer-events: none; z-index: 2;
  }}
  .doodle-draw-path {{
    stroke-dasharray: 900; stroke-dashoffset: 900;
    animation: strokeDraw 1.15s cubic-bezier(0.22,1,0.36,1) 0.25s forwards;
  }}
  .doodle-draw {{
    stroke-dasharray: 120; stroke-dashoffset: 120;
    animation: strokeDraw 0.65s ease-out 0.2s forwards;
  }}
  .card {{
    background: {pal.card_bg};
    border: 1.5px solid {pal.card_border};
    border-left: 7px solid {pal.accent_primary};
    border-radius: 20px;
    padding: 26px 34px;
    box-shadow: {card_shadow};
  }}
  ul {{ list-style: none; display: flex; flex-direction: column; gap: 16px; }}
  li {{
    display: flex; align-items: flex-start; gap: 16px;
    font-size: {li_size}; line-height: 1.32; color: {pal.text_secondary}; font-weight: 600;
  }}
  .bullet-dot {{
    margin-top: 12px; min-width: 12px; height: 12px; border-radius: 3px;
    background: {pal.accent_primary};
  }}
  .deg-grid {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; }}
  .deg-card {{
    padding: 13px 16px; border-radius: 14px;
    display: flex; justify-content: space-between; align-items: center; gap: 8px;
    font-size: 20px; font-weight: 800; background: {pal.card_bg}; border: 1.5px solid {pal.card_border};
  }}
  .deg-status {{ font-size: 16px; font-weight: 900; white-space: nowrap; }}
  .pill-yes {{ border-color: #10B981; background: rgba(16,185,129,0.14); }}
  .pill-yes .deg-status {{ color: #10B981; }}
  .pill-no {{ border-color: #EF4444; background: rgba(239,68,68,0.12); }}
  .pill-no .deg-status {{ color: #EF4444; }}
  .pill-warn {{ border-color: #F59E0B; background: rgba(245,158,11,0.12); }}
  .pill-warn .deg-status {{ color: #F59E0B; }}
  .kpi-row {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; }}
  .kpi-tile {{
    background: {pal.card_bg}; border: 1.5px solid {pal.card_border};
    border-top: 5px solid {pal.accent_secondary}; border-radius: 16px; padding: 16px 20px;
    box-shadow: {card_shadow};
  }}
  .kpi-k {{ font-size: 15px; font-weight: 800; color: {pal.accent_secondary}; letter-spacing: 0.08em; margin-bottom: 6px; }}
  .kpi-v {{ font-size: 25px; font-weight: 900; color: {pal.text_primary}; line-height: 1.25; }}
  .step-row {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; }}
  .step-chip {{
    display: flex; align-items: center; gap: 12px;
    background: {pal.card_bg}; border: 1.5px solid {pal.card_border};
    border-radius: 14px; padding: 14px 18px;
  }}
  .step-num {{
    min-width: 40px; height: 40px; border-radius: 10px;
    background: {pal.accent_primary}; color: #FFFFFF; font-weight: 900; font-size: 19px;
    display: flex; align-items: center; justify-content: center;
  }}
  .step-txt {{ font-size: 20px; font-weight: 700; color: {pal.text_secondary}; line-height: 1.25; }}
  .verdict-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 20px; }}
  .verdict-box {{ padding: 22px 26px; border-radius: 18px; background: {pal.card_bg}; border: 2px solid; }}
  .v-apply {{ border-color: #10B981; }}
  .v-skip {{ border-color: #EF4444; }}
  .v-title {{ font-size: 23px; font-weight: 900; margin-bottom: 8px; }}
  .v-apply .v-title {{ color: #10B981; }}
  .v-skip .v-title {{ color: #EF4444; }}
  .v-text {{ font-size: 24px; line-height: 1.35; color: {pal.text_secondary}; }}

  /* Dedicated Animated LIKE / COMMENT / SHARE / SUBSCRIBE Outro Bar */
  .outro-wrap {{ display: flex; flex-direction: column; gap: 12px; }}
  .cta-grid-long {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; }}
  .cta-stack-short {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 12px; }}
  .cta-pill {{
    display: flex; align-items: center; justify-content: center; gap: 10px;
    padding: 14px 12px; border-radius: 16px; font-size: 22px; font-weight: 900;
    background: {pal.card_bg}; border: 2.5px solid {pal.card_border}; color: {pal.text_primary};
    box-shadow: {card_shadow};
  }}
  .cta-like {{ animation: ctaPopBlue 2.4s ease-in-out infinite 0.1s; }}
  .cta-comment {{ animation: ctaPopGreen 2.4s ease-in-out infinite 0.55s; }}
  .cta-share {{ animation: ctaPopAmber 2.4s ease-in-out infinite 1.0s; }}
  .cta-sub {{
    background: #DC2626; border-color: #FFFFFF; color: #FFFFFF;
    animation: subPulse 2.4s ease-in-out infinite 1.45s;
  }}
  .cta-poll-box {{
    padding: 12px 18px; border-radius: 14px; font-size: 20px; font-weight: 800; line-height: 1.3;
    background: {pal.accent_primary}1A; border: 2px dashed {pal.accent_primary};
    color: {pal.text_primary}; text-align: center;
  }}
  .footer {{
    position: relative; z-index: 2;
    display: flex; flex-direction: column; gap: 10px;
  }}
  .progress-track {{
    width: 100%; height: 8px; border-radius: 999px; background: rgba(148,163,184,0.25); overflow: hidden;
  }}
  .progress-fill {{ width: {progress_pct}%; height: 100%; background: linear-gradient(90deg, {pal.accent_primary}, {pal.accent_secondary}); }}
  .foot-meta {{
    display: flex; justify-content: space-between; font-size: 19px; color: {pal.text_secondary}; opacity: 0.85;
  }}

  /* Deterministic 1.4s intro entrances + exact 2.4s seamless loop cycles */
  .pop-in, .li-stagger {{
    opacity: 0; transform: translateY(16px) scale(0.97);
    animation: introPop 0.45s cubic-bezier(0.22,1,0.36,1) var(--d, 0.1s) forwards;
  }}
  .mascot-body {{ transform-origin: 125px 295px; animation: mascotBreathe 2.4s ease-in-out infinite; }}
  .head-bob {{ transform-origin: 125px 115px; animation: headNod 2.4s ease-in-out infinite; }}
  .eyes-blink {{ transform-origin: 125px 77px; animation: blinkEye 2.4s linear infinite; }}
  .arm-wave-r {{ transform-origin: 146px 140px; animation: waveArm 2.4s ease-in-out infinite; }}
  .arm-wave-l {{ transform-origin: 104px 140px; animation: waveArmL 2.4s ease-in-out infinite; }}
  .arm-point {{ transform-origin: 146px 140px; animation: pointArm 2.4s ease-in-out infinite; }}
  .legs-walk {{ transform-origin: 125px 214px; animation: legStep 2.4s ease-in-out infinite; }}
  .doodle-bounce {{ transform-origin: center; animation: floatY 2.4s ease-in-out infinite; }}
  .sparkle {{ animation: sparkPulse 2.4s ease-in-out infinite; }}

  @keyframes introPop {{
    to {{ opacity: 1; transform: translateY(0) scale(1); }}
  }}
  @keyframes strokeDraw {{
    to {{ stroke-dashoffset: 0; }}
  }}
  @keyframes mascotBreathe {{
    0%, 100% {{ transform: translateY(0px) scaleY(1); }}
    50% {{ transform: translateY(-7px) scaleY(1.015); }}
  }}
  @keyframes headNod {{
    0%, 100% {{ transform: rotate(0deg); }}
    25% {{ transform: rotate(3.5deg); }}
    75% {{ transform: rotate(-2.5deg); }}
  }}
  @keyframes blinkEye {{
    0%, 84%, 92%, 100% {{ transform: scaleY(1); }}
    88% {{ transform: scaleY(0.12); }}
  }}
  @keyframes waveArm {{
    0%, 100% {{ transform: rotate(0deg); }}
    50% {{ transform: rotate(-10deg); }}
  }}
  @keyframes waveArmL {{
    0%, 100% {{ transform: rotate(0deg); }}
    50% {{ transform: rotate(10deg); }}
  }}
  @keyframes pointArm {{
    0%, 100% {{ transform: rotate(0deg) translateX(0px); }}
    50% {{ transform: rotate(-5deg) translateX(4px); }}
  }}
  @keyframes legStep {{
    0%, 100% {{ transform: skewX(0deg); }}
    50% {{ transform: skewX(2.5deg); }}
  }}
  @keyframes floatY {{
    0%, 100% {{ transform: translateY(0px); }}
    50% {{ transform: translateY(-9px); }}
  }}
  @keyframes sparkPulse {{
    0%, 100% {{ opacity: 0.45; transform: scale(0.9); }}
    50% {{ opacity: 1; transform: scale(1.25); }}
  }}
  @keyframes ctaPopBlue {{
    0%, 60%, 100% {{ transform: scale(1); border-color: {pal.card_border}; }}
    25% {{ transform: scale(1.09); border-color: #3B82F6; background: rgba(59,130,246,0.22); }}
  }}
  @keyframes ctaPopGreen {{
    0%, 60%, 100% {{ transform: scale(1); border-color: {pal.card_border}; }}
    25% {{ transform: scale(1.09); border-color: #10B981; background: rgba(16,185,129,0.22); }}
  }}
  @keyframes ctaPopAmber {{
    0%, 60%, 100% {{ transform: scale(1); border-color: {pal.card_border}; }}
    25% {{ transform: scale(1.09); border-color: #F59E0B; background: rgba(245,158,11,0.22); }}
  }}
  @keyframes subPulse {{
    0%, 100% {{ transform: scale(1); box-shadow: 0 0 0 rgba(220,38,38,0); }}
    35% {{ transform: scale(1.1); box-shadow: 0 0 28px rgba(220,38,38,0.75); }}
  }}
</style>
</head>
<body>
  <div class="topbar">
    <div class="brand">{logo_html}<span>LUCIDPREP</span></div>
    <div class="pills">
      <span class="pill {nature_cls}">{html.escape(job.recruitment_type.upper())}</span>
      <span class="pill">SCENE {scene.scene_id}/{total_scenes}</span>
    </div>
  </div>
  <div class="main">
    <div class="sec-label">{html.escape(scene.section_label)}</div>
    <h1>{html.escape(scene.headline)}</h1>
    {stage_inner}
  </div>
  <div class="footer">
    <div class="progress-track"><div class="progress-fill"></div></div>
    <div class="foot-meta">
      <span>Verified Official Source: {html.escape(job.organization)}</span>
      <span>{html.escape(pal.label)} • Verify Official PDF</span>
    </div>
  </div>
<script>
  window.__setAnimTime = function(ms) {{
    document.getAnimations().forEach(function(a) {{
      a.pause();
      a.currentTime = ms;
    }});
  }};
</script>
</body>
</html>"""


async def render_scenes_to_png(
    scenes: list[SceneSpec],
    job: VerifiedJob,
    out_dir: Path,
    is_short: bool = False,
    logo_data_uri: Optional[str] = None,
    theme_id: Optional[ThemeId] = None,
    pdf_proof_pages: Optional[dict[str, PdfProofPage]] = None,
) -> list[Path]:
    """Render static final-state scene PNGs (used for quick previews/tests)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    if logo_data_uri is None:
        logo_data_uri = await fetch_org_logo_data_uri(job.organization, job.official_url)
    active_theme = resolve_mascot_theme(job, explicit_theme=theme_id)
    width, height = (1080, 1920) if is_short else (1920, 1080)
    rendered: list[Path] = []
    proof_map = pdf_proof_pages or {}

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1)
        page = await context.new_page()

        for scene in scenes:
            vt = (scene.visual_type or "").upper()
            proof = proof_map.get(vt) if not is_short else None
            html_str = build_scene_html(
                scene,
                job,
                total_scenes=len(scenes),
                is_short=is_short,
                logo_data_uri=logo_data_uri,
                theme_id=active_theme,
                pdf_proof=proof,
            )
            await page.set_content(html_str, wait_until="load")
            await page.evaluate("window.__setAnimTime(2400)")
            png_path = out_dir / f"scene_{scene.scene_id:02d}.png"
            await page.screenshot(path=str(png_path), type="png")
            rendered.append(png_path)

        await browser.close()
    return rendered


async def render_animated_scenes(
    scenes: list[SceneSpec],
    job: VerifiedJob,
    out_dir: Path,
    is_short: bool = False,
    logo_data_uri: Optional[str] = None,
    theme_id: Optional[ThemeId] = None,
    fps: int = 12,
    intro_dur: float = 1.5,
    loop_dur: float = 2.4,
    pdf_proof_pages: Optional[dict[str, PdfProofPage]] = None,
) -> list[RenderedSceneClip]:
    """Capture true animated intro frames + seamless 2.4s gesture loop frames per scene."""
    out_dir.mkdir(parents=True, exist_ok=True)
    if logo_data_uri is None:
        logo_data_uri = await fetch_org_logo_data_uri(job.organization, job.official_url)
    active_theme = resolve_mascot_theme(job, explicit_theme=theme_id)
    width, height = (1080, 1920) if is_short else (1920, 1080)
    proof_map = pdf_proof_pages or {}

    intro_count = max(1, int(round(intro_dur * fps)))
    loop_count = max(1, int(round(loop_dur * fps)))
    rendered: list[RenderedSceneClip] = []

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1)
        page = await context.new_page()

        for scene in scenes:
            vt = (scene.visual_type or "").upper()
            proof = proof_map.get(vt) if not is_short else None
            html_str = build_scene_html(
                scene,
                job,
                total_scenes=len(scenes),
                is_short=is_short,
                logo_data_uri=logo_data_uri,
                theme_id=active_theme,
                pdf_proof=proof,
            )
            await page.set_content(html_str, wait_until="load")

            s_dir = out_dir / f"scene_{scene.scene_id:02d}"
            intro_dir = s_dir / "intro"
            loop_dir = s_dir / "loop"
            intro_dir.mkdir(parents=True, exist_ok=True)
            loop_dir.mkdir(parents=True, exist_ok=True)

            # Capture dynamic entrance (bullets stagger, doodle stroke draw, mascot pose)
            for idx in range(intro_count):
                t_ms = int(round((idx / fps) * 1000))
                await page.evaluate(f"window.__setAnimTime({t_ms})")
                await page.screenshot(path=str(intro_dir / f"f_{idx + 1:04d}.jpg"), type="jpeg", quality=92)

            # Capture exact 2.4s (2400ms) seamless gesture loop starting at 2400ms (intros finished at 1.4s)
            for idx in range(loop_count):
                t_ms = 2400 + int(round((idx / fps) * 1000))
                await page.evaluate(f"window.__setAnimTime({t_ms})")
                await page.screenshot(path=str(loop_dir / f"f_{idx + 1:04d}.jpg"), type="jpeg", quality=92)

            rendered.append(
                RenderedSceneClip(
                    scene_id=scene.scene_id,
                    visual_type=scene.visual_type,
                    single_png=intro_dir / f"f_{intro_count:04d}.jpg",
                    intro_frames_dir=intro_dir,
                    loop_frames_dir=loop_dir,
                    fps=fps,
                    intro_dur=intro_dur,
                    loop_dur=loop_dur,
                )
            )

        await browser.close()
    return rendered
