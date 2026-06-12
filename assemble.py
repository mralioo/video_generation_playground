"""
Assemble approved clips + narration + music into final YouTube video.
Usage:
  python assemble.py
  python assemble.py --narration audio/narration.wav --music audio/bg_music.mp3 --output exports/final.mp4
"""

import subprocess
import argparse
from pathlib import Path


def build_concat_list(approved_dir: str = "approved") -> str:
    clips = sorted(Path(approved_dir).glob("**/*.mp4"))
    if not clips:
        raise FileNotFoundError(f"No .mp4 files found in {approved_dir}/")
    list_path = "exports/filelist.txt"
    Path("exports").mkdir(exist_ok=True)
    with open(list_path, "w") as f:
        for clip in clips:
            f.write(f"file '../{clip}'\n")
    print(f"Found {len(clips)} clips → {list_path}")
    return list_path


def rough_cut(approved_dir: str, narration_path: str, output: str = "exports/rough_cut.mp4"):
    list_path = build_concat_list(approved_dir)
    cmd = [
        "ffmpeg", "-y",
        "-f", "concat", "-safe", "0", "-i", list_path,
        "-i", narration_path,
        "-c:v", "copy",
        "-c:a", "aac", "-b:a", "192k",
        "-shortest",
        output,
    ]
    subprocess.run(cmd, check=True)
    print(f"Rough cut saved: {output}")


def add_music_and_mix(
    video_path: str,
    music_path: str,
    narration_path: str,
    output: str = "exports/mixed.mp4",
    music_vol: float = 0.12,
):
    """Mix narration (full volume) + background music (ducked at music_vol 0.0–1.0)."""
    cmd = [
        "ffmpeg", "-y",
        "-i", video_path,
        "-i", narration_path,
        "-i", music_path,
        "-filter_complex",
        f"[1:a]volume=1.0[narr];"
        f"[2:a]volume={music_vol}[music];"
        f"[narr][music]amix=inputs=2:duration=first[aout]",
        "-map", "0:v",
        "-map", "[aout]",
        "-c:v", "copy",
        "-c:a", "aac", "-b:a", "320k",
        "-shortest",
        output,
    ]
    subprocess.run(cmd, check=True)
    print(f"Mixed audio saved: {output}")


def burn_text_overlay(
    video_path: str,
    text: str,
    output: str,
    x: int = 100,
    y: int = 50,
    font_size: int = 36,
    duration_sec: int = 3,
    start_sec: int = 0,
):
    safe_text = text.replace("'", "\\'").replace(":", "\\:")
    cmd = [
        "ffmpeg", "-y", "-i", video_path,
        "-vf", (
            f"drawtext=text='{safe_text}'"
            f":fontsize={font_size}:fontcolor=white"
            f":x={x}:y={y}"
            f":enable='between(t,{start_sec},{start_sec + duration_sec})'"
            f":box=1:boxcolor=black@0.5:boxborderw=8"
        ),
        "-c:a", "copy",
        output,
    ]
    subprocess.run(cmd, check=True)


def final_export(input_path: str, output: str = "exports/final_1080p.mp4"):
    """Encode final deliverable — H.264 CRF 18, AAC 320k, web-optimised for YouTube."""
    cmd = [
        "ffmpeg", "-y", "-i", input_path,
        "-c:v", "libx264", "-crf", "18", "-preset", "slow",
        "-c:a", "aac", "-b:a", "320k",
        "-movflags", "+faststart",
        "-vf", "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2",
        output,
    ]
    subprocess.run(cmd, check=True)
    size_mb = round(Path(output).stat().st_size / 1_000_000, 1)
    print(f"Final export: {output} ({size_mb} MB)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--approved",  default="approved")
    parser.add_argument("--narration", default="audio/narration.wav")
    parser.add_argument("--music",     default="audio/bg_music.mp3")
    parser.add_argument("--output",    default="exports/final_1080p.mp4")
    args = parser.parse_args()

    rough_cut(args.approved, args.narration)
    add_music_and_mix("exports/rough_cut.mp4", args.music, args.narration)
    final_export("exports/mixed.mp4", args.output)
    print("Done!")
