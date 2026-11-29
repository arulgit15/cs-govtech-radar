"""6-Layer Zero-Break Long-Form Voiceover Engine (edge-tts + Piper CPU fallback + FFmpeg)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import logging
from pathlib import Path
import shutil
import subprocess
import wave

import edge_tts

from src.audio.text_normalizer import chunk_sentences
from src.config import get_env
from src.models import SceneSpec

logger = logging.getLogger(__name__)


@dataclass
class SceneAudioResult:
    """Synthesized and mastered audio metadata for a single visual scene."""

    scene_id: int
    wav_path: Path
    duration_sec: float
    subtitle_text: str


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


def _try_piper_fallback(text_chunk: str, out_wav: Path) -> bool:
    """Offline CPU fallback using piper-tts if a local ONNX voice model is configured."""
    model_path = get_env("PIPER_MODEL_PATH")
    if not model_path or not Path(model_path).exists():
        return False
    try:
        from piper import PiperVoice  # type: ignore

        voice = PiperVoice.load(model_path)
        with wave.open(str(out_wav), "wb") as wf:
            voice.synthesize(text_chunk, wf)
        return _is_chunk_valid(out_wav, text_chunk)
    except Exception as exc:
        logger.warning("Piper offline fallback failed: %s", exc)
        return False


async def _synthesize_chunk(
    text_chunk: str,
    voice: str,
    rate: str,
    mp3_path: Path,
    wav_path: Path,
    retries: int = 3,
) -> Path:
    """Synthesize one sentence-safe chunk with paced retries and PCM WAV decode."""
    for attempt in range(retries):
        try:
            comm = edge_tts.Communicate(text=text_chunk, voice=voice, rate=rate)
            await comm.save(str(mp3_path))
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
                return wav_path
        except Exception as exc:
            logger.warning("edge-tts attempt %d/%d failed: %s", attempt + 1, retries, exc)
        await asyncio.sleep(1.5 * (2**attempt))

    if _try_piper_fallback(text_chunk, wav_path):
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
                str(wav_path.with_suffix(".norm.wav")),
            ],
            capture_output=True,
            check=True,
        )
        shutil.move(str(wav_path.with_suffix(".norm.wav")), str(wav_path))
        return wav_path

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
    ms = int(round(seconds * 1000))
    hrs, rem = divmod(ms, 3_600_000)
    mins, rem = divmod(rem, 60_000)
    secs, millis = divmod(rem, 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{millis:03d}"


def build_srt_from_scenes(scene_results: list[SceneAudioResult], out_srt: Path) -> Path:
    """Generate clean, time-locked SRT captions across all scenes."""
    entries: list[str] = []
    cursor = 0.0
    idx = 1
    for sr in scene_results:
        sentences = chunk_sentences(sr.subtitle_text, max_chars=95)
        if not sentences:
            cursor += sr.duration_sec
            continue
        total_chars = sum(len(s) for s in sentences) or 1
        scene_end = cursor + sr.duration_sec
        local_start = cursor
        for s_idx, line in enumerate(sentences):
            share = (len(line) / total_chars) * sr.duration_sec
            local_end = scene_end if s_idx == len(sentences) - 1 else min(scene_end, local_start + share)
            entries.append(
                f"{idx}\n{_format_srt_ts(local_start)} --> {_format_srt_ts(local_end)}\n{line}\n"
            )
            idx += 1
            local_start = local_end
        cursor = scene_end
    out_srt.write_text("\n".join(entries), encoding="utf-8")
    return out_srt


async def synthesize_scenes(
    scenes: list[SceneSpec],
    work_dir: Path,
    voice: str | None = None,
    rate: str | None = None,
) -> tuple[list[SceneAudioResult], Path, Path]:
    """Synthesize all scenes with chunking, verification, mastering, and SRT generation."""
    work_dir.mkdir(parents=True, exist_ok=True)
    voice_id = voice or get_env("TTS_VOICE", "en-IN-PrabhatNeural")
    rate_str = rate or get_env("TTS_RATE", "+4%")

    intra_silence = work_dir / "silence_200ms.wav"
    scene_gap = work_dir / "silence_450ms.wav"
    _make_silence_wav(0.20, intra_silence)
    _make_silence_wav(0.45, scene_gap)

    scene_results: list[SceneAudioResult] = []
    all_scene_wavs: list[Path] = []

    for scene in scenes:
        chunks = chunk_sentences(scene.narration, max_chars=750)
        chunk_wavs: list[Path] = []
        for c_idx, chunk in enumerate(chunks, start=1):
            mp3_p = work_dir / f"s{scene.scene_id:02d}_c{c_idx:02d}.mp3"
            wav_p = work_dir / f"s{scene.scene_id:02d}_c{c_idx:02d}.wav"
            await _synthesize_chunk(chunk, voice_id, rate_str, mp3_p, wav_p)
            chunk_wavs.append(wav_p)
            if c_idx < len(chunks):
                chunk_wavs.append(intra_silence)
            await asyncio.sleep(0.4)

        chunk_wavs.append(scene_gap)
        raw_scene_wav = work_dir / f"scene_{scene.scene_id:02d}_raw.wav"
        master_scene_wav = work_dir / f"scene_{scene.scene_id:02d}.wav"
        _concat_wavs(chunk_wavs, raw_scene_wav, work_dir)

        # Broadcast mastering per scene keeps exact loudness consistency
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
            )
        )
        all_scene_wavs.append(master_scene_wav)

    full_audio_wav = work_dir / "master_narration.wav"
    _concat_wavs(all_scene_wavs, full_audio_wav, work_dir)
    srt_path = build_srt_from_scenes(scene_results, work_dir / "captions.srt")
    return scene_results, full_audio_wav, srt_path
