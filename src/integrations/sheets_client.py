"""Google Sheets database client (4-tab CS GovTech Radar OS with Evergreen & Roundup support)."""

from __future__ import annotations

from datetime import date, datetime, timezone
import json
import logging
from pathlib import Path
from typing import Any, Optional

import gspread
from google.oauth2.service_account import Credentials as ServiceAccountCredentials

from src.config import CONFIG_DIR, get_env, load_org_master
from src.integrations.google_oauth import get_google_oauth_credentials
from src.models import DegreeMatrix, VerifiedJob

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

    def append_job(self, job: VerifiedJob, approval_override: Optional[str] = None) -> None:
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
        ws.append_row(row, value_input_option="USER_ENTERED")

    def get_approved_jobs(self) -> list[tuple[int, VerifiedJob, str]]:
        """Return (row_number, VerifiedJob, approval_status) for APPROVED_LONG or APPROVED_SHORT."""
        ws = self._ensure_tab("Jobs_Master", JOBS_HEADERS)
        records = ws.get_all_records()
        out: list[tuple[int, VerifiedJob, str]] = []
        for idx, rec in enumerate(records, start=2):
            status = str(rec.get("Approval_Status", "")).strip().upper()
            upload = str(rec.get("Upload_Status", "")).strip()
            if status in ("APPROVED_LONG", "APPROVED_SHORT") and upload in ("", "Not_Uploaded"):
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
                        deadline=str(rec.get("Deadline", "")),
                        salary=str(rec.get("Salary", "Not Disclosed")),
                        vacancy_count=str(rec.get("Vacancy_Count", "Not Disclosed")),
                        degree_matrix=DegreeMatrix(),
                    )
                out.append((idx, job, status))
        return out

    def get_active_roundup_jobs(self) -> list[dict[str, Any]]:
        """Return active verified jobs eligible for Sunday Weekly CS Recruitment Radar."""
        ws = self._ensure_tab("Jobs_Master", JOBS_HEADERS)
        records = ws.get_all_records()
        active: list[dict[str, Any]] = []
        for rec in records:
            if str(rec.get("Update_Status", "")) != "Active":
                continue
            try:
                conf = int(rec.get("Source_Confidence_Score", 0) or 0)
            except ValueError:
                conf = 0
            if conf >= 75:
                active.append(rec)
        return active

    def has_job_id(self, job_id: str) -> bool:
        ws = self._ensure_tab("Jobs_Master", JOBS_HEADERS)
        ids = {v.strip() for v in ws.col_values(1)[1:] if v.strip()}
        return job_id in ids

    def get_next_evergreen_topic(self) -> Optional[tuple[int, dict[str, Any]]]:
        """Return next APPROVED or QUEUED topic row from Evergreen_Queue."""
        ws = self._ensure_tab("Evergreen_Queue", EVERGREEN_HEADERS)
        records = ws.get_all_records()
        # Prioritize explicitly APPROVED topics first, then QUEUED in order
        for target_status in ("APPROVED", "QUEUED"):
            for idx, rec in enumerate(records, start=2):
                st = str(rec.get("Approval_Status", "")).strip().upper()
                url = str(rec.get("Video_URL", "")).strip()
                if st == target_status and not url:
                    return idx, rec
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
        today = date.today()
        closed_count = 0
        status_col = JOBS_HEADERS.index("Update_Status") + 1

        for idx, rec in enumerate(records, start=2):
            if str(rec.get("Update_Status", "")) != "Active":
                continue
            dl = str(rec.get("Deadline", "")).strip()[:10]
            if not dl:
                continue
            try:
                dt = datetime.strptime(dl, "%Y-%m-%d").date()
            except ValueError:
                continue
            if dt < today:
                ws.update_cell(idx, status_col, "Closed")
                closed_count += 1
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
