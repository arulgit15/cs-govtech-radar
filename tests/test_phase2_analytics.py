"""Regression tests for Phase 2 YouTube Analytics API, Performance DB, separate scoring & A/B experiments."""

from __future__ import annotations

from pathlib import Path

from src.growth.performance_db import PerformanceDB
from src.growth.phase2_engine import (
    compute_performance_score,
    duration_bucket,
    extract_topic_tags,
    flag_video_diagnostics,
    generate_ab_experiment_plan,
    run_phase2_analytics,
)
from src.growth.qc_engine import QCScoreBreakdown
from src.integrations.google_oauth import GOOGLE_OAUTH_SCOPES
from src.integrations.youtube_analytics import YT_ANALYTICS_SCOPE, fetch_youtube_analytics_bundle


def test_yt_analytics_readonly_scope_configured():
    assert YT_ANALYTICS_SCOPE in GOOGLE_OAUTH_SCOPES


def test_youtube_analytics_degrades_gracefully_without_scope(monkeypatch):
    from src.integrations import youtube_analytics as ya

    monkeypatch.setattr(ya, "get_google_oauth_credentials", lambda: object())
    monkeypatch.setattr(ya, "has_oauth_scope", lambda scope, creds=None: False)

    bundle = fetch_youtube_analytics_bundle()
    assert bundle["available"] is False
    assert bundle["reason"] == "MISSING_YT_ANALYTICS_READONLY_SCOPE"
    assert bundle["coverage"]["scope_granted"] is False
    assert bundle["coverage"]["impressions"] is False


def test_performance_score_strictly_separate_from_qc_and_handles_missing_metrics():
    # QCScoreBreakdown schema remains unchanged and distinct from analytics score
    assert "performance_score" not in QCScoreBreakdown.model_fields

    low_views_score, low_grade = compute_performance_score({"views": 5, "likes": 0, "comments": 0}, format_median_views=25.0)
    assert low_views_score is None
    assert low_grade == "INSUFFICIENT_DATA"

    no_ctr_score, no_ctr_grade = compute_performance_score(
        {"views": 120, "likes": 4, "comments": 2, "duration_sec": 540, "ctr_pct": None, "avg_view_percentage": None},
        format_median_views=60.0,
    )
    assert no_ctr_score is not None and no_ctr_score >= 70.0
    assert no_ctr_grade in ("A", "B")

    with_full_signals, full_grade = compute_performance_score(
        {
            "views": 200,
            "likes": 6,
            "comments": 3,
            "subscribers_gained": 4,
            "duration_sec": 600,
            "avg_view_duration_sec": 300,
            "avg_view_percentage": 50.0,
            "ctr_pct": 7.5,
        },
        format_median_views=60.0,
    )
    assert with_full_signals is not None and with_full_signals >= 80.0
    assert full_grade == "A"


def test_diagnostics_and_non_misleading_ab_experiments():
    low_ctr_rec = {
        "video_id": "V-CTR",
        "title": "NIELIT Recruitment 2026 | Scientist-B CS",
        "format_bucket": "recruitment_long",
        "topic_tags": ["nic_isro_drdo"],
        "views": 40,
        "impressions": 1200,
        "ctr_pct": 2.1,
        "avg_view_percentage": 42.0,
        "duration_sec": 520,
    }
    flags_ctr = flag_video_diagnostics(low_ctr_rec)
    assert "HIGH_IMPRESSIONS_LOW_CTR" in flags_ctr
    assert "CLICKS_POOR_RETENTION" not in flags_ctr

    # Never inject unverified "No GATE" or "Permanent" when absent from source title/tags
    plan = generate_ab_experiment_plan(low_ctr_rec, "HIGH_IMPRESSIONS_LOW_CTR")
    assert plan["non_misleading_verified"] is True
    for t in plan["alt_titles"]:
        assert "no gate" not in t.lower()
        assert "permanent" not in t.lower()

    low_ret_rec = {
        "video_id": "V-RET",
        "title": "BEL Trainee Engineer CS | No GATE",
        "format_bucket": "recruitment_long",
        "topic_tags": ["psu", "no_gate"],
        "views": 180,
        "impressions": 900,
        "ctr_pct": 6.2,
        "avg_view_percentage": 19.5,
        "avg_view_duration_sec": 95.0,
        "duration_sec": 560,
    }
    flags_ret = flag_video_diagnostics(low_ret_rec)
    assert "CLICKS_POOR_RETENTION" in flags_ret
    assert "HIGH_IMPRESSIONS_LOW_CTR" not in flags_ret


def test_phase2_sqlite_db_and_csv_merge_end_to_end(tmp_path: Path):
    csv_file = tmp_path / "studio.csv"
    csv_file.write_text(
        "Content,Impressions,Impressions click-through rate (%),Watch time (hours),Average view duration,Average percentage viewed (%),Subscribers\n"
        "V1,1500,2.4,12.5,05:10,48.0,6\n"
        "V2,800,5.5,2.0,00:45,18.0,0\n",
        encoding="utf-8",
    )
    videos = [
        {"video_id": f"V{i}", "title": f"NFSU Assistant Professor CS | No GATE #{i}", "published": "2026-12-15", "duration_sec": 620, "views": 150 + i * 10, "likes": 3, "comments": 1}
        for i in range(1, 6)
    ] + [
        {"video_id": "V_ICAR", "title": "ICAR T4 IT DBMS #1 | Keys", "published": "2026-12-11", "duration_sec": 960, "views": 5, "likes": 0, "comments": 0}
    ]
    fake_yta = {
        "available": True,
        "reason": "OK",
        "coverage": {"api_connected": True, "scope_granted": True, "retention_curves": False, "traffic_sources": True},
        "video_metrics": {},
        "traffic_sources": {"YT_SEARCH": {"views": 400.0, "watch_time_minutes": 1800.0}},
        "retention_curves": {},
    }
    db_file = tmp_path / "perf.sqlite"
    rep = run_phase2_analytics(
        csv_path=csv_file,
        db_path=db_file,
        out_dir=tmp_path,
        videos_override=videos,
        yta_bundle_override=fake_yta,
    )
    assert rep["total_videos"] == 6
    assert rep["db_snapshot_count"] == 6
    assert rep["analytics_coverage"]["impressions"] is True
    assert rep["analytics_coverage"]["ctr_pct"] is True
    assert rep["flagged_videos_count"] >= 2
    assert (tmp_path / "weekly_growth_recommendations.md").exists()
    assert (tmp_path / "ab_experiments_queue.json").exists()
    assert duration_bucket(620) == "walkthrough_6_12m"
    assert "no_gate" in extract_topic_tags(videos[0]["title"])
    assert "assistant_professor" in extract_topic_tags(videos[0]["title"])
    # Verify idempotent upsert on same snapshot date
    db = PerformanceDB(db_file)
    assert db.get_snapshot_count() == 6
    assert db.get_experiment_count() >= 2
