"""Course Studio CLI: Handwritten A4 Classroom & Exam Marathon Video Pipeline.

Ingests dropbox materials in ``course_studio/sources/<exam>/<subject>/``, builds a
student-friendly handwritten notebook manifest + printable revision guide, synthesizes
synced Indian-English teacher narration ($0 edge-tts + micro-SFX + -16 LUFS loudnorm),
renders via Remotion + Rough.js, audits via ffprobe, clips 9:16 Shorts, and stitches
full 2.5-3h YouTube One-Shot marathons losslessly via FFmpeg.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import wave
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.audio.sfx_generator import mix_sfx_onto_narration  # noqa: E402
from src.audio.text_normalizer import normalize_for_tts  # noqa: E402
from src.audio.tts_engine import _try_piper_fallback  # noqa: E402

STUDIO_DIR = ROOT_DIR / "course_studio"
SOURCES_DIR = STUDIO_DIR / "sources"
CURRICULA_DIR = STUDIO_DIR / "curricula"
NOTES_DIR = STUDIO_DIR / "notes_pdf"
AUDIO_DIR = STUDIO_DIR / "audio"
RENDERS_DIR = STUDIO_DIR / "renders"
RENDERER_DIR = STUDIO_DIR / "renderer"
PUBLIC_AUDIO_DIR = RENDERER_DIR / "public" / "audio"

VOICE_NAME = "en-IN-PrabhatNeural"
FPS = 30


def _read_source_file(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in {".md", ".txt", ".csv", ".json"}:
        return path.read_text(encoding="utf-8", errors="ignore")
    if ext == ".pdf":
        try:
            import pdfplumber

            chunks: list[str] = []
            with pdfplumber.open(path) as pdf:
                for idx, page in enumerate(pdf.pages[:40], start=1):
                    txt = (page.extract_text() or "").strip()
                    if txt:
                        chunks.append(f"[PDF Page {idx}]\n{txt}")
            return "\n\n".join(chunks)
        except Exception as exc:
            return f"[Could not parse PDF {path.name}: {exc}]"
    return ""


def load_sources_for_subject(exam: str, subject: str) -> tuple[str, list[Path]]:
    """Read all source notes, syllabus PDFs, and PYQs inside sources/<exam>/<subject>/."""
    subj_dir = SOURCES_DIR / exam / subject
    if not subj_dir.exists():
        raise FileNotFoundError(f"Source directory not found: {subj_dir}")
    files = sorted(
        p
        for p in subj_dir.rglob("*")
        if p.is_file() and p.suffix.lower() in {".md", ".txt", ".pdf", ".csv", ".json"}
    )
    parts: list[str] = []
    for f in files:
        content = _read_source_file(f).strip()
        if content:
            parts.append(f"=== SOURCE: {f.name} ===\n{content}")
    return "\n\n".join(parts), files


def _build_icar_blueprint_sample(exam_title: str, subject_title: str) -> dict[str, Any]:
    """Rich structured handwritten notebook sample directly grounded in ICAR blueprint."""
    return {
        "examName": exam_title,
        "subjectName": subject_title,
        "chapterTitle": "Ch 00: ICAR Exam Pattern & 60-Day Strategy",
        "fps": FPS,
        "slides": [
            {
                "slideId": 1,
                "topicTag": "Exam Structure & Selection Rule",
                "title": "ICAR ASRB Technical (T-3 / T-4) Blueprint",
                "titleClarifier": "100% Merit via Single CBT — Zero Interview",
                "slideType": "diagram",
                "narrationText": (
                    "Welcome to day one of your ICAR Technical IT preparation. "
                    "First big motivation: for T-3 and T-4 Technical posts, there is NO interview! "
                    "Your final rank is decided purely out of your CBT marks. "
                    "Paper one tests general knowledge, quantitative aptitude, and agriculture basics for 100 marks. "
                    "Paper two tests your core Computer Science and IT subjects for another 100 marks, and this technical paper decides the top merit cutoff."
                ),
                "points": [
                    {
                        "text": "Selection = 100% CBT Exam (No Interview!)",
                        "clarifier": "Clear written cutoff -> straight document verification",
                        "ink": "blue",
                        "annotation": "highlight",
                        "highlightPhrase": "100% CBT Exam",
                    },
                    {
                        "text": "Negative Marking active: -1/3 (or -0.25) per wrong guess",
                        "clarifier": "Skip unsure traps; protect your net score!",
                        "ink": "red",
                        "annotation": "underline",
                    },
                    {
                        "text": "Part II Core IT / CS = Ultimate Rank Decider",
                        "clarifier": "OS, DBMS, Networks & Programming hold ~65% share",
                        "ink": "green",
                        "annotation": "box",
                    },
                ],
                "diagram": {
                    "kind": "table",
                    "title": "ICAR T-3 / T-4 Paper Split",
                    "headers": ["Section", "Focus Area", "Target Safe Score"],
                    "rows": [
                        ["Part I (100 Q)", "GK, Reasoning, Math, Agri", "62+ Marks"],
                        ["Part II (100 Q)", "Core CS / IT Subjects", "76+ Marks"],
                        ["Total (200 Q)", "Final Merit Ranklist", "138+ / 200"],
                    ],
                    "highlightRow": 1,
                },
                "sideNotes": [
                    {"text": "High ROI: Zero interview bias!", "ink": "red", "position": "corner"},
                    {"text": "Solve Part II PYQs twice minimum.", "ink": "green", "position": "corner"},
                ],
                "doubt": {
                    "question": "Should I memorize all Agriculture chapters equally with OS & DBMS?",
                    "teacherReply": "No! Lock 76+ in your CS/IT core first, then cover high-yield Agri basics.",
                },
                "durationSec": 18.0,
            },
            {
                "slideId": 2,
                "topicTag": "60-Day Execution Flow",
                "title": "60-Day Zero-to-Selection Study Flow",
                "titleClarifier": "Foundation -> PYQs -> Full Mocks",
                "slideType": "diagram",
                "narrationText": (
                    "How do we cover every core computer science subject cleanly in 60 days? "
                    "Follow our four-step study pipeline drawn on the right. "
                    "Phase one, watch each handwritten One-Shot subject class to build zero-to-exam intuition. "
                    "Phase two, revise the printable A4 notebook PDF within 24 hours. "
                    "Phase three, drill GATE, NIC, and ASRB previous year questions. "
                    "And phase four, practice negative-marking discipline in timed mock tests."
                ),
                "points": [
                    {
                        "text": "Step 1: One-Shot Conceptual Notebook Classes",
                        "clarifier": "Understand 'Why', not dry definitions",
                        "ink": "blue",
                        "annotation": "highlight",
                        "highlightPhrase": "One-Shot Conceptual",
                    },
                    {
                        "text": "Step 2: 24-Hour Notebook Margin Revision Rule",
                        "clarifier": "Re-read yellow highlights & red side-notes only",
                        "ink": "black",
                        "annotation": "none",
                    },
                    {
                        "text": "Step 3: Drill NIC + GATE + ASRB Technical PYQs",
                        "clarifier": "70% of PSU/ICAR questions repeat core PYQ patterns",
                        "ink": "green",
                        "annotation": "box",
                    },
                ],
                "diagram": {
                    "kind": "flowchart",
                    "title": "60-Day Study Loop",
                    "ink": "blue",
                    "items": [
                        "1. One-Shot Handwritten Class (2.5h)",
                        "2. Same-Day A4 Highlight Revision",
                        "3. Timed NIC / GATE PYQ Drill",
                        "4. Error-Notebook Mistake Log",
                    ],
                },
                "sideNotes": [
                    {"text": "Never skip your Error-Notebook!", "ink": "red", "position": "corner"},
                ],
                "durationSec": 16.0,
            },
            {
                "slideId": 3,
                "topicTag": "Quick PYQ Check (+1 or -0.25?)",
                "title": "Rapid Strategy & Technical Warmup Quiz",
                "titleClarifier": "5-Second Exam Hall Decision Check",
                "slideType": "quiz",
                "narrationText": (
                    "Before we close today's strategy briefing, test your exam hall mindset with one rapid question! "
                    "In ICAR ASRB Technical T-3 and T-4 recruitment for Computer Science, "
                    "which factor carries the weightage after clearing the CBT written exam? "
                    "Take five seconds to lock your answer in the comments. "
                    "Three, two, one! The correct answer is Option B: Zero interview weightage, merit is 100 percent based on CBT marks. "
                    "Don't get trapped by interview myths — focus everything on CBT accuracy!"
                ),
                "points": [],
                "sideNotes": [
                    {"text": "Always check negative mark ratio!", "ink": "red", "position": "corner"},
                    {"text": "Comment A/B/C/D below!", "ink": "green", "position": "corner"},
                ],
                "quiz": {
                    "question": "In ICAR ASRB T-3 / T-4 CS Technical selection, what weightage does the Personal Interview carry?",
                    "options": [
                        "20% Interview + 80% CBT",
                        "0% (100% CBT Written Merit)",
                        "50% Interview + 50% Skill",
                        "15% Academic + 85% CBT",
                    ],
                    "correctIndex": 1,
                    "trapNote": "Senior T-6/ARS posts have interviews, NOT T-3/T-4 Technical! Stay focused on CBT score.",
                    "countdownSec": 5,
                },
                "durationSec": 18.0,
            },
        ],
    }


def _build_generic_source_manifest(exam: str, subject: str, source_text: str, mode: str) -> dict[str, Any]:
    """Deterministic fallback generator for any exam/subject source text."""
    if exam == "icar_it_technical" and subject == "00_strategy_syllabus":
        return _build_icar_blueprint_sample(
            "ICAR ASRB Technical (T-3 / T-4)",
            "IT & Computer Science",
        )

    lines = [ln.strip(" -*#\t") for ln in source_text.splitlines() if len(ln.strip(" -*#\t")) > 12]
    chunks: list[list[str]] = []
    cur: list[str] = []
    for ln in lines:
        if ln.startswith("==="):
            continue
        cur.append(ln[:110])
        if len(cur) >= 3:
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)

    max_slides = 3 if mode == "sample" else min(12, max(2, len(chunks)))
    slides: list[dict[str, Any]] = []
    palette = ["blue", "black", "green"]
    for idx, grp in enumerate(chunks[:max_slides], start=1):
        pts = [
            {
                "text": txt,
                "ink": palette[i % len(palette)],
                "annotation": "highlight" if i == 0 else ("box" if i == 2 else "none"),
                "highlightPhrase": " ".join(txt.split()[:3]) if i == 0 else None,
            }
            for i, txt in enumerate(grp)
        ]
        narration = f"Page {idx}. " + " ".join(grp)
        slides.append(
            {
                "slideId": idx,
                "topicTag": f"Notebook Concept {idx}",
                "title": grp[0][:56],
                "titleClarifier": "Key Exam Takeaway",
                "slideType": "concept",
                "narrationText": narration,
                "points": pts,
                "sideNotes": [{"text": "Revise before PYQ drill!", "ink": "red", "position": "corner"}],
                "durationSec": 12.0,
            }
        )
    if not slides:
        return _build_icar_blueprint_sample(exam.upper(), subject.replace("_", " ").title())
    return {
        "examName": exam.replace("_", " ").upper(),
        "subjectName": subject.replace("_", " ").title(),
        "chapterTitle": f"Notes: {subject.replace('_', ' ').title()}",
        "fps": FPS,
        "slides": slides,
    }


def generate_manifest_with_gemini_or_fallback(
    exam: str,
    subject: str,
    source_text: str,
    mode: str,
    offline_only: bool = False,
    chapter_index: int | None = None,
) -> dict[str, Any]:
    """Load curated multi-chapter curriculum.json when present, else generate via Gemini or fallback."""
    curriculum_file = CURRICULA_DIR / exam / subject / "curriculum.json"
    if curriculum_file.exists():
        curriculum = json.loads(curriculum_file.read_text(encoding="utf-8"))
        chapters = curriculum.get("chapters", [])
        if chapters:
            idx = max(0, (chapter_index - 1) if chapter_index else 0)
            chosen = chapters[min(idx, len(chapters) - 1)]
            return {
                "examName": curriculum.get("examName", exam),
                "subjectName": curriculum.get("subjectName", subject),
                "chapterTitle": chosen.get("chapterTitle", f"Chapter {idx + 1}"),
                "chapterSlug": chosen.get("chapterSlug", f"ch_{idx + 1:02d}"),
                "fps": curriculum.get("fps", FPS),
                "slides": chosen.get("slides", []),
            }

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if offline_only or not api_key or (exam == "icar_it_technical" and subject == "00_strategy_syllabus" and mode == "sample"):
        return _build_generic_source_manifest(exam, subject, source_text, mode)

    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        target_slides = 4 if mode == "sample" else 8
        prompt = (
            f"You are an engaging Indian CS/IT professor writing student-friendly A4 handwritten classroom notes.\n"
            f"Create a JSON LessonManifest with `{target_slides}` slides (including at least 1 diagram/table slide and 1 MCQ quiz slide) "
            f"for exam `{exam}`, subject `{subject}`, mode `{mode}` based strictly on the source material below.\n"
            "Rules:\n"
            "- Keep bullet points crisp (<14 words each), simple student-friendly language, with short `clarifier` notes.\n"
            "- Assign ink colors rotating across `blue`, `black`, `green`, `red`, yellow `highlight` phrases, and `examTier` (`foundation` | `tier1_icar_ibps` | `tier2_net_nic` | `tier3_gate`).\n"
            "- Write warm, natural `narrationText` per slide suitable for spoken Indian-English teacher voiceover.\n"
            "- Return pure JSON matching: {examName, subjectName, chapterTitle, fps: 30, slides: [{slideId, topicTag, title, titleClarifier, examTier, slideType, narrationText, points:[{text,clarifier,ink,annotation,highlightPhrase}], diagram?, sideNotes:[{text,ink,position}], doubt?, quiz?, durationSec}]}.\n\n"
            f"SOURCE MATERIAL:\n{source_text[:28000]}"
        )
        resp = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.35),
        )
        data = json.loads(resp.text)
        if isinstance(data, dict) and data.get("slides"):
            data.setdefault("fps", FPS)
            return data
    except Exception as exc:
        print(f"[CourseStudio] Gemini fallback activated ({exc})")

    return _build_generic_source_manifest(exam, subject, source_text, mode)


def write_full_subject_workbook(exam: str, subject: str) -> Path | None:
    """When curriculum.json exists, emit an all-chapters printable A4 revision workbook."""
    curriculum_file = CURRICULA_DIR / exam / subject / "curriculum.json"
    if not curriculum_file.exists():
        return None
    curriculum = json.loads(curriculum_file.read_text(encoding="utf-8"))
    out_dir = NOTES_DIR / exam
    out_dir.mkdir(parents=True, exist_ok=True)
    out_md = out_dir / f"{subject}_full_workbook.md"

    lines = [
        f"# {curriculum.get('examName', exam)} — {curriculum.get('subjectName', subject)}",
        "> Printable Student Handwritten-Style Master Workbook & Tier 1–3 PYQ Bank",
        "",
    ]
    for ch_idx, ch in enumerate(curriculum.get("chapters", []), start=1):
        lines.append(f"## {ch.get('chapterTitle', f'Chapter {ch_idx}')}")
        lines.append("")
        for s_idx, s in enumerate(ch.get("slides", []), start=1):
            tier = s.get("examTier", "foundation")
            lines.append(f"### {ch_idx}.{s_idx} {s.get('title', '')} `[{tier}]`")
            if s.get("titleClarifier"):
                lines.append(f"*Quick Note:* `{s['titleClarifier']}`")
            lines.append("")
            for p in s.get("points", []):
                clr = f" _(-> {p['clarifier']})_" if p.get("clarifier") else ""
                lines.append(f"- **{p.get('text', '')}**{clr}")
            if s.get("diagram") and s["diagram"].get("rows"):
                hdr = s["diagram"].get("headers", [])
                lines.extend(["", "| " + " | ".join(hdr) + " |", "| " + " | ".join(["---"] * len(hdr)) + " |"])
                for r in s["diagram"]["rows"]:
                    lines.append("| " + " | ".join(r) + " |")
            if s.get("quiz"):
                q = s["quiz"]
                ans = q["options"][q["correctIndex"]] if q.get("options") else ""
                lines.append(f"\n> **PYQ Drill:** {q.get('question', '')}")
                lines.append(f"> **Answer:** `{ans}` — *Trap Alert:* {q.get('trapNote', '')}")
            for sn in s.get("sideNotes", []):
                lines.append(f"- *Margin Tip:* {sn.get('text', '')}")
            lines.append("")

    out_md.write_text("\n".join(lines), encoding="utf-8")
    return out_md


def write_printable_study_notes(exam: str, subject: str, manifest: dict[str, Any]) -> Path:
    """Emit clean A4-style Markdown revision sheet alongside the rendered video."""
    out_dir = NOTES_DIR / exam
    out_dir.mkdir(parents=True, exist_ok=True)
    out_md = out_dir / f"{subject}_notes.md"

    lines = [
        f"# {manifest.get('examName', exam)} — {manifest.get('subjectName', subject)}",
        f"## {manifest.get('chapterTitle', subject)}",
        "",
    ]
    for idx, s in enumerate(manifest.get("slides", []), start=1):
        lines.append(f"### Page {idx}: {s.get('title', '')}")
        if s.get("titleClarifier"):
            lines.append(f"*Quick Note:* `{s['titleClarifier']}`")
        lines.append("")
        for p in s.get("points", []):
            clr = f" _(↳ {p['clarifier']})_" if p.get("clarifier") else ""
            lines.append(f"- **{p.get('text', '')}**{clr}")
        if s.get("diagram") and s["diagram"].get("rows"):
            lines.append("")
            hdr = s["diagram"].get("headers", [])
            lines.append("| " + " | ".join(hdr) + " |")
            lines.append("| " + " | ".join(["---"] * len(hdr)) + " |")
            for r in s["diagram"]["rows"]:
                lines.append("| " + " | ".join(r) + " |")
        if s.get("quiz"):
            q = s["quiz"]
            ans = q["options"][q["correctIndex"]] if q.get("options") else ""
            lines.append(f"\n> **PYQ Practice:** {q.get('question', '')}")
            lines.append(f"> **Answer:** {ans} — *Trap Alert:* {q.get('trapNote', '')}")
        for sn in s.get("sideNotes", []):
            lines.append(f"- ★ *Margin Tip:* {sn.get('text', '')}")
        lines.append("")

    out_md.write_text("\n".join(lines), encoding="utf-8")
    return out_md


def _wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as wf:
        return wf.getnframes() / float(wf.getframerate() or 48000)


async def _synth_edge_simple(text: str, voice: str, out_mp3: Path) -> bool:
    """Use edge-tts 7.x default parameters (no forced pitch/WordBoundary) that Microsoft accepts cleanly."""
    import edge_tts

    for candidate_voice in (voice, "en-IN-NeerjaNeural"):
        for attempt in range(2):
            try:
                comm = edge_tts.Communicate(text, voice=candidate_voice, rate="+2%")
                await comm.save(str(out_mp3))
                if out_mp3.exists() and out_mp3.stat().st_size > 2000:
                    return True
            except Exception as exc:
                print(f"[CourseStudio] edge-tts ({candidate_voice}) retry {attempt + 1}: {exc}")
                await asyncio.sleep(1.0)
    return False


def _synth_slide_with_fallbacks(spoken: str, mp3_path: Path, raw_wav: Path) -> None:
    """Synthesize slide narration via edge-tts, gTTS (co.in), or Piper CPU offline fallback."""
    ok = asyncio.run(_synth_edge_simple(spoken, VOICE_NAME, mp3_path))
    if ok:
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(mp3_path), "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(raw_wav)],
            capture_output=True,
            check=True,
        )
        return

    try:
        from gtts import gTTS

        gTTS(text=spoken, lang="en", tld="co.in").save(str(mp3_path))
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(mp3_path), "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(raw_wav)],
            capture_output=True,
            check=True,
        )
        return
    except Exception:
        pass

    if _try_piper_fallback(spoken, raw_wav):
        return

    raise RuntimeError(f"All free TTS engines failed for: {spoken[:80]}...")


def _build_caption_cues_for_slide(spoken: str, slide_start: float, slide_dur: float, words_per_cue: int = 7) -> list[dict[str, Any]]:
    """Distribute spoken words evenly across active speech window (excluding 0.6s breathing tail)."""
    words = spoken.split()
    if not words:
        return []
    groups = [" ".join(words[i : i + words_per_cue]) for i in range(0, len(words), words_per_cue)]
    speech_dur = max(2.0, slide_dur - 0.65)
    total_chars = sum(len(g) for g in groups) or 1
    cues: list[dict[str, Any]] = []
    cur = slide_start + 0.1
    for idx, grp in enumerate(groups):
        share = (len(grp) / total_chars) * speech_dur
        end_s = slide_start + speech_dur if idx == len(groups) - 1 else min(slide_start + speech_dur, cur + share)
        cues.append({"startSec": round(cur, 2), "endSec": round(max(cur + 0.25, end_s), 2), "text": grp})
        cur = end_s
    return cues


def _fmt_srt_ts(sec: float) -> str:
    ms = max(0, int(round(sec * 1000)))
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms_rem = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms_rem:03d}"


def write_srt_captions(captions: list[dict[str, Any]], srt_path: Path) -> Path:
    """Export standard YouTube-ready .srt Closed Captions alongside rendered MP4."""
    srt_path.parent.mkdir(parents=True, exist_ok=True)
    blocks: list[str] = []
    for idx, cue in enumerate(captions, start=1):
        blocks.append(f"{idx}\n{_fmt_srt_ts(cue['startSec'])} --> {_fmt_srt_ts(cue['endSec'])}\n{cue['text']}\n")
    srt_path.write_text("\n".join(blocks), encoding="utf-8")
    return srt_path


async def _render_icar_thumbnail_async(
    unit_badge: str,
    topic_headline: str,
    ctr_hook: str,
    out_png: Path,
) -> Path:
    import html as html_lib
    from playwright.async_api import async_playwright

    out_png.parent.mkdir(parents=True, exist_ok=True)
    html_str = f"""<!DOCTYPE html>
