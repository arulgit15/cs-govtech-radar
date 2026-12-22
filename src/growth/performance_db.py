"""Phase 2 Format-Specific SQLite Performance Database (strictly separate from QC scores)."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any, Optional

from src.config import OUTPUT_DIR

DEFAULT_DB_PATH = OUTPUT_DIR / "performance_db.sqlite"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS videos (
    video_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    published_at TEXT,
    duration_sec INTEGER DEFAULT 0,
    format_bucket TEXT NOT NULL,
    duration_bucket TEXT NOT NULL,
    topic_tags_json TEXT DEFAULT '[]',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS video_snapshots (
    video_id TEXT NOT NULL,
    snapshot_date TEXT NOT NULL,
    views INTEGER DEFAULT 0,
    likes INTEGER DEFAULT 0,
    comments INTEGER DEFAULT 0,
    shares INTEGER,
    engaged_views INTEGER,
    watch_time_minutes REAL,
    avg_view_duration_sec REAL,
    avg_view_percentage REAL,
    subscribers_gained INTEGER,
    subscribers_lost INTEGER,
    impressions INTEGER,
    ctr_pct REAL,
    performance_score REAL,
    performance_grade TEXT,
    diagnostic_flags_json TEXT DEFAULT '[]',
    retention_curve_json TEXT,
    data_source TEXT NOT NULL,
    PRIMARY KEY (video_id, snapshot_date),
    FOREIGN KEY (video_id) REFERENCES videos(video_id)
);

CREATE TABLE IF NOT EXISTS traffic_source_snapshots (
    snapshot_date TEXT NOT NULL,
    source_type TEXT NOT NULL,
    views REAL DEFAULT 0,
    watch_time_minutes REAL DEFAULT 0,
    PRIMARY KEY (snapshot_date, source_type)
);

CREATE TABLE IF NOT EXISTS ab_experiments (
    experiment_id TEXT PRIMARY KEY,
    video_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    flag_type TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'PROPOSED',
    control_title TEXT NOT NULL,
    alt_titles_json TEXT NOT NULL,
    alt_thumbnails_json TEXT NOT NULL,
    hypothesis TEXT NOT NULL,
    non_misleading_verified INTEGER NOT NULL DEFAULT 1,
    FOREIGN KEY (video_id) REFERENCES videos(video_id)
);
"""


