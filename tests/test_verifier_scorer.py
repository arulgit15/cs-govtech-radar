"""Tests for official domain verifier, mixed-PDF slicer, 5-track CS scorer, and Non-CS rejection."""

from datetime import date, timedelta

from src.models import DegreeMatrix, VerifiedJob
from src.radar.date_parser import is_job_live, parse_indian_date, resolve_deadline
from src.radar.pdf_extractor import slice_mixed_pages
from src.radar.scorer import parse_days_remaining, score_opportunity
from src.radar.third_party_discovery import extract_official_urls_from_html
from src.radar.verifier import compute_source_confidence, is_official_domain, match_seeded_org


def test_official_domain_allowlist_blocks_aggregators():
    assert is_official_domain("https://www.recruitment.nic.in/advt.pdf") is True
    assert is_official_domain("https://curec.samarth.ac.in/") is True
    assert is_official_domain("https://www.isro.gov.in/Careers.html") is True
    assert is_official_domain("https://www.iitb.ac.in/career") is True
    assert is_official_domain("https://www.sarkariresult.com/nic-job") is False
    assert is_official_domain("https://www.freejobalert.com/psu") is False
    assert is_official_domain("https://www.careerpower.in/blog/jobs") is False
    assert is_official_domain("https://www.indgovtjobs.in/2026/09/isro.html") is False


def test_source_confidence_hard_blocks_unofficial():
    score = compute_source_confidence(
        official_url="https://www.sarkariresult.com/fake",
        pdf_url="https://www.recruitment.nic.in/a.pdf",
        advt_number="NIC/01",
        apply_url_live=True,
        has_conflict=False,
    )
    assert score == 0


def test_opportunity_scorer_prioritizes_permanent_fresher_nic_job():
    future_dl = (date.today() + timedelta(days=20)).isoformat()
    job = VerifiedJob(
        job_id="TEST-NIC-1",
        organization="National Informatics Centre (NIC)",
        org_category="Core IT & Digital Governance",
        job_title="Scientist-B",
        has_cs_it_post=True,
        role_track="IT_Software",
        recruitment_type="Permanent",
        advt_number="NIELIT/NIC/2026/01",
        official_url="https://www.recruitment.nic.in/",
        notification_pdf="https://www.recruitment.nic.in/advt.pdf",
        vacancy_count="145",
        degree_matrix=DegreeMatrix(btech_cse="Yes", btech_it="Yes", mca="Yes", msc_cs_it="Yes", bca="No"),
        fresher_eligible=True,
        salary="Pay Level-10 (₹56,100-1,77,500)",
        deadline=future_dl,
        gate_required=False,
        source_confidence_score=100,
    )
    cs_pts, opp, prio = score_opportunity(job)
    assert cs_pts == 15.0
    assert opp >= 85
    assert prio in ("Immediate", "High")


def test_teaching_faculty_and_research_cs_tracks_score_high():
    future_dl = (date.today() + timedelta(days=20)).isoformat()
    prof = VerifiedJob(
        job_id="TEST-PROF-1",
        organization="UGC CU-Chayan (Central Universities Faculty)",
        org_category="Teaching Recruitment Boards",
        job_title="Assistant Professor (Computer Science)",
        has_cs_it_post=True,
        role_track="Teaching_Faculty",
        recruitment_type="Permanent",
        advt_number="CU/2026/09",
        official_url="https://curec.samarth.ac.in/",
        vacancy_count="18",
        degree_matrix=DegreeMatrix(btech_cse="Yes", mca="Yes", msc_cs_it="Yes"),
        fresher_eligible=True,
        salary="Pay Level-10 (₹57,700)",
        deadline=future_dl,
        source_confidence_score=95,
    )
    cs_pts, opp, prio = score_opportunity(prof)
    assert cs_pts >= 14.0
    assert opp >= 75
    assert prio in ("Immediate", "High")


def test_non_cs_job_strictly_rejected():
    job = VerifiedJob(
        job_id="TEST-AGRI-1",
        organization="Agriculture Department",
        org_category="Ministries",
        job_title="Field Agriculture Officer",
        has_cs_it_post=False,
        role_track="Non_CS",
        official_url="https://agricoop.gov.in/",
        source_confidence_score=100,
    )
    cs_pts, opp, prio = score_opportunity(job)
    assert cs_pts == 0.0
    assert opp == 0
    assert prio == "Skip_Non_CS"


def test_phd_and_tiny_contract_routed_to_short_only():
    future_dl = (date.today() + timedelta(days=20)).isoformat()
    phd_prof = VerifiedJob(
        job_id="TEST-PHD-FAC",
        organization="IIT Delhi",
        org_category="IITs",
        job_title="Assistant Professor (Ph.D. Required in CSE)",
        has_cs_it_post=True,
        role_track="Teaching_Faculty",
        recruitment_type="Permanent",
        advt_number="IITD/FAC/2026",
        official_url="https://www.iitd.ac.in/jobs-iitd",
        vacancy_count="25",
        degree_matrix=DegreeMatrix(btech_cse="Unclear", btech_it="Unclear", mca="No", msc_cs_it="Unclear", bca="No", equivalence_quote="Ph.D. in CSE required"),
        fresher_eligible=False,
        salary="Pay Level-12",
        deadline=future_dl,
        source_confidence_score=95,
    )
    _, _, prio = score_opportunity(phd_prof)
    assert prio == "Short_Only"


