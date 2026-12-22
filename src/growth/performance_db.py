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

CREATE TABLE IF NOT EXISTS studio_csv_imports (
    file_sha256 TEXT PRIMARY KEY,
    file_name TEXT NOT NULL,
    imported_at TEXT NOT NULL,
    rows_total INTEGER NOT NULL DEFAULT 0,
    rows_merged INTEGER NOT NULL DEFAULT 0,
    rows_skipped INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS experiment_results (
    result_id TEXT PRIMARY KEY,
    experiment_id TEXT NOT NULL,
    measured_at TEXT NOT NULL,
    variant_label TEXT NOT NULL,
    impressions INTEGER,
    ctr_pct REAL,
    views INTEGER DEFAULT 0,
    engaged_views INTEGER,
    avg_view_percentage REAL,
    watch_time_minutes REAL,
    subscribers_gained INTEGER,
    outcome_status TEXT NOT NULL,
    FOREIGN KEY (experiment_id) REFERENCES ab_experiments(experiment_id)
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

    def has_csv_import(self, file_sha256: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM studio_csv_imports WHERE file_sha256 = ?",
                (file_sha256,),
            ).fetchone()
            return row is not None

    def record_csv_import(
        self,
        file_sha256: str,
        file_name: str,
        rows_total: int,
        rows_merged: int,
        rows_skipped: int,
    ) -> None:
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO studio_csv_imports (file_sha256, file_name, imported_at, rows_total, rows_merged, rows_skipped)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(file_sha256) DO UPDATE SET
                    imported_at=excluded.imported_at,
                    rows_total=excluded.rows_total,
                    rows_merged=excluded.rows_merged,
                    rows_skipped=excluded.rows_skipped
                """,
                (file_sha256, file_name, now_iso, rows_total, rows_merged, rows_skipped),
            )

    def get_csv_imports(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM studio_csv_imports ORDER BY imported_at DESC"
            ).fetchall()
            return [dict(r) for r in rows]

    def record_experiment_result(
        self,
        experiment_id: str,
        variant_label: str,
        metrics: dict[str, Any],
        outcome_status: str,
    ) -> str:
        measured_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        day_key = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        result_id = f"{experiment_id}-{variant_label}-{day_key}"
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO experiment_results (
                    result_id, experiment_id, measured_at, variant_label,
                    impressions, ctr_pct, views, engaged_views, avg_view_percentage,
                    watch_time_minutes, subscribers_gained, outcome_status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(result_id) DO UPDATE SET
                    measured_at=excluded.measured_at,
                    impressions=excluded.impressions,
                    ctr_pct=excluded.ctr_pct,
                    views=excluded.views,
                    engaged_views=excluded.engaged_views,
                    avg_view_percentage=excluded.avg_view_percentage,
                    watch_time_minutes=excluded.watch_time_minutes,
                    subscribers_gained=excluded.subscribers_gained,
                    outcome_status=excluded.outcome_status
                """,
                (
                    result_id,
                    experiment_id,
                    measured_at,
                    variant_label,
                    metrics.get("impressions"),
                    metrics.get("ctr_pct"),
                    int(metrics.get("views", 0) or 0),
                    metrics.get("engaged_views"),
                    metrics.get("avg_view_percentage"),
                    metrics.get("watch_time_minutes"),
                    metrics.get("subscribers_gained"),
                    outcome_status,
                ),
            )
            conn.execute(
                "UPDATE ab_experiments SET status = ? WHERE experiment_id = ?",
                (outcome_status, experiment_id),
            )
        return result_id

    def get_experiments_with_status(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM ab_experiments ORDER BY created_at DESC"
            ).fetchall()
            out: list[dict[str, Any]] = []
            for r in rows:
                d = dict(r)
                d["alt_titles"] = json.loads(d.pop("alt_titles_json", "[]"))
                d["alt_thumbnails"] = json.loads(d.pop("alt_thumbnails_json", "[]"))
                out.append(d)
            return out

    def get_latest_video_snapshots(self) -> list[dict[str, Any]]:
        sql = """
        WITH latest AS (
            SELECT s.*, ROW_NUMBER() OVER (PARTITION BY s.video_id ORDER BY s.snapshot_date DESC) AS rn
            FROM video_snapshots s
        )
        SELECT v.video_id, v.title, v.published_at, v.duration_sec, v.format_bucket, v.duration_bucket,
               v.topic_tags_json, l.*
        FROM latest l
        JOIN videos v ON v.video_id = l.video_id
        WHERE l.rn = 1
        ORDER BY l.views DESC
        """
        with self._connect() as conn:
            out: list[dict[str, Any]] = []
            for r in conn.execute(sql).fetchall():
                d = dict(r)
                d["topic_tags"] = json.loads(d.pop("topic_tags_json", "[]"))
                d["diagnostic_flags"] = json.loads(d.pop("diagnostic_flags_json", "[]"))
                out.append(d)
            return out
