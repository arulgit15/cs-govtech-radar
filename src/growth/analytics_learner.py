"""Master Prompt Section 10: Real-Data YouTube Analytics Learning Engine.

Computes format performance, winning title patterns, weak topics, and sample-size
guards strictly from verified YouTube Data API stats (and optional YouTube Studio
CSV export for Impressions/CTR/AVD/APV/Subs/Traffic). Never fabricates missing metrics.
"""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import re
from typing import Any, Optional

from src.config import OUTPUT_DIR
from src.integrations.youtube_uploader import _iso_duration_sec, get_youtube_service

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

_MIN_SAMPLE_FOR_CONCLUSION = 5
_PATTERN_KEYWORDS = (
    "no gate",
    "permanent",
    "assistant professor",
    "faculty",
    "nfsu",
    "bel ",
    "dfsl",
    "nit ",
    "iit ",
    "nic ",
    "isro",
    "ibps",
    "cyber",
    "jrf",
    "walkin",
    "apprentice",
)


def classify_video_format(title: str, duration_sec: int) -> str:
    tl = (title or "").lower().strip()
    if tl.startswith(("icar t4 it", "icar asrb it", "icar paper-ii")):
        return "exam_prep_icar_class"
    if "#shorts" in tl or (0 < duration_sec <= 65):
        return "youtube_short"
    if any(k in tl for k in ("top active", "top cs govt", "roadmap", "guide:", "worth joining")):
        return "compilation_or_guide"
    return "recruitment_long"


