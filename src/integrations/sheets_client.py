"""Google Sheets database client (4-tab CS GovTech Radar OS with Evergreen & Roundup support)."""

from __future__ import annotations

from datetime import date, datetime, timezone
import json
import logging
from pathlib import Path
import re
from typing import Any, Optional

import gspread
from google.oauth2.service_account import Credentials as ServiceAccountCredentials

from src.config import CONFIG_DIR, get_env, load_org_master
from src.integrations.google_oauth import get_google_oauth_credentials
from src.models import DegreeMatrix, VerifiedJob
from src.radar.date_parser import is_job_live, parse_indian_date, resolve_deadline, today_ist

logger = logging.getLogger(__name__)

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

JOBS_HEADERS = [
    "Job_ID",
    "Organization",
    "Org_Category",
    "Job_Title",
    "Recruitment_Type",
    "Advt_Number",
    "Official_URL",
    "Notification_PDF",
    "PDF_SHA256",
    "Notification_Date",
    "Last_Verified_Date",
    "Vacancy_Count",
    "Degree_Requirements",
    "Experience_Requirements",
    "Age",
    "Salary",
    "Selection_Process",
    "Application_Fee",
    "Deadline",
    "CS_Relevance_Score",
    "Source_Confidence_Score",
    "Opportunity_Score",
    "Video_Priority",
    "Approval_Status",
    "Script_Status",
    "Video_Status",
    "Thumbnail_Status",
    "Upload_Status",
    "Video_URL",
    "Shorts_URL",
    "Update_Status",
    "Recommended_Title",
    "Pinned_Comment",
    "Raw_JSON",
]

ORG_HEADERS = [
    "Org_ID",
    "Org_Name",
    "Category",
    "Official_Domain",
    "Careers_URL",
    "Cadence_Hours",
    "Keywords",
]

EVERGREEN_HEADERS = [
    "Idea_ID",
    "Bucket",
    "Topic",
    "Target_Audience",
    "Suggested_Title",
    "Evergreen_Score",
    "Approval_Status",
    "Video_URL",
]

ANALYTICS_HEADERS = [
    "Synced_At",
    "Video_ID",
    "Title",
    "Views",
    "Likes",
    "Comments",
]


def _load_evergreen_seed() -> list[dict[str, Any]]:
    path = CONFIG_DIR / "evergreen_seed.json"
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


