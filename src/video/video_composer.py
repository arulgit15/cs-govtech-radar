"""FFmpeg video composer with Ken Burns micro-zoom, exact A/V sync, and burned captions."""

from __future__ import annotations

from pathlib import Path
import subprocess

from src.audio.tts_engine import SceneAudioResult


def compose_video(
    scene_pngs: list[Path],
    scene_audios: list[SceneAudioResult],
    master_wav: Path,
    srt_path: Path,
    out_mp4: Path,
    work_dir: Path,
    is_short: bool = False,
    burn_subtitles: bool = True,
) -> Path:
    """Animate static PNG cards with subtle Ken Burns motion and mux time-locked narration."""
    work_dir.mkdir(parents=True, exist_ok=True)
    if len(scene_pngs) != len(scene_audios):
        raise ValueError("Mismatch between rendered scene PNG count and audio count.")

    width, height = (1080, 1920) if is_short else (1920, 1080)
    fps = 30
    clip_paths: list[Path] = []

    for idx, (png_path, audio_meta) in enumerate(zip(scene_pngs, scene_audios), start=1):
        clip_path = work_dir / f"clip_{idx:02d}.mp4"
        frames = max(30, int(round(audio_meta.duration_sec * fps)))
        # Alternate subtle camera motion per scene so visual pacing stays dynamic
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
            f"d={frames}:s={width}x{height}:fps={fps},format=yuv420p"
        )
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loop",
                "1",
                "-i",
                str(png_path),
                "-vf",
                zoom_filter,
                "-t",
                f"{audio_meta.duration_sec:.3f}",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "20",
                "-pix_fmt",
                "yuv420p",
                str(clip_path),
            ],
            capture_output=True,
            check=True,
        )
        clip_paths.append(clip_path)

    concat_txt = work_dir / "video_concat.txt"
    concat_txt.write_text(
        "\n".join(f"file '{p.resolve().as_posix()}'" for p in clip_paths),
        encoding="utf-8",
    )
    raw_video = work_dir / "silent_concat.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_txt),
            "-c:v",
            "copy",
            str(raw_video),
        ],
        capture_output=True,
        check=True,
    )

    cmd = ["ffmpeg", "-y", "-i", str(raw_video), "-i", str(master_wav)]
    if burn_subtitles and srt_path.exists() and srt_path.stat().st_size > 0:
        # Escape colons/backslashes for FFmpeg libass filter on Windows & Linux.
        # Note: libass virtual canvas defaults to PlayResY=288 -> MarginV=64 lands around Y=1386..1499 on 1080x1920 Shorts.
        escaped_srt = srt_path.resolve().as_posix().replace(":", "\\:")
        margin_v = 64 if is_short else 16
        font_size = 15 if is_short else 13
        style = (
            f"FontName=DejaVu Sans,Bold=1,FontSize={font_size},PrimaryColour=&H00FFFFFF,"
            f"OutlineColour=&H000B1120,BackColour=&HCC0B1120,BorderStyle=4,Outline=1,Shadow=0,"
            f"Alignment=2,MarginL=24,MarginR=36,MarginV={margin_v}"
        )
        cmd.extend(["-vf", f"subtitles='{escaped_srt}':force_style='{style}'"])
        cmd.extend(["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"])
    else:
        cmd.extend(["-c:v", "copy"])

    cmd.extend(["-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(out_mp4)])
    subprocess.run(cmd, capture_output=True, check=True)
    return out_mp4
