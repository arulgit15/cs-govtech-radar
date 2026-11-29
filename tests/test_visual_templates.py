"""Tests for deterministic video package, scene HTML, and 3-archetype thumbnail HTML."""

from src.ai.gemini_pipeline import build_deterministic_video_package
from src.models import DegreeMatrix, VerifiedJob
from src.thumbnails.generate_thumbnails import _default_variants, build_thumbnail_html
from src.video.scene_renderer import build_scene_html


def _sample_job() -> VerifiedJob:
    return VerifiedJob(
        job_id="TEST-ISRO-01",
        organization="ISRO ICRB",
        org_category="Space Organizations",
        job_title="Scientist/Engineer SC (Computer Science)",
        recruitment_type="Permanent",
        advt_number="ISRO:ICRB:01:2026",
        official_url="https://www.isro.gov.in/Careers.html",
        notification_pdf="https://www.isro.gov.in/advt.pdf",
        vacancy_count="65",
        degree_matrix=DegreeMatrix(btech_cse="Yes", btech_it="Yes", mca="No", bca="No"),
        fresher_eligible=True,
        salary="Pay Level-10",
        deadline="2026-12-25",
        gate_required=False,
        source_confidence_score=100,
    )


def test_deterministic_package_and_scene_html():
    job = _sample_job()
    pkg = build_deterministic_video_package(job)
    assert len(pkg.long_scenes) >= 5
    assert len(pkg.short_scenes) >= 2
    html_out = build_scene_html(pkg.long_scenes[2], job, total_scenes=len(pkg.long_scenes))
    assert "CS GOVTECH RADAR" in html_out
    assert "BTech CSE" in html_out


def test_three_unique_thumbnail_archetypes_generated():
    job = _sample_job()
    variants = _default_variants(job)
    assert len(variants) == 3
    assert len({v.archetype for v in variants}) == 3
    for v in variants:
        thumb_html = build_thumbnail_html(v, job, logo_data_uri="data:image/png;base64,iVBORw0KGgo=")
        assert "width: 1280px; height: 720px;" in thumb_html
        assert "CS GOVTECH RADAR" in thumb_html
        assert "data:image/png;base64," in thumb_html
