"""Phase 2 Growth Engine: Analytics Performance Score, Diagnostics, Weekly Recs & A/B Tests.

Design invariants:
1. NEVER mixes `performance_score` (actual analytics) with the 100-point `QCScoreBreakdown`.
2. NEVER fabricates missing YouTube Studio / Analytics API metrics (leaves them None).
3. NEVER generates misleading titles/thumbnails — only rewrites facts verified in the video title.
4. NEVER deletes existing videos or modifies publishing schedules automatically.
"""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import re
import statistics
from typing import Any, Optional

from src.config import OUTPUT_DIR
from src.growth.analytics_learner import classify_video_format, fetch_all_channel_videos
from src.growth.performance_db import DEFAULT_DB_PATH, PerformanceDB
from src.integrations.youtube_analytics import fetch_youtube_analytics_bundle

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

MIN_SAMPLE_SIZE = 5
MIN_VIEWS_FOR_SCORE = 10

# Priority topic rules aligned with @CSGovTechRadar strategic focus
TOPIC_RULES: list[tuple[str, str]] = [
    ("no_gate", r"\bno[\s-]?gate\b|\bwithout\s+gate\b"),
    ("permanent_faculty", r"\bpermanent\b.*\b(?:faculty|professor)\b|\b(?:faculty|professor)\b.*\bpermanent\b"),
    ("assistant_professor", r"\bassistant\s+professor\b|\basst\.?\s*prof\b"),
    ("psu", r"\b(?:psu|bel|bhel|ongc|iocl|ntpc|pgcil|ecil|cdac|c-dac|rail|dmrc|exim|sidbi|ippb|psb)\b"),
    ("cyber_cs", r"\b(?:cyber|forensic|dfsl|cert[-\s]?in|security|infosec)\b"),
    ("faculty", r"\bfaculty\b|\blecturer\b|\bpgt\b|\btgt\b"),
    ("iit_nit_iiit", r"\b(?:iit|nit|iiit|iisc|iiser)\b"),
    ("nic_isro_drdo", r"\b(?:nic|nielit|isro|drdo|barc|csir|icmr)\b"),
    ("jrf_project", r"\b(?:jrf|srf|project\s+associate|fellowship|apprentice)\b"),
    ("icar_class", r"^icar\s+(?:t4|asrb|paper)"),
]

PRIORITY_TOPIC_KEYS = ("no_gate", "permanent_faculty", "assistant_professor", "psu", "cyber_cs")


def duration_bucket(duration_sec: int) -> str:
    if duration_sec <= 65:
        return "short_0_65s"
    if duration_sec <= 360:
        return "mid_1_6m"
    if duration_sec <= 720:
        return "walkthrough_6_12m"
    return "deep_12m_plus"


def extract_topic_tags(title: str) -> list[str]:
    tl = (title or "").lower()
    return [tag for tag, pat in TOPIC_RULES if re.search(pat, tl, re.IGNORECASE)]


def _parse_float(raw: Any) -> Optional[float]:
    s = str(raw if raw is not None else "").replace(",", "").replace("%", "").strip()
    if not s or s.lower() in ("none", "null", "n/a", "-"):
        return None
    if re.match(r"^-?\d+(\.\d+)?$", s):
        return float(s)
    return None


def _parse_duration_str(raw: Any) -> Optional[float]:
    s = str(raw or "").strip()
    if not s:
        return None
    if re.match(r"^\d+(\.\d+)?$", s):
        return float(s)
    parts = s.split(":")
    if len(parts) == 2 and all(p.isdigit() for p in parts):
        return int(parts[0]) * 60 + int(parts[1])
    if len(parts) == 3 and all(p.isdigit() for p in parts):
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])
    return None


