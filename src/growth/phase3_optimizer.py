"""CS GovTech Radar — Phase 3: Autonomous Growth Optimization Engine.

Extends Phase 2 WITHOUT rebuilding, deleting videos, altering schedules, or
mixing QCScoreBreakdown with analytics performance_score.

Hard invariants:
- Never fabricate missing analytics metrics (leave None).
- Never confuse `views` with `engaged_views`.
- Never compare Shorts and Long-Form with identical performance thresholds.
- Never declare experiment winners from insufficient sample sizes.
- Never sacrifice factual accuracy for CTR.
- Never automatically delete videos or change publishing schedules.
"""

from __future__ import annotations

import argparse
import csv
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import logging
from pathlib import Path
import re
import statistics
from typing import Any, Optional

from src.config import OUTPUT_DIR
from src.growth.performance_db import DEFAULT_DB_PATH, PerformanceDB
from src.growth.phase2_engine import (
    PRIORITY_TOPIC_KEYS,
    _parse_duration_str,
    _parse_float,
    generate_ab_experiment_plan,
    run_phase2_analytics,
)
from src.integrations.google_oauth import audit_oauth_scopes

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

MIN_TOPIC_SAMPLE = 5
MIN_TREND_BUCKET_SAMPLE = 3
MIN_EXP_IMPRESSIONS = 300
MIN_EXP_VIEWS = 50
MIN_EXP_DAYS = 7

# Separate thresholds — Shorts and Long-Form are NEVER judged on identical bars.
SHORTS_THRESHOLDS: dict[str, float] = {
    "min_impressions_ctr": 500.0,
    "low_ctr_pct": 4.5,
    "min_views_ret": 50.0,
    "low_retention_pct": 55.0,
    "low_perf_median_views": 15.0,
}

LONG_FORM_THRESHOLDS: dict[str, float] = {
    "min_impressions_ctr": 300.0,
    "low_ctr_pct": 3.5,
    "min_views_ret": 30.0,
    "low_retention_pct": 30.0,
    "min_avd_sec_for_3m_plus": 60.0,
    "low_perf_median_views": 10.0,
}

_FACTUAL_CLAIM_PATTERNS: list[tuple[str, str]] = [
    ("no gate", r"\bno[\s-]?gate\b|\bwithout\s+gate\b"),
    ("permanent", r"\bpermanent\b"),
    ("fresher", r"\bfresher\b"),
    ("walkin", r"\bwalk[-\s]?in\b"),
]


def _is_short_record(rec: dict[str, Any]) -> bool:
    return rec.get("format_bucket") == "youtube_short" or int(rec.get("duration_sec", 0) or 0) <= 65


def get_thresholds_for_record(rec: dict[str, Any]) -> dict[str, float]:
    """Return format-appropriate evaluation thresholds (Shorts != Long-Form)."""
    return SHORTS_THRESHOLDS if _is_short_record(rec) else LONG_FORM_THRESHOLDS


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _parse_studio_csv_file(csv_path: Path) -> list[dict[str, Any]]:
    """Parse YouTube Studio Content CSV while keeping `views` strictly separate from `engaged_views`."""
    rows: list[dict[str, Any]] = []
    with csv_path.open("r", encoding="utf-8-sig", errors="ignore") as fh:
        for raw in csv.DictReader(fh):
            vid = str(raw.get("Content") or raw.get("Video ID") or raw.get("video_id") or "").strip()
            if not vid or vid.lower() == "total":
                continue
            wt_hrs = _parse_float(raw.get("Watch time (hours)"))
            views_val = _parse_float(raw.get("Views"))
            engaged_val = _parse_float(raw.get("Engaged views"))
            impr_val = _parse_float(raw.get("Impressions"))
            subs_val = _parse_float(raw.get("Subscribers") or raw.get("Subscribers gained"))
            rows.append(
                {
                    "video_id": vid,
                    "title": str(raw.get("Video title") or raw.get("Title") or "").strip(),
                    "impressions": int(impr_val) if impr_val is not None else None,
                    "ctr_pct": _parse_float(raw.get("Impressions click-through rate (%)") or raw.get("CTR")),
                    "views": int(views_val) if views_val is not None else None,
                    # STRICT: never copy `views` into `engaged_views`!
                    "engaged_views": int(engaged_val) if engaged_val is not None else None,
                    "watch_time_minutes": round(wt_hrs * 60.0, 2) if wt_hrs is not None else None,
                    "avg_view_duration_sec": _parse_duration_str(raw.get("Average view duration")),
                    "avg_view_percentage": _parse_float(raw.get("Average percentage viewed (%)")),
                    "subscribers_gained": int(subs_val) if subs_val is not None else None,
                }
            )
    return rows