<html>
<head><meta charset="UTF-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: 1280px; height: 720px; overflow: hidden;
    background: #FDFBF7;
    background-image:
      linear-gradient(90deg, transparent 88px, #FCA5A5 88px, #FCA5A5 91px, transparent 91px, transparent 96px, #FCA5A5 96px, #FCA5A5 99px, transparent 99px),
      linear-gradient(#DBEAFE 2px, transparent 2px);
    background-size: 100% 100%, 100% 44px;
    font-family: 'Segoe UI', 'Impact', sans-serif;
    padding: 20px 26px 18px 116px;
    display: flex; flex-direction: column; justify-content: space-between;
  }}
  .top-row {{ display: flex; justify-content: space-between; align-items: center; gap: 16px; }}
  .exam-badge {{
    background: #0A2B7A; color: #FFFFFF; border: 4px solid #090D16; border-radius: 14px;
    padding: 10px 22px; font-size: 38px; font-weight: 900; letter-spacing: 0.02em;
  }}
  .marks-badge {{
    background: #FACC15; color: #090D16; border: 4px solid #090D16; border-radius: 14px;
    padding: 10px 22px; font-size: 34px; font-weight: 900;
  }}
  .unit-band {{
    background: #DC2626; color: #FFFFFF; border: 4px solid #090D16; border-radius: 16px;
    padding: 12px 24px; text-align: center; font-size: 48px; font-weight: 900;
    box-shadow: 6px 6px 0 #090D16;
  }}
  .topic-card {{
    background: #FFFFFF; border: 5px solid #1D4ED8; border-radius: 18px;
    padding: 22px 26px; text-align: center; box-shadow: 8px 8px 0 rgba(29,78,216,0.22);
  }}
  .topic-main {{
    font-size: 68px; font-weight: 900; color: #0F172A; line-height: 1.05; text-transform: uppercase;
  }}
  .hook-pill {{
    display: inline-block; margin-top: 10px;
    background: #FEF08A; color: #DC2626; border: 3px solid #DC2626;
    border-radius: 10px; padding: 6px 18px; font-size: 32px; font-weight: 900;
  }}
  .bottom-row {{
    display: flex; justify-content: space-between; align-items: center; gap: 16px; padding-right: 125px;
  }}
  .bot-left {{
    background: #15803D; color: #FFFFFF; border: 4px solid #090D16; border-radius: 12px;
    padding: 10px 22px; font-size: 30px; font-weight: 900;
  }}
  .bot-right {{
    background: #090D16; color: #FACC15; border: 3px solid #FACC15; border-radius: 12px;
    padding: 10px 22px; font-size: 28px; font-weight: 900;
  }}