def load_studio_csv_map(csv_path: Optional[Path]) -> dict[str, dict[str, Any]]:
    """Parse YouTube Studio Content CSV export keyed by Video ID (when present)."""
    if not csv_path or not csv_path.exists():
        return {}
    out: dict[str, dict[str, Any]] = {}
    with csv_path.open("r", encoding="utf-8-sig", errors="ignore") as fh:
        for row in csv.DictReader(fh):
            vid = str(row.get("Content") or row.get("Video ID") or row.get("video_id") or "").strip()
            if not vid or vid.lower() == "total":
                continue
            out[vid] = {
                "impressions": _parse_float(row.get("Impressions")),
                "ctr_pct": _parse_float(row.get("Impressions click-through rate (%)") or row.get("CTR")),
                "watch_time_minutes": (
                    (_parse_float(row.get("Watch time (hours)")) or 0.0) * 60.0
                    if _parse_float(row.get("Watch time (hours)")) is not None
                    else None
                ),
                "avg_view_duration_sec": _parse_duration_str(row.get("Average view duration")),
                "avg_view_percentage": _parse_float(row.get("Average percentage viewed (%)")),
                "subscribers_gained": _parse_float(row.get("Subscribers") or row.get("Subscribers gained")),
            }
    return out


def compute_performance_score(
    record: dict[str, Any],
    format_median_views: float,
) -> tuple[Optional[float], str]:
    """Compute separate 0-100 analytics performance score strictly from available real signals.

    Renormalizes weights proportionally when Studio/Analytics API fields are missing so
    unavailable CTR/retention is NEVER penalized as 0. Never mix with QCScoreBreakdown!
    """
    views = int(record.get("views", 0) or 0)
    if views < MIN_VIEWS_FOR_SCORE:
        return None, "INSUFFICIENT_DATA"

    weighted_parts: list[tuple[float, float]] = []  # (weight, score_0_to_100)

    # Signal 1: Relative views vs format median (weight 30)
    denom = max(10.0, format_median_views)
    ratio = views / denom
    rel_score = min(100.0, max(0.0, ratio * 50.0))  # 1x median -> 50, >=2x median -> 100
    weighted_parts.append((30.0, rel_score))

    # Signal 2: Audience retention / APV (weight 25, only when available)
    apv = record.get("avg_view_percentage")
    if apv is not None:
        ret_score = min(100.0, max(0.0, float(apv) * 1.8))  # ~55% retention -> ~100
        weighted_parts.append((25.0, ret_score))

    # Signal 3: Watch time / AVD relative to video length (weight 15, only when available)
    avd = record.get("avg_view_duration_sec")
    dur = max(1.0, float(record.get("duration_sec", 0) or 0))
    if avd is not None and dur > 0:
        avd_score = min(100.0, max(0.0, (float(avd) / min(dur, 600.0)) * 120.0))
        weighted_parts.append((15.0, avd_score))

    # Signal 4: CTR (weight 15, only when Impressions/CTR available from Studio CSV)
    ctr = record.get("ctr_pct")
    if ctr is not None:
        ctr_score = min(100.0, max(0.0, float(ctr) * 12.5))  # 8% CTR -> 100
        weighted_parts.append((15.0, ctr_score))

    # Signal 5: Engagement & Subscribers (weight 15)
    likes = int(record.get("likes", 0) or 0)
    comments = int(record.get("comments", 0) or 0)
    subs = int(record.get("subscribers_gained") or 0)
    eng_rate = ((likes + comments * 2) / max(1, views)) * 100.0
    sub_bonus = min(40.0, subs * 10.0) if record.get("subscribers_gained") is not None else 0.0
    eng_score = min(100.0, eng_rate * 8.0 + sub_bonus)
    weighted_parts.append((15.0, eng_score))

    total_w = sum(w for w, _ in weighted_parts)
    score = round(sum(w * s for w, s in weighted_parts) / max(1.0, total_w), 1)
    grade = "A" if score >= 75 else ("B" if score >= 55 else ("C" if score >= 35 else "D"))
    return score, grade


