"""Regression tests for Phase 3 Autonomous Growth Optimization."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from src.growth.performance_db import PerformanceDB
from src.growth.phase3_optimizer import (
    LONG_FORM_THRESHOLDS,
    SHORTS_THRESHOLDS,
    build_segmented_comparisons,
    detect_declining_topics,
    evaluate_experiment_outcome,
    get_thresholds_for_record,
    merge_studio_csv_into_db,
    recommend_next_week_content_mix,
    run_phase3_optimization,
    verify_experiment_factual_safety,
)
from src.integrations.google_oauth import GOOGLE_OAUTH_SCOPES, audit_oauth_scopes


def test_oauth_scope_audit_reports_missing_analytics_scope(monkeypatch):
    from src.integrations import google_oauth as go

    monkeypatch.setattr(go, "get_google_oauth_credentials", lambda: object())
    monkeypatch.setattr(
        go,
        "get_granted_oauth_scopes",
        lambda creds=None: {s for s in GOOGLE_OAUTH_SCOPES if "yt-analytics" not in s},
    )
    audit = audit_oauth_scopes()
    assert audit["oauth_ready"] is False
    assert audit["missing_analytics_scope"] is True
    assert "https://www.googleapis.com/auth/yt-analytics.readonly" in audit["missing_scopes"]


def test_studio_csv_merge_is_idempotent_and_never_confuses_views_with_engaged_views(tmp_path: Path):
    db = PerformanceDB(tmp_path / "p3.sqlite")
    db.upsert_video_records([
        {
            "video_id": "VID1",
            "title": "BEL Trainee Engineer CS | No GATE",
            "published": "2026-12-14",
            "duration_sec": 560,
            "format_bucket": "recruitment_long",
            "duration_bucket": "walkthrough_6_12m",
            "topic_tags": ["psu", "no_gate"],
            "views": 225,
            "likes": 2,
            "comments": 1,
            "data_source": "youtube_data_api_v3",
        }
    ], snapshot_date="2026-12-22")

    csv_file = tmp_path / "studio_export.csv"
    csv_file.write_text(
        "Content,Impressions,Impressions click-through rate (%),Views,Watch time (hours),Average view duration,Average percentage viewed (%),Subscribers\n"
        "VID1,1800,3.1,240,14.5,04:12,42.5,5\n"
        "UNKNOWN_ID,500,2.0,10,0.5,01:00,20.0,0\n",
        encoding="utf-8",
    )
    r1 = merge_studio_csv_into_db(csv_file, db, snapshot_date="2026-12-22")
    assert r1["status"] == "MERGED" and r1["rows_merged"] == 1 and r1["rows_skipped"] == 1

    latest = db.get_latest_video_snapshots()[0]
    assert latest["impressions"] == 1800
    assert latest["ctr_pct"] == 3.1
    assert latest["views"] == 240
    # CRITICAL: CSV lacked "Engaged views" column -> MUST stay None, never copied from views!
    assert latest["engaged_views"] is None

    # Re-importing exact same CSV SHA-256 is skipped cleanly
    r2 = merge_studio_csv_into_db(csv_file, db, snapshot_date="2026-12-22")
    assert r2["status"] == "ALREADY_IMPORTED" and r2["rows_merged"] == 0


def test_shorts_and_long_form_use_separate_thresholds():
    short_rec = {"format_bucket": "youtube_short", "duration_sec": 34}
    long_rec = {"format_bucket": "recruitment_long", "duration_sec": 610}
    assert get_thresholds_for_record(short_rec) == SHORTS_THRESHOLDS
    assert get_thresholds_for_record(long_rec) == LONG_FORM_THRESHOLDS
    assert SHORTS_THRESHOLDS["low_retention_pct"] > LONG_FORM_THRESHOLDS["low_retention_pct"]
    assert SHORTS_THRESHOLDS["min_impressions_ctr"] > LONG_FORM_THRESHOLDS["min_impressions_ctr"]


def test_experiment_evaluator_never_declares_winner_on_insufficient_sample():
    # Too few days
    r_days = evaluate_experiment_outcome(
        {"impressions": 600, "ctr_pct": 3.0},
        {"impressions": 600, "ctr_pct": 6.0},
        days_elapsed=3,
    )
    assert r_days["status"] == "INSUFFICIENT_SAMPLE"

    # Too few impressions
    r_impr = evaluate_experiment_outcome(
        {"impressions": 120, "ctr_pct": 3.0},
        {"impressions": 450, "ctr_pct": 6.0},
        days_elapsed=10,
    )
    assert r_impr["status"] == "INSUFFICIENT_SAMPLE"

    # Valid lift above minimum floor
    r_win = evaluate_experiment_outcome(
        {"impressions": 600, "ctr_pct": 3.0},
        {"impressions": 620, "ctr_pct": 4.2},
        days_elapsed=10,
    )
    assert r_win["status"] == "TREATMENT_WINS"
    assert r_win["lift_pct"] == 40.0

    # Factual safety rejects hallucinated claims
    ok, viol = verify_experiment_factual_safety(
        "NIELIT Scientist-B CS Recruitment 2026",
        ["NIELIT Scientist-B CS | No GATE Permanent"],
        [{"hero_words": "NO GATE JOB"}],
    )
    assert ok is False and len(viol) >= 2


def test_declining_topics_and_repeated_low_format_detection_and_report(tmp_path: Path):
    today = date(2026, 12, 22)
    recent_d = (today - timedelta(days=5)).isoformat()
    base_d = (today - timedelta(days=25)).isoformat()

    recs = []
    # Declining topic: "jrf_project" (recent avg 10 vs baseline avg 40)
    for i in range(3):
        recs.append({
            "video_id": f"BR{i}", "title": "IIT JRF CS", "published_at": base_d, "duration_sec": 500,
            "format_bucket": "recruitment_long", "duration_bucket": "walkthrough_6_12m",
            "topic_tags": ["jrf_project"], "views": 40, "likes": 1, "comments": 0, "performance_score": 60.0,
        })
        recs.append({
            "video_id": f"RR{i}", "title": "IIT JRF CS", "published_at": recent_d, "duration_sec": 500,
            "format_bucket": "recruitment_long", "duration_bucket": "walkthrough_6_12m",
            "topic_tags": ["jrf_project"], "views": 10, "likes": 0, "comments": 0, "performance_score": 30.0,
        })
    # Repeated low-performing format: 5 ICAR classes with views 3..6
    for i in range(5):
        recs.append({
            "video_id": f"IC{i}", "title": f"ICAR T4 IT #{i}", "published_at": recent_d, "duration_sec": 960,
            "format_bucket": "exam_prep_icar_class", "duration_bucket": "deep_12m_plus",
            "topic_tags": ["icar_class"], "views": 3 + i % 4, "likes": 0, "comments": 0, "performance_score": 50.0,
        })

    db_file = tmp_path / "p3_full.sqlite"
    db = PerformanceDB(db_file)
    db.upsert_video_records(recs, snapshot_date=today.isoformat())

    comps = build_segmented_comparisons(recs)
    assert any("exam_prep_icar_class" in f["bucket"] for f in comps["repeated_low_performing_formats"])
    trends = detect_declining_topics(recs, ref_date=today)
    jrf_t = next(t for t in trends if t["topic"] == "jrf_project")
    assert jrf_t["status"] == "DECLINING" and jrf_t["change_pct"] == -75.0

    mix = recommend_next_week_content_mix(comps, trends)
    assert mix["advisory_only"] is True and mix["schedule_modified"] is False
    assert mix["recommended_share_pct"]["exam_prep_bulk_pct"] == 0

    rep = run_phase3_optimization(db_path=db_file, out_dir=tmp_path, refresh_phase2=False, ref_date=today)
    assert rep["qc_score_kept_separate"] is True
    assert rep["auto_delete_enabled"] is False
    assert rep["schedule_auto_changed"] is False
    assert (tmp_path / "phase3_weekly_growth_report.md").exists()
    assert (tmp_path / "phase3_weekly_growth_report.json").exists()
