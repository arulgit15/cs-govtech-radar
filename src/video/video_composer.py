"""FFmpeg video composer supporting animated 2D character clips, static PNG fallback, micro-SFX mix & A/V sync."""

from __future__ import annotations

from pathlib import Path
import subprocess
from typing import Union

from src.audio.sfx_generator import mix_sfx_onto_narration
from src.audio.tts_engine import SceneAudioResult
from src.video.scene_renderer import RenderedSceneClip


def _sfx_events_for_scenes(scene_audios: list[SceneAudioResult], visual_types: list[str]) -> list[tuple[float, str]]:
    """Compute voice-first subtle micro-SFX cues aligned to scene transitions & CTA highlights."""
    events: list[tuple[float, str]] = []
    cursor = 0.0
    for idx, (aud, vtype) in enumerate(zip(scene_audios, visual_types)):
        vt = (vtype or "").upper()
        if idx == 0:
            events.append((0.08, "chime"))
        else:
            events.append((max(0.0, cursor - 0.06), "whoosh"))
            if vt == "WARNING_VERDICT":
                events.append((cursor + 0.12, "alert"))
            elif vt == "OUTRO_CTA":
                events.append((cursor + 0.15, "pop"))
                events.append((cursor + 1.55, "chime"))
            elif vt in ("DEGREE_MATRIX", "SALARY"):
                events.append((cursor + 0.25, "pop"))
        cursor += aud.duration_sec
    return events


def compose_video(
    scene_pngs: list[Union[Path, RenderedSceneClip]],
    scene_audios: list[SceneAudioResult],
    master_wav: Path,
    srt_path: Path,
    out_mp4: Path,
    work_dir: Path,
    is_short: bool = False,
    burn_subtitles: bool = True,
    add_sfx: bool = True,
) -> Path:
    """Compose either true animated 2D frame-sequence clips or static PNG slides + time-locked narration."""
    work_dir.mkdir(parents=True, exist_ok=True)
    if len(scene_pngs) != len(scene_audios):
        raise ValueError("Mismatch between rendered scene visual count and audio count.")

    width, height = (1080, 1920) if is_short else (1920, 1080)
    out_fps = 30
    clip_paths: list[Path] = []
    visual_types: list[str] = []

    for idx, (visual, audio_meta) in enumerate(zip(scene_pngs, scene_audios), start=1):
        clip_path = work_dir / f"clip_{idx:02d}.mp4"
        dur = max(0.5, float(audio_meta.duration_sec))

        if isinstance(visual, RenderedSceneClip):
            visual_types.append(visual.visual_type)
            intro_Pattern = str(visual.intro_frames_dir / "f_%04d.jpg")
            loop_Pattern = str(visual.loop_frames_dir / "f_%04d.jpg") if visual.loop_frames_dir else intro_Pattern

            if dur <= visual.intro_dur + 0.05:
                cmd = [
                    "ffmpeg", "-y",
                    "-framerate", str(visual.fps), "-i", intro_Pattern,
                    "-t", f"{dur:.3f}",
                    "-vf", f"scale={width}:{height},fps={out_fps},format=yuv420p",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                    str(clip_path),
                ]
            else:
                tail_dur = max(0.1, dur - visual.intro_dur)
                cmd = [
                    "ffmpeg", "-y",
                    "-framerate", str(visual.fps), "-i", intro_Pattern,
                    "-stream_loop", "-1", "-framerate", str(visual.fps), "-i", loop_Pattern,
                    "-filter_complex",
                    (
                        f"[0:v]fps={out_fps},scale={width}:{height},setsar=1[v0];"
                        f"[1:v]fps={out_fps},scale={width}:{height},setsar=1,trim=duration={tail_dur:.3f},setpts=PTS-STARTPTS[v1];"
                        f"[v0][v1]concat=n=2:v=1:a=0,format=yuv420p[v]"
                    ),
                    "-map", "[v]",
                    "-t", f"{dur:.3f}",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                    str(clip_path),
                ]
            subprocess.run(cmd, capture_output=True, check=True)
        else:
            visual_types.append("HOOK" if idx == 1 else "VACANCY")
            frames = max(30, int(round(dur * out_fps)))
            motion_mode = idx % 3
            if motion_mode == 1:
                zoom_expr = "min(zoom+0.00022,1.045)"
                x_expr = "iw/2-(iw/zoom/2)"
                y_expr = "ih/2-(ih/zoom/2)"
            elif motion_mode == 2:
                zoom_expr = "1.035"
                x_expr = f"max(0,min(iw-iw/zoom,(iw-iw/zoom)*(0.5+0.4*on/{frames})))"
                y_expr = "ih/2-(ih/zoom/2)"
            else:
                zoom_expr = f"max(1.005,1.045-0.04*(on/{frames}))"
                x_expr = "iw/2-(iw/zoom/2)"
                y_expr = "ih/2-(ih/zoom/2)"

            zoom_filter = (
                f"scale={width * 2}:{height * 2},"
                f"zoompan=z='{zoom_expr}':x='{x_expr}':y='{y_expr}':"
                f"d={frames}:s={width}x{height}:fps={out_fps},format=yuv420p"
            )
            subprocess.run(
                [
                    "ffmpeg", "-y", "-loop", "1", "-i", str(visual),
                    "-vf", zoom_filter, "-t", f"{dur:.3f}",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                    str(clip_path),
                ],
                capture_output=True,
                check=True,
            )

        clip_paths.append(clip_path)

    concat_txt = work_dir / "video_concat.txt"
    concat_txt.write_text("\n".join(f"file '{p.resolve().as_posix()}'" for p in clip_paths), encoding="utf-8")
    raw_video = work_dir / "silent_concat.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c:v", "copy", str(raw_video)],
        capture_output=True,
        check=True,
    )

    audio_track = master_wav
    if add_sfx:
        sfx_events = _sfx_events_for_scenes(scene_audios, visual_types)
        sfx_wav = work_dir / "master_with_sfx.wav"
        try:
            audio_track = mix_sfx_onto_narration(master_wav, sfx_events, sfx_wav)
        except Exception:
            audio_track = master_wav

    cmd = ["ffmpeg", "-y", "-i", str(raw_video), "-i", str(audio_track)]
    if burn_subtitles and srt_path.exists() and srt_path.stat().st_size > 0:
        escaped_srt = srt_path.resolve().as_posix().replace(":", "\\:")
        margin_v = 66 if is_short else 16
        font_size = 13 if is_short else 13
        style = (
            f"FontName=DejaVu Sans,Bold=1,FontSize={font_size},PrimaryColour=&H00FFFFFF,"
            f"OutlineColour=&H00081018,BackColour=&HD8081018,BorderStyle=3,Outline=2,Shadow=1,"
            f"Alignment=2,MarginL=24,MarginR=42,MarginV={margin_v}"
        )
        cmd.extend(["-vf", f"subtitles='{escaped_srt}':force_style='{style}'"])
        cmd.extend(["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"])
    else:
        cmd.extend(["-c:v", "copy"])

    cmd.extend(["-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(out_mp4)])
    subprocess.run(cmd, capture_output=True, check=True)
    return out_mp4