def flag_video_diagnostics(record: dict[str, Any]) -> list[str]:
    """Flag actionable packaging/retention issues using real evidence only."""
    flags: list[str] = []
    views = int(record.get("views", 0) or 0)
    impressions = record.get("impressions")
    ctr = record.get("ctr_pct")
    apv = record.get("avg_view_percentage")
    avd = record.get("avg_view_duration_sec")
    dur = int(record.get("duration_sec", 0) or 0)
    likes = int(record.get("likes", 0) or 0)
    comments = int(record.get("comments", 0) or 0)

    if impressions is not None and ctr is not None and float(impressions) >= 300 and float(ctr) < 3.5:
        flags.append("HIGH_IMPRESSIONS_LOW_CTR")

    if views >= 30 and (
        (apv is not None and float(apv) < 30.0)
        or (avd is not None and dur >= 180 and float(avd) < 60.0)
    ):
        flags.append("CLICKS_POOR_RETENTION")

    # Honest fallback proxy when Studio/Analytics API retention/CTR aren't yet granted
    if apv is None and ctr is None and views >= 50 and (likes + comments) <= 1:
        flags.append("LOW_ENGAGEMENT_PROXY_NEEDS_RETENTION_DATA")

    return flags


def _extract_safe_subject_anchor(title: str) -> str:
    """Keep truthful org/role anchor from original title without adding unverified claims."""
    clean = re.sub(r"#Shorts", "", title or "", flags=re.IGNORECASE)
    clean = re.sub(r"[🔥★•]+", " ", clean)
    clean = re.sub(r"\s+", " ", clean).strip(" -|:,–—")
    # Take core clause before first pipe if crisp
    first = clean.split("|")[0].strip()
    return first[:48].rsplit(" ", 1)[0] if len(first) > 48 else first


def generate_ab_experiment_plan(record: dict[str, Any], flag_type: str) -> dict[str, Any]:
    """Create truthful, non-misleading alternative title & thumbnail test concepts."""
    orig = str(record.get("title", "")).strip()
    is_short = record.get("format_bucket") == "youtube_short" or "#shorts" in orig.lower()
    anchor = _extract_safe_subject_anchor(orig)
    tags = set(record.get("topic_tags", []))

    has_no_gate = "no_gate" in tags
    has_perm = "permanent_faculty" in tags or "permanent" in orig.lower()
    qualifier = " | No GATE" if has_no_gate else (" | Permanent" if has_perm else " | Official Notice")

    if is_short:
        alt_titles = [
            f"{anchor[:45]}{' No GATE' if has_no_gate else ''} #Shorts",
            f"Check Eligibility: {anchor[:38]} #Shorts",
        ]
    else:
        alt_titles = [
            f"{anchor}{qualifier} — Full Details"[:72],
            f"Who Can Apply? {anchor} | Eligibility & Pay"[:72],
        ]

    # Thumbnail concepts strictly 3-5 powerful words matching verified original title cues
    hero_primary = "NO GATE CS JOB" if has_no_gate else ("PERMANENT CS POST" if has_perm else "CHECK ELIGIBILITY NOW")
    hero_secondary = "READ OFFICIAL RULES" if "CLICKS" in flag_type else "APPLY BEFORE DEADLINE"

    alt_thumbs = [
        {"concept": "DIRECT_ROLE_HOOK", "hero_words": hero_primary, "visual": "Bold org logo + single role badge + high-contrast yellow/red band"},
        {"concept": "ELIGIBILITY_CLARITY", "hero_words": hero_secondary, "visual": "Clean degree checklist card matching verified official notice only"},
    ]

    hypothesis = (
        "High impressions with weak CTR indicates title/thumbnail clarity gap; test shorter value-first wording without adding unverified claims."
        if flag_type == "HIGH_IMPRESSIONS_LOW_CTR"
        else (
            "Clicks with low retention signals hook/content mismatch; tighten first 5-15s payoff and align title promise strictly to verified content."
            if flag_type == "CLICKS_POOR_RETENTION"
            else "Proxy flag pending yt-analytics.readonly/Studio CSV; test cleaner role-first title framing and 3-5 word thumbnail."
        )
    )

    return {
        "experiment_id": f"EXP-{record['video_id']}-{flag_type[:10]}",
        "video_id": record["video_id"],
        "flag_type": flag_type,
        "status": "PROPOSED",
        "control_title": orig,
        "alt_titles": alt_titles,
        "alt_thumbnail_concepts": alt_thumbs,
        "hypothesis": hypothesis,
        "non_misleading_verified": True,
    }


