"""6-Layer Zero-Break Long-Form Voiceover Engine (edge-tts WordBoundary + auto Piper CPU fallback + FFmpeg)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import logging
from pathlib import Path
import shutil
import subprocess
from typing import Optional
import wave

import edge_tts

from src.audio.text_normalizer import chunk_sentences
from src.config import ROOT_DIR, get_env
from src.models import SceneSpec

logger = logging.getLogger(__name__)

PIPER_CACHE_DIR = ROOT_DIR / "assets" / "piper"
DEFAULT_PIPER_VOICE = "en_GB-alan-medium"
PIPER_VOICE_SUBPATH = "en/en_GB/alan/medium"


@dataclass
class CaptionCue:
    """Exact millisecond-aligned subtitle phrase."""

    start_sec: float
    end_sec: float
    text: str


@dataclass
class SceneAudioResult:
    """Synthesized and mastered audio metadata for a single visual scene."""

    scene_id: int
    wav_path: Path
    duration_sec: float
    subtitle_text: str
    cues: list[CaptionCue] = field(default_factory=list)


def probe_duration(media_path: Path) -> float:
    """Return exact duration in seconds using ffprobe."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(media_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return float(res.stdout.strip())


def _is_chunk_valid(audio_path: Path, text_chunk: str) -> bool:
    """Verify chunk is non-empty and speaking rate is within realistic bounds."""
    if not audio_path.exists() or audio_path.stat().st_size < 1000:
        return False
    try:
        dur = probe_duration(audio_path)
    except Exception:
        return False
    if dur < 0.35:
        return False
    word_count = max(1, len(text_chunk.split()))
    wpm = (word_count / dur) * 60.0
    if word_count >= 10 and (wpm < 75 or wpm > 260):
        logger.warning("Chunk WPM outlier detected (%.1f WPM for %d words, %.2fs)", wpm, word_count, dur)
        return False
    return True


def _ensure_piper_model() -> Optional[Path]:
    """Return configured Piper ONNX model or auto-download cached medium English voice from HuggingFace."""
    custom = get_env("PIPER_MODEL_PATH")
    if custom and Path(custom).exists():
        return Path(custom)

    PIPER_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    local_onnx = PIPER_CACHE_DIR / f"{DEFAULT_PIPER_VOICE}.onnx"
    local_json = PIPER_CACHE_DIR / f"{DEFAULT_PIPER_VOICE}.onnx.json"
    if local_onnx.exists() and local_json.exists():
        return local_onnx

    try:
        from huggingface_hub import hf_hub_download  # type: ignore

        dl_onnx = Path(
            hf_hub_download(
                repo_id="rhasspy/piper-voices",
                filename=f"{PIPER_VOICE_SUBPATH}/{DEFAULT_PIPER_VOICE}.onnx",
                local_dir=str(PIPER_CACHE_DIR),
            )
        )
        dl_json = Path(
            hf_hub_download(
                repo_id="rhasspy/piper-voices",
                filename=f"{PIPER_VOICE_SUBPATH}/{DEFAULT_PIPER_VOICE}.onnx.json",
                local_dir=str(PIPER_CACHE_DIR),
            )
        )
        shutil.copy2(dl_onnx, local_onnx)
        shutil.copy2(dl_json, local_json)
        return local_onnx
    except Exception as exc:
        logger.warning("Auto-download of Piper voice model failed: %s", exc)
        return None


def _get_piper_voice():
    """Load and cache the Piper ONNX voice once per process."""
    global _CACHED_PIPER_VOICE
    if _CACHED_PIPER_VOICE is not None:
        return _CACHED_PIPER_VOICE
    from piper import PiperVoice  # type: ignore

    model_path = _ensure_piper_model()
    if not model_path:
        return None
    _CACHED_PIPER_VOICE = PiperVoice.load(str(model_path))
    return _CACHED_PIPER_VOICE


_CACHED_PIPER_VOICE = None


def _scene_prosody(visual_type: str, is_final: bool = False) -> tuple[str, str, float, float, float]:
    """Return expressive per-scene modulation: (edge_rate, edge_pitch, piper_len, piper_noise, gap_sec)."""
    vt = (visual_type or "").upper()
    if vt in ("HOOK", "SHORT_CARD"):
        return "+8%", "+3Hz", 0.92, 0.68, 0.35
    if vt == "WARNING_VERDICT":
        return "-3%", "-2Hz", 1.08, 0.58, 0.55
    if is_final:
        return "+5%", "+2Hz", 0.95, 0.66, 0.45
    return "+1%", "+0Hz", 0.99, 0.62, 0.45


