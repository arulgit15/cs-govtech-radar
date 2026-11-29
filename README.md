# CS GovTech Radar (`@CSGovTechRadar`) — $0 Automated YouTube OS

100% Free-Tier automated pipeline for **CS, IT, BTech, MCA, BCA, BSc/MSc CS & Diploma** government & PSU recruitment intelligence in India.

## Architecture ($0/month)
- **Orchestrator:** GitHub Actions (`.github/workflows/`)
- **Database & Approval UI:** Google Sheets (`Org_Master`, `Jobs_Master`, `Evergreen_Queue`, `Analytics_Daily`)
- **Official Radar & Verification:** Python (`httpx`, `bs4`, `pdfplumber`) + official-domain allowlist + 0–100 Source Confidence & Opportunity Score
- **AI Extraction & Scripting:** Google Gemini 2.5 Flash (unbilled Free Tier)
- **Zero-Break Voiceover:** `edge-tts` (`en-IN-PrabhatNeural` / `en-IN-NeerjaNeural`) with sentence-safe chunking (`<=750` chars), `ffprobe` WPM sanity gate, optional `piper-tts` offline fallback, and FFmpeg `-14 LUFS` broadcast mastering
- **Video & Dynamic Thumbnails:** Playwright HTML/CSS/SVG + FFmpeg Ken Burns motion + burned SRT captions + 3 distinct non-static `1280x720` thumbnail variants per video
- **YouTube Upload:** YouTube Data API v3 OAuth 2.0 (`private` draft + thumbnail)

## Quick Local Setup
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chromium
copy .env.example .env
```

1. **Test Everything Offline Right Now ($0, no API keys needed):**
   ```powershell
   pytest -v
   python -m src.scripts_local.run_local_demo
   ```
   Check `output/DEMO-NIC-2026/` for your generated 16:9 MP4, 9:16 Short MP4, captions, and 3 distinct PNG thumbnails!

2. **One-Time Credential Setup (for Live Cloud Automation):**
   - Put `client_secret.json` (Desktop OAuth App from Google Cloud) in project root and run:
     `python -m src.scripts_local.setup_youtube_oauth`
   - Put `service_account.json` in project root, share your Google Sheet with the service account email as **Editor**, set `GOOGLE_SHEET_ID` in `.env`, and run:
     `python -m src.scripts_local.init_sheets`
   - Push to a **private** GitHub repository and add these **GitHub Repository Secrets**:
     `GEMINI_API_KEY`, `GOOGLE_SHEET_ID`, `GOOGLE_SERVICE_ACCOUNT_JSON`, `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, `YOUTUBE_REFRESH_TOKEN`.

3. **Daily Workflow:**
   - Open Google Sheets → `Jobs_Master` → review PDF link → change `Approval_Status` from `PENDING_REVIEW` to `APPROVED_LONG` or `APPROVED_SHORT`.
   - GitHub Actions automatically renders, thumbnails, and uploads a **`private` draft** to YouTube Studio!
