"""Tests for deterministic video package, scene HTML, and 3-archetype thumbnail HTML."""

from src.ai.gemini_pipeline import build_deterministic_video_package
from src.audio.tts_engine import SceneAudioResult
from src.integrations.seo_formatter import (
    build_seo_long_metadata,
    build_seo_short_metadata,
    format_chapters_from_audio,
    pick_playlist_title,
    sanitize_url_newlines,
)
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
    hook_html = build_scene_html(
        pkg.long_scenes[0], job, total_scenes=len(pkg.long_scenes), logo_data_uri="data:image/png;base64,ABC"
    )
    assert "kpi-tile" in hook_html
    assert 'class="org-logo" src="data:image/png;base64,ABC"' in hook_html
    html_out = build_scene_html(pkg.long_scenes[2], job, total_scenes=len(pkg.long_scenes))
    assert "CS GOVTECH RADAR" in html_out
    assert "BTech CSE" in html_out
    short_html = build_scene_html(pkg.short_scenes[0], job, total_scenes=len(pkg.short_scenes), is_short=True)
    assert "110px 140px 380px 56px" in short_html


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


def test_seo_formatter_chapters_urls_and_shorts_bridge(tmp_path):
    job = _sample_job()
    pkg = build_deterministic_video_package(job)
    pkg.recommended_title = "CS GovTech Radar: ISRO Scientist CS Recruitment 2026 Permanent Level-10 Guide"
    pkg.description = "Summary line. Portal: https://www.isro.gov.in/Careers.htmlOfficial PDF: https://www.isro.gov.in/advt.pdf"
    pkg.pinned_comment = "Apply: https://dic.gov.in/careersCentre for Dev"

    fixed_url_text = sanitize_url_newlines(pkg.pinned_comment)
    assert "https://dic.gov.in/careers\nCentre" in fixed_url_text

    auds = [
        SceneAudioResult(scene_id=s.scene_id, wav_path=tmp_path / f"s{s.scene_id}.wav", duration_sec=20.0, subtitle_text="x")
        for s in pkg.long_scenes
    ]
    chapters = format_chapters_from_audio(pkg.long_scenes, auds)
    assert chapters.startswith("00:00 ")
    assert "00:20 " in chapters

    long_meta = build_seo_long_metadata(job, pkg, auds)
    assert not long_meta["title"].startswith("CS GovTech Radar:")
    assert len(long_meta["title"]) <= 72
    assert "CHAPTERS:\n00:00 " in long_meta["description"]
    assert "#" in long_meta["description"].splitlines()[-1]

    short_meta = build_seo_short_metadata(job, pkg, long_url="https://youtu.be/sr-CCMne0Bc")
    assert short_meta["title"].endswith("#Shorts")
    assert "https://youtu.be/sr-CCMne0Bc" in short_meta["description"]
    assert pick_playlist_title(job, is_short=False) == "Permanent & Core CS/IT Govt Recruitments"
    assert pick_playlist_title(job, is_short=True) == "Quick CS & IT Govt Job Alerts (#Shorts)"