def _build_piper_config(length_scale: float, noise_scale: float):
    """Build piper SynthesisConfig when piper-tts>=1.3 is installed, else None."""
    try:
        from piper import SynthesisConfig  # type: ignore

        return SynthesisConfig(length_scale=length_scale, noise_scale=noise_scale, noise_w_scale=0.8)
    except Exception:
        return None


def _try_piper_fallback(
    text_chunk: str,
    out_wav: Path,
    length_scale: float = 1.0,
    noise_scale: float = 0.65,
) -> bool:
    """Offline CPU synthesis using piper-tts (immune to cloud IP blocking)."""
    try:
        voice = _get_piper_voice()
        if voice is None:
            return False
        syn_cfg = _build_piper_config(length_scale, noise_scale)
        with wave.open(str(out_wav), "wb") as wf:
            # Ensure WAV header always has valid defaults even if synthesis yields zero chunks.
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(22050)
            if hasattr(voice, "synthesize_wav"):
                if syn_cfg is not None:
                    try:
                        voice.synthesize_wav(text_chunk, wf, syn_config=syn_cfg)
                    except TypeError:
                        voice.synthesize_wav(text_chunk, wf)
                else:
                    voice.synthesize_wav(text_chunk, wf)
            else:
                voice.synthesize(text_chunk, wf)
        return _is_chunk_valid(out_wav, text_chunk)
    except Exception as exc:
        logger.warning("Piper offline fallback failed: %s", exc)
        return False


def _group_words_to_cues(word_events: list[tuple[float, float, str]], words_per_cue: int = 5) -> list[CaptionCue]:
    """Group exact WordBoundary timestamps into crisp readable subtitle phrases."""
    cues: list[CaptionCue] = []
    for idx in range(0, len(word_events), words_per_cue):
        batch = word_events[idx : idx + words_per_cue]
        if not batch:
            continue
        start_s = batch[0][0]
        end_s = max(start_s + 0.25, batch[-1][1])
        phrase = " ".join(w[2] for w in batch).strip()
        if phrase:
            cues.append(CaptionCue(start_sec=start_s, end_sec=end_s, text=phrase))
    return cues


def _build_proportional_cues(text_chunk: str, total_dur: float, words_per_cue: int = 5) -> list[CaptionCue]:
    words = text_chunk.split()
    if not words:
        return []
    groups = [" ".join(words[i : i + words_per_cue]) for i in range(0, len(words), words_per_cue)]
    total_chars = sum(len(g) for g in groups) or 1
    cues: list[CaptionCue] = []
    cur = 0.0
    for idx, grp in enumerate(groups):
        share = (len(grp) / total_chars) * total_dur
        end_s = total_dur if idx == len(groups) - 1 else min(total_dur, cur + share)
        cues.append(CaptionCue(start_sec=cur, end_sec=max(cur + 0.2, end_s), text=grp))
        cur = end_s
    return cues


async def _synthesize_chunk(
    text_chunk: str,
    voice: str,
    rate: str,
    mp3_path: Path,
    wav_path: Path,
    retries: int = 2,
    words_per_cue: int = 5,
    skip_edge: bool = False,
    pitch: str = "+0Hz",
    piper_length_scale: float = 1.0,
    piper_noise_scale: float = 0.65,
) -> tuple[Path, list[CaptionCue], float, bool]:
    """Synthesize one chunk via edge-tts stream() with automatic Piper CPU fallback."""
    edge_blocked = skip_edge
    if not skip_edge:
        for attempt in range(retries):
            try:
                comm = edge_tts.Communicate(text=text_chunk, voice=voice, rate=rate, pitch=pitch, boundary="WordBoundary")
                word_events: list[tuple[float, float, str]] = []
                with mp3_path.open("wb") as audio_fh:
                    async for item in comm.stream():
                        itype = item.get("type")
                        if itype == "audio":
                            audio_fh.write(item["data"])
                        elif itype == "WordBoundary":
                            start_s = float(item["offset"]) / 10_000_000.0
                            dur_s = float(item["duration"]) / 10_000_000.0
                            word_text = str(item.get("text", "")).strip()
                            if word_text:
                                word_events.append((start_s, start_s + dur_s, word_text))

                if _is_chunk_valid(mp3_path, text_chunk):
                    subprocess.run(
                        [
                            "ffmpeg",
                            "-y",
                            "-i",
                            str(mp3_path),
                            "-ar",
                            "48000",
                            "-ac",
                            "2",
                            "-c:a",
                            "pcm_s16le",
                            str(wav_path),
                        ],
                        capture_output=True,
                        check=True,
                    )
                    actual_dur = probe_duration(wav_path)
                    cues = _group_words_to_cues(word_events, words_per_cue=words_per_cue)
                    if not cues:
                        cues = _build_proportional_cues(text_chunk, actual_dur, words_per_cue=words_per_cue)
                    return wav_path, cues, actual_dur, False
            except Exception as exc:
                msg = str(exc)
                logger.warning("edge-tts attempt %d/%d failed: %s", attempt + 1, retries, msg[:160])
                if "403" in msg or "WSServerHandshakeError" in msg or "No audio was received" in msg:
                    edge_blocked = True
                    break
            await asyncio.sleep(1.0 * (2**attempt))

    if _try_piper_fallback(text_chunk, wav_path, length_scale=piper_length_scale, noise_scale=piper_noise_scale):
        norm_wav = wav_path.with_suffix(".norm.wav")
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(wav_path),
                "-ar",
                "48000",
                "-ac",
                "2",
                "-c:a",
                "pcm_s16le",
                str(norm_wav),
            ],
            capture_output=True,
            check=True,
        )
        shutil.move(str(norm_wav), str(wav_path))
        actual_dur = probe_duration(wav_path)
        cues = _build_proportional_cues(text_chunk, actual_dur, words_per_cue=words_per_cue)
        return wav_path, cues, actual_dur, True

    raise RuntimeError(f"TTS failed permanently for chunk: {text_chunk[:80]}...")


