"""Tests for Indian-English TTS normalizer and sentence-safe chunker."""

from src.audio.text_normalizer import chunk_sentences, normalize_for_tts
from src.audio.tts_engine import _build_proportional_cues, _group_words_to_cues, _scene_prosody, _try_piper_fallback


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


def test_group_words_to_cues_preserves_millisecond_boundaries():
    words = [(0.1, 0.4, "NIC"), (0.4, 0.7, "is"), (0.7, 1.0, "hiring"), (1.0, 1.4, "now"), (1.4, 1.8, "online")]
    cues = _group_words_to_cues(words, words_per_cue=3)
    assert len(cues) == 2
    assert cues[0].start_sec == 0.1
    assert cues[0].end_sec == 1.0
    assert cues[0].text == "NIC is hiring"
    assert cues[1].text == "now online"


def test_build_proportional_cues_splits_duration_proportionally():
    cues = _build_proportional_cues("ISRO Scientist CS intake opens today", total_dur=6.0, words_per_cue=3)
    assert len(cues) == 2
    assert cues[0].start_sec == 0.0
    assert cues[0].text == "ISRO Scientist CS"
    assert cues[1].text == "intake opens today"
    assert cues[1].end_sec == 6.0
    assert cues[0].end_sec == cues[1].start_sec
    assert _build_proportional_cues("   ", total_dur=3.0) == []


def test_try_piper_fallback_uses_synthesize_wav_and_produces_valid_wav(tmp_path, monkeypatch):
    class _FakeVoice:
        def synthesize_wav(self, text: str, wf):
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(22050)
            wf.writeframes(b"\x00\x00" * 22050)  # 1.0 second valid PCM WAV

    monkeypatch.setattr("src.audio.tts_engine._get_piper_voice", lambda: _FakeVoice())
    out_wav = tmp_path / "piper_test.wav"
    ok = _try_piper_fallback("ISRO Scientist CS recruitment closes soon.", out_wav)
    assert ok is True
    assert out_wav.exists() and out_wav.stat().st_size > 1000


def test_phonetics_lakh_currency_and_scene_prosody():
    norm = normalize_for_tts("LucidPrep and CSGovTechRadar cover C-DAC & C-DOT paying ₹1,77,500 for JRF!")
    assert "Lucid Prep" in norm
    assert "CS GovTech Radar" in norm
    assert "See Dak" in norm
    assert "See Dot" in norm
    assert "1 lakh 77500 rupees" in norm
    assert "J R F" in norm

    hook_p = _scene_prosody("HOOK")
    warn_p = _scene_prosody("WARNING_VERDICT")
    assert hook_p[0] != warn_p[0]  # Distinct rate & pitch emotion curves
    assert hook_p[2] < warn_p[2]   # Hook speaks crisper than cautionary verdict