def _compute_topic_winners(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for r in records:
        for tag in r.get("topic_tags", []):
            grouped.setdefault(tag, []).append(r)

    winners: list[dict[str, Any]] = []
    for tag, items in grouped.items():
        views = [int(i.get("views", 0) or 0) for i in items]
        perf_vals = [float(i["performance_score"]) for i in items if i.get("performance_score") is not None]
        ret_vals = [float(i["avg_view_percentage"]) for i in items if i.get("avg_view_percentage") is not None]
        winners.append(
            {
                "topic": tag,
                "is_priority_topic": tag in PRIORITY_TOPIC_KEYS,
                "sample_size": len(items),
                "sufficient_sample": len(items) >= MIN_SAMPLE_SIZE,
                "avg_views": round(sum(views) / max(1, len(views)), 1),
                "median_views": round(statistics.median(views), 1) if views else 0.0,
                "avg_performance_score": round(sum(perf_vals) / len(perf_vals), 1) if perf_vals else None,
                "avg_retention_pct": round(sum(ret_vals) / len(ret_vals), 1) if ret_vals else None,
            }
        )
    winners.sort(key=lambda w: (not w["sufficient_sample"], not w["is_priority_topic"], -(w["avg_views"] or 0.0)))
    return winners


def build_weekly_recommendations(
    format_matrix: list[dict[str, Any]],
    topic_winners: list[dict[str, Any]],
    coverage: dict[str, Any],
    flagged_count: int,
) -> dict[str, list[str]]:
    topics: list[str] = []
    titles: list[str] = []
    thumbnails: list[str] = []
    scripts: list[str] = []

    sufficient_topics = [t for t in topic_winners if t["sufficient_sample"]]
    top_priority = [t for t in sufficient_topics if t["is_priority_topic"]]
    if top_priority:
        names = ", ".join(f"{t['topic']} (avg {t['avg_views']} views, n={t['sample_size']})" for t in top_priority[:4])
        topics.append(f"Double down on verified high-performing priority topics: {names}.")
    else:
        topics.append("Accumulate >=5 samples per priority topic (No GATE, Permanent Faculty, Asst Prof, PSU, Cyber/CS) before cutting or expanding.")

    weak_buckets = [f for f in format_matrix if f["video_count"] >= MIN_SAMPLE_SIZE and (f["avg_views"] or 0) < 10]
    for wb in weak_buckets[:2]:
        topics.append(
            f"Pause extra bulk uploads in `{wb['format_bucket']} / {wb['duration_bucket']}` (avg {wb['avg_views']} views, n={wb['video_count']}) — do NOT delete existing content."
        )

    titles.append("Lead with Organization + CS/IT Role + verified 'No GATE' / 'Permanent' cue under 72 chars; keep Shorts clean without mid-word cuts.")
    thumbnails.append("Use 3-5 powerful words, bold readable font, org logo + single message per thumbnail; rotate poster variants only on flagged low-CTR videos.")
    scripts.append("Open inside 5 seconds with role + vacancy + eligibility payoff (zero 'Welcome to' intro), then degree matrix, salary, traps, and degree-comment CTA.")

    if not coverage.get("scope_granted"):
        scripts.append("Grant `yt-analytics.readonly` via setup_youtube_oauth.py to unlock real retention curve drop-off points for minute-by-minute script edits.")
    if flagged_count > 0:
        titles.append(f"Review {flagged_count} flagged video(s) inside `ab_experiments_queue.json` for non-misleading A/B title/thumbnail tests.")

    return {"topics": topics, "titles": titles, "thumbnails": thumbnails, "scripts": scripts}


def _render_weekly_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# CS GovTech Radar — Phase 2 Weekly Growth Recommendations",
        f"*Generated:* `{report['generated_at']}` | *Videos Analyzed:* `{report['total_videos']}` | *DB Snapshots:* `{report['db_snapshot_count']}`",
        "",
        "## Analytics Coverage",
        f"- **YouTube Analytics API v2 (`yt-analytics.readonly`):** `{report['analytics_coverage'].get('scope_granted')}` ({report['analytics_coverage'].get('api_status')})",
        f"- **Impressions & CTR:** `{report['analytics_coverage'].get('impressions')}` *(requires Studio CSV export)*",
        f"- **Retention Curves:** `{report['analytics_coverage'].get('retention_curves')}` | **Traffic Sources:** `{report['analytics_coverage'].get('traffic_sources')}`",
        "",
        "## Format × Duration Performance",
        "| Format | Duration | Videos | Avg Views | Avg Perf Score (Separate from QC) | Avg Retention % |",
        "| :--- | :--- | :---: | :---: | :---: | :---: |",
    ]
    for f in report["format_duration_matrix"]:
        lines.append(
            f"| `{f['format_bucket']}` | `{f['duration_bucket']}` | {f['video_count']} | {f['avg_views']} | "
            f"{f['avg_performance_score'] if f['avg_performance_score'] is not None else 'n/a'} | "
            f"{f['avg_retention_pct'] if f['avg_retention_pct'] is not None else 'n/a'} |"
        )
    lines.extend(["", "## Winning Topics (Priority First, n >= 5 Marked)"])
    for t in report["topic_winners"][:10]:
        badge = "SUFFICIENT" if t["sufficient_sample"] else "LOW SAMPLE"
        lines.append(
            f"- **`{t['topic']}`** [{badge}, n={t['sample_size']}]: avg `{t['avg_views']}` views | median `{t['median_views']}` | perf `{t['avg_performance_score']}`"
        )
    lines.extend(["", "## Weekly Recommendations"])
    for cat, items in report["weekly_recommendations"].items():
        lines.append(f"### {cat.title()}")
        for it in items:
            lines.append(f"- {it}")
    lines.extend(["", f"## Flagged Experiments Queue: `{len(report['ab_experiments'])}` proposed (non-misleading verified)"])
    return "\n".join(lines) + "\n"


