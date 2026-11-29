---
name: cs-govtech-radar
description: >-
  Enforces CS GovTech Radar standards for Indian Computer Science & IT
  government recruitment discovery, zero-hallucination PDF verification,
  0-100 Opportunity Scoring, and 17-point educational script synthesis.
  Use when scraping, verifying, scoring, or scripting content for @CSGovTechRadar.
---

# CS GovTech Radar Core Standards

## Non-Negotiable Verification Rules
1. **Official Sources Only:** Only `.gov.in`, `.nic.in`, `.ac.in`, `.res.in`, `.edu.in`, or verified PSU/Bank corporate domains in `config/org_master_seed.json` are valid primary sources.
2. **Zero Inference Ban:** Never guess MCA/BCA/BSc/AI-DS eligibility, never invent vacancy numbers, and never confuse `Permanent` with `Contractual` / `Project` / `Deputation`.
3. **Confidence Gate:** Any record with `source_confidence_score < 75` is hard-blocked from scripting or video rendering.
4. **Originality Standard (YPP Inauthentic Content Safety):** Never output raw PDF readings. Every script must cover all 17 candidate-centric points including degree-by-degree matrix, realistic pay context, rejection traps, and an explicit *Who Should Apply / Skip* verdict.

## Active Pipeline Commands
- Radar Discovery: `python -m src.radar.run_radar`
- Produce Approved Jobs: `python -m src.pipeline.produce_approved`
- Lifecycle & Analytics Sync: `python -m src.pipeline.sync_lifecycle`
