---
name: cs-govtech-thumbnail
description: >-
  Generates 3 distinct, non-static 1280x720 high-CTR YouTube thumbnails using
  Gemini Art Director layout selection, bespoke inline SVG sector artwork,
  Playwright HTML-to-PNG rendering, and YouTube timestamp safe-zone validation.
  Use whenever creating or updating thumbnails for CS GovTech Radar videos.
---

# CS GovTech Radar Dynamic Thumbnail Skill

Never generate repetitive single-template thumbnails. For every video, produce **3 visually distinct 1280x720 PNG variants** so the creator can run YouTube Studio's *Test & Compare* A/B testing.

## 5 Rotating Visual Archetypes
1. `DEGREE_MATRIX`: Org pill + 2-3 word hook + glowing green/red eligibility card (`BTech ✅ | MCA ✅ | BCA ❌`).
2. `HERO_STAMP`: Oversized pay level or vacancy number + angled stamp (`NO GATE` / `PERMANENT`).
3. `SPLIT_COMPARISON`: High-contrast left-vs-right split (`GOVT vs PRIVATE` or `ORG A vs ORG B`).
4. `CLAUSE_ZOOM`: Simulated zoomed official PDF snippet with bright highlighter marker on a critical clause.
5. `SECTOR_SCENE`: Sector-matched palette + bespoke inline SVG illustration (Space Rocket, Cyber Shield, Bank Vault, Campus Columns, Server Rack).

## Execution Steps
1. Read CTR guardrails in [ctr_rules.md](./references/ctr_rules.md).
2. Run [generate_thumbnails.py](../../../../src/thumbnails/generate_thumbnails.py) with a verified job JSON or topic payload.
3. Verify all 3 PNG outputs are exactly `1280x720`, legible when scaled to mobile (`168x94`), and clear in the bottom-right `220x80` timestamp safe-zone.
