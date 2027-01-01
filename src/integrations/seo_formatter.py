"""YouTube Long-Form & Shorts SEO formatter, real-duration chapters, URL cleaner, and playlist router."""

from __future__ import annotations

import re
from typing import Any

from src.audio.tts_engine import SceneAudioResult
from src.models import SceneSpec, VerifiedJob, VideoPackage

# Fix occasional LLM-glued URLs like "https://dic.gov.in/careersCentre for..."
_GLUED_URL_SUFFIX_RE = re.compile(
    r"(https?://[A-Za-z0-9._~:/?#%@!$&()*+,;=-]+?\.(?:php|html|htm|aspx|jsp|pdf)|"
    r"https?://[A-Za-z0-9._~:/?#%@!$&()*+,;=-]+?/(?:careers|career|jobs|current_jobs))"
    r"(?=[A-Z][a-z])"
)
_BARE_URL_RE = re.compile(r"https?://[^\s<>]+")


def sanitize_url_newlines(text: str) -> str:
    """Prevent words from gluing onto official URLs and strip hallucinated placeholder domains."""
    if not text:
        return ""
    # Strip fake placeholder URLs sometimes invented by LLMs
    cleaned = re.sub(
        r"https?://[^\s<>]*?(?:example\.com|example\.org|yourdomain\.|yourwebsite\.|localhost)[^\s<>]*",
        "",
        text,
        flags=re.IGNORECASE,
    )
    fixed = _GLUED_URL_SUFFIX_RE.sub(r"\1\n", cleaned)
    # Strip trailing punctuation glued onto URLs by prose
    lines = []
    for line in fixed.splitlines():
        clean_line = re.sub(r"(https?://\S+?)[.,;]+(?=\s|$)", r"\1", line.strip())
        if clean_line or (lines and lines[-1] != ""):
            lines.append(clean_line)
    return "\n".join(lines).strip()


def format_chapters_from_audio(scenes: list[SceneSpec], scene_audios: list[SceneAudioResult]) -> str:
    """Build exact MM:SS YouTube Chapters aligned with actual rendered scene durations."""
    if not scenes or len(scenes) != len(scene_audios):
        return ""
    cursor = 0.0
    lines: list[str] = []
    for idx, (scene, audio_meta) in enumerate(zip(scenes, scene_audios)):
        total_sec = 0 if idx == 0 else max(1, int(round(cursor)))
        mins, secs = divmod(total_sec, 60)
        label = re.sub(r"^\d+\s*\|\s*", "", (scene.section_label or scene.headline)).strip()
        lines.append(f"{mins:02d}:{secs:02d} {label[:65]}")
        cursor += audio_meta.duration_sec
    return "\n".join(lines)


