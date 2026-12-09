"""Tests for deterministic video package, scene HTML, and 3-archetype thumbnail HTML."""

from src.ai.gemini_pipeline import build_deterministic_video_package
from src.audio.tts_engine import SceneAudioResult
from src.integrations.seo_formatter import (
    build_seo_long_metadata,
    build_seo_short_metadata,
    format_chapters_from_audio,
    pick_playlist_title,
    sanitize_url_newlines,
)
from src.models import DegreeMatrix, VerifiedJob
from src.thumbnails.generate_thumbnails import _default_variants, build_thumbnail_html
from src.video.scene_renderer import build_scene_html


def _sample_job() -> VerifiedJob:
    return VerifiedJob(
        job_id="TEST-ISRO-01",
        organization="ISRO ICRB",
        org_category="Space Organizations",
        job_title="Scientist/Engineer SC (Computer Science)",
        recruitment_type="Permanent",
        advt_number="ISRO:ICRB:01:2026",
        official_url="https://www.isro.gov.in/Careers.html",
        notification_pdf="https://www.isro.gov.in/advt.pdf",
        vacancy_count="65",
        degree_matrix=DegreeMatrix(btech_cse="Yes", btech_it="Yes", mca="No", bca="No"),
        fresher_eligible=True,
        salary="Pay Level-10",
        deadline="2026-12-25",
        gate_required=False,
        source_confidence_score=100,
    )


def test_deterministic_package_and_scene_html():
    job = _sample_job()
    pkg = build_deterministic_video_package(job)
    assert len(pkg.long_scenes) >= 5
    assert len(pkg.short_scenes) >= 2
    hook_html = build_scene_html(
        pkg.long_scenes[0], job, total_scenes=len(pkg.long_scenes), logo_data_uri="data:image/png;base64,ABC"
    )
    assert "kpi-tile" in hook_html
    assert 'class="org-logo" src="data:image/png;base64,ABC"' in hook_html
    html_out = build_scene_html(pkg.long_scenes[2], job, total_scenes=len(pkg.long_scenes))
    assert "CS GOVTECH RADAR" in html_out
    assert "BTech CSE" in html_out
    short_html = build_scene_html(pkg.short_scenes[0], job, total_scenes=len(pkg.short_scenes), is_short=True)
    assert "100px 140px 655px 54px" in short_html
    assert "mascot-svg" in hook_html
    assert "doodle-ring" in hook_html


def test_mascot_rotation_outro_cta_and_sfx(tmp_path):
    from src.audio.sfx_generator import ensure_sfx_assets
    from src.models import SceneSpec
    from src.pipeline.produce_approved import _with_animated_outro
    from src.video.character_rigs import THEMES_ORDER, resolve_mascot_theme

    state_file = tmp_path / "rot.json"
    j1 = _sample_job().model_copy(update={"job_id": "JOB-1", "organization": "NIC", "org_category": "Defence"})
    j2 = _sample_job().model_copy(update={"job_id": "JOB-2", "organization": "NIC", "org_category": "Defence"})
    t1 = resolve_mascot_theme(j1, state_path=state_file)
    t2 = resolve_mascot_theme(j2, state_path=state_file)
    assert t1 in THEMES_ORDER and t2 in THEMES_ORDER
    assert t1 != t2  # Adjacent videos never repeat the same visual mascot theme

    outro_scenes = _with_animated_outro([], j1, is_short=False)
    assert outro_scenes[-1].visual_type == "OUTRO_CTA"
    for tid in THEMES_ORDER:
        html_outro = build_scene_html(outro_scenes[-1], j1, total_scenes=1, theme_id=tid)
        assert "LIKE" in html_outro and "COMMENT" in html_outro and "SHARE" in html_outro and "SUBSCRIBE" in html_outro

    sfx = ensure_sfx_assets()
    assert all(p.exists() and p.stat().st_size > 1000 for p in sfx.values())