</style>
</head>
<body>
  <div class="top-row">
    <div class="exam-badge">ICAR ASRB T-3 / T-4 • IT PAPER-II</div>
    <div class="marks-badge">300 MARKS (+3 / -1)</div>
  </div>
  <div class="unit-band">{html_lib.escape(unit_badge)}</div>
  <div class="topic-card">
    <div class="topic-main">{html_lib.escape(topic_headline)}</div>
    <div class="hook-pill">★ {html_lib.escape(ctr_hook)}</div>
  </div>
  <div class="bottom-row">
    <div class="bot-left">HANDWRITTEN CLASS + PYQs + CAPTIONS</div>
    <div class="bot-right">15+ MIN DEEP LESSON</div>
  </div>
</body>
</html>"""
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        page = await browser.new_page(viewport={"width": 1280, "height": 720})
        await page.set_content(html_str, wait_until="load")
        await page.screenshot(path=str(out_png), type="png")
        await browser.close()
    return out_png


def render_icar_class_thumbnail(unit_badge: str, topic_headline: str, ctr_hook: str, out_png: Path) -> Path:
    """Synchronously render a 1280x720 high-CTR A4-Notebook ICAR IT class thumbnail PNG."""
    return asyncio.run(_render_icar_thumbnail_async(unit_badge, topic_headline, ctr_hook, out_png))


def synthesize_chapter_audio_and_sync(manifest: dict[str, Any], exam: str, subject: str, slug: str) -> dict[str, Any]:
    """Synthesize $0 slide narration (edge-tts + gTTS co.in + Piper fallback), trim silence, layer micro-SFX & -16 LUFS loudnorm, sync slide durations & captions."""
    work_dir = AUDIO_DIR / exam / subject / slug
    work_dir.mkdir(parents=True, exist_ok=True)
    PUBLIC_AUDIO_DIR.mkdir(parents=True, exist_ok=True)

    slide_wavs: list[Path] = []
    sfx_events: list[tuple[float, str]] = []
    all_captions: list[dict[str, Any]] = []
    running_t = 0.0

    for idx, slide in enumerate(manifest.get("slides", []), start=1):
        raw_narration = slide.get("narrationText") or slide.get("title") or "Let us review this concept."
        spoken = normalize_for_tts(raw_narration)
        mp3_path = work_dir / f"slide_{idx:02d}.mp3"
        raw_wav = work_dir / f"slide_{idx:02d}_raw.wav"
        trimmed_wav = work_dir / f"slide_{idx:02d}.wav"

        _synth_slide_with_fallbacks(spoken, mp3_path, raw_wav)

        # Trim sluggish silence > 0.4s and append 0.6s natural page-turn breathing tail
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(raw_wav),
                "-af",
                "silenceremove=stop_periods=-1:stop_duration=0.4:stop_threshold=-38dB,apad=pad_dur=0.6",
                "-ar",
                "48000",
                "-ac",
                "2",
                "-c:a",
                "pcm_s16le",
                str(trimmed_wav),
            ],
            capture_output=True,
            check=True,
        )

        dur = max(4.0, round(_wav_duration(trimmed_wav), 2))
        slide["durationSec"] = dur

        # Sync bullet reveal timing proportionally across first 75% of narration
        pts = slide.get("points", [])
        if pts:
            span = max(2.0, dur * 0.72)
            step = span / max(1, len(pts))
            for p_idx, pt in enumerate(pts):
                pt["revealAtSec"] = round(0.4 + p_idx * step, 2)

        if idx > 1:
            sfx_events.append((max(0.0, running_t - 0.05), "whoosh"))
        else:
            sfx_events.append((0.1, "pop"))

        if slide.get("slideType") == "quiz":
            reveal_ts = running_t + max(4.0, dur - 4.5)
            sfx_events.append((reveal_ts, "chime"))

        slide_wavs.append(trimmed_wav)
        all_captions.extend(_build_caption_cues_for_slide(spoken, running_t, dur, words_per_cue=7))
        running_t += dur

    concat_list = work_dir / "audio_concat.txt"
    concat_list.write_text(
        "\n".join(f"file '{p.as_posix()}'" for p in slide_wavs),
        encoding="utf-8",
    )
    merged_raw = work_dir / "master_raw.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list), "-c", "copy", str(merged_raw)],
        capture_output=True,
        check=True,
    )

    with_sfx = work_dir / "master_sfx.wav"
    mix_sfx_onto_narration(merged_raw, sfx_events, with_sfx, sfx_volume=0.12)

    final_wav = work_dir / f"{exam}_{subject}_{slug}.wav"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(with_sfx),
            "-af",
            "loudnorm=I=-16:TP=-1.5:LRA=11",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(final_wav),
        ],
        capture_output=True,
        check=True,
    )

    public_dest = PUBLIC_AUDIO_DIR / final_wav.name
    shutil.copy2(final_wav, public_dest)
    manifest["masterAudioFile"] = f"audio/{final_wav.name}"
    manifest["captions"] = all_captions
    return manifest


def audit_mp4(mp4_path: Path) -> dict[str, Any]:
    """Verify video & audio streams cleanly via ffprobe."""
    res = subprocess.run(
        ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(mp4_path)],
        capture_output=True,
        text=True,
        check=True,
    )
    info = json.loads(res.stdout)
    streams = info.get("streams", [])
    v_streams = [s for s in streams if s.get("codec_type") == "video"]
    a_streams = [s for s in streams if s.get("codec_type") == "audio"]
    if not v_streams or not a_streams:
        raise RuntimeError(f"Audit failed for {mp4_path}: video={len(v_streams)}, audio={len(a_streams)}")
    return {
        "duration": float(info.get("format", {}).get("duration", 0.0)),
        "width": v_streams[0].get("width"),
        "height": v_streams[0].get("height"),
        "audio_codec": a_streams[0].get("codec_name"),
    }


def render_remotion_mp4(manifest_path: Path, out_mp4: Path, extract_previews: bool = True) -> dict[str, Any]:
    """Render handwritten notebook video cleanly via Remotion + Chromium & audit streams."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    npx_cmd = "npx.cmd" if os.name == "nt" else "npx"
    subprocess.run(
        [
            npx_cmd,
            "remotion",
            "render",
            "src/index.ts",
            "ChapterClass",
            str(out_mp4),
            f"--props={manifest_path}",
            "--concurrency=4",
        ],
        cwd=str(RENDERER_DIR),
        check=True,
    )
    stats = audit_mp4(out_mp4)

    if extract_previews:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        prev_dir = out_mp4.parent / "previews"
        prev_dir.mkdir(parents=True, exist_ok=True)
        t_cur = 0.0
        for idx, s in enumerate(manifest.get("slides", []), start=1):
            dur = float(s.get("durationSec", 6.0))
            capture_at = t_cur + (dur - 1.2 if s.get("slideType") == "quiz" else dur * 0.55)
            png = prev_dir / f"slide_{idx:02d}.png"
            subprocess.run(
                ["ffmpeg", "-y", "-ss", f"{max(0.2, capture_at):.2f}", "-i", str(out_mp4), "-frames:v", "1", str(png)],
                capture_output=True,
                check=True,
            )
            t_cur += dur

    return stats


