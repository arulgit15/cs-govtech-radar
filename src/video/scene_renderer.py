"""HTML/CSS/SVG dynamic scene renderer (16:9 Long-Form & 9:16 Shorts) via Playwright."""

from __future__ import annotations

import html
from pathlib import Path
from typing import Optional

from playwright.async_api import async_playwright

from src.models import SceneSpec, VerifiedJob
from src.thumbnails.logo_fetcher import fetch_org_logo_data_uri

SECTOR_THEMES = {
    "space": ("#090D24", "#F97316", "#38BDF8"),
    "defence": ("#0A1412", "#10B981", "#F59E0B"),
    "bank": ("#0B1120", "#EAB308", "#3B82F6"),
    "warning": ("#160B0E", "#EF4444", "#F59E0B"),
    "default": ("#0B1120", "#10B981", "#3B82F6"),
}


def _pick_theme(job: VerifiedJob) -> tuple[str, str, str]:
    text = f"{job.organization} {job.org_category} {job.recruitment_type}".lower()
    if any(k in text for k in ("isro", "space", "nrsc", "sac")):
        return SECTOR_THEMES["space"]
    if any(k in text for k in ("drdo", "bel", "ecil", "cert", "defence")):
        return SECTOR_THEMES["defence"]
    if any(k in text for k in ("bank", "ibps", "sbi", "rbi", "sebi", "nabard")):
        return SECTOR_THEMES["bank"]
    if job.recruitment_type in ("Contract", "Project"):
        return SECTOR_THEMES["warning"]
    return SECTOR_THEMES["default"]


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
    for label, status in items:
        if status == "Yes":
            cls, icon = "pill-yes", "ELIGIBLE"
        elif status == "No":
            cls, icon = "pill-no", "NOT ELIGIBLE"
        else:
            cls, icon = "pill-warn", "CHECK PDF"
        cards.append(
            f'<div class="deg-card {cls}">'
            f'<span class="deg-name">{html.escape(label)}</span>'
            f'<span class="deg-status">{icon}</span>'
            f"</div>"
        )
    return '<div class="deg-grid">' + "".join(cards) + "</div>"


def _render_infographic_widget(scene: SceneSpec, job: VerifiedJob, is_short: bool) -> str:
    """Render visual_type-specific infographic widgets so scenes stay varied and scannable."""
    if is_short:
        return ""
    if scene.visual_type == "DEGREE_MATRIX":
        return _render_degree_grid_html(job)
    if scene.visual_type == "WARNING_VERDICT":
        return f"""
        <div class="verdict-grid">
          <div class="verdict-box v-apply">
            <div class="v-title">APPLY IF</div>
            <div class="v-text">{html.escape(job.verdict_apply_if or "Your exact CS/IT degree matches the PDF clause.")}</div>
          </div>
          <div class="verdict-box v-skip">
            <div class="v-title">SKIP / CAUTION IF</div>
            <div class="v-text">{html.escape(job.verdict_skip_if or "You require permanent tenure and this is short-term contract.")}</div>
          </div>
        </div>
        """
    if scene.visual_type in ("HOOK", "VACANCY", "SALARY"):
        kpis = [
            ("POSTS / VACANCY", job.vacancy_count or "Check PDF"),
            ("OFFICIAL PAY", job.salary or "Level / PSU"),
            ("LAST DATE", job.deadline or "Check Portal"),
        ]
        if scene.visual_type == "SALARY":
            kpis = [
                ("OFFICIAL SCALE", job.salary or "Check PDF"),
                ("REALISTIC IN-HAND", job.estimated_inhand or "City Dependent"),
                ("TENURE TYPE", job.recruitment_type),
            ]
        tiles = "".join(
            f'<div class="kpi-tile"><div class="kpi-k">{html.escape(k)}</div>'
            f'<div class="kpi-v">{html.escape(v[:42])}</div></div>'
            for k, v in kpis
        )
        return f'<div class="kpi-row">{tiles}</div>'
    if scene.visual_type == "SELECTION" and scene.bullets:
        steps = "".join(
            f'<div class="step-chip"><span class="step-num">0{i}</span>'
            f'<span class="step-txt">{html.escape(b[:68])}</span></div>'
            for i, b in enumerate(scene.bullets[:3], start=1)
        )
        return f'<div class="step-row">{steps}</div>'
    return ""