def test_three_unique_thumbnail_archetypes_generated(tmp_path):
    from src.thumbnails.generate_thumbnails import THUMB_WORLDS, _apply_world, select_rotated_thumbnail

    job = _sample_job()
    variants = _default_variants(job)
    assert len(variants) == 3
    assert len({v.archetype for v in variants}) == 3
    assert len({v.color_world for v in variants}) == 3
    for world_id in ("WHITE_CRIMSON", "YELLOW_INK", "BLUE_WHITE_CLEAN", "DARK_RED_GOLD"):
        assert world_id in THUMB_WORLDS
    for v in variants:
        thumb_html = build_thumbnail_html(v, job, logo_data_uri="data:image/png;base64,iVBORw0KGgo=")
        assert "width: 1280px; height: 720px;" in thumb_html
        assert "CS GOVTECH RADAR" in thumb_html
        assert "mascot-svg" in thumb_html
        assert "band-yellow" in thumb_html and "band-red" in thumb_html
        assert "data:image/png;base64," in thumb_html

    white_red_html = build_thumbnail_html(_apply_world(variants[0], "WHITE_CRIMSON"), job)
    assert "#FFFFFF" in white_red_html and "#DC2626" in white_red_html

    rot_file = tmp_path / "thumb_rot.json"
    fake_thumbs = [tmp_path / "t1.png", tmp_path / "t2.png", tmp_path / "t3.png"]
    p1 = select_rotated_thumbnail(job, fake_thumbs, state_path=rot_file)
    p2 = select_rotated_thumbnail(job, fake_thumbs, state_path=rot_file)
    assert p1 != p2  # Consecutive uploads never reuse the same thumbnail archetype/palette index

    # Verify OUTRO_CTA Shorts suppress duplicate .card box & Evergreen seed has 100 topics
    import json
    from pathlib import Path
    from src.models import SceneSpec

    outro_with_bullets = SceneSpec(
        scene_id=4,
        section_label="CTA",
        visual_type="OUTRO_CTA",
        headline="Watch Full Guide",
        bullets=["Redundant card"],
        narration="Subscribe for updates.",
    )
    outro_html = build_scene_html(outro_with_bullets, job, total_scenes=4, is_short=True, theme_id="BLUE_HOODIE_DOODLE")
    assert 'class="outro-wrap"' in outro_html
    assert 'class="card pop-in"' not in outro_html

    seed_items = json.loads((Path(__file__).resolve().parents[1] / "config" / "evergreen_seed.json").read_text(encoding="utf-8"))
    assert len(seed_items) >= 100
    assert len({it["idea_id"] for it in seed_items}) == len(seed_items)


def test_seo_formatter_chapters_urls_and_shorts_bridge(tmp_path):
    job = _sample_job()
    pkg = build_deterministic_video_package(job)
    pkg.recommended_title = "CS GovTech Radar: ISRO Scientist CS Recruitment 2026 Permanent Level-10 Guide"
    pkg.description = "Summary line. Portal: https://www.isro.gov.in/Careers.htmlOfficial PDF: https://www.isro.gov.in/advt.pdf"
    pkg.pinned_comment = "Apply: https://dic.gov.in/careersCentre for Dev"

    fixed_url_text = sanitize_url_newlines(pkg.pinned_comment)
    assert "https://dic.gov.in/careers\nCentre" in fixed_url_text

    auds = [
        SceneAudioResult(scene_id=s.scene_id, wav_path=tmp_path / f"s{s.scene_id}.wav", duration_sec=20.0, subtitle_text="x")
        for s in pkg.long_scenes
    ]
    chapters = format_chapters_from_audio(pkg.long_scenes, auds)
    assert chapters.startswith("00:00 ")
    assert "00:20 " in chapters

    long_meta = build_seo_long_metadata(job, pkg, auds)
    assert not long_meta["title"].startswith("CS GovTech Radar:")
    assert len(long_meta["title"]) <= 72
    assert "CHAPTERS:\n00:00 " in long_meta["description"]
    assert "#" in long_meta["description"].splitlines()[-1]

    short_meta = build_seo_short_metadata(job, pkg, long_url="https://youtu.be/sr-CCMne0Bc")
    assert short_meta["title"].endswith("#Shorts")
    assert "https://youtu.be/sr-CCMne0Bc" in short_meta["description"]
    assert pick_playlist_title(job, is_short=False) == "Permanent & Core CS/IT Govt Recruitments"
    assert pick_playlist_title(job, is_short=True) == "Quick CS & IT Govt Job Alerts (#Shorts)"


