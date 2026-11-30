"""Zero-cost procedural studio micro-SFX synthesizer (whoosh, pop, chime, alert) via stdlib wave/math."""

from __future__ import annotations

import math
from pathlib import Path
import random
import struct
import subprocess
from typing import Optional

from src.config import ROOT_DIR

SFX_DIR = ROOT_DIR / "assets" / "sfx"
SAMPLE_RATE = 48000


def _write_mono_wav(path: Path, samples: list[float]) -> None:
    """Write clamped [-1, 1] mono float samples into 48kHz stereo PCM WAV."""
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = bytearray()
    for s in samples:
        clamped = max(-0.98, min(0.98, s))
        val = int(clamped * 32767.0)
        raw.extend(struct.pack("<hh", val, val))
    with path.with_suffix(".tmp.wav").open("wb") as fh:
        import wave

        with wave.open(fh, "wb") as wf:
            wf.setnchannels(2)
            wf.setsampwidth(2)
            wf.setframerate(SAMPLE_RATE)
            wf.writeframes(bytes(raw))
    path.with_suffix(".tmp.wav").replace(path)


def _gen_pop() -> list[float]:
    dur = 0.14
    n = int(SAMPLE_RATE * dur)
    out = []
    phase = 0.0
    for i in range(n):
        t = i / SAMPLE_RATE
        freq = 780.0 * math.exp(-t * 16.0) + 190.0
        phase += 2.0 * math.pi * freq / SAMPLE_RATE
        env = math.sin(min(1.0, t / 0.01) * math.pi * 0.5) * math.exp(-t * 28.0)
        out.append(0.65 * env * math.sin(phase))
    return out


def _gen_whoosh() -> list[float]:
    dur = 0.32
    n = int(SAMPLE_RATE * dur)
    rng = random.Random(42)
    lp = 0.0
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        u = t / dur
        env = math.sin(math.pi * u) ** 1.6
        cutoff = 0.05 + 0.22 * math.sin(math.pi * u)
        white = rng.uniform(-1.0, 1.0)
        lp = lp + cutoff * (white - lp)
        tone = 0.22 * math.sin(2.0 * math.pi * (160.0 + 260.0 * u) * t)
        out.append(0.55 * env * (lp * 1.8 + tone))
    return out


def _gen_chime() -> list[float]:
    dur = 0.65
    n = int(SAMPLE_RATE * dur)
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        n1 = math.sin(2.0 * math.pi * 659.25 * t) * math.exp(-t * 7.5)  # E5
        n2_t = max(0.0, t - 0.11)
        n2 = (math.sin(2.0 * math.pi * 987.77 * n2_t) * math.exp(-n2_t * 6.0)) if t >= 0.11 else 0.0  # B5
        out.append(0.45 * (n1 + 0.85 * n2))
    return out


def _gen_alert() -> list[float]:
    dur = 0.26
    n = int(SAMPLE_RATE * dur)
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        env = math.sin(min(1.0, t / 0.008) * math.pi * 0.5) * math.exp(-t * 14.0)
        sig = 0.6 * math.sin(2.0 * math.pi * 440.0 * t) + 0.35 * math.sin(2.0 * math.pi * 660.0 * t)
        out.append(0.5 * env * sig)
    return out


def ensure_sfx_assets() -> dict[str, Path]:
    """Generate procedural SFX assets if missing and return {kind: wav_path}."""
    generators = {
        "pop": _gen_pop,
        "whoosh": _gen_whoosh,
        "chime": _gen_chime,
        "alert": _gen_alert,
    }
    paths: dict[str, Path] = {}
    for kind, fn in generators.items():
        p = SFX_DIR / f"{kind}.wav"
        if not p.exists() or p.stat().st_size < 1000:
            _write_mono_wav(p, fn())
        paths[kind] = p
    return paths


def mix_sfx_onto_narration(
    master_wav: Path,
    sfx_events: list[tuple[float, str]],
    out_wav: Path,
    sfx_volume: float = 0.14,
) -> Path:
    """Layer subtle micro-SFX onto voice track at exact scene timestamps while preserving voice priority."""
    if not sfx_events or not master_wav.exists():
        return master_wav
    assets = ensure_sfx_assets()
    valid_events = [(max(0.0, ts), assets[kind]) for ts, kind in sfx_events if kind in assets]
    if not valid_events:
        return master_wav

    cmd = ["ffmpeg", "-y", "-i", str(master_wav)]
    filter_parts = ["[0:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[voice]"]
    mix_labels = ["[voice]"]

    for idx, (ts_sec, sfx_path) in enumerate(valid_events[:24], start=1):
        cmd.extend(["-i", str(sfx_path)])
        delay_ms = max(0, int(round(ts_sec * 1000)))
        lbl = f"[s{idx}]"
        filter_parts.append(f"[{idx}:a]volume={sfx_volume:.2f},adelay={delay_ms}|{delay_ms}{lbl}")
        mix_labels.append(lbl)

    inputs_str = "".join(mix_labels)
    filter_parts.append(
        f"{inputs_str}amix=inputs={len(mix_labels)}:duration=first:dropout_transition=0:normalize=0,"
        f"alimiter=limit=0.95[out]"
    )
    cmd.extend(["-filter_complex", ";".join(filter_parts), "-map", "[out]", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(out_wav)])
    subprocess.run(cmd, capture_output=True, check=True)
    return out_wav
