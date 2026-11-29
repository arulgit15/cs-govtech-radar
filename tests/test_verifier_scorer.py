"""Tests for official domain verifier, confidence gate, and Opportunity Score."""

from datetime import date, timedelta

from src.models import DegreeMatrix, VerifiedJob
from src.radar.scorer import score_opportunity
from src.radar.verifier import compute_source_confidence, is_official_domain


def test_official_domain_allowlist_blocks_aggregators():
    assert is_official_domain("https://www.recruitment.nic.in/advt.pdf") is True
    assert is_official_domain("https://www.isro.gov.in/Careers.html") is True
    assert is_official_domain("https://www.iitb.ac.in/career") is True
    assert is_official_domain("https://www.sarkariresult.com/nic-job") is False
    assert is_official_domain("https://www.freejobalert.com/psu") is False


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
