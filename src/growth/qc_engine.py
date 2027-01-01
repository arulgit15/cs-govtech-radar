"""Master Prompt Section 9 & 12: 100-point QC Gate + Structured Stage-by-Stage JSON Report."""

from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from src.models import VerifiedJob, VideoPackage

ContentFormat = Literal[
    "recruitment_video",
    "youtube_short",
    "career_guidance",
    "compilation",
    "exam_prep",
]

Decision = Literal["PUBLISH", "REJECT", "MANUAL_REVIEW"]

_SLOW_INTRO_RE = re.compile(
    r"^\s*(welcome\s+to|hello\s+(?:everyone|friends|guys|students)|hi\s+(?:everyone|friends|guys)|hey\s+(?:everyone|friends|guys)|in\s+this\s+video\s+we\s+will)",
    re.IGNORECASE,
)
_TRUNCATED_TAIL_RE = re.compile(
    r"\b(?:resea|projec|engin|asso|notif|recruit|eligib|appli|scien|techn|assis|depar|offic|progr|devel|manag|₹\d)\s*#shorts$",
    re.IGNORECASE,
)
_FAKE_URL_RE = re.compile(r"(example\.com|example\.org|yourdomain\.|yourwebsite\.|localhost)", re.IGNORECASE)


class QCScoreBreakdown(BaseModel):
    """Exact 100-point Quality Control rubric from the Master Prompt."""

    accuracy: int = Field(ge=0, le=25)
    topic_relevance: int = Field(ge=0, le=20)
    title_and_thumbnail: int = Field(ge=0, le=20)
    opening_hook: int = Field(ge=0, le=15)
    viewer_value_and_retention: int = Field(ge=0, le=20)
    total: int = Field(ge=0, le=100)
    critical_checks_passed: bool
    issues: list[str] = Field(default_factory=list)
    decision: Decision


class GrowthEngineReport(BaseModel):
    """Structured JSON covering every pipeline stage (Master Prompt Section 12)."""

    generated_at: str
    job_id: str
    research_findings: dict[str, Any]
    source_urls: list[str]
    verification_status: Literal["VERIFIED", "UNVERIFIED_FLAGGED", "EXPIRED_OR_DUPLICATE"]
    topic_score: int
    selected_content_format: ContentFormat
    title_variations: list[str]
    selected_title: str
    thumbnail_concepts: list[dict[str, str]]
    complete_script: list[dict[str, Any]]
    voiceover_text: str
    video_scene_instructions: list[dict[str, Any]]
    seo_metadata: dict[str, Any]
    quality_score: QCScoreBreakdown
    decision: Decision
    manual_review_reason: str = ""


def infer_content_format(job: VerifiedJob, is_short_only: bool = False) -> ContentFormat:
    """Select the best content format for a verified opportunity."""
    if is_short_only:
        return "youtube_short"
    jid = (job.job_id or "").upper()
    if jid.startswith(("WEEKLY-", "TOP-")):
        return "compilation"
    if jid.startswith("EG-"):
        return "career_guidance"
    if jid.startswith("ICAR-"):
        return "exam_prep"
    return "recruitment_video"


def _clean_word_count(text: str) -> int:
    return len([w for w in re.split(r"\s+", (text or "").strip()) if w])