def _collapse_spaces(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def _word_safe_trim(text: str, max_len: int) -> str:
    clean = _collapse_spaces(text).strip(" -|:,–—")
    if len(clean) <= max_len:
        return clean
    clipped = clean[:max_len]
    if " " in clipped:
        clipped = clipped.rsplit(" ", 1)[0]
    return clipped.strip(" -|:,–—")


def _clean_short_headline(raw_head: str, fallback_title: str) -> str:
    """Strip noisy scraped phrases ('Apply Online for', 'Walkin: ₹1') so Shorts stay crisp & non-truncated."""
    h = _collapse_spaces(raw_head)
    h = re.sub(r"#Shorts", "", h, flags=re.IGNORECASE)
    h = re.sub(r"\bapply\s+online\s+for\b", "", h, flags=re.IGNORECASE)
    h = re.sub(r"[\-–—:]\s*walk[-\s]?in\s*:\s*₹?\s*\d{1,2}\b", "", h, flags=re.IGNORECASE)
    h = re.sub(r"\bfor\s+\d+\s*$", "", h, flags=re.IGNORECASE)
    h = _collapse_spaces(h).strip(" -|:,–—")
    if not h or len(h) < 4:
        h = _collapse_spaces(fallback_title)
    return h


def pick_search_first_title(job: VerifiedJob, pkg: VideoPackage, max_len: int = 72) -> str:
    """Select the highest-intent search-first title without weak channel-name prefixing or mid-word cuts."""
    candidates = [pkg.recommended_title] + list(pkg.seo_titles or [])
    cleaned_cands: list[str] = []
    for cand in candidates:
        t = re.sub(r"^(?:Lucid\s*Prep|CS\s*GovTech\s*Radar)\s*:\s*", "", _collapse_spaces(cand), flags=re.IGNORECASE).strip()
        if t:
            cleaned_cands.append(t)

    for cand in cleaned_cands:
        if len(cand) <= max_len:
            return cand

    if cleaned_cands:
        trimmed = _word_safe_trim(cleaned_cands[0], max_len)
        if trimmed:
            return trimmed

    org_short = job.organization.split("(")[0].strip()
    fallback = f"{org_short} {job.job_title} | Eligibility & Pay"
    return _word_safe_trim(fallback, max_len)


def _normalize_hashtags(tags: list[str], extra: tuple[str, ...] = ()) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in list(extra) + list(tags or []):
        token = re.sub(r"[^A-Za-z0-9]", "", (raw or "").lstrip("#"))
        if not token:
            continue
        tag = f"#{token}"
        if tag.lower() not in seen:
            seen.add(tag.lower())
            out.append(tag)
        if len(out) >= 6:
            break
    return out


def _clean_tags_list(hashtags: list[str], extra: tuple[str, ...] = ()) -> list[str]:
    tags: list[str] = []
    seen: set[str] = set()
    total_chars = 0
    for raw in list(extra) + list(hashtags or []):
        t = re.sub(r"[^A-Za-z0-9 &+-]", "", (raw or "").lstrip("#")).strip()
        if not t or t.lower() in seen:
            continue
        if total_chars + len(t) + 1 > 440 or len(tags) >= 15:
            break
        seen.add(t.lower())
        tags.append(t)
        total_chars += len(t) + 1
    return tags


def _official_links_block(job: VerifiedJob, cleaned_source: str) -> str:
    """Emit guaranteed newline-clean official portal, PDF, and apply links."""
    if job.job_id.startswith("WEEKLY-"):
        urls: list[str] = []
        seen: set[str] = set()
        for match in _BARE_URL_RE.findall(cleaned_source):
            u = match.rstrip(").,;")
            if u not in seen:
                seen.add(u)
                urls.append(u)
        if urls:
            return "VERIFIED OFFICIAL PORTALS:\n" + "\n".join(f"- {u}" for u in urls)
        return f"Official Portal: {job.official_url}"

    lines = [f"- Official Portal: {job.official_url}"]
    if job.notification_pdf and job.notification_pdf != job.official_url:
        lines.append(f"- Notification PDF: {job.notification_pdf}")
    if job.apply_portal_url and job.apply_portal_url not in (job.official_url, job.notification_pdf):
        lines.append(f"- Apply Online: {job.apply_portal_url}")
    return "VERIFIED OFFICIAL LINKS:\n" + "\n".join(lines)


def build_seo_long_metadata(
    job: VerifiedJob,
    pkg: VideoPackage,
    scene_audios: list[SceneAudioResult],
) -> dict[str, Any]:
    """Build complete Long-Form SEO title, structured description + chapters + hashtags, and comment."""
    title = pick_search_first_title(job, pkg, max_len=72)
    clean_desc = sanitize_url_newlines(pkg.description)
    # Remove trailing raw hashtag blocks from LLM body so bottom hashtags appear cleanly once
    clean_desc = re.sub(r"(?:\s*#[A-Za-z0-9_]+)+\s*$", "", clean_desc).strip()

    chapters = format_chapters_from_audio(pkg.long_scenes, scene_audios)
    links_block = _official_links_block(job, clean_desc)
    hashtags = _normalize_hashtags(
        pkg.hashtags,
        extra=("CSGovtJobs", "BTechCSE", "MCAJobs", "LucidPrep"),
    )
    bottom_hashtags = " ".join(hashtags[:5])

    sections = [
        clean_desc,
        f"CHAPTERS:\n{chapters}" if chapters else "",
        links_block,
        "Verify exact eligibility & latest corrigenda on the official portal before paying fees.",
        bottom_hashtags,
    ]
    full_description = "\n\n".join(s for s in sections if s)[:4900]

    pinned_clean = sanitize_url_newlines(pkg.pinned_comment)
    pinned_clean = re.sub(r"(?:\s*#[A-Za-z0-9_]+)+\s*$", "", pinned_clean).strip()
    poll = (
        "Which option matches you? Reply below so we prioritize matching alerts:\n"
        "1) BTech CS / IT\n"
        "2) MCA / MSc CS\n"
        "3) BCA / BSc CS / Diploma\n"
        "4) Looking for No-GATE Permanent Govt Jobs"
    )
    full_comment = f"{pinned_clean}\n\n{links_block}\n\n{poll}".strip()[:9000]

    tags = _clean_tags_list(
        hashtags,
        extra=(job.organization.split("(")[0].strip(), job.job_title, "CS Govt Jobs", "IT Govt Jobs", "BTech CSE", "MCA Govt Jobs"),
    )
    return {
        "title": title,
        "description": full_description,
        "tags": tags,
        "pinned_comment": full_comment,
    }


def _short_org_label(org_name: str) -> str:
    """Prefer crisp org acronym inside parens (e.g. 'C-DOT') so Short titles never truncate keywords."""
    paren = re.search(r"\(([A-Za-z0-9-]{2,12})\)", org_name or "")
    if paren:
        return paren.group(1).strip()
    return (org_name or "").split("(")[0].strip()


def build_seo_short_metadata(
    job: VerifiedJob,
    pkg: VideoPackage,
    long_url: str = "",
) -> dict[str, Any]:
    """Build Short-specific punchy title, Long-Form funnel description, and engagement comment."""
    org_short = _short_org_label(job.organization)
    full_org = job.organization.split("(")[0].strip()
    raw_head = _clean_short_headline(
        pkg.short_scenes[0].headline if pkg.short_scenes else job.job_title,
        fallback_title=job.job_title,
    )
    head_low = raw_head.lower()
    is_synthetic_brand = org_short.lower().startswith(("lucidprep", "cs govtech")) or full_org.lower().startswith(("lucidprep", "cs govtech"))
    known_other_org = any(k in head_low for k in ("cdac", "c-dac", "isro", "drdo", "nic", "nielit", "bhel", "bel", "iit", "nit", "ibps", "sbi", "nfsu", "aiims"))
    if is_synthetic_brand or org_short.lower() in head_low or full_org.lower() in head_low or known_other_org:
        core = raw_head
    else:
        core = f"{org_short}: {raw_head}"
    core = _word_safe_trim(core, 56)
    short_title = f"{core} #Shorts"

    long_title = pick_search_first_title(job, pkg, max_len=65)
    bridge = (
        f"Watch Full Syllabus & Eligibility Breakdown: {long_url}\n"
        f"On Mobile? Tap Related Video or Search: {long_title}\n\n"
        if long_url
        else f"Search Channel for Full Syllabus Breakdown: {long_title}\n\n"
    )
    summary = (pkg.short_scenes[0].narration if pkg.short_scenes else pkg.description[:180]).strip()
    links_block = _official_links_block(job, sanitize_url_newlines(pkg.description))
    hashtags = _normalize_hashtags(pkg.hashtags, extra=("Shorts", "CSGovtJobs", "ITJobs", "BTechCSE"))

    description = (
        f"{bridge}{summary}\n\n{links_block}\n\n{' '.join(hashtags[:5])}"
    )[:4900]

    comment = (
        f"{f'Full Syllabus & Cutoff Breakdown: {long_url} (Search: {long_title})' + chr(10) + chr(10) if long_url else ''}"
        f"{links_block}\n\n"
        f"Comment your degree (BTech / MCA / BCA / BSc) for matching CS alerts!"
    )[:9000]

    tags = _clean_tags_list(hashtags, extra=("Shorts", org_short, job.job_title, "CS Govt Jobs"))
    return {
        "title": short_title,
        "description": description,
        "tags": tags,
        "pinned_comment": comment,
    }


def pick_playlist_title(job: VerifiedJob, is_short: bool = False) -> str:
    """Route uploaded video cleanly to the matching channel playlist for session growth."""
    if is_short:
        return "Quick CS & IT Govt Job Alerts (#Shorts)"
    if job.job_id.startswith("WEEKLY-"):
        return "Sunday Weekly CS Recruitment Radar"
    if job.org_category in ("Core Evergreen", "CS Jobs vs Private", "Prep & Traps", "State PSC & Teaching", "GovTech Future") or job.job_id.startswith("EG-"):
        return "CS Govt Career Roadmaps & Eligibility Guides"
    return "Permanent & Core CS/IT Govt Recruitments"