def merge_studio_csv_into_db(
    csv_path: Path,
    db: PerformanceDB,
    snapshot_date: Optional[str] = None,
    force: bool = False,
) -> dict[str, Any]:
    """Idempotently merge a YouTube Studio CSV export into SQLite snapshots without duplicating imports."""
    if not csv_path.exists():
        return {"status": "MISSING_FILE", "file": str(csv_path), "rows_merged": 0, "rows_skipped": 0}

    sha = _file_sha256(csv_path)
    if not force and db.has_csv_import(sha):
        return {"status": "ALREADY_IMPORTED", "file": csv_path.name, "rows_merged": 0, "rows_skipped": 0}

    parsed = _parse_studio_csv_file(csv_path)
    existing_by_id = {r["video_id"]: r for r in db.get_latest_video_snapshots()}
    to_upsert: list[dict[str, Any]] = []
    skipped = 0

    for item in parsed:
        vid = item["video_id"]
        base = existing_by_id.get(vid)
        if not base:
            skipped += 1
            continue
        merged_rec = dict(base)
        # Keep existing values when CSV column is absent; NEVER overwrite real engaged_views with views
        if item["impressions"] is not None:
            merged_rec["impressions"] = item["impressions"]
        if item["ctr_pct"] is not None:
            merged_rec["ctr_pct"] = item["ctr_pct"]
        if item["views"] is not None and item["views"] >= int(base.get("views", 0) or 0):
            merged_rec["views"] = item["views"]
        if item["engaged_views"] is not None:
            merged_rec["engaged_views"] = item["engaged_views"]
        if item["watch_time_minutes"] is not None:
            merged_rec["watch_time_minutes"] = item["watch_time_minutes"]
        if item["avg_view_duration_sec"] is not None:
            merged_rec["avg_view_duration_sec"] = item["avg_view_duration_sec"]
        if item["avg_view_percentage"] is not None:
            merged_rec["avg_view_percentage"] = item["avg_view_percentage"]
        if item["subscribers_gained"] is not None:
            merged_rec["subscribers_gained"] = item["subscribers_gained"]
        src_parts = set(str(base.get("data_source", "youtube_data_api_v3")).split("+"))
        src_parts.add("studio_csv")
        merged_rec["data_source"] = "+".join(sorted(src_parts))
        merged_rec["published"] = base.get("published_at", "")
        to_upsert.append(merged_rec)

    merged_count = db.upsert_video_records(to_upsert, snapshot_date=snapshot_date) if to_upsert else 0
    db.record_csv_import(sha, csv_path.name, len(parsed), merged_count, skipped)
    return {
        "status": "MERGED",
        "file": csv_path.name,
        "rows_total": len(parsed),
        "rows_merged": merged_count,
        "rows_skipped": skipped,
    }


def _auto_discover_studio_csvs(export_dir: Path) -> list[Path]:
    if not export_dir.exists():
        return []
    return sorted(export_dir.glob("*.csv"))


def verify_experiment_factual_safety(control_title: str, alt_titles: list[str], alt_thumbs: list[dict[str, Any]]) -> tuple[bool, list[str]]:
    """Reject any alternative title/thumbnail introducing unverified claims absent from control_title."""
    ctrl_low = (control_title or "").lower()
    violations: list[str] = []
    combined_candidates = list(alt_titles) + [str(t.get("hero_words", "")) for t in alt_thumbs]
    for label, pat in _FACTUAL_CLAIM_PATTERNS:
        ctrl_has = bool(re.search(pat, ctrl_low, re.IGNORECASE))
        if ctrl_has:
            continue
        for cand in combined_candidates:
            if re.search(pat, cand, re.IGNORECASE):
                violations.append(f"Unverified claim '{label}' added in variant: {cand!r}")
    return len(violations) == 0, violations


