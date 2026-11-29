"""Tests for Indian-English TTS normalizer and sentence-safe chunker."""

from src.audio.text_normalizer import chunk_sentences, normalize_for_tts


def test_normalize_indian_currency_and_degrees():
    raw = "B.Tech CS/IT & M.Sc. get ₹56,100 at Level-10 with 60% min. marks! Check https://nic.in"
    norm = normalize_for_tts(raw)
    assert "₹" not in norm
    assert "56100 rupees" in norm
    assert "Pay Level 10" in norm
    assert "60 percent" in norm
    assert "https://" not in norm
    assert "B Tech" in norm


def test_chunk_sentences_respects_max_chars_without_cutting_words():
    para = " ".join([f"Sentence number {i} explains CS eligibility clearly." for i in range(40)])
    chunks = chunk_sentences(para, max_chars=250)
    assert len(chunks) > 3
    for c in chunks:
        assert len(c) <= 250
        assert c.endswith(".")
