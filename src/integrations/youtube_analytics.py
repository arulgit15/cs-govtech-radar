"""YouTube Analytics API v2 client (yt-analytics.readonly) with graceful scope fallback.

Collects real channel & per-video analytics wherever permitted:
- views, engagedViews (when supported), estimatedMinutesWatched,
  averageViewDuration, averageViewPercentage, subscribersGained,
  subscribersLost, likes, comments, shares
- traffic sources (dimension=insightTrafficSourceType)
- audience retention curves (dimension=elapsedVideoTimeRatio)

Honesty note: Standard YouTube Analytics API v2 `reports.query` does NOT expose
thumbnail `impressions` or `impressionsCtr`. Those fields remain None unless
supplied via a YouTube Studio CSV export or Reporting API bulk CSV.
"""

from __future__ import annotations

from datetime import date, timedelta
import logging
from typing import Any, Optional

from googleapiclient.discovery import build

from src.integrations.google_oauth import get_google_oauth_credentials, has_oauth_scope

logger = logging.getLogger(__name__)

YT_ANALYTICS_SCOPE = "https://www.googleapis.com/auth/yt-analytics.readonly"


def _rows_to_dicts(resp: dict[str, Any]) -> list[dict[str, Any]]:
    headers = [h.get("name", f"col_{i}") for i, h in enumerate(resp.get("columnHeaders", []))]
    out: list[dict[str, Any]] = []
    for row in resp.get("rows", []) or []:
        out.append({headers[i]: row[i] for i in range(min(len(headers), len(row)))})
    return out


