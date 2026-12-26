"""
Clip Lab — ffmpeg side (the AI side lives in studio-api):

  extract_frames   cut the video into a filmstrip (every N s, N frames, or on scene changes)
  full_frame       full-resolution still of one frame
  apply_plan       execute a segment edit plan (LabOp list) → new clip
"""
from __future__ import annotations

import math
import re
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from studio_core import motion
from studio_core import storage as store
from studio_core.domain import ASPECTS, Asset, LabFrame, LabOp, LabSession, OverlayClip, Project

from .compose import GRADE_FILTERS, seen
from .render import RenderError, _font, _text_filter

MAX_FRAMES = 60


def _src(proj: Project, asset_id: str) -> tuple[Asset, Path]:
    a = proj.asset(asset_id)
    if not a or a.kind != "video":
        raise RenderError("Clip Lab works on video assets")
    return a, store.abs_path(proj.id, a.path)


def _grab(src: Path, t: float, dest: Path, width: int | None = 480) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    vf = ["-vf", f"scale={width}:-2"] if width else []
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{max(0.0, t):.3f}", "-i", str(src),
                        "-frames:v", "1", *vf, "-q:v", "3", str(dest)], capture_output=True, text=True, timeout=60)
    if r.returncode != 0 or not dest.exists():
        raise RenderError(f"frame grab at {t:.2f}s failed: {r.stderr[-300:]}")


# ── frames ───────────────────────────────────────────────────────────────────

def scene_times(src: Path, threshold: float, t0: float, t1: float) -> list[float]:
    r = subprocess.run(
        ["ffmpeg", "-v", "info", "-ss", f"{t0:.3f}", "-to", f"{t1:.3f}", "-i", str(src),
         "-vf", f"select='gt(scene,{threshold})',showinfo", "-f", "null", "-"],
        capture_output=True, text=True, timeout=600)
    times = [t0 + float(m) for m in re.findall(r"pts_time:([0-9.]+)", r.stderr)]
    return [t0] + [t for t in times if t - t0 > 0.3]


def extract_frames(proj: Project, sess: LabSession, mode: str, value: float, only_range: bool) -> list[LabFrame]:
    a, src = _src(proj, sess.asset_id)
    dur = a.duration or 0
    t0, t1 = (sess.range_in, sess.range_out or dur) if only_range else (0.0, dur)
    t1 = min(t1, dur) if dur else t1
    span = max(0.1, t1 - t0)
    if mode == "scene":
        times = scene_times(src, value or 0.3, t0, t1)
    elif mode == "count":
        n = max(2, min(int(value or 12), MAX_FRAMES))
        times = [t0 + span * (i + 0.5) / n for i in range(n)]
    else:  # interval
        step = max(0.2, value or 1.0)
        times, t = [], t0
        while t < t1 - 0.05:
            times.append(t)
            t += step
    times = times[:MAX_FRAMES]
    folder = store.project_dir(proj.id) / "thumbs" / "lab" / sess.id
    frames = []
    for i, t in enumerate(times):
        dest = folder / f"f_{int(t * 1000):08d}.jpg"
        _grab(src, min(t, max(0.0, dur - 0.05)) if dur else t, dest)
        frames.append(LabFrame(t=round(t, 3), thumb=str(dest.relative_to(store.project_dir(proj.id)))))
    return frames


def full_frame(proj: Project, asset_id: str, t: float, tag: str) -> str:
    """Full-resolution PNG of one frame, saved as a bin-able file; returns relative path."""
    a, src = _src(proj, asset_id)
    t = min(t, max(0.0, (a.duration or t) - 0.05))
    dest = store.unique_path(store.project_dir(proj.id) / "assets", f"{tag}_{int(t * 1000)}.png")
    _grab(src, t, dest, width=None)
    return f"assets/{dest.name}"


# ── execute ──────────────────────────────────────────────────────────────────

def _atempo(speed: float) -> list[str]:
    chain, s = [], speed
    while s > 2.0:
        chain.append("atempo=2.0"); s /= 2.0
    while s < 0.5:
        chain.append("atempo=0.5"); s /= 0.5
    chain.append(f"atempo={s:.4f}")
    return chain