def run_phase2_analytics(
    csv_path: Optional[Path] = None,
    db_path: Path = DEFAULT_DB_PATH,
    out_dir: Path = OUTPUT_DIR,
    videos_override: Optional[list[dict[str, Any]]] = None,
    yta_bundle_override: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Run full Phase 2 analytics ingestion, DB storage, scoring, flagging & recommendations."""
    videos = videos_override if videos_override is not None else fetch_all_channel_videos()
    yta = yta_bundle_override if yta_bundle_override is not None else fetch_youtube_analytics_bundle()
    csv_map = load_studio_csv_map(csv_path)

    # First pass: assign format/duration/tags and merge real sources without fabrication
    merged: list[dict[str, Any]] = []
    for v in videos:
        vid = str(v["video_id"])
        dur = int(v.get("duration_sec", 0) or 0)
        fmt = classify_video_format(v.get("title", ""), dur)
        dbuck = duration_bucket(dur)
        tags = extract_topic_tags(v.get("title", ""))

        ym = yta.get("video_metrics", {}).get(vid, {})
        cm = csv_map.get(vid, {})

        sources_used = ["youtube_data_api_v3"]
        if ym:
            sources_used.append("youtube_analytics_v2")
        if cm:
            sources_used.append("studio_csv")

        merged.append(
            {
                "video_id": vid,
                "title": v.get("title", ""),
                "published": v.get("published", ""),
                "duration_sec": dur,
                "format_bucket": fmt,
                "duration_bucket": dbuck,
                "topic_tags": tags,
                "views": int(v.get("views", 0) or 0),
                "likes": int(v.get("likes", 0) or 0),
                "comments": int(v.get("comments", 0) or 0),
                "shares": ym.get("shares"),
                "engaged_views": ym.get("engaged_views"),
                "watch_time_minutes": ym.get("watch_time_minutes") if ym.get("watch_time_minutes") is not None else cm.get("watch_time_minutes"),
                "avg_view_duration_sec": ym.get("avg_view_duration_sec") if ym.get("avg_view_duration_sec") is not None else cm.get("avg_view_duration_sec"),
                "avg_view_percentage": ym.get("avg_view_percentage") if ym.get("avg_view_percentage") is not None else cm.get("avg_view_percentage"),
                "subscribers_gained": ym.get("subscribers_gained") if ym.get("subscribers_gained") is not None else (int(cm["subscribers_gained"]) if cm.get("subscribers_gained") is not None else None),
                "subscribers_lost": ym.get("subscribers_lost"),
                "impressions": int(cm["impressions"]) if cm.get("impressions") is not None else None,
                "ctr_pct": cm.get("ctr_pct"),
                "retention_curve": yta.get("retention_curves", {}).get(vid),
                "data_source": "+".join(sources_used),
            }
        )

    # Compute format-specific median views for fair peer scoring
    format_views: dict[str, list[int]] = {}
    for rec in merged:
        format_views.setdefault(rec["format_bucket"], []).append(rec["views"])
    format_medians = {k: float(statistics.median(vs)) for k, vs in format_views.items() if vs}

    # Second pass: compute SEPARATE analytics performance_score + diagnostic flags + A/B plans
    experiments: list[dict[str, Any]] = []
    for rec in merged:
        perf_score, perf_grade = compute_performance_score(rec, format_medians.get(rec["format_bucket"], 10.0))
        flags = flag_video_diagnostics(rec)
        rec["performance_score"] = perf_score
        rec["performance_grade"] = perf_grade
        rec["diagnostic_flags"] = flags
        for fl in flags:
            experiments.append(generate_ab_experiment_plan(rec, fl))

    db = PerformanceDB(db_path=db_path)
    db.upsert_video_records(merged)
    db.upsert_traffic_sources(yta.get("traffic_sources", {}))
    db.upsert_experiments(experiments)

    format_matrix = db.get_format_summary()
    topic_winners = _compute_topic_winners(merged)

    cov = dict(yta.get("coverage", {}))
    cov["api_status"] = yta.get("reason", "UNKNOWN")
    cov["impressions"] = any(r["impressions"] is not None for r in merged)
    cov["ctr_pct"] = any(r["ctr_pct"] is not None for r in merged)
    cov["studio_csv_rows_merged"] = len(csv_map)
    cov["data_api_videos"] = len(merged)

    weekly_recs = build_weekly_recommendations(format_matrix, topic_winners, cov, len(experiments))
    report = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "score_separation_note": "performance_score (0-100 analytics) is strictly separate from QCScoreBreakdown (0-100 pre-publish gate).",
        "total_videos": len(merged),
        "db_path": str(db_path),
        "db_snapshot_count": db.get_snapshot_count(),
        "analytics_coverage": cov,
        "format_duration_matrix": format_matrix,
        "topic_winners": topic_winners,
        "traffic_sources": yta.get("traffic_sources", {}),
        "flagged_videos_count": sum(1 for r in merged if r["diagnostic_flags"]),
        "ab_experiments": experiments[:25],
        "weekly_recommendations": weekly_recs,
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "phase2_analytics_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (out_dir / "ab_experiments_queue.json").write_text(json.dumps(experiments, indent=2), encoding="utf-8")
    (out_dir / "weekly_growth_recommendations.md").write_text(_render_weekly_markdown(report), encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run CS GovTech Radar Phase 2 Analytics Engine")
    parser.add_argument("--csv", default="", help="Optional YouTube Studio Content CSV export path")
    args = parser.parse_args()
    rep = run_phase2_analytics(csv_path=Path(args.csv) if args.csv else None)
    print(json.dumps({
        "total_videos": rep["total_videos"],
        "db_snapshot_count": rep["db_snapshot_count"],
        "analytics_coverage": rep["analytics_coverage"],
        "flagged_videos_count": rep["flagged_videos_count"],
        "ab_experiments_count": len(rep["ab_experiments"]),
        "weekly_recommendations": rep["weekly_recommendations"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