def build_scene_html(
    scene: SceneSpec,
    job: VerifiedJob,
    total_scenes: int,
    is_short: bool = False,
    logo_data_uri: Optional[str] = None,
) -> str:
    """Build self-contained responsive HTML/CSS/SVG for one scene."""
    bg, accent1, accent2 = _pick_theme(job)
    width, height = (1080, 1920) if is_short else (1920, 1080)
    progress_pct = round((scene.scene_id / max(1, total_scenes)) * 100)

    nature_cls = "badge-warn" if job.recruitment_type in ("Contract", "Project") else "badge-perm"
    bullets_html = "".join(
        f'<li><span class="bullet-dot"></span><span>{html.escape(b)}</span></li>'
        for b in scene.bullets
    )
    body_widget = _render_infographic_widget(scene, job, is_short=is_short)
    logo_html = (
        f'<img class="org-logo" src="{logo_data_uri}" alt="logo" />'
        if logo_data_uri and logo_data_uri.startswith("data:image/")
        else '<span class="brand-dot"></span>'
    )

    # On 9:16 Shorts, reserve right 140px (Like/Comment buttons) and bottom 380px (title/Subscribe UI)
    pad = "110px 140px 380px 56px" if is_short else "56px 88px"
    h1_size = "62px" if is_short else "58px"
    li_size = "36px" if is_short else "31px"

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
    background: radial-gradient(circle at 85% 15%, {accent2}22, transparent 45%),
                radial-gradient(circle at 15% 85%, {accent1}18, transparent 45%),
                {bg};
    color: #F8FAFC;
    font-family: 'Segoe UI', 'Inter', 'DejaVu Sans', sans-serif;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    padding: {pad};
  }}
  .grid-bg {{
    position: absolute; inset: 0;
    background-image: linear-gradient(rgba(148,163,184,0.06) 1px, transparent 1px),
                      linear-gradient(90deg, rgba(148,163,184,0.06) 1px, transparent 1px);
    background-size: 48px 48px;
    pointer-events: none;
  }}
  .topbar {{
    position: relative; z-index: 2;
    display: flex; justify-content: space-between; align-items: center;
    border-bottom: 1px solid rgba(148,163,184,0.2);
    padding-bottom: 22px;
  }}
  .brand {{
    display: flex; align-items: center; gap: 16px;
    font-size: 26px; font-weight: 800; letter-spacing: 0.04em; color: #E2E8F0;
  }}
  .brand-dot {{
    width: 16px; height: 16px; border-radius: 50%;
    background: {accent1}; box-shadow: 0 0 18px {accent1};
  }}
  .org-logo {{
    width: 44px; height: 44px; border-radius: 10px; object-fit: contain;
    background: #FFFFFF; padding: 4px;
  }}
  .kpi-row {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 18px; }}
  .kpi-tile {{
    background: rgba(15,23,42,0.88); border: 1px solid {accent2}66;
    border-top: 4px solid {accent2}; border-radius: 16px; padding: 18px 22px;
  }}
  .kpi-k {{ font-size: 16px; font-weight: 800; color: {accent2}; letter-spacing: 0.08em; margin-bottom: 6px; }}
  .kpi-v {{ font-size: 26px; font-weight: 800; color: #FFFFFF; line-height: 1.25; }}
  .step-row {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; }}
  .step-chip {{
    display: flex; align-items: center; gap: 12px;
    background: rgba(15,23,42,0.88); border: 1px solid {accent1}55;
    border-radius: 14px; padding: 16px 20px;
  }}
  .step-num {{
    min-width: 42px; height: 42px; border-radius: 10px;
    background: {accent1}; color: #052E16; font-weight: 900; font-size: 20px;
    display: flex; align-items: center; justify-content: center;
  }}
  .step-txt {{ font-size: 21px; font-weight: 700; color: #E2E8F0; line-height: 1.25; }}
  .pills {{ display: flex; gap: 14px; align-items: center; }}
  .pill {{
    padding: 10px 22px; border-radius: 999px; font-size: 22px; font-weight: 700;
    background: rgba(30,41,59,0.9); border: 1px solid rgba(148,163,184,0.3);
  }}
  .badge-perm {{ background: rgba(16,185,129,0.18); border-color: #10B981; color: #6EE7B7; }}
  .badge-warn {{ background: rgba(239,68,68,0.18); border-color: #EF4444; color: #FCA5A5; }}
  .main {{
    position: relative; z-index: 2;
    flex: 1; display: flex; flex-direction: column; justify-content: center; gap: 32px;
    padding: 36px 0;
  }}
  .sec-label {{
    font-size: 24px; font-weight: 700; letter-spacing: 0.1em;
    color: {accent1}; text-transform: uppercase;
  }}
  h1 {{
    font-size: {h1_size}; line-height: 1.12; font-weight: 800;
    color: #FFFFFF; max-width: 96%;
  }}
  .highlight-pill {{
    align-self: flex-start;
    padding: 12px 26px; border-radius: 12px;
    background: {accent2}24; border: 1px solid {accent2};
    color: #BAE6FD; font-size: 28px; font-weight: 700;
  }}
  .card {{
    background: rgba(15, 23, 42, 0.82);
    border: 1px solid rgba(148, 163, 184, 0.22);
    border-left: 6px solid {accent1};
    border-radius: 20px;
    padding: 36px 42px;
    box-shadow: 0 24px 48px rgba(0,0,0,0.45);
  }}
  ul {{ list-style: none; display: flex; flex-direction: column; gap: 22px; }}
  li {{
    display: flex; align-items: flex-start; gap: 18px;
    font-size: {li_size}; line-height: 1.35; color: #E2E8F0; font-weight: 500;
  }}
  .bullet-dot {{
    margin-top: 14px; min-width: 12px; height: 12px; border-radius: 3px;
    background: {accent1};
  }}
  .deg-grid {{
    display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px;
  }}
  .deg-card {{
    padding: 18px 22px; border-radius: 14px;
    display: flex; justify-content: space-between; align-items: center;
    font-size: 24px; font-weight: 700;
    background: rgba(15,23,42,0.85); border: 1px solid rgba(148,163,184,0.25);
  }}
  .pill-yes {{ border-color: #10B981; background: rgba(16,185,129,0.14); }}
  .pill-yes .deg-status {{ color: #34D399; }}
  .pill-no {{ border-color: #EF4444; background: rgba(239,68,68,0.12); }}
  .pill-no .deg-status {{ color: #F87171; }}
  .pill-warn {{ border-color: #F59E0B; background: rgba(245,158,11,0.12); }}
  .pill-warn .deg-status {{ color: #FBBF24; }}
  .verdict-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 24px; }}
  .verdict-box {{
    padding: 26px 30px; border-radius: 18px; background: rgba(15,23,42,0.9);
    border: 2px solid;
  }}
  .v-apply {{ border-color: #10B981; }}
  .v-skip {{ border-color: #EF4444; }}
  .v-title {{ font-size: 24px; font-weight: 800; margin-bottom: 10px; }}
  .v-apply .v-title {{ color: #34D399; }}
  .v-skip .v-title {{ color: #F87171; }}
  .v-text {{ font-size: 26px; line-height: 1.35; color: #E2E8F0; }}
  .footer {{
    position: relative; z-index: 2;
    display: flex; flex-direction: column; gap: 14px;
  }}
  .progress-track {{
    width: 100%; height: 8px; border-radius: 999px; background: rgba(148,163,184,0.2); overflow: hidden;
  }}
  .progress-fill {{ width: {progress_pct}%; height: 100%; background: linear-gradient(90deg, {accent1}, {accent2}); }}
  .foot-meta {{
    display: flex; justify-content: space-between; font-size: 20px; color: #94A3B8;
  }}
</style>
</head>
<body>
  <div class="grid-bg"></div>
  <div class="topbar">
    <div class="brand">{logo_html}<span>CS GOVTECH RADAR</span></div>
    <div class="pills">
      <span class="pill {nature_cls}">{html.escape(job.recruitment_type.upper())}</span>
      <span class="pill">SCENE {scene.scene_id}/{total_scenes}</span>
    </div>
  </div>
  <div class="main">
    <div class="sec-label">{html.escape(scene.section_label)}</div>
    <h1>{html.escape(scene.headline)}</h1>
    {f'<div class="highlight-pill">{html.escape(scene.highlight_badge)}</div>' if scene.highlight_badge else ''}
    {body_widget}
    <div class="card"><ul>{bullets_html}</ul></div>
  </div>
  <div class="footer">
    <div class="progress-track"><div class="progress-fill"></div></div>
    <div class="foot-meta">
      <span>Verified Official Source: {html.escape(job.organization)}</span>
      <span>Verify Official PDF Before Applying</span>
    </div>
  </div>
</body>
</html>"""


async def render_scenes_to_png(
    scenes: list[SceneSpec],
    job: VerifiedJob,
    out_dir: Path,
    is_short: bool = False,
    logo_data_uri: Optional[str] = None,
) -> list[Path]:
    """Render all scene HTML layouts into PNG files via headless Chromium."""
    out_dir.mkdir(parents=True, exist_ok=True)
    if logo_data_uri is None:
        logo_data_uri = await fetch_org_logo_data_uri(job.organization, job.official_url)
    width, height = (1080, 1920) if is_short else (1920, 1080)
    rendered: list[Path] = []

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1)
        page = await context.new_page()

        for scene in scenes:
            html_str = build_scene_html(
                scene,
                job,
                total_scenes=len(scenes),
                is_short=is_short,
                logo_data_uri=logo_data_uri,
            )
            await page.set_content(html_str, wait_until="load")
            png_path = out_dir / f"scene_{scene.scene_id:02d}.png"
            await page.screenshot(path=str(png_path), type="png")
            rendered.append(png_path)

        await browser.close()
    return rendered