def _make_silence_wav(duration_sec: float, out_wav: Path) -> None:
    """Create uniform 48kHz stereo PCM silence clip for clean inter-chunk pacing."""
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=channel_layout=stereo:sample_rate=48000",
            "-t",
            f"{duration_sec:.3f}",
            "-c:a",
            "pcm_s16le",
            str(out_wav),
        ],
        capture_output=True,
        check=True,
    )


def _concat_wavs(wav_files: list[Path], out_wav: Path, work_dir: Path) -> None:
    """Concatenate uniform PCM WAVs losslessly via FFmpeg concat demuxer."""
    list_file = work_dir / f"{out_wav.stem}_concat.txt"
    lines = [f"file '{p.resolve().as_posix()}'" for p in wav_files]
    list_file.write_text("\n".join(lines), encoding="utf-8")
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(list_file),
            "-c:a",
            "pcm_s16le",
            str(out_wav),
        ],
        capture_output=True,
        check=True,
    )


def _format_srt_ts(seconds: float) -> str:
    ms = max(0, int(round(seconds * 1000)))
    hrs, rem = divmod(ms, 3_600_000)
    mins, rem = divmod(rem, 60_000)
    secs, millis = divmod(rem, 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{millis:03d}"


def build_srt_from_scenes(scene_results: list[SceneAudioResult], out_srt: Path) -> Path:
    """Generate millisecond-accurate SRT captions from captured WordBoundary cues."""
    entries: list[str] = []
    cursor = 0.0
    idx = 1
    for sr in scene_results:
        if sr.cues:
            for cue in sr.cues:
                start_abs = cursor + cue.start_sec
                end_abs = min(cursor + sr.duration_sec, cursor + cue.end_sec)
                if end_abs <= start_abs:
                    end_abs = start_abs + 0.25
                entries.append(
                    f"{idx}\n{_format_srt_ts(start_abs)} --> {_format_srt_ts(end_abs)}\n{cue.text}\n"
                )
                idx += 1
        cursor += sr.duration_sec
    out_srt.write_text("\n".join(entries), encoding="utf-8")
    return out_srt


async def _synthesize_all_scenes(
    scenes: list[SceneSpec],
    work_dir: Path,
    voice_id: str,
    default_rate: str,
    words_per_cue: int,
    force_piper: bool = False,
    custom_rate: bool = False,
) -> tuple[list[SceneAudioResult], Path, Path, bool, bool]:
    """Internal scene synthesis returning (results, wav, srt, used_edge, switched_piper)."""
    intra_silence = work_dir / "silence_200ms.wav"
    _make_silence_wav(0.20, intra_silence)

    scene_results: list[SceneAudioResult] = []
    all_scene_wavs: list[Path] = []
    skip_edge = force_piper
    used_edge = False
    switched_piper = False

    for s_idx, scene in enumerate(scenes):
        is_final = s_idx == len(scenes) - 1
        p_rate, p_pitch, piper_len, piper_noise, gap_sec = _scene_prosody(scene.visual_type, is_final=is_final)
        scene_rate = default_rate if custom_rate else p_rate

        scene_gap = work_dir / f"silence_{int(round(gap_sec * 1000))}ms.wav"
        if not scene_gap.exists():
            _make_silence_wav(gap_sec, scene_gap)

        chunks = chunk_sentences(scene.narration, max_chars=750)
        chunk_wavs: list[Path] = []
        scene_cues: list[CaptionCue] = []
        scene_offset = 0.0

        for c_idx, chunk in enumerate(chunks, start=1):
            mp3_p = work_dir / f"s{scene.scene_id:02d}_c{c_idx:02d}.mp3"
            wav_p = work_dir / f"s{scene.scene_id:02d}_c{c_idx:02d}.wav"
            wav_out, chunk_cues, chunk_dur, chunk_used_piper = await _synthesize_chunk(
                chunk,
                voice_id,
                scene_rate,
                mp3_p,
                wav_p,
                words_per_cue=words_per_cue,
                skip_edge=skip_edge,
                pitch=p_pitch,
                piper_length_scale=piper_len,
                piper_noise_scale=piper_noise,
            )
            if chunk_used_piper:
                switched_piper = True
                skip_edge = True
            else:
                used_edge = True

            for c in chunk_cues:
                scene_cues.append(
                    CaptionCue(
                        start_sec=scene_offset + c.start_sec,
                        end_sec=scene_offset + c.end_sec,
                        text=c.text,
                    )
                )
            chunk_wavs.append(wav_out)
            scene_offset += chunk_dur
            if c_idx < len(chunks):
                chunk_wavs.append(intra_silence)
                scene_offset += 0.20
            if not skip_edge:
                await asyncio.sleep(0.35)

        chunk_wavs.append(scene_gap)
        raw_scene_wav = work_dir / f"scene_{scene.scene_id:02d}_raw.wav"
        master_scene_wav = work_dir / f"scene_{scene.scene_id:02d}.wav"
        _concat_wavs(chunk_wavs, raw_scene_wav, work_dir)

        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(raw_scene_wav),
                "-af",
                "highpass=f=80,acompressor=threshold=-18dB:ratio=2.5:attack=15:release=150,loudnorm=I=-14:TP=-1.0:LRA=11",
                "-ar",
                "48000",
                "-ac",
                "2",
                "-c:a",
                "pcm_s16le",
                str(master_scene_wav),
            ],
            capture_output=True,
            check=True,
        )
        dur = probe_duration(master_scene_wav)
        scene_results.append(
            SceneAudioResult(
                scene_id=scene.scene_id,
                wav_path=master_scene_wav,
                duration_sec=dur,
                subtitle_text=scene.narration,
                cues=scene_cues,
            )
        )
        all_scene_wavs.append(master_scene_wav)

    full_audio_wav = work_dir / "master_narration.wav"
    _concat_wavs(all_scene_wavs, full_audio_wav, work_dir)
    srt_path = build_srt_from_scenes(scene_results, work_dir / "captions.srt")
    return scene_results, full_audio_wav, srt_path, used_edge, switched_piper


