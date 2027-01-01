"""Regression tests for LucidPrep growth upgrade: logo anti-photo/substring, poster anti-truncation/contradiction, PDF proof & bright UI."""

from __future__ import annotations

import io
from datetime import date, timedelta
from pathlib import Path

import numpy as np
from PIL import Image

from src.ai.gemini_pipeline import build_deterministic_video_package
from src.models import DegreeMatrix, VerifiedJob
from src.radar.scorer import score_opportunity
from src.thumbnails.generate_thumbnails import (
    _clean_pay_badge,
    _default_variants,
    _sanitize_poster_role_line,
    build_thumbnail_html,
)
from src.thumbnails.logo_fetcher import _find_local_logo, _looks_like_photograph
from src.video.pdf_proof import (
    PdfHighlightBox,
    PdfProofPage,
    extract_pdf_proof_pages_from_file,
    render_pdf_proof_html,
)
from src.video.scene_renderer import build_scene_html


def _job(org: str = "Bharat Electronics Limited (BEL)", title: str = "Project Engineer (CS/IT)", salary: str = "Rs. 47,790 - 49,220", fresher: bool = False, gate: bool = False, rtype: str = "Contract", vacancies: str = "8") -> VerifiedJob:
    return VerifiedJob(
        job_id="TEST-UPGRADE-01",
        organization=org,
        org_category="PSUs",
        job_title=title,
        has_cs_it_post=True,
        role_track="IT_Software",
        recruitment_type=rtype,
        advt_number="TEST/2027/01",
        official_url="https://bel-india.in/careers/",
        notification_pdf="https://bel-india.in/advt.pdf",
        vacancy_count=vacancies,
        salary=salary,
        deadline=(date.today() + timedelta(days=20)).isoformat(),
        fresher_eligible=fresher,
        gate_required=gate,
        source_confidence_score=95,
        degree_matrix=DegreeMatrix(btech_cse="Yes", btech_it="Yes", mca="Yes", bca="No"),
    )


def test_logo_fetcher_blocks_substring_and_photographs():
    # Must NOT match REC.png or REBIT.png against "... Recruitment"
    assert _find_local_logo("NONEXISTENT_XYZ", "FakeOrg Recruitment", "https://fakeorg.ac.in/") is None

    # Noisy photographic RGB scene should be rejected
    rng = np.random.default_rng(42)
    noisy = rng.integers(0, 255, size=(120, 160, 3), dtype=np.uint8)
    assert _looks_like_photograph(Image.fromarray(noisy, mode="RGB")) is True

    # Crisp logo on white background must pass
    logo_arr = np.full((120, 120, 3), 255, dtype=np.uint8)
    logo_arr[30:90, 30:90] = [10, 43, 122]
    assert _looks_like_photograph(Image.fromarray(logo_arr, mode="RGB")) is False


def test_thumbnail_zero_contradiction_zero_truncation_and_positive_hero():
    job = _job(salary="Rs. 47,790 - 49,220", fresher=False, gate=False, rtype="Contract", vacancies="8")
    assert _clean_pay_badge("Rs. 47,790 - 49,220") == "₹47,790–49,220"
    assert _clean_pay_badge("₹14.62 LPA CTC") == "₹14.62 LPA"
    assert _sanitize_poster_role_line("EXPERIENCE REQUIRED", job) == "PROJECT ENGINEER"
    assert _sanitize_poster_role_line("GOVT TECH JOB 2024", job) == "PROJECT ENGINEER"
    assert _sanitize_poster_role_line("1.17 LAKH/MO IT AO", job) == "PROJECT ENGINEER"

    spec = _default_variants(job)[0].model_copy(update={"hero_line_1": "EXPERIENCE", "hero_line_2": "REQUIRED"})
    html_out = build_thumbnail_html(spec, job, logo_data_uri=None)
    assert "EXP / GATE REQUIRED" not in html_out
    assert "₹47,790–49,220" in html_out
    assert "49,22<" not in html_out
    assert "EXPERIENCE REQUIRED" not in html_out.split('class="role-txt"')[1].split("</div>")[0]
    assert "padding-right: 220px;" in html_out
    assert "org-monogram" in html_out
    assert "LUCIDPREP" in html_out


