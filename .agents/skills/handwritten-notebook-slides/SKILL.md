---
name: handwritten-notebook-slides
description: Strictly transforms study sources into Student Handwritten A4 Notebook visual lessons (for Remotion + Rough.js video classes and printable decks). Enforces handwritten fonts only, sketchy Rough.js diagrams/tables/flowcharts, Blue/Black/Red/Green pen inks + Yellow highlighter, tiny side notes, simple student-friendly language, and spacious A4 notebook clarity. Load BEFORE designing or rendering any classroom slide deck or educational video lesson.
---

# Student Handwritten A4 Notebook Slides Skill

Follow **EVERY** rule below whenever creating an educational class presentation, Remotion lesson deck, or revision slides from any folder in `course_studio/sources/`.

---

## 1. Authentic A4 Student Notebook Look (Never Typed PPT Slides)
- **Paper Surface:** Warm off-white / cream A4 notebook sheet (`#FDFBF7` / `#F9F6EE`) styled to `1920×1080` video frame with:
  - Pale blue horizontal notebook ruled lines (`1.5px` lines every `44px`, `#DBEAFE`)
  - Left vertical red margin rule (`2px` double/single line at `x = 135px`, `#FCA5A5`) — keep main content to the right and **tiny margin notes / stars / page tags** cleanly inside or along the red rule
  - Crisp top notebook header (`Subject • Topic`, `Page #`, handwritten underline)
- **Typography (`100%` Handwritten Fonts Only):**
  - **ZERO typed sans-serif/PPT fonts** (`Arial`, `Inter`, `Segoe UI`, `Roboto`, `Helvetica`) inside any note card, diagram label, table cell, or formula!
  - Use bundled handwritten fonts:
    - **Headings / Box Titles:** `'Caveat'` (bold `700`) or `'Architects Daughter'`
    - **Body Notes / Code / Steps / Side Notes:** `'Patrick Hand'` or `'Kalam'` (high legibility on 1080p mobile screens!)

---

## 2. Strict 4-Pen Ink + Yellow Highlighter System
Every element on a slide MUST use the real classroom pen palette:
- **Blue Pen (`#1D4ED8`):** Concept definitions, topic explanations, headings, main notes
- **Black Pen (`#18181B`):** Formulas, step-by-step derivations, C/Python/SQL code traces, table values, numericals
- **Red Pen (`#DC2626`):** Exam alerts (`PYQ!`), `-1` negative-mark traps, important circles, wavy underlines, arrows, strike-throughs on common wrong assumptions
- **Green Pen (`#15803D`):** Final numeric answers, shortcuts, verified correct MCQ options, summary takeaways
- **Yellow Highlighter (`rgba(253, 224, 71, 0.60)`):** Animated brush highlight behind key terms (drawn progressively left-to-right as the voice speaks the word)

---

## 3. Hand-Drawn Diagrams, Flowcharts, Tables & Annotations ONLY
- **NO rigid computer rectangles, flat vector boxes, or sterile PowerPoint SmartArt.**
- **Diagrams & Flowcharts (`Rough.js`):** Every box, node, database cylinder, OSI layer stack, Gantt bar, tree/graph node, and connector arrow MUST be rendered using `roughjs` (`roughness: 1.4–2.1`, `bowing: 1.8`, subtle multi-stroke sketch) and drawn sequentially (`stroke-dashoffset` / progressive reveal).
- **Handwritten Tables:** Comparison or SQL/OS tables MUST draw sketchy wavy borders with alternating light pen ink text + highlighted key row.
- **Ink Markings Everywhere Meaningful:** Use `roughjs` / `rough-notation` styles cleanly:
  - Handwritten **yellow highlighter sweeps**
  - **Red circles / ovals** around traps or crucial numbers (`"3 marks! -1 trap"`)
  - **Underlines & double-underlines** under main terms
  - **Curved sketchy arrows** linking diagram pieces or pointing to tiny side-notes
  - **Handwritten brackets** grouping related points

---

## 4. Language, Spacing & Student Teaching Pedagogy
- **Simple Student-Friendly English (+ natural Indian classroom clarity):** Write like a top-ranking senior explaining notes to a friend—never robotic textbook prose.
- **Short Clarification Words:** Include bite-size helper tags like `"basically →"`, `"trick!"`, `"why?"`, `"careful!"`, `"vs"`, `"same meaning"`.
- **Tiny Side Notes (`marginalia`):** Include **1–2 small angled side-notes** (`-2deg` to `+3deg`) per page in Red/Blue pen (e.g., `"★ Asked in NIELIT/ISRO!"`, `"Remember: UDP = connectionless"`, `"Skip if unsure: -1 mark"`).
- **Clean Breathing Room:** Keep **`45–55%` open paper space** on every page (`3–5` crisp lines OR `1` structured diagram + `2–3` points per slide; max `~40–55` visible words per page). Never cram dense paragraphs!
- **Timed Interactive Class Elements:** Pair with animated Teacher/Student doodle characters (Student asking real doubts in small corner note bubbles) and **`5s` Timed MCQ Drill slides** with countdown + green tick answer + red strikeout on wrong traps.