class SheetsClient:
    """Thin gspread wrapper for reading/updating CS GovTech Radar Google Sheets."""

    def __init__(self, spreadsheet: gspread.Spreadsheet):
        self.sheet = spreadsheet
        self._eg_synced = False

    @classmethod
    def from_env_optional(cls) -> Optional["SheetsClient"]:
        sheet_id = get_env("GOOGLE_SHEET_ID")
        if not sheet_id or sheet_id == "your_google_sheet_id_here":
            return None

        sa_json = get_env("GOOGLE_SERVICE_ACCOUNT_JSON")
        sa_file = get_env("GOOGLE_SERVICE_ACCOUNT_FILE", "service_account.json")

        if sa_json:
            info = json.loads(sa_json)
            creds = ServiceAccountCredentials.from_service_account_info(info, scopes=SCOPES)
        elif Path(sa_file).exists():
            creds = ServiceAccountCredentials.from_service_account_file(sa_file, scopes=SCOPES)
        else:
            creds = get_google_oauth_credentials()
            if creds is None:
                logger.warning("Neither Service Account nor Google OAuth credentials configured; Sheets disabled.")
                return None

        gc = gspread.authorize(creds)
        return cls(gc.open_by_key(sheet_id))

    def _ensure_tab(self, title: str, headers: list[str]) -> gspread.Worksheet:
        try:
            ws = self.sheet.worksheet(title)
        except gspread.WorksheetNotFound:
            ws = self.sheet.add_worksheet(title=title, rows=1000, cols=len(headers) + 2)
        existing = ws.row_values(1)
        if existing != headers:
            ws.update("A1", [headers])
        return ws

    def initialize_schema(self, refresh_org_master: bool = True) -> None:
        """Create all 4 tabs and seed Org_Master + Evergreen_Queue."""
        org_ws = self._ensure_tab("Org_Master", ORG_HEADERS)
        self._ensure_tab("Jobs_Master", JOBS_HEADERS)
        eg_ws = self._ensure_tab("Evergreen_Queue", EVERGREEN_HEADERS)
        self._ensure_tab("Analytics_Daily", ANALYTICS_HEADERS)

        existing_orgs = {r[0] for r in org_ws.get_all_values()[1:] if r}
        if refresh_org_master or not existing_orgs:
            new_org_rows = [
                [
                    o["org_id"],
                    o["org_name"],
                    o["category"],
                    o["domain"],
                    o["careers_url"],
                    str(o["cadence_hours"]),
                    ", ".join(o.get("keywords", [])),
                ]
                for o in load_org_master()
                if o["org_id"] not in existing_orgs
            ]
            if new_org_rows:
                org_ws.append_rows(new_org_rows)

        existing_eg = {r[0] for r in eg_ws.get_all_values()[1:] if r}
        new_eg_rows = [
            [
                item["idea_id"],
                item["bucket"],
                item["topic"],
                item["target_audience"],
                item["suggested_title"],
                str(item["evergreen_score"]),
                "QUEUED",
                "",
            ]
            for item in _load_evergreen_seed()
            if item["idea_id"] not in existing_eg
        ]
        if new_eg_rows:
            eg_ws.append_rows(new_eg_rows)

    def get_existing_pdf_hashes(self) -> set[str]:
        ws = self._ensure_tab("Jobs_Master", JOBS_HEADERS)
        col_idx = JOBS_HEADERS.index("PDF_SHA256") + 1
        vals = ws.col_values(col_idx)[1:]
        return {v.strip() for v in vals if v.strip()}

    @staticmethod
    def normalize_job_signature(org: str, title: str) -> tuple[str, str]:
        """Return canonical (org, title) key to prevent duplicate listings across portals."""
        org_k = re.sub(r"[^a-z0-9]+", "", (org or "").split("(")[0].lower())
        title_k = re.sub(r"[^a-z0-9]+", "", (title or "").lower())[:48]
        return org_k, title_k

    def get_existing_job_signatures(self) -> set[tuple[str, str]]:
        """Return canonical signatures for currently Active jobs in Jobs_Master."""
        ws = self._ensure_tab("Jobs_Master", JOBS_HEADERS)
        records = ws.get_all_records()
        sigs: set[tuple[str, str]] = set()
        for rec in records:
            if str(rec.get("Update_Status", "")) != "Active":
                continue
            sigs.add(self.normalize_job_signature(str(rec.get("Organization", "")), str(rec.get("Job_Title", ""))))
        return sigs

    def get_existing_job_ids(self) -> set[str]:
        """Return existing non-placeholder Job_ID values currently in Jobs_Master."""
        ws = self._ensure_tab("Jobs_Master", JOBS_HEADERS)
        vals = ws.col_values(1)[1:]
        return {
            v.strip()
            for v in vals
            if v.strip() and v.strip().lower() != "not disclosed"
        }

    def append_job(self, job: VerifiedJob, approval_override: Optional[str] = None) -> int:
        ws = self._ensure_tab("Jobs_Master", JOBS_HEADERS)
        if approval_override:
            approval = approval_override
        else:
            approval = "PENDING_REVIEW" if job.source_confidence_score >= 75 else "BLOCKED_VERIFY"
        row = [
            job.job_id,
            job.organization,
            job.org_category,
            job.job_title,
            job.recruitment_type,
            job.advt_number,
            job.official_url,
            job.notification_pdf,
            job.pdf_sha256,
            job.notification_date,
            job.last_verified_date,
            job.vacancy_count,
            job.degree_matrix.model_dump_json(),
            job.experience_requirements,
            job.age_limit,
            job.salary,
            job.selection_process,
            job.application_fee,
            job.deadline,
            str(job.cs_relevance_score),
            str(job.source_confidence_score),
            str(job.opportunity_score),
            job.video_priority,
            approval,
            "Not_Started",
            "Queued",
            "Pending",
            "Not_Uploaded",
            "",
            "",
            "Active",
            "",
            "",
            job.model_dump_json(),
        ]
        resp = ws.append_row(row, value_input_option="USER_ENTERED")
        if isinstance(resp, dict):
            rng = str(resp.get("updates", {}).get("updatedRange", ""))
            m = re.search(r"(\d+)$", rng)
            if m:
                return int(m.group(1))
        return 0

    def get_approved_jobs(self) -> list[tuple[int, VerifiedJob, str]]:
        """Return (row_number, VerifiedJob, approval_status) for live APPROVED_LONG or APPROVED_SHORT."""
        ws = self._ensure_tab("Jobs_Master", JOBS_HEADERS)
        records = ws.get_all_records()
        today = today_ist()
        status_col = JOBS_HEADERS.index("Update_Status") + 1
        out: list[tuple[int, VerifiedJob, str]] = []
        for idx, rec in enumerate(records, start=2):
            status = str(rec.get("Approval_Status", "")).strip().upper()
            upload = str(rec.get("Upload_Status", "")).strip()
            update_st = str(rec.get("Update_Status", "")).strip()
            if status in ("APPROVED_LONG", "APPROVED_SHORT") and upload in ("", "Not_Uploaded", "Rendered_Local", "Upload_Failed_Retry") and update_st != "Closed":
                raw_json = str(rec.get("Raw_JSON", "")).strip()
                if raw_json:
                    job = VerifiedJob.model_validate_json(raw_json)
                else:
                    job = VerifiedJob(
                        job_id=str(rec.get("Job_ID", f"ROW-{idx}")),
                        organization=str(rec.get("Organization", "")),
                        org_category=str(rec.get("Org_Category", "")),
                        job_title=str(rec.get("Job_Title", "")),
                        recruitment_type=str(rec.get("Recruitment_Type", "Unknown")) or "Unknown",  # type: ignore[arg-type]
                        official_url=str(rec.get("Official_URL", "")),
                        notification_pdf=str(rec.get("Notification_PDF", "")),
                        notification_date=str(rec.get("Notification_Date", "")),
                        deadline=str(rec.get("Deadline", "")),
                        salary=str(rec.get("Salary", "Not Disclosed")),
                        vacancy_count=str(rec.get("Vacancy_Count", "Not Disclosed")),
                        degree_matrix=DegreeMatrix(),
                    )
                live, reason = is_job_live(
                    job.deadline,
                    notification_date_str=job.notification_date,
                    job_title=job.job_title,
                    job_id=job.job_id,
                    today=today,
                )
                if not live:
                    logger.info("Skipping & closing expired approved row %d (%s): %s", idx, job.job_id, reason)
                    ws.update_cell(idx, status_col, "Closed")
                    continue
                out.append((idx, job, status))
        return out

    def get_active_roundup_jobs(self) -> list[dict[str, Any]]:
        """Return strictly live verified jobs eligible for Sunday Weekly CS Recruitment Radar."""
        ws = self._ensure_tab("Jobs_Master", JOBS_HEADERS)
        records = ws.get_all_records()
        today = today_ist()
        active: list[dict[str, Any]] = []
        seen_sigs: set[tuple[str, str]] = set()
        for rec in records:
            if str(rec.get("Update_Status", "")) != "Active":
                continue
            try:
                conf = int(rec.get("Source_Confidence_Score", 0) or 0)
            except ValueError:
                conf = 0
            if conf < 75:
                continue

            dl = str(rec.get("Deadline", ""))
            notif = str(rec.get("Notification_Date", ""))
            title = str(rec.get("Job_Title", ""))
            jid = str(rec.get("Job_ID", ""))
            live, _ = is_job_live(dl, notif, title, jid, today=today, max_undated_age_days=21)
            if not live:
                continue

            # Roundup requires either an explicit upcoming deadline (>= today) or a recent notice within 21 days
            resolved_dl = resolve_deadline(dl, notif)
            notif_dt = parse_indian_date(notif)
            if not resolved_dl and (not notif_dt or (today - notif_dt).days > 21):
                continue

            sig = self.normalize_job_signature(str(rec.get("Organization", "")), title)
            if sig in seen_sigs:
                continue
            seen_sigs.add(sig)
            active.append(rec)
        return active

    def has_job_id(self, job_id: str) -> bool:
        ws = self._ensure_tab("Jobs_Master", JOBS_HEADERS)
        ids = {v.strip() for v in ws.col_values(1)[1:] if v.strip()}
        return job_id in ids

    def sync_evergreen_backlog(self) -> int:
        """Append any newly added Evergreen seed topics (e.g. EG-031..EG-100) into live Sheet once."""
        if getattr(self, "_eg_synced", False):
            return 0
        self._eg_synced = True
        eg_ws = self._ensure_tab("Evergreen_Queue", EVERGREEN_HEADERS)
        existing_eg = {r[0].strip() for r in eg_ws.get_all_values()[1:] if r and r[0].strip()}
        new_eg_rows = [
            [
                item["idea_id"],
                item["bucket"],
                item["topic"],
                item["target_audience"],
                item["suggested_title"],
                str(item["evergreen_score"]),
                "QUEUED",
                "",
            ]
            for item in _load_evergreen_seed()
            if item["idea_id"] not in existing_eg
        ]
        if new_eg_rows:
            eg_ws.append_rows(new_eg_rows)
            logger.info("Synced %d new Evergreen growth topics into Evergreen_Queue.", len(new_eg_rows))
        return len(new_eg_rows)

    def get_next_evergreen_topic(self, for_short: bool = False) -> Optional[tuple[int, dict[str, Any]]]:
        """Return next unuploaded Evergreen topic (Short picks Prep Bites first; Long picks core roadmaps first)."""
        self.sync_evergreen_backlog()
        ws = self._ensure_tab("Evergreen_Queue", EVERGREEN_HEADERS)
        records = ws.get_all_records()

        def _candidates(statuses: tuple[str, ...]) -> list[tuple[int, dict[str, Any]]]:
            rows: list[tuple[int, dict[str, Any]]] = []
            for target_status in statuses:
                for idx, rec in enumerate(records, start=2):
                    st = str(rec.get("Approval_Status", "")).strip().upper()
                    url = str(rec.get("Video_URL", "")).strip()
                    if st == target_status and not url:
                        rows.append((idx, rec))
            return rows

        cands = _candidates(("APPROVED", "QUEUED"))
        if cands:
            if for_short:
                # Prioritize punchy Prep Bites / Comparisons / GovTech Future for viral Shorts
                preferred = [
                    r for r in cands
                    if str(r[1].get("Bucket", "")).strip() in ("Prep Bites", "Comparison", "GovTech Future")
                ]
                return preferred[0] if preferred else cands[-1]
            return cands[0]

        if not for_short:
            # If all fresh rows are used, allow Short-only items to also get full Long breakdowns
            short_done = [
                (idx, rec)
                for idx, rec in enumerate(records, start=2)
                if str(rec.get("Approval_Status", "")).strip().upper() == "SHORT_DONE"
            ]
            if short_done:
                return short_done[0]
        return None

    def mark_evergreen_uploaded(self, row_num: int, video_url: str, status: str) -> None:
        ws = self._ensure_tab("Evergreen_Queue", EVERGREEN_HEADERS)
        ws.update_cell(row_num, EVERGREEN_HEADERS.index("Approval_Status") + 1, status)
        ws.update_cell(row_num, EVERGREEN_HEADERS.index("Video_URL") + 1, video_url)

    def update_job_production(
        self,
        row_num: int,
        title: str,
        pinned_comment: str,
        long_url: str = "",
        short_url: str = "",
        upload_status: str = "Published_Public",
    ) -> None:
        ws = self._ensure_tab("Jobs_Master", JOBS_HEADERS)
        updates = {
            "Script_Status": "Fact_Checked",
            "Video_Status": "Rendered",
            "Thumbnail_Status": "3_Generated",
            "Upload_Status": upload_status,
            "Video_URL": long_url,
            "Shorts_URL": short_url,
            "Recommended_Title": title,
            "Pinned_Comment": pinned_comment,
        }
        for col_name, val in updates.items():
            col_idx = JOBS_HEADERS.index(col_name) + 1
            ws.update_cell(row_num, col_idx, val)

    def close_expired_jobs(self) -> int:
        ws = self._ensure_tab("Jobs_Master", JOBS_HEADERS)
        records = ws.get_all_records()
        today = today_ist()
        closed_count = 0
        status_col = JOBS_HEADERS.index("Update_Status") + 1
        seen_sigs: dict[tuple[str, str], int] = {}
        seen_ids: dict[str, int] = {}

        for idx, rec in enumerate(records, start=2):
            if str(rec.get("Update_Status", "")) != "Active":
                continue
            jid = str(rec.get("Job_ID", "")).strip()
            if jid.startswith("WEEKLY-"):
                continue
            title = str(rec.get("Job_Title", ""))
            org = str(rec.get("Organization", ""))
            dl = str(rec.get("Deadline", ""))
            notif = str(rec.get("Notification_Date", ""))

            live, reason = is_job_live(dl, notif, title, jid, today=today)
            sig = self.normalize_job_signature(org, title)
            has_real_id = bool(jid and jid.lower() != "not disclosed")
            is_dup = sig in seen_sigs or (has_real_id and jid in seen_ids)
            if not live or is_dup:
                logger.info("Closing Jobs_Master row %d (%s): %s", idx, jid, "duplicate active listing" if is_dup else reason)
                ws.update_cell(idx, status_col, "Closed")
                closed_count += 1
            else:
                seen_sigs[sig] = idx
                if has_real_id:
                    seen_ids[jid] = idx
        return closed_count

    def append_analytics_rows(self, stats: list[dict[str, Any]]) -> None:
        ws = self._ensure_tab("Analytics_Daily", ANALYTICS_HEADERS)
        now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        rows = [
            [now, s["video_id"], s["title"], s["views"], s["likes"], s["comments"]]
            for s in stats
        ]
        if rows:
            ws.append_rows(rows)