def test_short_acronym_title_and_playlist_409_retry_and_queue_priority(monkeypatch):
    import asyncio
    from src.integrations.youtube_uploader import ensure_and_add_to_playlist
    from src.pipeline import produce_approved as pa

    cdot_job = _sample_job().model_copy(update={"organization": "Centre for Development of Telematics (C-DOT)", "job_title": "Paid Intern"})
    pkg = build_deterministic_video_package(cdot_job)
    pkg.short_scenes[0].headline = "Rs 50,000 / Month Paid Intern"
    short_meta = build_seo_short_metadata(cdot_job, pkg)
    assert short_meta["title"] == "C-DOT: Rs 50,000 / Month Paid Intern #Shorts"

    class _FakeExec:
        def __init__(self, fn):
            self.fn = fn

        def execute(self):
            return self.fn()

    calls = {"insert": 0}

    class _FakePlaylists:
        def list(self, **_kw):
            return _FakeExec(lambda: {"items": []})

        def insert(self, **_kw):
            return _FakeExec(lambda: {"id": "PL123"})

    class _FakePlaylistItems:
        def insert(self, **_kw):
            def _do():
                calls["insert"] += 1
                if calls["insert"] == 1:
                    raise RuntimeError("<HttpError 409 SERVICE_UNAVAILABLE>")
                return {"id": "ITEM1"}

            return _FakeExec(_do)

    class _FakeYT:
        def playlists(self):
            return _FakePlaylists()

        def playlistItems(self):
            return _FakePlaylistItems()

    assert ensure_and_add_to_playlist(_FakeYT(), "VID1", "Quick CS & IT Govt Job Alerts (#Shorts)", retry_delay_sec=0) is True
    assert calls["insert"] == 2

    # Verify run_approved_queue runs APPROVED_LONG before APPROVED_SHORT
    order: list[str] = []

    class _FakeSheets:
        def has_job_id(self, _):
            return True

        def get_approved_jobs(self):
            j_short = _sample_job().model_copy(update={"job_id": "SHORT-1"})
            j_long = _sample_job().model_copy(update={"job_id": "LONG-1"})
            return [(2, j_short, "APPROVED_SHORT"), (3, j_long, "APPROVED_LONG")]

        def update_job_production(self, **_kw):
            return None

    async def _fake_produce(job, mode="APPROVED_LONG", upload_to_youtube=True):
        order.append(f"{mode}:{job.job_id}")
        return {"job_id": job.job_id, "recommended_title": "t", "pinned_comment": "c", "long_url": "https://youtu.be/mockL", "short_url": "https://youtu.be/mockS", "upload_status": "Published_Public"}

    monkeypatch.setattr(pa.SheetsClient, "from_env_optional", classmethod(lambda cls: _FakeSheets()))
    monkeypatch.setattr(pa, "count_today_channel_uploads", lambda: 0)
    monkeypatch.setattr(pa, "produce_job_assets", _fake_produce)
    monkeypatch.setenv("MAX_DAILY_LONG", "1")
    monkeypatch.setenv("AUTO_FILL_EVERGREEN", "false")

    out = asyncio.run(pa.run_approved_queue())
    assert len(out) == 1
    assert order == ["APPROVED_LONG:LONG-1"]

    # Verify Breaking override bypasses full 2-slot daily cap when Tier-1 Permanent CS job drops
    breaking_job = _sample_job().model_copy(
        update={"job_id": "NIC-BREAK-1", "recruitment_type": "Permanent", "opportunity_score": 90, "video_priority": "Immediate"}
    )

    class _BreakingSheets(_FakeSheets):
        def get_approved_jobs(self):
            return [(5, breaking_job, "APPROVED_LONG")]

    monkeypatch.setattr(pa.SheetsClient, "from_env_optional", classmethod(lambda cls: _BreakingSheets()))
    monkeypatch.setattr(pa, "count_today_channel_uploads", lambda: 2)
    monkeypatch.setenv("BREAKING_MODE", "true")
    order.clear()
    out_breaking = asyncio.run(pa.run_approved_queue())
    assert len(out_breaking) == 1
    assert order == ["APPROVED_LONG:NIC-BREAK-1"]

    # Verify mobile thumbnail line clamp & Short mobile search-cue CTA
    from src.thumbnails.generate_thumbnails import _split_hero_lines

    l1, l2 = _split_hero_lines("NIC RECRUITMENT NOTIFICATION IN INDIA NO GATE")
    assert len(l1) <= 14 and len(l2) <= 14
    short_with_cue = build_seo_short_metadata(breaking_job, pkg, long_url="https://youtu.be/abc123")
    assert "On Mobile? Tap Related Video or Search:" in short_with_cue["description"]
    assert "example.com" not in sanitize_url_newlines("Links:\nhttps://csgovtechradar.example.com/res\nhttps://www.ncs.gov.in/")
    eg_job = _sample_job().model_copy(update={"organization": "CS GovTech Radar Guide"})
    eg_meta = build_seo_short_metadata(eg_job, pkg)
    assert not eg_meta["title"].startswith("CS GovTech Radar")