def test_mixed_pdf_slicer_extracts_deep_cs_page_out_of_20_pages():
    pages = [f"--- PAGE {i} ---\nGeneral Agriculture & Finance Officer Rules" for i in range(1, 21)]
    pages[0] = "--- PAGE 1 ---\nCombined Notification Advt 2026 Last Date 2026-12-30"
    pages[14] = "--- PAGE 15 ---\nPost 12: IT Officer / Computer Programmer | MCA / B.Tech CSE Eligible"
    sliced = slice_mixed_pages(pages, max_chars=28000)
    assert "PAGE 1" in sliced
    assert "PAGE 15" in sliced
    assert "PAGE 8" not in sliced


def test_indian_date_parser_and_strict_live_guard():
    ref = date(2026, 11, 29)
    assert parse_indian_date("9th December 2026") == date(2026, 12, 9)
    assert parse_indian_date("09th October 2026") == date(2026, 10, 9)
    assert parse_indian_date("28.09.2026") == date(2026, 9, 28)
    assert parse_indian_date("August 17, 2026") == date(2026, 8, 17)
    assert resolve_deadline("30 days from publication in Employment News", "2026-10-07") == date(2026, 11, 6)

    assert is_job_live("9th December 2026", today=ref)[0] is True
    assert is_job_live("09th October 2026", today=ref)[0] is False
    assert is_job_live("28.09.2026", today=ref)[0] is False
    assert is_job_live("30 days from publication", notification_date_str="2026-10-07", today=ref)[0] is False
    assert is_job_live("Not Disclosed", job_id="CORP/II/02/2020-DL_SelectionList", today=ref)[0] is False
    assert parse_days_remaining("Not Disclosed", today=ref) == 0


def test_expired_indian_date_blocked_in_scorer():
    ref = date(2026, 11, 29)
    job = VerifiedJob(
        job_id="CDAC-OLD",
        organization="C-DAC",
        org_category="R&D",
        job_title="Project Engineer",
        has_cs_it_post=True,
        role_track="IT_Software",
        recruitment_type="Contract",
        official_url="https://www.cdac.in/",
        deadline="09th October 2026",
        source_confidence_score=95,
    )
    _, _, prio = score_opportunity(job, today=ref)
    assert prio == "Blocked_Verify"


def test_third_party_extractor_keeps_only_official_urls():
    html = """
    <a href="https://www.careerpower.in/blog/wp-content/uploads/copy.pdf">Mirror PDF</a>
    <a href="https://slprb.ap.gov.in/apply-online/notif.pdf">Official PDF</a>
    <a href="https://www.freejobalert.com/other">Other</a>
    <a href="https://www.bhel.com/">BHEL Home</a>
    <a href="https://www.isro.gov.in/Careers.html">ISRO</a>
    """
    urls = extract_official_urls_from_html(html)
    assert urls == [
        "https://slprb.ap.gov.in/apply-online/notif.pdf",
        "https://www.isro.gov.in/Careers.html",
        "https://www.bhel.com/",
    ]
    assert match_seeded_org("https://uppsc.up.nic.in/")["org_id"] == "UPPSC"
    assert match_seeded_org("https://customdept.state.nic.in/") is None
    assert match_seeded_org("https://www.recruitment.nic.in/advt.pdf")["org_id"] == "NIC"


def test_run_radar_unpacks_third_party_leads_cleanly(monkeypatch):
    import asyncio
    from src.radar import run_radar as rr
    from src.radar.scraper import DiscoveredNotice

    fake_org = {"org_id": "TEST", "org_name": "Test Org", "category": "PSU", "domain": "nic.in", "careers_url": "https://recruitment.nic.in/"}
    fake_tp_notice = DiscoveredNotice(
        org_id="DISC", org_name="IIT Mandi", org_category="IIT", official_url="https://iitmandi.ac.in/",
        notice_title="IIT Mandi JRF Computer Science", target_url="https://iitmandi.ac.in/jrf.pdf", is_pdf=True,
    )

    async def _fake_fetch(_org):
        return "", []

    async def _fake_tp():
        return [(fake_org, ("", [fake_tp_notice]))]

    async def _fake_dl(_url):
        return None

    monkeypatch.setattr(rr, "load_org_master", lambda: [fake_org])
    monkeypatch.setattr(rr.SheetsClient, "from_env_optional", classmethod(lambda cls: None))
    monkeypatch.setattr(rr, "fetch_portal_notices", _fake_fetch)
    monkeypatch.setattr(rr, "fetch_verified_third_party_notices", _fake_tp)
    monkeypatch.setattr(rr, "download_pdf", _fake_dl)

    out = asyncio.run(rr.run_radar(max_orgs=1, max_new_jobs=5))
    assert out == []


def test_corrupt_pdf_does_not_crash_extractor():
    from src.radar.pdf_extractor import extract_pdf_text

    assert extract_pdf_text(b"%PDF-1.4\n\x00corrupt-stream-garbage") == ""