def evaluate_video_qc(
    job: VerifiedJob,
    pkg: VideoPackage,
    seo_meta: dict[str, Any],
    is_short: bool = False,
    min_score: int = 80,
) -> QCScoreBreakdown:
    """Score a generated video package out of 100 and enforce the >= 80 publish gate."""
    issues: list[str] = []
    critical_ok = True

    # 1. Accuracy (25 pts)
    accuracy = 0
    is_synthetic = job.job_id.startswith(("WEEKLY-", "TOP-", "EG-", "ICAR-"))
    if is_synthetic:
        accuracy += 15 if job.official_url.startswith("https://") else 0
    else:
        conf = int(job.source_confidence_score or 0)
        if conf >= 90:
            accuracy += 15
        elif conf >= 75:
            accuracy += 12
        else:
            critical_ok = False
            issues.append(f"CRITICAL: source_confidence_score={conf} (<75)")

    if job.official_url and not _FAKE_URL_RE.search(job.official_url):
        accuracy += 5
    else:
        critical_ok = False
        issues.append("CRITICAL: missing or placeholder official_url")

    desc_text = str(seo_meta.get("description", ""))
    if _FAKE_URL_RE.search(desc_text) or _FAKE_URL_RE.search(str(seo_meta.get("pinned_comment", ""))):
        critical_ok = False
        issues.append("CRITICAL: fake/placeholder URL detected in SEO metadata")
    else:
        accuracy += 5

    # Reject completely empty/unverified non-synthetic role info
    if not is_synthetic and (not job.has_cs_it_post or job.role_track == "Non_CS"):
        critical_ok = False
        accuracy = 0
        issues.append("CRITICAL: Non-CS role cannot be published")

    # 2. Topic Relevance (20 pts)
    opp = int(job.opportunity_score or 0)
    if is_synthetic:
        relevance = 18
    elif opp >= 75:
        relevance = 20
    elif opp >= 60:
        relevance = 17
    elif opp >= 50:
        relevance = 13
    else:
        relevance = 8
        issues.append(f"Low topic opportunity score ({opp}/100)")

    # 3. Title & Thumbnail (20 pts)
    title_thumb = 0
    title = str(seo_meta.get("title", "")).strip()
    if title and not title.lower().startswith(("lucidprep:", "cs govtech radar:")) and "  " not in title:
        title_thumb += 6
    else:
        issues.append(f"Title formatting flaw: {title!r}")

    if is_short:
        if len(title) <= 68 and title.endswith("#Shorts") and not _TRUNCATED_TAIL_RE.search(title):
            title_thumb += 6
        else:
            critical_ok = False
            issues.append(f"CRITICAL: Short title truncated or malformed: {title!r}")
    else:
        if 28 <= len(title) <= 100 and not title.endswith("...") and not title.endswith("–"):
            title_thumb += 6
        else:
            issues.append(f"Long title length/ending suboptimal ({len(title)} chars): {title!r}")

    concepts = list(pkg.thumbnail_concepts or [])
    if len(concepts) >= 3 and len({c.archetype for c in concepts}) >= 2:
        word_counts = [_clean_word_count(c.hero_text) for c in concepts[:3]]
        if all(1 <= wc <= 6 for wc in word_counts):
            title_thumb += 8
        else:
            title_thumb += 5
            issues.append(f"Thumbnail hero word count outside crisp 3-5 word target: {word_counts}")
    elif is_short:
        title_thumb += 6  # Shorts rely on feed frame rather than custom 3-concept thumbs
    else:
        title_thumb += 3
        issues.append("Fewer than 3 distinct thumbnail concepts")

    # 4. Opening Hook (15 pts)
    scenes = pkg.short_scenes if is_short else pkg.long_scenes
    hook_score = 0
    if scenes:
        first_narr = (scenes[0].narration or "").strip()
        first_words = _clean_word_count(first_narr)
        if first_narr and not _SLOW_INTRO_RE.search(first_narr):
            hook_score += 9
        else:
            issues.append(f"Opening hook starts with slow intro phrase: {first_narr[:45]!r}")
        if is_short and 6 <= first_words <= 35:
            hook_score += 6
        elif not is_short and first_words >= 20:
            hook_score += 6
        else:
            hook_score += 3
            issues.append(f"Opening hook word count weak ({first_words} words)")
    else:
        critical_ok = False
        issues.append("CRITICAL: zero scenes generated")

    # 5. Viewer Value & Retention (20 pts)
    value_score = 0
    if is_short:
        total_words = sum(_clean_word_count(s.narration) for s in scenes)
        if len(scenes) >= 2 and 40 <= total_words <= 150:
            value_score += 12
        else:
            value_score += 7
            issues.append(f"Short pacing outside 30-45s ideal ({total_words} words across {len(scenes)} scenes)")
        full_narr_low = " ".join(s.narration for s in scenes).lower()
        if any(k in full_narr_low for k in ("comment", "subscribe", "check", "channel", "link", "search")):
            value_score += 8
        else:
            value_score += 3
            issues.append("Short missing clear CTA")
    else:
        total_words = sum(_clean_word_count(s.narration) for s in scenes)
        if len(scenes) >= 7 and total_words >= 550:
            value_score += 10
        elif len(scenes) >= 5 and total_words >= 300:
            value_score += 7
            issues.append(f"Long script thinner than target depth ({len(scenes)} scenes, {total_words} words)")
        else:
            value_score += 3
            issues.append(f"Long script too thin ({len(scenes)} scenes, {total_words} words)")

        full_narr_low = " ".join(s.narration for s in scenes).lower()
        has_cta = "subscribe" in full_narr_low or "comment" in full_narr_low
        has_links = "https://" in desc_text and bool(seo_meta.get("pinned_comment"))
        if has_cta:
            value_score += 5
        else:
            issues.append("Long script missing meaningful subscribe/comment CTA")
        if has_links:
            value_score += 5
        else:
            issues.append("Missing official URLs or pinned comment")

    total = accuracy + relevance + title_thumb + hook_score + value_score
    if not critical_ok:
        decision: Decision = "REJECT" if ("Non-CS" in " ".join(issues) or "placeholder" in " ".join(issues)) else "MANUAL_REVIEW"
    elif total >= min_score:
        decision = "PUBLISH"
    else:
        decision = "MANUAL_REVIEW"

    return QCScoreBreakdown(
        accuracy=accuracy,
        topic_relevance=relevance,
        title_and_thumbnail=title_thumb,
        opening_hook=hook_score,
        viewer_value_and_retention=value_score,
        total=total,
        critical_checks_passed=critical_ok,
        issues=issues,
        decision=decision,
    )