def evaluate_experiment_outcome(
    control: dict[str, Any],
    treatment: dict[str, Any],
    days_elapsed: int = 0,
    primary_metric: str = "ctr_pct",
) -> dict[str, Any]:
    """Conservative A/B evaluator that NEVER declares a winner from insufficient samples."""
    c_impr = control.get("impressions")
    t_impr = treatment.get("impressions")
    c_views = int(control.get("views", 0) or 0)
    t_views = int(treatment.get("views", 0) or 0)

    if days_elapsed < MIN_EXP_DAYS:
        return {"status": "INSUFFICIENT_SAMPLE", "reason": f"Only {days_elapsed}/{MIN_EXP_DAYS} days elapsed", "lift_pct": None}

    if primary_metric == "ctr_pct":
        if c_impr is None or t_impr is None or c_impr < MIN_EXP_IMPRESSIONS or t_impr < MIN_EXP_IMPRESSIONS:
            return {
                "status": "INSUFFICIENT_SAMPLE",
                "reason": f"Need >={MIN_EXP_IMPRESSIONS} impressions per variant (control={c_impr}, treatment={t_impr})",
                "lift_pct": None,
            }
        c_val = float(control.get("ctr_pct") or 0.0)
        t_val = float(treatment.get("ctr_pct") or 0.0)
    else:
        if c_views < MIN_EXP_VIEWS or t_views < MIN_EXP_VIEWS:
            return {
                "status": "INSUFFICIENT_SAMPLE",
                "reason": f"Need >={MIN_EXP_VIEWS} views per variant (control={c_views}, treatment={t_views})",
                "lift_pct": None,
            }
        c_val = float(control.get(primary_metric) or 0.0)
        t_val = float(treatment.get(primary_metric) or 0.0)

    if c_val <= 0:
        return {"status": "INSUFFICIENT_SAMPLE", "reason": "Control baseline metric is zero/missing", "lift_pct": None}

    lift_pct = round(((t_val - c_val) / c_val) * 100.0, 2)
    if lift_pct >= 15.0:
        status = "TREATMENT_WINS"
        reason = f"+{lift_pct}% relative lift on {primary_metric} above minimum sample floor"
    elif lift_pct <= -10.0:
        status = "CONTROL_WINS"
        reason = f"{lift_pct}% relative drop on {primary_metric}; keep control"
    else:
        status = "INCONCLUSIVE"
        reason = f"{lift_pct}% relative change within noise band (-10% to +15%)"

    return {"status": status, "reason": reason, "lift_pct": lift_pct}


def _summarize_bucket(records: list[dict[str, Any]], label: str, is_short: bool) -> dict[str, Any]:
    th = SHORTS_THRESHOLDS if is_short else LONG_FORM_THRESHOLDS
    views = [int(r.get("views", 0) or 0) for r in records]
    engaged = [int(r["engaged_views"]) for r in records if r.get("engaged_views") is not None]
    ctrs = [float(r["ctr_pct"]) for r in records if r.get("ctr_pct") is not None]
    rets = [float(r["avg_view_percentage"]) for r in records if r.get("avg_view_percentage") is not None]
    perfs = [float(r["performance_score"]) for r in records if r.get("performance_score") is not None]
    median_v = round(float(statistics.median(views)), 1) if views else 0.0
    return {
        "bucket": label,
        "format_class": "shorts" if is_short else "long_form",
        "threshold_bar_used": th,
        "video_count": len(records),
        "sufficient_sample": len(records) >= MIN_TOPIC_SAMPLE,
        "avg_views": round(sum(views) / max(1, len(views)), 1),
        "median_views": median_v,
        "engaged_views_coverage": len(engaged),
        "avg_engaged_views": round(sum(engaged) / len(engaged), 1) if engaged else None,
        "avg_ctr_pct": round(sum(ctrs) / len(ctrs), 2) if ctrs else None,
        "avg_retention_pct": round(sum(rets) / len(rets), 1) if rets else None,
        "avg_performance_score": round(sum(perfs) / len(perfs), 1) if perfs else None,
        "is_repeated_low_performer": (
            len(records) >= MIN_TOPIC_SAMPLE and median_v < th["low_perf_median_views"]
        ),
    }


