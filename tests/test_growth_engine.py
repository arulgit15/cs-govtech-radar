"""Tests for Master Prompt 100-point QC Gate, Short title sanitizer, and Analytics Learning."""

from __future__ import annotations

from src.growth.analytics_learner import analyze_videos, classify_video_format
from src.growth.qc_engine import build_growth_engine_report, evaluate_video_qc
from src.integrations.seo_formatter import build_seo_short_metadata
from src.models import DegreeMatrix, SceneSpec, ThumbnailConceptItem, VerifiedJob, VideoPackage


def _strong_job() -> VerifiedJob:
    return VerifiedJob(
        job_id="BEL-2026-CS",
        organization="Bharat Electronics Limited (BEL)",
        org_category="Miniratna & Specialized PSUs",
        job_title="Trainee Engineer (CS/IT)",
        has_cs_it_post=True,
        role_track="IT_Software",
        recruitment_type="Permanent",
        advt_number="BEL/CS/2026/01",
        official_url="https://bel-india.in/careers/",
        notification_pdf="https://bel-india.in/advt.pdf",
        vacancy_count="85",
        salary="Pay Level-7",
        deadline="2027-01-15",
        fresher_eligible=True,
        gate_required=False,
        opportunity_score=88,
        source_confidence_score=95,
        degree_matrix=DegreeMatrix(btech_cse="Yes", btech_it="Yes", mca="Yes"),
    )


def _strong_pkg(job_id: str = "BEL-2026-CS") -> VideoPackage:
    body = " ".join(["Verified official CS government job breakdown with eligibility, pay scale, syllabus, selection stages, age rules, and form checklist."] * 7)
    scenes = [
        SceneSpec(
            scene_id=i,
            section_label=f"Section {i}",
            visual_type="HOOK" if i == 1 else "VACANCY",
            headline=f"BEL Trainee Engineer Point {i}",
            narration=(
                "BEL just released 85 permanent CS and IT Trainee Engineer vacancies with zero GATE required for freshers! " + body
                if i == 1
                else body + (" Comment your degree and subscribe for verified alerts." if i == 7 else "")
            ),
            bullets=["Official clause verified"],
        )
        for i in range(1, 8)
    ]
    short_scenes = [
        SceneSpec(
            scene_id=1,
            section_label="HOOK",
            visual_type="SHORT_CARD",
            headline="85 CS Posts No GATE",
            narration="85 permanent CS Trainee Engineer posts at BEL with zero GATE score required! Check our full video now.",
        ),
        SceneSpec(
            scene_id=2,
            section_label="CTA",
            visual_type="OUTRO_CTA",
            headline="Apply Before Deadline",
            narration="BTech CS, IT, and MCA eligible. Comment your degree below and subscribe for daily verified CS govt alerts!",
        ),
    ]
    return VideoPackage(
        job_id=job_id,
        seo_titles=[
            "BEL Recruitment 2026 | Trainee Engineer CS | No GATE",
            "BEL Trainee Engineer CS Eligibility, Salary & Dates",
            "85 BEL CS Posts Without GATE: Complete Breakdown",
        ],
        recommended_title="BEL Recruitment 2026 | Trainee Engineer CS | No GATE",
        description="Official notification breakdown.\n\nhttps://bel-india.in/careers/",
        chapters=["00:00 Hook"],
        hashtags=["#CSGovtJobs", "#BEL", "#BTechCSE"],
        pinned_comment="Official Portal:\nhttps://bel-india.in/careers/",
        community_post="Applying to BEL?",
        long_scenes=scenes,
        short_scenes=short_scenes,
        thumbnail_concepts=[
            ThumbnailConceptItem(archetype="HERO_STAMP", hero_text="BEL 85 CS POSTS", sub_badge="NO GATE"),
            ThumbnailConceptItem(archetype="DEGREE_MATRIX", hero_text="BTECH MCA ELIGIBLE", sub_badge="LEVEL-7"),
            ThumbnailConceptItem(archetype="CLAUSE_ZOOM", hero_text="READ THIS CLAUSE", sub_badge="OFFICIAL PDF"),
        ],
    )


def test_qc_gate_approves_strong_verified_package():
    job = _strong_job()
    pkg = _strong_pkg(job.job_id)
    seo = {
        "title": "BEL Recruitment 2026 | Trainee Engineer CS | No GATE",
        "description": pkg.description,
        "pinned_comment": pkg.pinned_comment,
        "tags": ["BEL", "CS Govt Jobs"],
        "playlist": "Permanent & Core CS/IT Govt Recruitments",
    }
    report = build_growth_engine_report(job, pkg, seo, is_short=False, min_score=80)
    assert report.decision == "PUBLISH"
    assert report.quality_score.total >= 80
    assert report.quality_score.critical_checks_passed is True
    assert report.verification_status == "VERIFIED"
    assert len(report.title_variations) == 3
    assert len(report.thumbnail_concepts) == 3


def test_qc_gate_rejects_unverified_placeholder_and_truncated_short():
    bad_job = _strong_job().model_copy(update={"source_confidence_score": 40})
    pkg = _strong_pkg(bad_job.job_id)
    seo = {
        "title": "AIIMS Gorakhpur Recruitment 2026 Apply Online for 4 Projec #Shorts",
        "description": "Fake link https://example.com/job",
        "pinned_comment": "",
    }
    qc = evaluate_video_qc(bad_job, pkg, seo, is_short=True, min_score=80)
    assert qc.critical_checks_passed is False
    assert qc.decision in ("REJECT", "MANUAL_REVIEW")
    assert qc.total < 80


def test_short_title_sanitizer_prevents_midword_truncation_and_wrong_prefix():
    job = _strong_job().model_copy(update={"organization": "Centre for Development of Telematics (C-DOT)", "job_title": "Project Engineer"})
    pkg = _strong_pkg(job.job_id)
    pkg.short_scenes[0].headline = "NIT Calicut Recruitment 2026 – Apply Online for Junior Research Fellow"
    meta = build_seo_short_metadata(job, pkg)
    assert meta["title"].endswith("#Shorts")
    assert "  " not in meta["title"]
    assert "Apply Online for" not in meta["title"]
    assert not meta["title"].startswith("C-DOT: NIT")
    assert "Resea #Shorts" not in meta["title"]


def test_analytics_learner_does_not_fabricate_studio_metrics_and_guards_small_samples():
    sample = [
        {"title": "NFSU Dharwad Recruitment 2026 Assistant Professor CS | No GATE", "views": 359, "likes": 1, "comments": 1, "duration_sec": 652, "published": "2026-12-15"},
        {"title": "BEL Recruitment 2026 Trainee Engineer CS | No GATE", "views": 225, "likes": 1, "comments": 1, "duration_sec": 559, "published": "2026-12-14"},
        {"title": "ICAR T4 IT DBMS #1 | Keys", "views": 6, "likes": 0, "comments": 1, "duration_sec": 950, "published": "2026-12-11"},
    ]
    assert classify_video_format(sample[2]["title"], 950) == "exam_prep_icar_class"
    rep = analyze_videos(sample)
    assert rep["insufficient_data_warning"] is True
    assert rep["studio_only_metrics"]["impressions"] is None
    assert rep["studio_only_metrics"]["ctr_pct"] is None
    assert rep["studio_only_metrics"]["data_status"] == "UNAVAILABLE_REQUIRES_STUDIO_CSV_OR_YT_ANALYTICS_SCOPE"
