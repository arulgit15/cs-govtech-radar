---
name: cs-govtech-growth-engine
description: >-
  Master Prompt operating doctrine for @CSGovTechRadar YouTube Growth Engine:
  official-source research, value-over-quantity topic selection, 3 titles + 3
  thumbnail concepts (3-5 powerful words), 5-second cold hooks, 30-45s Shorts,
  YouTube SEO, 100-point QC gate (>= 80 to publish), Analytics Learning without
  fabricated metrics, and structured stage-by-stage JSON outputs.
---

# CS GovTech Radar — Master YouTube Growth Engine

Every pipeline run and agent session producing `@CSGovTechRadar` content must enforce these 12 standards:

1. **Research:** Current CS/IT govt jobs, PSUs, IIT/NIT, Scientist & technical roles from official sources only (`.gov.in`, `.nic.in`, `.ac.in`, `.res.in`, `.edu.in`, seeded PSU/Bank portals). Verify vacancies, eligibility, salary, age, deadline, and apply URL. Zero fabrication. Reject expired/duplicate/unverified notices.
2. **Topic Selection:** Score audience relevance, search potential, career value, urgency, and uniqueness. Value over upload quantity; skip repetitive/low-interest 1-post filler notices.
3. **Content Format:** Choose best fit (`recruitment`, `short`, `career_guidance`, `compilation`, `exam_prep`) guided by real channel analytics.
4. **Title & Thumbnail:** Produce 3 searchable, curiosity-driven title options and pick the strongest. Produce 3 thumbnail concepts with **3–5 powerful words**, large readable typography, and one clear message. Zero clickbait.
5. **Script Generation:** Powerful 5-second cold hook (no `"Welcome to"` / lengthy intros), natural conversational Indian English, zero filler/repetition, natural keywords, meaningful Subscribe CTA, length matched to content value.
6. **Shorts:** 30–45s, immediate hook, one key opportunity/fact, clear CTA, linked to the detailed Long video whenever available.
7. **Video & Audio Quality:** Clear narration, correct pronunciation, synced subtitles, relevant visuals, readable on-screen text; avoid repetitive footage/excessive music.
8. **YouTube SEO:** Optimized title, concise detailed description, search keywords, natural hashtags, matching playlist, pinned comment.
9. **Quality Control Gate (`>= 80 / 100` required to publish):**
   - Accuracy: `25`
   - Topic relevance: `20`
   - Title & thumbnail: `20`
   - Opening hook: `15`
   - Viewer value & retention: `20`
   - Hard-reject / `Manual_Review` if score `< 80` OR any critical factual/technical check fails.
10. **Analytics Learning:** Track Impressions, CTR, Views/Engaged Views, AVD, APV, Watch Time, Subs Gained, Traffic Sources. Never fabricate missing Studio-only metrics; never conclude from insufficient data.
11. **Channel Strategy:** Audience trust, usefulness, consistency, and long-term growth over daily upload volume.
12. **Output Requirements:** Return structured JSON (`output/<job_id>/growth_engine_report.json`) for every stage with research findings + URLs, verification status, topic score, format, 3 titles, 3 thumbnail concepts, complete script, voiceover text, scene instructions, SEO metadata, QC breakdown, and `PUBLISH` / `REJECT` / `MANUAL_REVIEW` decision.

## Key Modules
- QC Gate & Stage JSON: `src/growth/qc_engine.py`
- Analytics Learner: `src/growth/analytics_learner.py` (`python -m src.growth.analytics_learner`)
- Live Pipeline: `src/pipeline/produce_approved.py` (`STRICT_QC_GATE=true`, `QC_MIN_SCORE=80`)
