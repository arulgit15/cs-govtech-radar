"""Strict Pydantic models for verified recruitments, evergreen content, and pipeline assets."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


RecruitmentType = Literal[
    "Permanent",
    "Probation-Perm",
    "Contract",
    "Project",
    "Deputation",
    "Apprenticeship",
    "Unknown",
]

RoleTrack = Literal[
    "IT_Software",
    "Teaching_Faculty",
    "Research_JRF",
    "Data_AI_Cyber",
    "Hybrid_CS",
    "Non_CS",
]


class DegreeMatrix(BaseModel):
    """Exact degree-by-degree eligibility extracted strictly from official source."""

    btech_cse: Literal["Yes", "No", "Unclear"] = "Unclear"
    btech_it: Literal["Yes", "No", "Unclear"] = "Unclear"
    btech_ai_ds: Literal["Yes", "No", "Unclear"] = "Unclear"
    ece_eee: Literal["Yes", "No", "Unclear"] = "Unclear"
    mca: Literal["Yes", "No", "Unclear"] = "Unclear"
    msc_cs_it: Literal["Yes", "No", "Unclear"] = "Unclear"
    bca: Literal["Yes", "No", "Unclear"] = "Unclear"
    bsc_cs_it: Literal["Yes", "No", "Unclear"] = "Unclear"
    diploma_cs: Literal["Yes", "No", "Unclear"] = "Unclear"
    equivalence_quote: str = ""
    min_percentage: str = "Not Specified"


class VerifiedJob(BaseModel):
    """Canonical record stored in Jobs_Master after official extraction."""

    job_id: str
    organization: str
    org_category: str
    job_title: str
    has_cs_it_post: bool = True
    role_track: RoleTrack = "IT_Software"
    recruitment_type: RecruitmentType = "Unknown"
    advt_number: str = "Not Disclosed"
    official_url: str
    notification_pdf: str = ""
    pdf_sha256: str = ""
    notification_date: str = ""
    last_verified_date: str = ""
    vacancy_count: str = "Not Disclosed"
    vacancy_split: str = "Not Disclosed"
    location: str = "Across India / As per posting"
    degree_matrix: DegreeMatrix = Field(default_factory=DegreeMatrix)
    experience_requirements: str = "Check official PDF"
    fresher_eligible: bool = False
    age_limit: str = "Check official PDF"
    salary: str = "Not Disclosed"
    estimated_inhand: str = "Depends on posting city / allowances"
    selection_process: str = "Check official PDF"
    syllabus_highlight: str = "Core CS/IT + Aptitude (verify PDF)"
    application_fee: str = "Check official PDF"
    start_date: str = ""
    deadline: str = ""
    gate_required: bool = False
    apply_portal_url: str = ""
    conflicts_or_warnings: list[str] = Field(default_factory=list)
    verdict_apply_if: str = ""
    verdict_skip_if: str = ""
    source_confidence_score: int = 0
    cs_relevance_score: float = 0.0
    opportunity_score: int = 0
    video_priority: str = "Skip"


class SceneSpec(BaseModel):
    """Single visual + narration scene for the 16:9 or 9:16 video renderer."""

    scene_id: int
    section_label: str
    visual_type: Literal[
        "HOOK",
        "VACANCY",
        "DEGREE_MATRIX",
        "SALARY",
        "SELECTION",
        "WARNING_VERDICT",
        "SHORT_CARD",
        "OUTRO_CTA",
    ]
    headline: str
    narration: str
    bullets: list[str] = Field(default_factory=list)
    highlight_badge: str = ""


class ThumbnailConceptItem(BaseModel):
    """Typed thumbnail concept entry (Gemini Developer API forbids untyped dict schemas)."""

    archetype: str
    hero_text: str
    sub_badge: str


class VideoPackage(BaseModel):
    """Complete 12-asset output generated from one VerifiedJob or EvergreenTopic."""

    job_id: str
    seo_titles: list[str]
    recommended_title: str
    description: str
    chapters: list[str]
    hashtags: list[str]
    pinned_comment: str
    community_post: str
    long_scenes: list[SceneSpec]
    short_scenes: list[SceneSpec]
    thumbnail_concepts: list[ThumbnailConceptItem]