def extract_quiz_short(source_mp4: Path, manifest: dict[str, Any], out_short_mp4: Path) -> Path | None:
    """Clip a 9:16 vertical Short from the first quiz (or final concept) slide for funneling viewers."""
    slides = manifest.get("slides", [])
    if not slides:
        return None
    t_cur = 0.0
    chosen: tuple[float, float, str] | None = None
    for s in slides:
        dur = float(s.get("durationSec", 8.0))
        if s.get("slideType") == "quiz":
            chosen = (t_cur, dur, s.get("title", "Quick PYQ Check"))
            break
        t_cur += dur
    if chosen is None:
        last = slides[-1]
        dur = float(last.get("durationSec", 8.0))
        chosen = (max(0.0, t_cur - dur), min(35.0, dur), last.get("title", "Quick Revision"))

    start_s, clip_dur, _ = chosen
    out_short_mp4.parent.mkdir(parents=True, exist_ok=True)
    # Place 16:9 handwritten slide centered onto cream 1080x1920 vertical canvas cleanly
    vf = (
        "scale=1080:-2,"
        "pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color=#FDFBF7"
    )
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-ss",
            f"{start_s:.2f}",
            "-t",
            f"{min(58.0, clip_dur):.2f}",
            "-i",
            str(source_mp4),
            "-vf",
            vf,
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "20",
            "-c:a",
            "aac",
            "-b:a",
            "160k",
            str(out_short_mp4),
        ],
        capture_output=True,
        check=True,
    )
    return out_short_mp4