async def synthesize_scenes(
    scenes: list[SceneSpec],
    work_dir: Path,
    voice: str | None = None,
    rate: str | None = None,
    words_per_cue: int = 6,
) -> tuple[list[SceneAudioResult], Path, Path]:
    """Synthesize all scenes with consistent single-voice guarantee, prosody modulation & mastering."""
    work_dir.mkdir(parents=True, exist_ok=True)
    voice_id = voice or get_env("TTS_VOICE", "en-IN-PrabhatNeural")
    rate_str = rate or get_env("TTS_RATE", "+4%")
    custom_rate = rate is not None

    scene_results, full_wav, srt_path, used_edge, switched_piper = await _synthesize_all_scenes(
        scenes=scenes,
        work_dir=work_dir,
        voice_id=voice_id,
        default_rate=rate_str,
        words_per_cue=words_per_cue,
        force_piper=False,
        custom_rate=custom_rate,
    )
    if used_edge and switched_piper:
        logger.warning("edge-tts interrupted mid-video; re-rendering full video cleanly with one consistent Piper male voice.")
        scene_results, full_wav, srt_path, _, _ = await _synthesize_all_scenes(
            scenes=scenes,
            work_dir=work_dir,
            voice_id=voice_id,
            default_rate=rate_str,
            words_per_cue=words_per_cue,
            force_piper=True,
            custom_rate=custom_rate,
        )
    return scene_results, full_wav, srt_path
