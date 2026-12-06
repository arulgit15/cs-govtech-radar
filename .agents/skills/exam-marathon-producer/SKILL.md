---
name: exam-marathon-producer
description: End-to-end orchestration workflow for creating full strategy videos, 2.5–3 hour chapter-stitched subject One-Shot classes, printable A4 study notes, and extracted viral Shorts from user source folders in `course_studio/sources/`. Chains `handwritten-notebook-slides`, `video-editing` (FFmpeg loudnorm/silencedetect/concat), `remotion`, and `motion-doctrine`. Use whenever the user drops notes/PDFs in `course_studio/sources/` and asks to prepare an exam class, strategy video, or marathon lecture.
---

# Exam Marathon & Classroom Producer Skill

Use this workflow whenever building an educational video or full 2.5–3 hour subject marathon from `course_studio/sources/<exam>/<subject>/`.

---

## 1. Source Ingestion & Zero-Hallucination Grounding
1. Scan **all files** inside the requested `course_studio/sources/<exam>/<subject>/` folder (`.pdf`, `.md`, `.txt`, `.json`, `.png`).
2. Extract syllabus units, formulas, PYQs, numerical examples, and key tables strictly from provided sources first.
3. Only when a source folder is partial/syllabus-only, supplement with verified **foundation-to-exam level explanations**, numericals, and standard competitive CS/IT/Exam MCQ drills without inventing fake exam dates, fees, or cutoff numbers.

---

## 2. Pedagogy Blueprint (Strategy + 2.5–3h Marathon Chaptering)
- **Never generate a 3-hour video in one giant LLM call or single FFmpeg pass.**
- Decompose every 2.5–3 hour subject One-Shot into **`8–10` self-contained Chapters** (`15–20 mins` each):
  - **Every topic teaches in 4 progressive layers:**
    1. *Intuition Hook:* Real-world everyday analogy (`15–25s`)
    2. *Handwritten A4 Concept & Diagram:* `Rough.js` flowchart/table + highlighted definitions + tiny margin side-notes
    3. *Exam-Level Numerical / Code Trace:* Step-by-step ink walkthrough in Black/Blue/Green pen
    4. *Timed MCQ / PYQ Drill:* `Question + 4 Options` → **`5s` animated pen-countdown + bell chime** → Green circle reveal + Red strikeout showing why distractors are `-1` traps!
  - **Student Doubt Interludes:** Every 2–3 pages, let the **Student Doodle** pop a common exam misconception bubble that the **Teacher** clarifies cleanly.

---

## 3. Audio-First Word-Sync + Classroom SFX (`$0/month`)
1. Normalize spoken text cleanly (`text_normalizer`: natural pauses, acronyms spaced cleanly, no markdown symbols spoken aloud).
2. Generate neural teacher audio per slide/step using `edge-tts` (`en-IN-PrabhatNeural` / configurable rate, with automatic local fallback) AND capture **word-level timestamps** (`word_timings.json`).
3. Apply `video-editing` Layer 3 audio discipline:
   - Trim excessive dead pauses (`silencedetect` / gentle gap cap)
   - Master to **`loudnorm=I=-16:TP=-1.5:LRA=11`**
   - Layer subtle procedural pen-scratch / page-turn / MCQ countdown tick / bell reveal SFX (`-22 dB`).
4. Drive Remotion slide timing & `Rough.js` highlight/underline/diagram animations from exact voiceover millisecond timestamps.

---

## 4. Resumable Render, Lossless Stitch & Shorts Repurposing
1. Render each chapter independently via Remotion (`npx remotion render`) → `renders/<exam>/<subject>/chapters/ch_01.mp4` ... `ch_10.mp4`.
2. Audit every rendered chapter with `ffprobe` (verify both video + non-silent audio streams exist).
3. Stitch finished chapters losslessly via FFmpeg (`ffmpeg -f concat -safe 0 -i concat.txt -c copy final_marathon.mp4`) and generate:
   - Exact **`HH:MM:SS` YouTube Chapters** description file
   - **Printable A4 Handwritten Revision Notes + PYQ Markdown/PDF** in `course_studio/notes_pdf/`
   - **3–5 Reframed `9:16` Shorts Clips** (`video-editing` Layer 3 highlight crop/re-render of best MCQ/shortcut slides).