def stitch_marathon(chapter_mp4s: list[Path], out_mp4: Path, chapters_txt: Path, titles: list[str]) -> Path:
    """Losslessly concatenate multiple rendered chapters into a 2.5-3h One-Shot MP4 + YouTube timestamps."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    concat_file = out_mp4.parent / "marathon_concat.txt"
    concat_file.write_text(
        "\n".join(f"file '{p.as_posix()}'" for p in chapter_mp4s),
        encoding="utf-8",
    )
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file), "-c", "copy", str(out_mp4)],
        capture_output=True,
        check=True,
    )

    ts_lines: list[str] = ["YouTube Chapter Timestamps:"]
    cur = 0.0
    for ch_path, title in zip(chapter_mp4s, titles):
        secs = int(cur)
        h, rem = divmod(secs, 3600)
        m, s = divmod(rem, 60)
        stamp = f"{h:d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"
        ts_lines.append(f"{stamp} - {title}")
        cur += audit_mp4(ch_path)["duration"]
    chapters_txt.write_text("\n".join(ts_lines), encoding="utf-8")
    return out_mp4


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Handwritten Classroom / Marathon Videos from sources/")
    parser.add_argument("--exam", default="icar_it_technical")
    parser.add_argument("--subject", default="00_strategy_syllabus")
    parser.add_argument("--mode", choices=["sample", "chapter", "marathon"], default="sample")
    parser.add_argument("--chapter", type=int, default=None, help="Chapter index (1-based) inside curriculum.json")
    parser.add_argument("--render", action="store_true", help="Synthesize voiceover + render MP4 via Remotion")
    parser.add_argument("--shorts", action="store_true", help="Clip 9:16 Short from Quiz/Key slide")
    parser.add_argument("--stitch", action="store_true", help="Stitch rendered chapter MP4s into One-Shot Marathon")
    parser.add_argument("--offline-only", action="store_true", help="Skip Gemini API and build deterministically")
    args = parser.parse_args()

    source_text, source_files = load_sources_for_subject(args.exam, args.subject)
    print(f"[CourseStudio] Loaded {len(source_files)} source file(s) from {args.exam}/{args.subject}")

    workbook_path = write_full_subject_workbook(args.exam, args.subject)
    if workbook_path:
        print(f"[CourseStudio] Wrote full subject printable workbook: {workbook_path}")

    curriculum_file = CURRICULA_DIR / args.exam / args.subject / "curriculum.json"
    if args.mode == "marathon" and curriculum_file.exists():
        curriculum = json.loads(curriculum_file.read_text(encoding="utf-8"))
        chapters = curriculum.get("chapters", [])
        ch_mp4s: list[Path] = []
        ch_titles: list[str] = []
        curr_dir = CURRICULA_DIR / args.exam / args.subject / "chapters"
        curr_dir.mkdir(parents=True, exist_ok=True)
        ch_renders_dir = RENDERS_DIR / args.exam / args.subject / "chapters"
        ch_renders_dir.mkdir(parents=True, exist_ok=True)

        for idx, ch in enumerate(chapters, start=1):
            c_slug = ch.get("chapterSlug", f"ch_{idx:02d}")
            ch_mp4 = ch_renders_dir / f"{c_slug}.mp4"
            ch_titles.append(ch.get("chapterTitle", f"Chapter {idx}"))
            manifest = {
                "examName": curriculum.get("examName", args.exam),
                "subjectName": curriculum.get("subjectName", args.subject),
                "chapterTitle": ch.get("chapterTitle", f"Chapter {idx}"),
                "fps": curriculum.get("fps", FPS),
                "slides": ch.get("slides", []),
            }
            m_path = curr_dir / f"{c_slug}_manifest.json"
            if args.render and not ch_mp4.exists():
                manifest = synthesize_chapter_audio_and_sync(manifest, args.exam, args.subject, c_slug)
                m_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
                stats = render_remotion_mp4(m_path, ch_mp4, extract_previews=True)
                print(f"[CourseStudio] Rendered {c_slug}: {stats}")
            else:
                m_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
            if ch_mp4.exists():
                ch_mp4s.append(ch_mp4)

        if (args.stitch or args.render) and len(ch_mp4s) >= 2:
            final_mp4 = RENDERS_DIR / args.exam / args.subject / f"{args.subject}_marathon_oneshot.mp4"
            ch_txt = RENDERS_DIR / args.exam / args.subject / "youtube_chapters.txt"
            stitch_marathon(ch_mp4s, final_mp4, ch_txt, ch_titles)
            print(f"[CourseStudio] Stitched full One-Shot Marathon -> {final_mp4} (+ {ch_txt})")
        return 0

    manifest = generate_manifest_with_gemini_or_fallback(
        args.exam, args.subject, source_text, args.mode, offline_only=args.offline_only, chapter_index=args.chapter
    )
    slug = manifest.get("chapterSlug") or (f"ch_{args.chapter:02d}" if args.chapter else f"{args.mode}")
    curr_dir = CURRICULA_DIR / args.exam / args.subject
    curr_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = curr_dir / f"{slug}_manifest.json"

    notes_path = write_printable_study_notes(args.exam, args.subject, manifest)
    print(f"[CourseStudio] Wrote printable A4 study guide: {notes_path}")

    if args.render:
        print(f"[CourseStudio] Synthesizing narration + micro-SFX + -16 LUFS loudnorm ({VOICE_NAME})...")
        manifest = synthesize_chapter_audio_and_sync(manifest, args.exam, args.subject, slug)
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

        out_mp4 = RENDERS_DIR / args.exam / args.subject / "chapters" / f"{slug}.mp4" if args.chapter else RENDERS_DIR / args.exam / args.subject / f"{args.subject}_{slug}.mp4"
        print(f"[CourseStudio] Rendering Remotion A4 Handwritten Notebook MP4 -> {out_mp4}")
        stats = render_remotion_mp4(manifest_path, out_mp4, extract_previews=True)
        print(f"[CourseStudio] Audited MP4 OK: {stats}")

        if manifest.get("captions"):
            srt_out = out_mp4.with_suffix(".srt")
            write_srt_captions(manifest["captions"], srt_out)
            print(f"[CourseStudio] Exported YouTube SRT Captions: {srt_out}")

        thumb_out = out_mp4.with_name(f"{out_mp4.stem}_thumb.png")
        render_icar_class_thumbnail(
            unit_badge=manifest.get("subjectName", args.subject).upper(),
            topic_headline=manifest.get("chapterTitle", slug).split(":", 1)[-1].strip().upper()[:42],
            ctr_hook=f"{len(manifest.get('slides', []))} HANDWRITTEN PAGES • PYQs",
            out_png=thumb_out,
        )
        print(f"[CourseStudio] Generated High-CTR Class Thumbnail: {thumb_out}")

        if args.shorts:
            short_mp4 = RENDERS_DIR / args.exam / args.subject / f"{args.subject}_{slug}_short_9x16.mp4"
            extract_quiz_short(out_mp4, manifest, short_mp4)
            print(f"[CourseStudio] Clipped 9:16 Short OK: {short_mp4}")
    else:
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        print(f"[CourseStudio] Dry-run manifest saved (pass --render to synthesize & render): {manifest_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