def test_failed_upload_keeps_retry_eligibility(monkeypatch):
    import asyncio
    from datetime import date, timedelta
    from src.integrations.sheets_client import JOBS_HEADERS, SheetsClient
    from src.pipeline import produce_approved as pa

    future_dl = (date.today() + timedelta(days=15)).isoformat()
    eg_marked = []

    class _RetrySheets:
        def has_job_id(self, _):
            return True

        def get_approved_jobs(self):
            return []

        def get_next_evergreen_topic(self):
            return (2, {"Idea_ID": "EG-TEST", "Topic": "No GATE CS Jobs"})

        def mark_evergreen_uploaded(self, *args):
            eg_marked.append(args)

    async def _failed_render(*_args, **_kwargs):
        return {
            "job_id": "EG-TEST",
            "recommended_title": "t",
            "pinned_comment": "c",
            "long_url": "",
            "short_url": "",
            "upload_status": "Upload_Failed_Retry",
        }

    monkeypatch.setattr(pa, "render_and_upload_package", _failed_render)
    monkeypatch.setattr(pa, "generate_evergreen_package", lambda rec: (_sample_job().model_copy(update={"job_id": "EG-TEST"}), build_deterministic_video_package(_sample_job())))
    res = asyncio.run(pa._try_produce_evergreen(_RetrySheets(), "RetryTest"))
    assert res is None
    assert eg_marked == []  # Never marks Evergreen done when YouTube upload failed

    # Also verify get_approved_jobs picks up Upload_Failed_Retry and Rendered_Local rows
    row_dict = {h: "" for h in JOBS_HEADERS}
    row_dict.update(
        {
            "Job_ID": "RETRY-1",
            "Organization": "NIC",
            "Job_Title": "Scientist-B",
            "Deadline": future_dl,
            "Approval_Status": "APPROVED_LONG",
            "Upload_Status": "Upload_Failed_Retry",
            "Update_Status": "Active",
        }
    )

    class _FakeWS:
        def get_all_records(self):
            return [row_dict]

    fake_client = SheetsClient.__new__(SheetsClient)
    monkeypatch.setattr(fake_client, "_ensure_tab", lambda *a: _FakeWS())
    requeued = fake_client.get_approved_jobs()
    assert len(requeued) == 1 and requeued[0][1].job_id == "RETRY-1"


def test_staggered_2_long_2_short_slot_routing(monkeypatch):
    import asyncio
    from src.pipeline import produce_approved as pa

    calls: list[tuple[str, str]] = []

    class _StaggerSheets:
        def has_job_id(self, _):
            return False

        def get_active_roundup_jobs(self):
            return []

        def get_approved_jobs(self):
            return []

        def get_next_evergreen_topic(self, for_short=False):
            return (12, {"Idea_ID": "EG-091" if for_short else "EG-003", "Topic": "OS Deadlock Revision", "Bucket": "Prep Bites" if for_short else "Core Evergreen"})

        def mark_evergreen_uploaded(self, row, url, status):
            calls.append((f"mark:{row}:{status}", url))

    async def _fake_render(job, pkg, mode="APPROVED_LONG", upload_to_youtube=True, theme_override=None, slot_mode="long_plus_short"):
        calls.append((slot_mode, job.job_id))
        return {
            "job_id": job.job_id,
            "recommended_title": "t",
            "pinned_comment": "c",
            "long_url": "https://youtu.be/L1" if slot_mode != "short_only" else "",
            "short_url": "https://youtu.be/S1" if slot_mode != "long_only" else "",
            "upload_status": "Published_Public",
        }

    monkeypatch.setattr(pa.SheetsClient, "from_env_optional", classmethod(lambda cls: _StaggerSheets()))
    monkeypatch.setattr(pa, "count_today_uploads_by_type", lambda: (1, 1))
    monkeypatch.setattr(pa, "generate_evergreen_package", lambda rec: (_sample_job().model_copy(update={"job_id": rec["Idea_ID"]}), build_deterministic_video_package(_sample_job())))
    monkeypatch.setattr(pa, "render_and_upload_package", _fake_render)
    monkeypatch.setenv("MAX_DAILY_LONG", "2")
    monkeypatch.setenv("MAX_DAILY_SHORT", "2")
    monkeypatch.setenv("SLOT_MODE", "short_only")
    res_s = asyncio.run(pa.run_approved_queue())
    assert len(res_s) == 1 and ("short_only", "EG-091") in calls and ("mark:12:SHORT_DONE", "https://youtu.be/S1") in calls

    calls.clear()
    monkeypatch.setenv("SLOT_MODE", "long_only")
    res_l = asyncio.run(pa.run_approved_queue())
    assert len(res_l) == 1 and ("long_only", "EG-003") in calls