def build_segmented_comparisons(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Compare topics, formats, and durations SEPARATELY for Shorts vs Long-Form."""
    long_recs = [r for r in records if not _is_short_record(r)]
    short_recs = [r for r in records if _is_short_record(r)]

    # Format & duration buckets (never pool Shorts with Long-Form!)
    long_fmt: dict[str, list[dict[str, Any]]] = {}
    for r in long_recs:
        key = f"{r['format_bucket']}::{r['duration_bucket']}"
        long_fmt.setdefault(key, []).append(r)

    long_topic: dict[str, list[dict[str, Any]]] = {}
    for r in long_recs:
        for t in r.get("topic_tags", []):
            long_topic.setdefault(t, []).append(r)

    short_topic: dict[str, list[dict[str, Any]]] = {}
    for r in short_recs:
        for t in r.get("topic_tags", []):
            short_topic.setdefault(t, []).append(r)

    long_format_table = sorted(
        [_summarize_bucket(vs, k, is_short=False) for k, vs in long_fmt.items()],
        key=lambda x: (-int(x["sufficient_sample"]), -x["avg_views"]),
    )
    shorts_summary = _summarize_bucket(short_recs, "youtube_short::short_0_65s", is_short=True) if short_recs else None

    long_topic_winners = sorted(
        [_summarize_bucket(vs, t, is_short=False) for t, vs in long_topic.items()],
        key=lambda x: (not x["sufficient_sample"], x["bucket"] not in PRIORITY_TOPIC_KEYS, -x["avg_views"]),
    )
    shorts_topic_winners = sorted(
        [_summarize_bucket(vs, t, is_short=True) for t, vs in short_topic.items()],
        key=lambda x: (not x["sufficient_sample"], -x["avg_views"]),
    )

    repeated_low_formats = [
        b for b in long_format_table + ([shorts_summary] if shorts_summary else [])
        if b["is_repeated_low_performer"]
    ]

    return {
        "long_form_formats": long_format_table,
        "shorts_summary": shorts_summary,
        "long_form_topics": long_topic_winners,
        "shorts_topics": shorts_topic_winners,
        "repeated_low_performing_formats": repeated_low_formats,
    }


def detect_declining_topics(
    records: list[dict[str, Any]],
    ref_date: Optional[date] = None,
) -> list[dict[str, Any]]:
    """Compare recent 14 days vs prior 15-45 day baseline per topic within Long-Form only."""
    today = ref_date or date.today()
    recent_cut = today - timedelta(days=14)
    base_cut = today - timedelta(days=45)

    recent_by_topic: dict[str, list[int]] = {}
    base_by_topic: dict[str, list[int]] = {}

    for r in records:
        if _is_short_record(r):
            continue
        pub_raw = str(r.get("published_at") or r.get("published") or "")[:10]
        try:
            pub_dt = date.fromisoformat(pub_raw)
        except ValueError:
            continue
        v = int(r.get("views", 0) or 0)
        for tag in r.get("topic_tags", []):
            if pub_dt >= recent_cut:
                recent_by_topic.setdefault(tag, []).append(v)
            elif base_cut <= pub_dt < recent_cut:
                base_by_topic.setdefault(tag, []).append(v)

    all_tags = sorted(set(recent_by_topic.keys()) | set(base_by_topic.keys()))
    findings: list[dict[str, Any]] = []
    for tag in all_tags:
        rec_vals = recent_by_topic.get(tag, [])
        bas_vals = base_by_topic.get(tag, [])
        if len(rec_vals) < MIN_TREND_BUCKET_SAMPLE or len(bas_vals) < MIN_TREND_BUCKET_SAMPLE:
            findings.append(
                {
                    "topic": tag,
                    "status": "INSUFFICIENT_TREND_DATA",
                    "recent_n": len(rec_vals),
                    "baseline_n": len(bas_vals),
                    "change_pct": None,
                }
            )
            continue
        rec_avg = sum(rec_vals) / len(rec_vals)
        bas_avg = sum(bas_vals) / len(bas_vals)
        if bas_avg <= 0:
            continue
        chg = round(((rec_avg - bas_avg) / bas_avg) * 100.0, 1)
        status = "DECLINING" if chg <= -25.0 else ("GROWING" if chg >= 20.0 else "STABLE")
        findings.append(
            {
                "topic": tag,
                "status": status,
                "recent_n": len(rec_vals),
                "baseline_n": len(bas_vals),
                "recent_avg_views": round(rec_avg, 1),
                "baseline_avg_views": round(bas_avg, 1),
                "change_pct": chg,
            }
        )
    return findings


def recommend_next_week_content_mix(
    comparisons: dict[str, Any],
    declining_topics: list[dict[str, Any]],
) -> dict[str, Any]:
    """Advisory-only next-week mix (does NOT modify Apps Script or workflow schedules!)."""
    winning_long = [
        t["bucket"] for t in comparisons.get("long_form_topics", [])
        if t["sufficient_sample"] and t["bucket"] in PRIORITY_TOPIC_KEYS and not t["is_repeated_low_performer"]
    ]
    declining_names = {d["topic"] for d in declining_topics if d["status"] == "DECLINING"}
    low_formats = {f["bucket"] for f in comparisons.get("repeated_low_performing_formats", [])}

    allocations = {
        "recruitment_long_6_12m_pct": 55,
        "youtube_short_linked_pct": 30,
        "compilation_or_guide_pct": 15,
        "exam_prep_bulk_pct": 0 if any("exam_prep" in f for f in low_formats) else 10,
    }
    if allocations["exam_prep_bulk_pct"] > 0:
        allocations["recruitment_long_6_12m_pct"] = 45

    return {
        "advisory_only": True,
        "schedule_modified": False,
        "recommended_share_pct": allocations,
        "priority_topics_next_week": winning_long[:5] or list(PRIORITY_TOPIC_KEYS[:3]),
        "pause_or_rethink_topics": sorted(declining_names),
        "repeated_low_performing_formats_to_pause": sorted(low_formats),
        "rationale": (
            "Weighted toward verified Long-Form walkthroughs (6-12m) & linked Shorts because real channel data favors high-intent live job topics; "
            "existing publishing schedules remain unchanged pending your explicit approval."
        ),
    }


def _build_safe_experiments(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    experiments: list[dict[str, Any]] = []
    for r in records:
        th = get_thresholds_for_record(r)
        is_short = _is_short_record(r)
        flags: list[str] = []
        impr = r.get("impressions")
        ctr = r.get("ctr_pct")
        views = int(r.get("views", 0) or 0)
        apv = r.get("avg_view_percentage")
        avd = r.get("avg_view_duration_sec")
        dur = int(r.get("duration_sec", 0) or 0)

        if impr is not None and ctr is not None and float(impr) >= th["min_impressions_ctr"] and float(ctr) < th["low_ctr_pct"]:
            flags.append("HIGH_IMPRESSIONS_LOW_CTR")
        if views >= th["min_views_ret"] and (
            (apv is not None and float(apv) < th["low_retention_pct"])
            or (not is_short and avd is not None and dur >= 180 and float(avd) < th.get("min_avd_sec_for_3m_plus", 60.0))
        ):
            flags.append("CLICKS_POOR_RETENTION")

        for fl in flags:
            plan = generate_ab_experiment_plan(r, fl)
            ok, violations = verify_experiment_factual_safety(
                plan["control_title"], plan["alt_titles"], plan["alt_thumbnail_concepts"]
            )
            plan["non_misleading_verified"] = ok
            plan["safety_violations"] = violations
            plan["format_class"] = "shorts" if is_short else "long_form"
            if ok:
                experiments.append(plan)
    return experiments


def _render_phase3_markdown(report: dict[str, Any]) -> str:
    oa = report["oauth_scope_audit"]
    cov = report["analytics_coverage"]
    lines = [
        "# CS GovTech Radar — Phase 3 Weekly Growth Report",
        f"*Generated:* `{report['generated_at']}` | *Videos:* `{report['total_videos']}` | *DB Snapshots:* `{report['db_snapshot_count']}`",
        "",
        "## 1. OAuth & Analytics Coverage",
        f"- **All Required Scopes Ready:** `{oa['oauth_ready']}` | **Missing `yt-analytics.readonly`:** `{oa['missing_analytics_scope']}`",
    ]
    if oa.get("missing_scopes"):
        lines.append(f"- **Missing Scopes:** `{', '.join(oa['missing_scopes'])}`")
    if oa.get("action_required"):
        lines.append(f"- **Action Required:** {oa['action_required']}")
    lines.extend([
        f"- **Data API v3 (`views`):** `{cov['data_api_videos']}` videos | **`engaged_views`:** `{cov['engaged_views_videos']}` videos *(strictly separate from `views`!)*",
        f"- **Impressions / CTR (Studio CSV):** `{cov['impressions_videos']}` videos | **Retention (`APV`):** `{cov['retention_videos']}` videos",
        f"- **Studio CSV Imports Logged:** `{len(report['csv_imports'])}`",
        "",
        "## 2. Format × Duration Comparisons (Separate Shorts vs Long-Form Thresholds)",
        "| Format :: Duration | Class | n | Avg Views | Median | Avg Engaged | Avg CTR % | Avg Ret % | Low Perf? |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])
    for b in report["comparisons"]["long_form_formats"] + (
        [report["comparisons"]["shorts_summary"]] if report["comparisons"]["shorts_summary"] else []
    ):
        lines.append(
            f"| `{b['bucket']}` | `{b['format_class']}` | {b['video_count']} | {b['avg_views']} | {b['median_views']} | "
            f"{b['avg_engaged_views'] if b['avg_engaged_views'] is not None else 'n/a'} | "
            f"{b['avg_ctr_pct'] if b['avg_ctr_pct'] is not None else 'n/a'} | "
            f"{b['avg_retention_pct'] if b['avg_retention_pct'] is not None else 'n/a'} | "
            f"{'YES' if b['is_repeated_low_performer'] else 'no'} |"
        )

    lines.extend(["", "## 3. Long-Form Winning Topics (n >= 5 Verified)"])
    for t in report["comparisons"]["long_form_topics"][:10]:
        badge = "WINNING_ELIGIBLE" if t["sufficient_sample"] else "LOW_SAMPLE"
        lines.append(f"- **`{t['bucket']}`** [{badge}, n={t['video_count']}]: avg `{t['avg_views']}` views | median `{t['median_views']}`")

    lines.extend(["", "## 4. Declining / Trend Detection (Recent 14d vs Prior 15–45d)"])
    for d in report["declining_topics"][:10]:
        lines.append(f"- **`{d['topic']}`**: `{d['status']}` (recent n={d['recent_n']}, baseline n={d['baseline_n']}, change={d['change_pct']})")

    mix = report["next_week_content_mix"]
    lines.extend([
        "",
        "## 5. Advisory Next-Week Content Mix (Schedule Unchanged)",
        f"- **Recommended Share:** `{mix['recommended_share_pct']}`",
        f"- **Priority Topics:** `{mix['priority_topics_next_week']}`",
        f"- **Pause / Rethink Repeated Low Formats:** `{mix['repeated_low_performing_formats_to_pause']}`",
        "",
        "## 6. Guardrails & Active Experiments",
        f"- **QC Gate (`>=80/100`) vs Analytics Performance Score:** Strictly separate; never mixed.",
        f"- **Auto-Delete Videos / Auto-Change Schedule:** Disabled.",
        f"- **Verified Factual Experiments Proposed:** `{len(report['experiments'])}`",
    ])
    return "\n".join(lines) + "\n"


def run_phase3_optimization(
    csv_path: Optional[Path] = None,
    db_path: Path = DEFAULT_DB_PATH,
    out_dir: Path = OUTPUT_DIR,
    export_dir: Optional[Path] = None,
    refresh_phase2: bool = True,
    ref_date: Optional[date] = None,
) -> dict[str, Any]:
    """Run complete Phase 3 Autonomous Growth Optimization cleanly over Phase 2 DB."""
    scope_audit = audit_oauth_scopes()
    db = PerformanceDB(db_path=db_path)

    if refresh_phase2:
        run_phase2_analytics(csv_path=None, db_path=db_path, out_dir=out_dir)

    csv_imports: list[dict[str, Any]] = []
    candidate_csvs: list[Path] = []
    if csv_path:
        candidate_csvs.append(csv_path)
    candidate_csvs.extend(_auto_discover_studio_csvs(export_dir or (out_dir / "studio_exports")))
    for cp in candidate_csvs:
        csv_imports.append(merge_studio_csv_into_db(cp, db))

    records = db.get_latest_video_snapshots()
    comparisons = build_segmented_comparisons(records)
    declining = detect_declining_topics(records, ref_date=ref_date)
    content_mix = recommend_next_week_content_mix(comparisons, declining)
    new_experiments = _build_safe_experiments(records)
    if new_experiments:
        db.upsert_experiments(new_experiments)

    coverage = {
        "data_api_videos": len(records),
        "engaged_views_videos": sum(1 for r in records if r.get("engaged_views") is not None),
        "impressions_videos": sum(1 for r in records if r.get("impressions") is not None),
        "ctr_videos": sum(1 for r in records if r.get("ctr_pct") is not None),
        "retention_videos": sum(1 for r in records if r.get("avg_view_percentage") is not None),
        "watch_time_videos": sum(1 for r in records if r.get("watch_time_minutes") is not None),
        "subs_videos": sum(1 for r in records if r.get("subscribers_gained") is not None),
    }

    report = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "phase": "PHASE_3_AUTONOMOUS_GROWTH_OPTIMIZATION",
        "qc_score_kept_separate": True,
        "auto_delete_enabled": False,
        "schedule_auto_changed": False,
        "oauth_scope_audit": scope_audit,
        "total_videos": len(records),
        "db_snapshot_count": db.get_snapshot_count(),
        "csv_imports": csv_imports,
        "analytics_coverage": coverage,
        "comparisons": comparisons,
        "declining_topics": declining,
        "next_week_content_mix": content_mix,
        "experiments": db.get_experiments_with_status()[:30],
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "phase3_weekly_growth_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (out_dir / "phase3_weekly_growth_report.md").write_text(_render_phase3_markdown(report), encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="CS GovTech Radar Phase 3 Autonomous Growth Optimizer")
    parser.add_argument("--csv", default="", help="Optional YouTube Studio Content CSV export to merge idempotently")
    parser.add_argument("--check-scopes", action="store_true", help="Only run OAuth scope health check")
    parser.add_argument("--no-refresh", action="store_true", help="Analyze existing SQLite snapshots without API fetch")
    args = parser.parse_args()

    if args.check_scopes:
        print(json.dumps(audit_oauth_scopes(), indent=2))
        return 0

    rep = run_phase3_optimization(
        csv_path=Path(args.csv) if args.csv else None,
        refresh_phase2=not args.no_refresh,
    )
    print(json.dumps({
        "oauth_ready": rep["oauth_scope_audit"]["oauth_ready"],
        "missing_scopes": rep["oauth_scope_audit"]["missing_scopes"],
        "total_videos": rep["total_videos"],
        "analytics_coverage": rep["analytics_coverage"],
        "next_week_content_mix": rep["next_week_content_mix"],
        "repeated_low_formats": [f["bucket"] for f in rep["comparisons"]["repeated_low_performing_formats"]],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