class PerformanceDB:
    """Lightweight SQLite store for longitudinal YouTube analytics & format benchmarks."""

    def __init__(self, db_path: Path = DEFAULT_DB_PATH):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA_SQL)

    def upsert_video_records(
        self,
        records: list[dict[str, Any]],
        snapshot_date: Optional[str] = None,
    ) -> int:
        snap = snapshot_date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        count = 0
        with self._connect() as conn:
            for r in records:
                vid = str(r["video_id"])
                conn.execute(
                    """
                    INSERT INTO videos (video_id, title, published_at, duration_sec, format_bucket, duration_bucket, topic_tags_json, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(video_id) DO UPDATE SET
                        title=excluded.title,
                        published_at=excluded.published_at,
                        duration_sec=excluded.duration_sec,
                        format_bucket=excluded.format_bucket,
                        duration_bucket=excluded.duration_bucket,
                        topic_tags_json=excluded.topic_tags_json,
                        updated_at=excluded.updated_at
                    """,
                    (
                        vid,
                        r.get("title", ""),
                        r.get("published", ""),
                        int(r.get("duration_sec", 0) or 0),
                        r.get("format_bucket", "recruitment_long"),
                        r.get("duration_bucket", "unknown"),
                        json.dumps(r.get("topic_tags", [])),
                        now_iso,
                    ),
                )
                conn.execute(
                    """
                    INSERT INTO video_snapshots (
                        video_id, snapshot_date, views, likes, comments, shares, engaged_views,
                        watch_time_minutes, avg_view_duration_sec, avg_view_percentage,
                        subscribers_gained, subscribers_lost, impressions, ctr_pct,
                        performance_score, performance_grade, diagnostic_flags_json,
                        retention_curve_json, data_source
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(video_id, snapshot_date) DO UPDATE SET
                        views=excluded.views,
                        likes=excluded.likes,
                        comments=excluded.comments,
                        shares=excluded.shares,
                        engaged_views=excluded.engaged_views,
                        watch_time_minutes=excluded.watch_time_minutes,
                        avg_view_duration_sec=excluded.avg_view_duration_sec,
                        avg_view_percentage=excluded.avg_view_percentage,
                        subscribers_gained=excluded.subscribers_gained,
                        subscribers_lost=excluded.subscribers_lost,
                        impressions=excluded.impressions,
                        ctr_pct=excluded.ctr_pct,
                        performance_score=excluded.performance_score,
                        performance_grade=excluded.performance_grade,
                        diagnostic_flags_json=excluded.diagnostic_flags_json,
                        retention_curve_json=excluded.retention_curve_json,
                        data_source=excluded.data_source
                    """,
                    (
                        vid,
                        snap,
                        int(r.get("views", 0) or 0),
                        int(r.get("likes", 0) or 0),
                        int(r.get("comments", 0) or 0),
                        r.get("shares"),
                        r.get("engaged_views"),
                        r.get("watch_time_minutes"),
                        r.get("avg_view_duration_sec"),
                        r.get("avg_view_percentage"),
                        r.get("subscribers_gained"),
                        r.get("subscribers_lost"),
                        r.get("impressions"),
                        r.get("ctr_pct"),
                        r.get("performance_score"),
                        r.get("performance_grade"),
                        json.dumps(r.get("diagnostic_flags", [])),
                        json.dumps(r.get("retention_curve")) if r.get("retention_curve") else None,
                        r.get("data_source", "youtube_data_api_v3"),
                    ),
                )
                count += 1
        return count

    def upsert_traffic_sources(
        self,
        traffic_sources: dict[str, dict[str, float]],
        snapshot_date: Optional[str] = None,
    ) -> int:
        if not traffic_sources:
            return 0
        snap = snapshot_date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
        with self._connect() as conn:
            for src_type, metrics in traffic_sources.items():
                conn.execute(
                    """
                    INSERT INTO traffic_source_snapshots (snapshot_date, source_type, views, watch_time_minutes)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(snapshot_date, source_type) DO UPDATE SET
                        views=excluded.views,
                        watch_time_minutes=excluded.watch_time_minutes
                    """,
                    (
                        snap,
                        src_type,
                        float(metrics.get("views", 0.0) or 0.0),
                        float(metrics.get("watch_time_minutes", 0.0) or 0.0),
                    ),
                )
        return len(traffic_sources)

    def upsert_experiments(self, experiments: list[dict[str, Any]]) -> int:
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        with self._connect() as conn:
            for exp in experiments:
                conn.execute(
                    """
                    INSERT INTO ab_experiments (
                        experiment_id, video_id, created_at, flag_type, status,
                        control_title, alt_titles_json, alt_thumbnails_json,
                        hypothesis, non_misleading_verified
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(experiment_id) DO UPDATE SET
                        alt_titles_json=excluded.alt_titles_json,
                        alt_thumbnails_json=excluded.alt_thumbnails_json,
                        hypothesis=excluded.hypothesis
                    """,
                    (
                        exp["experiment_id"],
                        exp["video_id"],
                        now_iso,
                        exp["flag_type"],
                        exp.get("status", "PROPOSED"),
                        exp["control_title"],
                        json.dumps(exp["alt_titles"]),
                        json.dumps(exp["alt_thumbnail_concepts"]),
                        exp["hypothesis"],
                        1 if exp.get("non_misleading_verified", True) else 0,
                    ),
                )
        return len(experiments)

    def get_format_summary(self) -> list[dict[str, Any]]:
        """Query latest snapshot per video grouped by format_bucket & duration_bucket."""
        sql = """
        WITH latest AS (
            SELECT s.*, ROW_NUMBER() OVER (PARTITION BY s.video_id ORDER BY s.snapshot_date DESC) AS rn
            FROM video_snapshots s
        )
        SELECT
            v.format_bucket,
            v.duration_bucket,
            COUNT(*) AS video_count,
            SUM(l.views) AS total_views,
            ROUND(AVG(l.views), 1) AS avg_views,
            ROUND(AVG(l.performance_score), 1) AS avg_performance_score,
            ROUND(AVG(l.avg_view_percentage), 1) AS avg_retention_pct,
            ROUND(AVG(l.ctr_pct), 2) AS avg_ctr_pct,
            SUM(COALESCE(l.subscribers_gained, 0)) AS total_subs_gained
        FROM latest l
        JOIN videos v ON v.video_id = l.video_id
        WHERE l.rn = 1
        GROUP BY v.format_bucket, v.duration_bucket
        ORDER BY avg_views DESC
        """
        with self._connect() as conn:
            return [dict(row) for row in conn.execute(sql).fetchall()]

    def get_snapshot_count(self) -> int:
        with self._connect() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM video_snapshots").fetchone()[0])

    def get_experiment_count(self) -> int:
        with self._connect() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM ab_experiments").fetchone()[0])