def build_growth_engine_report(
    job: VerifiedJob,
    pkg: VideoPackage,
    seo_meta: dict[str, Any],
    is_short: bool = False,
    min_score: int = 80,
) -> GrowthEngineReport:
    """Emit complete Master Prompt Section 12 structured JSON record for one video."""
    scenes = pkg.short_scenes if is_short else pkg.long_scenes
    qc = evaluate_video_qc(job, pkg, seo_meta, is_short=is_short, min_score=min_score)
    urls = [u for u in (job.official_url, job.notification_pdf, job.apply_portal_url) if u]
    # Deduplicate preserving order
    unique_urls = list(dict.fromkeys(urls))

    if qc.critical_checks_passed and (job.source_confidence_score >= 75 or job.job_id.startswith(("WEEKLY-", "TOP-", "EG-", "ICAR-"))):
        ver_status = "VERIFIED"
    elif "Non-CS" in " ".join(qc.issues):
        ver_status = "EXPIRED_OR_DUPLICATE"
    else:
        ver_status = "UNVERIFIED_FLAGGED"

    title_vars = [t for t in (pkg.seo_titles or [pkg.recommended_title]) if t][:3]
    if len(title_vars) < 3 and seo_meta.get("title"):
        title_vars.append(str(seo_meta["title"]))

    thumbs = [
        {"archetype": c.archetype, "hero_text": c.hero_text, "sub_badge": c.sub_badge}
        for c in (pkg.thumbnail_concepts or [])[:3]
    ]

    return GrowthEngineReport(
        generated_at=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        job_id=job.job_id,
        research_findings={
            "organization": job.organization,
            "job_title": job.job_title,
            "role_track": job.role_track,
            "recruitment_type": job.recruitment_type,
            "vacancy_count": job.vacancy_count,
            "salary": job.salary,
            "age_limit": job.age_limit,
            "deadline": job.deadline,
            "fresher_eligible": job.fresher_eligible,
            "gate_required": job.gate_required,
            "degree_matrix": job.degree_matrix.model_dump(),
            "conflicts_or_warnings": job.conflicts_or_warnings,
            "source_confidence_score": job.source_confidence_score,
        },
        source_urls=unique_urls,
        verification_status=ver_status,  # type: ignore[arg-type]
        topic_score=int(job.opportunity_score or 0),
        selected_content_format=infer_content_format(job, is_short_only=is_short),
        title_variations=title_vars,
        selected_title=str(seo_meta.get("title", pkg.recommended_title)),
        thumbnail_concepts=thumbs,
        complete_script=[s.model_dump() for s in scenes],
        voiceover_text="\n\n".join(s.narration for s in scenes if s.narration),
        video_scene_instructions=[
            {
                "scene_id": s.scene_id,
                "section_label": s.section_label,
                "visual_type": s.visual_type,
                "headline": s.headline,
                "bullets": s.bullets,
                "highlight_badge": s.highlight_badge,
            }
            for s in scenes
        ],
        seo_metadata={
            "title": seo_meta.get("title", ""),
            "description": seo_meta.get("description", ""),
            "keywords": seo_meta.get("tags", []),
            "hashtags": pkg.hashtags,
            "playlist": seo_meta.get("playlist", ""),
            "pinned_comment": seo_meta.get("pinned_comment", ""),
        },
        quality_score=qc,
        decision=qc.decision,
        manual_review_reason="; ".join(qc.issues) if qc.decision != "PUBLISH" else "",
    )