def test_pdf_proof_renders_split_screen_on_bright_white_ui(tmp_path: Path):
    # Minimal valid 1-page PDF containing CS recruitment text
    text = "BT /F1 12 Tf 40 720 Td (B.Tech Computer Science Vacancy 145 Pay Level-10 Last Date 2027-01-31) Tj ET"
    stream = text.encode("latin-1")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream)} >> stream\n".encode("latin-1") + stream + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    buf = io.BytesIO()
    buf.write(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(buf.tell())
        buf.write(obj)
    xref_pos = buf.tell()
    buf.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets[1:]:
        buf.write(f"{off:010d} 00000 n \n".encode("latin-1"))
    buf.write(f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1"))

    pdf_file = tmp_path / "official.pdf"
    pdf_file.write_bytes(buf.getvalue())
    proofs = extract_pdf_proof_pages_from_file(pdf_file, tmp_path / "proof_pngs")
    assert "DEGREE_MATRIX" in proofs
    p = proofs["DEGREE_MATRIX"]
    assert p.page_num == 1 and p.png_path.exists()
    assert len(p.highlight_boxes) >= 1

    # Verify bright white UI + split screen HTML
    job = _job(fresher=True, gate=False, rtype="Permanent", vacancies="145")
    pkg = build_deterministic_video_package(job)
    scene_html = build_scene_html(pkg.long_scenes[2], job, total_scenes=len(pkg.long_scenes), pdf_proof=p)
    assert "#F8FAFC" in scene_html
    assert "pdf-split-stage" in scene_html
    assert "pdf-circle-mark" in scene_html or "pdf-marker-sweep" in scene_html

    # Explicit html helper sanity
    frag = render_pdf_proof_html(
        PdfProofPage("VACANCY", 1, 1, p.png_path, p.png_data_uri, [PdfHighlightBox(10, 10, 50, 5, "highlight")], "PAGE 1 OF 1")
    )
    assert "pdf-marker-sweep" in frag


def test_scorer_demotes_micro_contract_and_boosts_high_demand_orgs():
    micro = _job(org="Some State University", title="JRF Computer Science", rtype="Contract", vacancies="3", fresher=True, gate=False)
    _, _, prio_micro = score_opportunity(micro)
    assert prio_micro == "Short_Only"

    oicl = _job(org="Oriental Insurance Company Limited (OICL)", title="AO IT Specialist", salary="Pay Level-10 (₹1.17 Lakh/month)", rtype="Permanent", vacancies="22", fresher=True, gate=False)
    _, score_oicl, prio_oicl = score_opportunity(oicl)
    assert score_oicl >= 80
    assert prio_oicl in ("Immediate", "High")


def test_youtube_channel_discovery_filters_noise_and_keeps_official_only():
    import json
    from src.config import CONFIG_DIR
    from src.radar.third_party_discovery import (
        extract_matching_seeded_orgs,
        extract_youtube_video_official_signals,
    )
    from src.radar.verifier import is_official_domain

    # 1. Verify all 7 newly added competitor orgs are seeded AND pass is_official_domain()
    orgs = json.loads((CONFIG_DIR / "org_master_seed.json").read_text(encoding="utf-8"))
    by_id = {o["org_id"]: o for o in orgs}
    for oid in ("BIADA", "UKPSC", "PSTCL", "HPRCA", "HPPA_CRID", "INDIAN_NAVY", "RCF", "OICL", "NABFID", "STOCKHOLDING", "EMRS", "NMRC", "RRB"):
        assert oid in by_id, f"Missing org {oid}"
        assert is_official_domain(by_id[oid]["careers_url"]), f"Domain rejected for {oid}: {by_id[oid]['careers_url']}"

    # 2. Verify noise/MCQ/exam-date skipped, Telegram/blog links dropped, official PDF kept, roundup catches multiple orgs
    sample_videos = [
        {
            "title": "BPSC TRE 4.0 DBMS PART-4 | TOP 50 MCQ | रट लो ये Questions!",
            "description": "Join Telegram https://t.me/fakechannel https://www.recruitment.nic.in/advt.pdf",
        },
        {
            "title": "BPSC TRE 4.0 Exam Date 2027? परीक्षा कब होगी?",
            "description": "Official https://www.bpsc.bih.nic.in/",
        },
        {
            "title": "OICL AO 2027 Notification Out | IT Specialist",
            "description": "Telegram: https://t.me/easybankers\nBlog: https://myblog.blogspot.com/oicl\nOfficial PDF: https://orientalinsurance.org.in/documents/oicl_ao_2027.pdf",
        },
        {
            "title": "17 NEW Govt Jobs for CS/IT | Weekly Update",
            "description": "0:00 Intro\n1:42 1. RCF Limited (Management Trainee - IT)\n2:43 2. UKPSC Assistant Engineer IT\n3:50 3. BISAG-N Young Professional",
        },
    ]
    direct, lookups = extract_youtube_video_official_signals(sample_videos, "YT Test")
    direct_urls = [p[1][0].target_url for _, p in direct]
    assert direct_urls == ["https://orientalinsurance.org.in/documents/oicl_ao_2027.pdf"]
    assert all("t.me" not in u and "blogspot" not in u and "nic.in" not in u for u in direct_urls)

    lookup_ids = {o["org_id"] for o in lookups}
    assert {"OICL", "RCF", "UKPSC", "BISAGN"}.issubset(lookup_ids)

    # Confirm multi-org matcher skips generic prose without uppercase acronyms
    assert extract_matching_seeded_orgs("This is a nice public notice for freshers") == []