def _with_camera(src: Path, op: LabOp, out: Path, W: int, H: int, fps: int, frames: int) -> Path:
    near = motion.largest(op.motion)
    w, h = math.ceil(W * near / 2) * 2, math.ceil(H * near / 2) * 2
    vf = ",".join([f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos", f"crop={w}:{h}", *(["reverse"] if op.reverse else []),
                   f"setpts=(PTS-STARTPTS)/{op.speed:.4f}", f"fps={fps}", "format=bgr24"])
    read = ["ffmpeg", "-v", "error", "-ss", f"{op.start:.3f}", "-t", f"{op.end - op.start:.3f}", "-i", str(src), "-an", "-vf", vf, "-f", "rawvideo", "-"]
    write = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
             "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "12", "-colorspace", "bt709", str(out)]
    moving = max(1, frames - round(op.freeze * fps))
    with subprocess.Popen(read, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as a, subprocess.Popen(write, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL) as b:
        k = 0
        while k < moving and len(data := a.stdout.read(w * h * 3)) == w * h * 3:
            b.stdin.write(seen(np.frombuffer(data, np.uint8).reshape(h, w, 3), motion.view(op.motion, k / max(1, moving - 1)), W, H).data)
            k += 1
        a.kill()
        b.stdin.close()
        if b.wait() or not k:
            raise RenderError("the camera could not be moved over this part")
    return out


def apply_plan(proj: Project, sess: LabSession, ops: list[LabOp], progress=None) -> tuple[str, float]:
    if not ops:
        raise RenderError("Edit plan is empty")
    W, H = ASPECTS.get(proj.settings.aspect, ASPECTS["16:9"])
    fps = proj.settings.fps or 30
    font = _font()
    palette = proj.style.palette or ["#0B0F19", "#34D399", "#FFFFFF"]
    progress = progress or (lambda *_: None)
    with tempfile.TemporaryDirectory(prefix="studio_lab_") as td:
        tmp = Path(td)
        segs, total = [], 0.0
        for i, op in enumerate(ops):
            progress(i / (len(ops) + 1), f"Segment {i + 1}/{len(ops)}")
            asset = proj.asset(op.source_asset_id or sess.asset_id)
            src = sound = store.abs_path(proj.id, asset.path)
            span = op.end - op.start
            out_d = span / op.speed + op.freeze
            frames = max(1, round(out_d * fps))
            if op.motion != "none":     # the camera is moved here, by parts of a pixel; ffmpeg's own zoompan shakes
                src = _with_camera(src, op, tmp / f"cam_{i:03d}.mkv", W, H, fps, frames)
                v = ["setpts=PTS-STARTPTS", f"fps={fps}"]
            else:
                v = [f"scale={W}:{H}:force_original_aspect_ratio=increase", f"crop={W}:{H}", f"fps={fps}"]
                if op.reverse:
                    v.append("reverse")
                v += [f"setpts=(PTS-STARTPTS)/{op.speed:.4f}", f"fps={fps}"]      # without a rate, tpad below holds nothing
            if op.freeze > 0:
                v.append(f"tpad=stop_mode=clone:stop_duration={op.freeze:.3f}")
            g = GRADE_FILTERS.get(op.grade or "none", "")
            if g:
                v.append(g)
            if op.text.strip():
                ov = OverlayClip(text=op.text, start=0.0, duration=out_d, style=op.text_style,
                                 position=op.text_position, animation="rise")
                v.append(_text_filter(ov, W, H, font, palette, tmp, i))
            v += ["setsar=1", "format=yuv420p"]

            has_audio = asset.meta.get("has_audio", False) and not op.mute
            if has_audio:
                a = (["areverse"] if op.reverse else []) + _atempo(op.speed) + \
                    [f"apad=whole_dur={out_d:.3f}", "aformat=sample_rates=48000:channel_layouts=stereo"]
                fc = f"[0:v]{','.join(v)}[v];[1:a]{','.join(a)}[a]"
                extra = ["-ss", f"{op.start:.3f}", "-t", f"{span:.3f}", "-i", str(sound)]
            else:
                fc = f"[0:v]{','.join(v)}[v];[1:a]anull[a]"
                extra = ["-f", "lavfi", "-t", f"{out_d:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
            out = tmp / f"seg_{i:03d}.mp4"
            part = [] if op.motion != "none" else ["-ss", f"{op.start:.3f}", "-t", f"{span:.3f}"]
            cmd = ["ffmpeg", "-y", "-v", "error", *part, "-i", str(src), *extra,
                   "-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-t", f"{out_d:.3f}",
                   "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-r", str(fps),
                   "-c:a", "aac", "-b:a", "192k", str(out)]
            r = subprocess.run(cmd, capture_output=True, text=True)
            if r.returncode != 0:
                raise RenderError(f"segment {i + 1} failed:\n{r.stderr[-1200:]}")
            segs.append(out)
            total += out_d

        progress(len(ops) / (len(ops) + 1), "Joining segments")
        inputs = sum((["-i", str(s)] for s in segs), [])
        joins = "".join(f"[{i}:v][{i}:a]" for i in range(len(segs)))
        dest = store.unique_path(store.project_dir(proj.id) / "assets", f"lab_edit.mp4")
        r = subprocess.run(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex",
                            f"{joins}concat=n={len(segs)}:v=1:a=1[v][a]", "-map", "[v]", "-map", "[a]",
                            "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
                            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(dest)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RenderError(f"join failed:\n{r.stderr[-1200:]}")
    progress(1.0, "Done")
    return f"assets/{dest.name}", round(total, 3)