def analyze_videos(
    videos: list[dict[str, Any]],
    studio_csv_rows: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    """Compute honest, non-fabricated channel learning JSON from fetched video rows."""
    by_format: dict[str, list[dict[str, Any]]] = {}
    for v in videos:
        fmt = classify_video_format(v.get("title", ""), int(v.get("duration_sec", 0)))
        by_format.setdefault(fmt, []).append(v)

    format_summary: dict[str, dict[str, Any]] = {}
    for fmt, items in sorted(by_format.items()):
        views = [int(x.get("views", 0)) for x in items]
        likes = [int(x.get("likes", 0)) for x in items]
        comments = [int(x.get("comments", 0)) for x in items]
        avg_v = round(sum(views) / max(1, len(views)), 1)
        format_summary[fmt] = {
            "video_count": len(items),
            "total_views": sum(views),
            "avg_views": avg_v,
            "total_likes": sum(likes),
            "total_comments": sum(comments),
            "sufficient_sample": len(items) >= _MIN_SAMPLE_FOR_CONCLUSION,
        }

    # Keyword pattern performance (only across buckets with >= 3 samples, flagged if small)
    pattern_stats: list[dict[str, Any]] = []
    for kw in _PATTERN_KEYWORDS:
        matched = [v for v in videos if kw in (v.get("title", "").lower())]
        if len(matched) < 2:
            continue
        avg_v = round(sum(int(m.get("views", 0)) for m in matched) / len(matched), 1)
        pattern_stats.append(
            {
                "keyword": kw.strip(),
                "count": len(matched),
                "avg_views": avg_v,
                "sufficient_sample": len(matched) >= _MIN_SAMPLE_FOR_CONCLUSION,
            }
        )
    pattern_stats.sort(key=lambda x: (-x["avg_views"], -x["count"]))

    ranked = sorted(videos, key=lambda x: int(x.get("views", 0)), reverse=True)
    winners = [
        {"title": x["title"], "views": x["views"], "likes": x["likes"], "duration_sec": x.get("duration_sec", 0), "published": x.get("published", "")}
        for x in ranked[:10]
    ]
    weak_recent = [
        {"title": x["title"], "views": x["views"], "duration_sec": x.get("duration_sec", 0), "published": x.get("published", "")}
        for x in sorted(videos, key=lambda z: (int(z.get("views", 0)), z.get("published", "")))[:10]
    ]

    # Studio-only metrics (never fabricated — populated ONLY if CSV export supplied)
    studio_metrics: dict[str, Any] = {
        "impressions": None,
        "ctr_pct": None,
        "engaged_views": None,
        "avg_view_duration": None,
        "avg_percentage_viewed": None,
        "watch_time_hours": None,
        "subscribers_gained": None,
        "traffic_sources": None,
        "data_status": "UNAVAILABLE_REQUIRES_STUDIO_CSV_OR_YT_ANALYTICS_SCOPE",
    }
    if studio_csv_rows:
        impressions = _sum_numeric(studio_csv_rows, ("Impressions",))
        ctr_vals = _float_values(studio_csv_rows, ("Impressions click-through rate (%)", "CTR"))
        wt_hrs = _sum_numeric(studio_csv_rows, ("Watch time (hours)",))
        subs = _sum_numeric(studio_csv_rows, ("Subscribers", "Subscribers gained"))
        studio_metrics = {
            "impressions": impressions,
            "ctr_pct": round(sum(ctr_vals) / len(ctr_vals), 2) if ctr_vals else None,
            "engaged_views": None,
            "avg_view_duration": None,
            "avg_percentage_viewed": None,
            "watch_time_hours": round(wt_hrs, 2) if wt_hrs is not None else None,
            "subscribers_gained": subs,
            "traffic_sources": None,
            "data_status": "PARTIAL_FROM_STUDIO_CSV",
        }

    recommendations: list[str] = []
    rec_long = format_summary.get("recruitment_long")
    icar = format_summary.get("exam_prep_icar_class")
    if rec_long and icar and rec_long["sufficient_sample"] and icar["sufficient_sample"]:
        if rec_long["avg_views"] > icar["avg_views"] * 2:
            recommendations.append(
                f"Prioritize high-intent live CS recruitment walkthroughs (avg {rec_long['avg_views']} views) over bulk daily classroom dumps (ICAR avg {icar['avg_views']} views)."
            )
    if any(p["keyword"] == "no gate" and p["avg_views"] >= 50 for p in pattern_stats):
        recommendations.append("Lead titles/thumbnails with 'No GATE' and clear CS/IT role when genuinely verified.")
    if not studio_csv_rows:
        recommendations.append("Export YouTube Studio Advanced Analytics CSV and pass --csv to unlock exact CTR, AVD, APV, and traffic sources.")

    return {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "total_videos_analyzed": len(videos),
        "insufficient_data_warning": len(videos) < _MIN_SAMPLE_FOR_CONCLUSION,
        "format_summary": format_summary,
        "keyword_patterns": pattern_stats[:12],
        "top_winners": winners,
        "weak_performers": weak_recent,
        "studio_only_metrics": studio_metrics,
        "recommendations": recommendations,
    }


def _sum_numeric(rows: list[dict[str, Any]], keys: tuple[str, ...]) -> Optional[float]:
    vals = _float_values(rows, keys)
    return round(sum(vals), 2) if vals else None


def _float_values(rows: list[dict[str, Any]], keys: tuple[str, ...]) -> list[float]:
    out: list[float] = []
    for r in rows:
        for k in keys:
            raw = str(r.get(k, "")).replace(",", "").replace("%", "").strip()
            if raw and re.match(r"^-?\d+(\.\d+)?$", raw):
                out.append(float(raw))
                break
    return out


def fetch_all_channel_videos(max_videos: int = 200) -> list[dict[str, Any]]:
    yt = get_youtube_service()
    if not yt:
        return []
    ch = yt.channels().list(part="contentDetails", mine=True).execute().get("items", [])
    if not ch:
        return []
    pl_id = ch[0]["contentDetails"]["relatedPlaylists"]["uploads"]
    raw_items: list[dict[str, Any]] = []
    token = None
    while len(raw_items) < max_videos:
        resp = yt.playlistItems().list(part="snippet,contentDetails", playlistId=pl_id, maxResults=50, pageToken=token).execute()
        raw_items.extend(resp.get("items", []))
        token = resp.get("nextPageToken")
        if not token:
            break

    out: list[dict[str, Any]] = []
    for i in range(0, len(raw_items), 50):
        ids = [it["contentDetails"]["videoId"] for it in raw_items[i : i + 50] if it.get("contentDetails", {}).get("videoId")]
        if not ids:
            continue
        v_resp = yt.videos().list(part="snippet,statistics,contentDetails", id=",".join(ids)).execute()
        for v in v_resp.get("items", []):
            st = v.get("statistics", {})
            out.append(
                {
                    "video_id": v["id"],
                    "title": v["snippet"]["title"],
                    "published": str(v["snippet"].get("publishedAt", ""))[:10],
                    "duration_sec": _iso_duration_sec(str(v.get("contentDetails", {}).get("duration", ""))),
                    "views": int(st.get("viewCount", 0)),
                    "likes": int(st.get("likeCount", 0)),
                    "comments": int(st.get("commentCount", 0)),
                }
            )
    return out


def run_analytics_learning(csv_path: Optional[Path] = None, out_path: Optional[Path] = None) -> dict[str, Any]:
    videos = fetch_all_channel_videos()
    csv_rows: Optional[list[dict[str, Any]]] = None
    if csv_path and csv_path.exists():
        with csv_path.open("r", encoding="utf-8-sig", errors="ignore") as fh:
            csv_rows = list(csv.DictReader(fh))
    report = analyze_videos(videos, studio_csv_rows=csv_rows)
    dest = out_path or (OUTPUT_DIR / "analytics_learning_report.json")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(report, indent=2), encoding="utf-8")
    logger.info("Analytics learning report saved (%d videos) -> %s", len(videos), dest)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate real-data CS GovTech Radar analytics learning report")
    parser.add_argument("--csv", default="", help="Optional path to YouTube Studio exported CSV")
    args = parser.parse_args()
    rep = run_analytics_learning(csv_path=Path(args.csv) if args.csv else None)
    print(json.dumps(rep, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
