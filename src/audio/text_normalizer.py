"""Deterministic Indian-English TTS text normalizer & sentence-safe chunker."""

from __future__ import annotations

import re

ACRONYM_MAP = {
    r"\bAdvt\.?\b": "Advertisement",
    r"\bNo\.?\b": "Number",
    r"\bCS/IT\b": "Computer Science and IT",
    r"\bCSE/IT\b": "C S E and IT",
    r"\bB\.?\s?Tech\b": "B Tech",
    r"\bM\.?\s?Tech\b": "M Tech",
    r"\bB\.?\s?E\.?\b": "B E",
    r"\bB\.?\s?Sc\.?\b": "B Sc",
    r"\bM\.?\s?Sc\.?\b": "M Sc",
    r"\bUR\b": "Unreserved",
    r"\bPwD\b": "Persons with Benchmark Disabilities",
    r"\bOBC-NCL\b": "OBC non creamy layer",
    r"\bCTC\b": "cost to company",
    r"\bGovt\.?\b": "Government",
    r"\bUniv\.?\b": "University",
    r"\bmin\.?\b": "minimum",
    r"\bmax\.?\b": "maximum",
    r"\byrs\.?\b": "years",
    r"\bmo\b": "month",
}


def normalize_for_tts(text: str) -> str:
    """Clean markdown/URLs and expand Indian currency, degrees, and symbols for smooth TTS."""
    if not text:
        return ""

    cleaned = re.sub(r"https?://\S+", "", text)
    cleaned = re.sub(r"[*_`#>~|]", " ", cleaned)

    # Convert Indian rupee amounts like ₹56,100 or ₹1,77,500 -> "56100 rupees"
    def _rupee_repl(match: re.Match[str]) -> str:
        digits = match.group(1).replace(",", "")
        return f"{digits} rupees"

    cleaned = re.sub(r"₹\s*([0-9][0-9,]*)", _rupee_repl, cleaned)
    cleaned = re.sub(r"\bRs\.?\s*([0-9][0-9,]*)", _rupee_repl, cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"([0-9]+(?:\.[0-9]+)?)\s*%", r"\1 percent", cleaned)
    cleaned = re.sub(r"\bLevel[-\s]?(\d+)\b", r"Pay Level \1", cleaned, flags=re.IGNORECASE)

    for pattern, replacement in ACRONYM_MAP.items():
        cleaned = re.sub(pattern, replacement, cleaned)

    cleaned = cleaned.replace("—", ", ").replace("–", " to ").replace("•", ". ")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if cleaned and cleaned[-1] not in ".!?":
        cleaned += "."
    return cleaned


def chunk_sentences(text: str, max_chars: int = 750) -> list[str]:
    """Split normalized text strictly at sentence boundaries (<= max_chars) to avoid TTS drops."""
    normalized = normalize_for_tts(text)
    if not normalized:
        return []

    sentences = re.split(r"(?<=[.!?])\s+", normalized)
    chunks: list[str] = []
    current = ""

    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue
        if len(current) + len(sentence) + 1 <= max_chars:
            current = f"{current} {sentence}".strip()
        else:
            if current:
                chunks.append(current)
            # If one ultra-long sentence exceeds max_chars, split on comma/semicolon before hard cut
            if len(sentence) > max_chars:
                clauses = re.split(r"(?<=[,;:])\s+", sentence)
                sub = ""
                for clause in clauses:
                    if len(sub) + len(clause) + 1 <= max_chars:
                        sub = f"{sub} {clause}".strip()
                    else:
                        if sub:
                            chunks.append(sub)
                        while len(clause) > max_chars:
                            chunks.append(clause[:max_chars].strip())
                            clause = clause[max_chars:].strip()
                        sub = clause
                current = sub
            else:
                current = sentence

    if current:
        chunks.append(current)
    return chunks
