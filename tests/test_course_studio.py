"""Unit tests for Course Studio handwritten classroom & marathon pipeline."""

from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from course_studio.scripts.build_class import (
    generate_manifest_with_gemini_or_fallback,
    load_sources_for_subject,
    write_full_subject_workbook,
    write_printable_study_notes,
)


def test_icar_source_dropbox_loads_cleanly():
    text, files = load_sources_for_subject("icar_it_technical", "00_strategy_syllabus")
    assert len(files) >= 1
    assert "ICAR" in text
    assert "T-3" in text or "Part II" in text


def test_deterministic_manifest_follows_handwritten_schema():
    text, _ = load_sources_for_subject("icar_it_technical", "00_strategy_syllabus")
    manifest = generate_manifest_with_gemini_or_fallback(
        "icar_it_technical",
        "00_strategy_syllabus",
        text,
        "sample",
        offline_only=True,
    )
    assert manifest["fps"] == 30
    slides = manifest["slides"]
    assert len(slides) >= 3
    inks_used = {pt.get("ink") for s in slides for pt in s.get("points", [])}
    assert {"blue", "red", "green"}.issubset(inks_used)
    assert any(s.get("diagram") for s in slides)
    assert any(s.get("doubt") for s in slides)
    assert any(s.get("quiz") for s in slides)


def test_generic_subject_fallback_works_for_any_exam(tmp_path, monkeypatch):
    fake_sources = tmp_path / "sources"
    subj = fake_sources / "ssc_cgl" / "reasoning"
    subj.mkdir(parents=True)
    (subj / "notes.md").write_text(
        "- Syllogism uses Venn diagram all and some rules.\n"
        "- Either Or case requires complimentary pair like Some and No.\n"
        "- Always draw minimum overlapping circles first for fast accuracy.\n",
        encoding="utf-8",
    )
    import course_studio.scripts.build_class as bc

    monkeypatch.setattr(bc, "SOURCES_DIR", fake_sources)
    monkeypatch.setattr(bc, "NOTES_DIR", tmp_path / "notes_pdf")

    text, files = load_sources_for_subject("ssc_cgl", "reasoning")
    assert len(files) == 1
    manifest = generate_manifest_with_gemini_or_fallback("ssc_cgl", "reasoning", text, "sample", offline_only=True)
    assert manifest["slides"]
    notes_file = write_printable_study_notes("ssc_cgl", "reasoning", manifest)
    assert notes_file.exists()
    assert "Syllogism" in notes_file.read_text(encoding="utf-8")


def test_dbms_dba_7chapter_curriculum_and_workbook():
    text, files = load_sources_for_subject("icar_it_technical", "02_dbms_dba")
    assert len(files) >= 1 and "BCNF" in text and "Write-Ahead Logging" in text

    ch1 = generate_manifest_with_gemini_or_fallback("icar_it_technical", "02_dbms_dba", text, "chapter", chapter_index=1)
    ch7 = generate_manifest_with_gemini_or_fallback("icar_it_technical", "02_dbms_dba", text, "chapter", chapter_index=7)
    assert ch1["chapterSlug"] == "ch_01_arch_and_keys"
    assert ch7["chapterSlug"] == "ch_07_indexing_and_dba_recovery"
    assert any(s.get("examTier") == "tier1_icar_ibps" for s in ch7["slides"])
    assert any(s.get("quiz") for s in ch7["slides"])

    wb = write_full_subject_workbook("icar_it_technical", "02_dbms_dba")
    assert wb is not None and wb.exists()
    wb_text = wb.read_text(encoding="utf-8")
    assert "Ch 04:" in wb_text and "Ch 07:" in wb_text and "REDO T1 and UNDO T2" in wb_text


def test_captions_srt_and_scheduler_isolation(tmp_path):
    from course_studio.scripts.build_class import _build_caption_cues_for_slide, write_srt_captions
    from course_studio.scripts.class_scheduler import load_catalog, pick_next_class_entry

    cues = _build_caption_cues_for_slide("Welcome to ICAR Paper Two DBMS Lecture One today.", 0.0, 10.0, words_per_cue=4)
    assert len(cues) >= 2 and cues[0]["startSec"] >= 0.0
    srt = write_srt_captions(cues, tmp_path / "test.srt")
    assert srt.exists() and "00:00:00," in srt.read_text(encoding="utf-8")

    cat = load_catalog()
    assert len(cat["videos"]) >= 31
    first = pick_next_class_entry(cat, existing_titles=set(), uploaded_ids=set())
    assert first is not None and first["video_id"] == "ICAR-IT-01"
    second = pick_next_class_entry(cat, existing_titles={first["title"].lower()}, uploaded_ids=set())
    assert second is not None and second["video_id"] == "ICAR-IT-02"


def test_all_31_icar_catalog_videos_are_deep_16_slides():
    import json
    from course_studio.scripts.class_scheduler import load_catalog

    cat = load_catalog()
    assert len(cat["videos"]) == 31
    for entry in cat["videos"]:
        subj = entry["subject"]
        ch_idx = int(entry["chapter_index"]) - 1
        curr_path = ROOT / "course_studio" / "curricula" / "icar_it_technical" / subj / "curriculum.json"
        assert curr_path.exists(), f"Missing curriculum.json for {subj}"
        chapters = json.loads(curr_path.read_text(encoding="utf-8"))["chapters"]
        assert ch_idx < len(chapters), f"Missing chapter {ch_idx+1} in {subj}"
        slides = chapters[ch_idx]["slides"]
        assert len(slides) == 16, f"{entry['video_id']} has {len(slides)} slides"
        assert sum(s["durationSec"] for s in slides) >= 900, f"{entry['video_id']} < 15 min"
        assert sum(1 for s in slides if s.get("quiz")) >= 3
