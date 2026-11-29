"""One-time helper to initialize the 4 Google Sheets tabs and seed 50+ official portals."""

from __future__ import annotations

from src.integrations.sheets_client import SheetsClient


def main() -> None:
    sheets = SheetsClient.from_env_optional()
    if not sheets:
        raise RuntimeError("Set GOOGLE_SHEET_ID and run setup_youtube_oauth (or set service_account.json) first.")
    sheets.initialize_schema()
    print("Google Sheets initialized with Org_Master, Jobs_Master, Evergreen_Queue, Analytics_Daily.")


if __name__ == "__main__":
    main()