def fetch_youtube_analytics_bundle(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    max_videos: int = 200,
    retention_top_n: int = 15,
) -> dict[str, Any]:
    """Query YouTube Analytics API v2 safely; degrade cleanly if scope is not yet granted."""
    end_dt = end_date or date.today().isoformat()
    start_dt = start_date or (date.today() - timedelta(days=90)).isoformat()

    base_coverage = {
        "api_connected": False,
        "scope_granted": False,
        "impressions": False,
        "ctr_pct": False,
        "engaged_views": False,
        "average_view_duration": False,
        "average_view_percentage": False,
        "watch_time_minutes": False,
        "subscribers_gained": False,
        "traffic_sources": False,
        "retention_curves": False,
        "date_range": {"start": start_dt, "end": end_dt},
    }

    creds = get_google_oauth_credentials()
    if not creds:
        return {
            "available": False,
            "reason": "OAUTH_CREDENTIALS_MISSING",
            "coverage": base_coverage,
            "video_metrics": {},
            "traffic_sources": {},
            "retention_curves": {},
        }

    if not has_oauth_scope(YT_ANALYTICS_SCOPE, creds):
        logger.warning(
            "OAuth token lacks %s; re-run `python -m src.scripts_local.setup_youtube_oauth` "
            "after enabling YouTube Analytics API in Google Cloud Console.",
            YT_ANALYTICS_SCOPE,
        )
        return {
            "available": False,
            "reason": "MISSING_YT_ANALYTICS_READONLY_SCOPE",
            "action_required": "Enable YouTube Analytics API in Cloud Console and re-run setup_youtube_oauth.py",
            "coverage": base_coverage,
            "video_metrics": {},
            "traffic_sources": {},
            "retention_curves": {},
        }

    base_coverage["scope_granted"] = True
    try:
        yta = build("youtubeAnalytics", "v2", credentials=creds)
    except Exception as exc:
        logger.warning("Could not initialize youtubeAnalytics v2 client: %s", exc)
        return {
            "available": False,
            "reason": f"CLIENT_INIT_FAILED: {exc}",
            "coverage": base_coverage,
            "video_metrics": {},
            "traffic_sources": {},
            "retention_curves": {},
        }

    # 1. Per-video metrics (try with engagedViews first, fallback cleanly if rejected)
    metric_sets = [
        "views,engagedViews,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,subscribersGained,subscribersLost,likes,comments,shares",
        "views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,subscribersGained,subscribersLost,likes,comments,shares",
    ]
    video_metrics: dict[str, dict[str, Any]] = {}
    used_engaged = False
    last_err = ""
    for m_str in metric_sets:
        try:
            resp = yta.reports().query(
                ids="channel==MINE",
                startDate=start_dt,
                endDate=end_dt,
                metrics=m_str,
                dimensions="video",
                sort="-views",
                maxResults=max_videos,
            ).execute()
            rows = _rows_to_dicts(resp)
            used_engaged = "engagedViews" in m_str
            for r in rows:
                vid = str(r.get("video", "")).strip()
                if not vid:
                    continue
                video_metrics[vid] = {
                    "views": int(r.get("views", 0) or 0),
                    "engaged_views": int(r["engagedViews"]) if used_engaged and r.get("engagedViews") is not None else None,
                    "watch_time_minutes": float(r.get("estimatedMinutesWatched", 0.0) or 0.0),
                    "avg_view_duration_sec": float(r.get("averageViewDuration", 0.0) or 0.0),
                    "avg_view_percentage": float(r.get("averageViewPercentage", 0.0) or 0.0),
                    "subscribers_gained": int(r.get("subscribersGained", 0) or 0),
                    "subscribers_lost": int(r.get("subscribersLost", 0) or 0),
                    "likes": int(r.get("likes", 0) or 0),
                    "comments": int(r.get("comments", 0) or 0),
                    "shares": int(r.get("shares", 0) or 0),
                }
            base_coverage["api_connected"] = True
            base_coverage["engaged_views"] = used_engaged
            base_coverage["average_view_duration"] = True
            base_coverage["average_view_percentage"] = True
            base_coverage["watch_time_minutes"] = True
            base_coverage["subscribers_gained"] = True
            break
        except Exception as exc:
            last_err = str(exc)
            logger.warning("YouTube Analytics query fallback (%s): %s", "engagedViews" if "engagedViews" in m_str else "core", last_err[:180])

    if not base_coverage["api_connected"]:
        return {
            "available": False,
            "reason": f"ANALYTICS_QUERY_FAILED: {last_err[:200]}",
            "coverage": base_coverage,
            "video_metrics": {},
            "traffic_sources": {},
            "retention_curves": {},
        }

    # 2. Channel-level traffic sources breakdown
    traffic_sources: dict[str, dict[str, float]] = {}
    try:
        ts_resp = yta.reports().query(
            ids="channel==MINE",
            startDate=start_dt,
            endDate=end_dt,
            metrics="views,estimatedMinutesWatched",
            dimensions="insightTrafficSourceType",
            sort="-views",
        ).execute()
        for r in _rows_to_dicts(ts_resp):
            src = str(r.get("insightTrafficSourceType", "UNKNOWN"))
            traffic_sources[src] = {
                "views": float(r.get("views", 0) or 0),
                "watch_time_minutes": float(r.get("estimatedMinutesWatched", 0.0) or 0.0),
            }
        base_coverage["traffic_sources"] = bool(traffic_sources)
    except Exception as exc:
        logger.warning("Traffic source query skipped: %s", exc)

    # 3. Per-video retention curves for top N videos (keeps quota light)
    retention_curves: dict[str, list[dict[str, float]]] = {}
    top_vids = list(video_metrics.keys())[:retention_top_n]
    for vid in top_vids:
        try:
            rc_resp = yta.reports().query(
                ids="channel==MINE",
                startDate=start_dt,
                endDate=end_dt,
                metrics="audienceWatchRatio,relativeRetentionPerformance",
                dimensions="elapsedVideoTimeRatio",
                filters=f"video=={vid}",
                sort="elapsedVideoTimeRatio",
            ).execute()
            curve = [
                {
                    "elapsed_ratio": round(float(r.get("elapsedVideoTimeRatio", 0.0) or 0.0), 3),
                    "watch_ratio": round(float(r.get("audienceWatchRatio", 0.0) or 0.0), 4),
                    "relative_retention": round(float(r.get("relativeRetentionPerformance", 0.0) or 0.0), 4),
                }
                for r in _rows_to_dicts(rc_resp)
            ]
            if curve:
                retention_curves[vid] = curve
        except Exception as exc:
            logger.debug("Retention curve skipped for %s: %s", vid, exc)
    base_coverage["retention_curves"] = bool(retention_curves)

    return {
        "available": True,
        "reason": "OK",
        "coverage": base_coverage,
        "video_metrics": video_metrics,
        "traffic_sources": traffic_sources,
        "retention_curves": retention_curves,
    }
