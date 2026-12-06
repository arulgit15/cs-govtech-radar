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
