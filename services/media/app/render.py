"""
FFmpeg renderer: Timeline → MP4.

Pass 1  normalise every main-track clip into a segment (size, fps, grade, Ken Burns, trim)
Pass 2  one filter graph: xfade chain over segments → overlays (drawtext / images)
        + audio (voice, music with sidechain ducking) → H.264/AAC mp4
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Callable

from studio_core import storage as store
from studio_core.domain import Project, timeline_duration, video_starts
from studio_core.worker import WorkerError

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/Library/Fonts/Arial Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
]

GRADE_FILTERS = {
    "none": "",
    "warm": "colorbalance=rs=0.06:gs=0.02:bs=-0.06,eq=saturation=1.08",
    "cool": "colorbalance=rs=-0.05:bs=0.07,eq=saturation=0.95",
    "mono": "hue=s=0,eq=contrast=1.08",
    "cinematic": "eq=contrast=1.08:saturation=0.9:gamma=0.97,colorbalance=rs=0.03:bs=0.04:rh=0.04:bh=-0.03,vignette=PI/5",
    "vivid": "eq=saturation=1.3:contrast=1.05",
    "fade": "eq=contrast=0.88:brightness=0.03:saturation=0.85",
    "noir": "hue=s=0,eq=contrast=1.35:brightness=-0.03,vignette=PI/4",
}


class RenderError(WorkerError):
    pass


def _font() -> str | None:
    for f in FONT_CANDIDATES:
        if Path(f).exists():
            return f
    try:
        out = subprocess.run(["fc-match", "-f", "%{file}", "sans:bold"], capture_output=True, text=True, timeout=5)
        return out.stdout.strip() or None
    except Exception:
        return None


def _hex(c: str | None, fallback: str = "#FFFFFF") -> str:
    c = (c or fallback).strip()
    if not c.startswith("#") or len(c) not in (4, 7):
        c = fallback
    if len(c) == 4:
        c = "#" + "".join(ch * 2 for ch in c[1:])
    return "0x" + c[1:]


def _motion_expr(motion: str, frames: int) -> tuple[str, str, str]:
    """zoompan z/x/y expressions. `on` = output frame index."""
    n = max(frames - 1, 1)
    p = f"(on/{n})"
    cx, cy = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    if motion == "zoom_in":
        return f"1+0.18*{p}", cx, cy
    if motion == "zoom_out":
        return f"1.18-0.18*{p}", cx, cy
    if motion == "pan_left":
        return "1.15", f"(iw-iw/zoom)*(1-{p})", cy
    if motion == "pan_right":
        return "1.15", f"(iw-iw/zoom)*{p}", cy
    if motion == "pan_up":
        return "1.15", cx, f"(ih-ih/zoom)*(1-{p})"
    if motion == "pan_down":
        return "1.15", cx, f"(ih-ih/zoom)*{p}"
    if motion == "zoom_in_left":
        return f"1+0.2*{p}", f"(iw-iw/zoom)*0.25", cy
    if motion == "zoom_in_right":
        return f"1+0.2*{p}", f"(iw-iw/zoom)*0.75", cy
    return "1", cx, cy


def _run(cmd: list[str], what: str) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RenderError(f"{what} failed:\n{r.stderr[-1500:]}")


def _segment(proj: Project, clip, idx: int, W: int, H: int, fps: int, tmp: Path) -> Path:
    out = tmp / f"seg_{idx:03d}.mp4"
    dur = clip.duration
    frames = max(1, round(dur * fps))
    grade = GRADE_FILTERS.get(clip.grade or proj.style.grade or "none", "")
    asset = proj.asset(clip.asset_id)
    enc = ["-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p", "-r", str(fps)]

    if asset is None:  # colour card
        vf = grade or "null"
        _run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
              f"color=c={_hex(clip.color, '#0B0F19')}:s={W}x{H}:r={fps}:d={dur}", "-vf", vf, *enc, str(out)],
             f"colour card {idx}")
        return out

    src = str(store.abs_path(proj.id, asset.path))
    if asset.kind == "image":
        z, x, y = _motion_expr(clip.motion, frames)
        # over-scale 2x before zoompan to avoid sub-pixel jitter
        chain = [
            f"scale={W * 2}:{H * 2}:force_original_aspect_ratio=increase",
            f"crop={W * 2}:{H * 2}",
            f"zoompan=z='{z}':x='{x}':y='{y}':d={frames}:s={W}x{H}:fps={fps}",
        ]
        if grade:
            chain.append(grade)
        chain.append("setsar=1")
        _run(["ffmpeg", "-y", "-v", "error", "-i", src,
              "-vf", ",".join(chain), "-frames:v", str(frames), *enc, str(out)], f"image clip {idx}")
        return out

    # video
    avail = (asset.duration or dur) - clip.trim_in
    pad = max(0.0, dur - avail)
    chain = [
        f"scale={W}:{H}:force_original_aspect_ratio=increase", f"crop={W}:{H}", f"fps={fps}",
    ]
    if clip.motion != "none":
        z, x, y = _motion_expr(clip.motion, frames)
        chain.append(f"zoompan=z='{z}':x='{x}':y='{y}':d=1:s={W}x{H}:fps={fps}")
    if pad > 0:
        chain.append(f"tpad=stop_mode=clone:stop_duration={pad + 0.1:.3f}")
    if grade:
        chain.append(grade)
    chain.append("setsar=1")
    _run(["ffmpeg", "-y", "-v", "error", "-ss", f"{clip.trim_in:.3f}", "-i", src,
          "-vf", ",".join(chain), "-t", f"{dur:.3f}", *enc, str(out)], f"video clip {idx}")
    return out


# ── overlays ─────────────────────────────────────────────────────────────────

STYLE_SIZE = {  # font size as fraction of canvas height
    "title": 0.085, "subtitle": 0.045, "kicker": 0.032, "lower_third": 0.04, "caption": 0.038,
    "stat": 0.12, "cta": 0.07, "quote": 0.05,
}


def _xy(position: str, box_w: str, box_h: str, W: int, H: int) -> tuple[str, str]:
    m = int(min(W, H) * 0.06)
    xs = {"left": f"{m}", "center": f"({W}-{box_w})/2", "right": f"{W}-{box_w}-{m}"}
    ys = {"top": f"{m}", "upper": f"{H}*0.28-{box_h}/2", "center": f"({H}-{box_h})/2",
          "lower": f"{H}*0.74-{box_h}/2", "bottom": f"{H}-{box_h}-{m}"}
    table = {
        "center": ("center", "center"), "top": ("center", "top"), "bottom": ("center", "bottom"),
        "upper_third": ("center", "upper"), "lower_third": ("left", "lower"),
        "top_left": ("left", "top"), "top_right": ("right", "top"),
        "bottom_left": ("left", "bottom"), "bottom_right": ("right", "bottom"),
    }
    hx, vy = table.get(position, ("center", "center"))
    return xs[hx], ys[vy]


def _alpha(a: float, b: float, anim: str) -> str:
    if anim == "none":
        return "1"
    f = 0.35
    return (f"if(lt(t,{a}),0,if(lt(t,{a + f}),(t-{a})/{f},"
            f"if(lt(t,{b - f}),1,if(lt(t,{b}),({b}-t)/{f},0))))")


def _text_filter(o, W: int, H: int, font: str | None, palette: list[str], tmp: Path, i: int) -> str:
    txt_file = tmp / f"ov_{i:03d}.txt"
    text = o.text.upper() if o.style in ("kicker",) else o.text
    txt_file.write_text(text, encoding="utf-8")
    size = int(H * STYLE_SIZE.get(o.style, 0.06) * (o.scale or 1.0))
    accent = palette[1] if len(palette) > 1 else "#34D399"
    color = o.color or (accent if o.style in ("kicker", "stat") else "#FFFFFF")
    a, b = o.start, o.start + o.duration
    x, y = _xy(o.position if o.style != "caption" else "bottom", "text_w", "text_h", W, H)
    if o.animation == "rise":
        y = f"({y})+{int(H * 0.04)}*(1-min(1,max(0,(t-{a})/0.5)))"
    elif o.animation == "slide_left":
        x = f"({x})+{int(W * 0.06)}*(1-min(1,max(0,(t-{a})/0.5)))"
    parts = [
        f"textfile='{txt_file}'", f"fontsize={size}", f"fontcolor={_hex(color)}",
        f"x='{x}'", f"y='{y}'", f"alpha='{_alpha(a, b, o.animation)}'",
        f"enable='between(t,{a:.3f},{b:.3f})'", "line_spacing=8", "expansion=none",
        f"shadowcolor=black@0.55:shadowx=2:shadowy=2",
    ]
    if font:
        parts.append(f"fontfile='{font}'")
    if o.style in ("lower_third", "caption", "cta"):
        bg = palette[0] if palette else "#000000"
        parts += ["box=1", f"boxcolor={_hex(bg, '#000000')}@0.62", f"boxborderw={int(size * 0.45)}"]
    return "drawtext=" + ":".join(parts)


# ── main ─────────────────────────────────────────────────────────────────────

def render(proj: Project, quality: str = "draft", progress: Callable[[float, str], None] | None = None) -> Path:
    if not shutil.which("ffmpeg"):
        raise RenderError("ffmpeg not found on PATH")
    tl = proj.timeline
    if not tl.video:
        raise RenderError("Main track is empty — add clips or ask the director for a cut")

    from studio_core.domain import ASPECTS
    W, H = ASPECTS.get(proj.settings.aspect, ASPECTS["16:9"])
    if quality == "draft":
        W, H = W // 2 // 2 * 2, H // 2 // 2 * 2
    fps = proj.settings.fps or 30
    progress = progress or (lambda *_: None)
    font = _font()
    palette = proj.style.palette or ["#0B0F19", "#34D399", "#FFFFFF"]

    renders_dir = store.project_dir(proj.id) / "renders"
    renders_dir.mkdir(parents=True, exist_ok=True)
    out_path = store.unique_path(renders_dir, f"{store.safe_name(proj.name)}_{quality}.mp4")

    with tempfile.TemporaryDirectory(prefix="studio_render_") as td:
        tmp = Path(td)
        segs = []
        for i, c in enumerate(tl.video):
            progress(0.6 * i / len(tl.video), f"Preparing clip {i + 1}/{len(tl.video)}")
            segs.append(_segment(proj, c, i, W, H, fps, tmp))

        starts = video_starts(tl)
        total = timeline_duration(proj)
        video_end = starts[-1] + tl.video[-1].duration

        inputs: list[str] = []
        for s in segs:
            inputs += ["-i", str(s)]
        fc: list[str] = []

        # xfade chain
        cur = "[0:v]"
        for i in range(1, len(segs)):
            c = tl.video[i]
            nxt = f"[{i}:v]"
            out = f"[vx{i}]"
            overlap = starts[i - 1] + tl.video[i - 1].duration - starts[i]
            if c.transition.type == "cut" or overlap <= 0.01:
                fc.append(f"{cur}{nxt}concat=n=2:v=1:a=0{out}")
            else:
                fc.append(f"{cur}{nxt}xfade=transition={c.transition.type}:duration={overlap:.3f}:offset={starts[i]:.3f}{out}")
            cur = out
        # pad main track if overlays / voice run past the last clip
        tail = max(0.0, total - video_end)
        fc.append(f"{cur}tpad=stop_mode=clone:stop_duration={tail + 0.05:.3f},format=yuv420p[vbase]")
        cur = "[vbase]"

        # image overlays
        n_in = len(segs)
        for i, o in enumerate(tl.overlays):
            if o.type != "image":
                continue
            asset = proj.asset(o.asset_id)
            if not asset:
                continue
            inputs += ["-loop", "1", "-t", f"{total + 1:.3f}", "-i", str(store.abs_path(proj.id, asset.path))]
            ow = int(W * 0.18 * (o.scale or 1.0))
            a, b = o.start, o.start + o.duration
            fc.append(f"[{n_in}:v]scale={ow}:-1,format=rgba,"
                      f"fade=t=in:st={a:.3f}:d=0.35:alpha=1,fade=t=out:st={max(a, b - 0.35):.3f}:d=0.35:alpha=1[img{i}]")
            x, y = _xy(o.position, "w", "h", W, H)
            fc.append(f"{cur}[img{i}]overlay=x='{x}':y='{y}':enable='between(t,{a:.3f},{b:.3f})'[vo{i}]")
            cur = f"[vo{i}]"
            n_in += 1

        # text overlays
        texts = [_text_filter(o, W, H, font, palette, tmp, i) for i, o in enumerate(tl.overlays) if o.type == "text"]
        if texts:
            fc.append(f"{cur}{','.join(texts)}[vtxt]")
            cur = "[vtxt]"
        fc.append(f"{cur}trim=duration={total:.3f},setpts=PTS-STARTPTS[vout]")

        # audio
        def audio_chain(clips, label: str) -> str | None:
            nonlocal n_in
            outs = []
            for j, a in enumerate(clips):
                asset = proj.asset(a.asset_id)
                if not asset:
                    continue
                inputs.extend(["-i", str(store.abs_path(proj.id, asset.path))])
                length = a.duration or max(0.1, (asset.duration or total) - a.trim_in)
                if label == "mus":  # music beds stop with the picture
                    length = min(length, max(0.1, total - a.start))
                d_ms = int(a.start * 1000)
                chain = [f"atrim=start={a.trim_in:.3f}:duration={length:.3f}", "asetpts=PTS-STARTPTS",
                         "aformat=sample_rates=48000:channel_layouts=stereo", f"volume={a.volume:.3f}"]
                if a.fade_in > 0:
                    chain.append(f"afade=t=in:st=0:d={a.fade_in:.3f}")
                if a.fade_out > 0:
                    chain.append(f"afade=t=out:st={max(0, length - a.fade_out):.3f}:d={a.fade_out:.3f}")
                chain.append(f"adelay={d_ms}|{d_ms}")
                fc.append(f"[{n_in}:a]{','.join(chain)}[{label}{j}]")
                outs.append(f"[{label}{j}]")
                n_in += 1
            if not outs:
                return None
            if len(outs) == 1:
                fc.append(f"{outs[0]}apad=whole_dur={total:.3f}[{label}]")
            else:
                fc.append(f"{''.join(outs)}amix=inputs={len(outs)}:normalize=0:duration=longest,"
                          f"apad=whole_dur={total:.3f}[{label}]")
            return f"[{label}]"

        voice = audio_chain(tl.voice, "vox")
        music = audio_chain(tl.music, "mus")
        duck = any(m.duck for m in tl.music)
        if voice and music and duck:
            fc.append(f"{voice}asplit=2[voxa][voxsc]")
            fc.append(f"{music}[voxsc]sidechaincompress=threshold=0.03:ratio=10:attack=15:release=450[musd]")
            fc.append("[voxa][musd]amix=inputs=2:normalize=0:duration=longest[amix]")
        elif voice and music:
            fc.append(f"{voice}{music}amix=inputs=2:normalize=0:duration=longest[amix]")
        elif voice or music:
            fc.append(f"{voice or music}anull[amix]")
        else:
            inputs += ["-f", "lavfi", "-t", f"{total:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
            fc.append(f"[{n_in}:a]anull[amix]")
            n_in += 1
        fc.append(f"[amix]atrim=duration={total:.3f},alimiter=limit=0.95[aout]")

        script = tmp / "graph.txt"
        script.write_text(";\n".join(fc), encoding="utf-8")
        crf = "23" if quality == "draft" else "18"
        preset = "veryfast" if quality == "draft" else "medium"
        cmd = ["ffmpeg", "-y", "-v", "error", "-progress", "pipe:1", "-nostats", *inputs,
               "-filter_complex_script", str(script), "-map", "[vout]", "-map", "[aout]",
               "-c:v", "libx264", "-preset", preset, "-crf", crf, "-pix_fmt", "yuv420p", "-r", str(fps),
               "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-t", f"{total:.3f}", str(out_path)]
        progress(0.6, "Compositing")
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        assert proc.stdout
        for line in proc.stdout:
            if line.startswith("out_time_us=") or line.startswith("out_time_ms="):
                try:
                    t = int(line.split("=")[1]) / 1_000_000
                    progress(0.6 + 0.4 * min(1.0, t / max(total, 0.1)), f"Compositing {t:.1f}s / {total:.1f}s")
                except ValueError:
                    pass
        err = proc.stderr.read() if proc.stderr else ""
        if proc.wait() != 0:
            (renders_dir / "last_error_graph.txt").write_text(";\n".join(fc), encoding="utf-8")
            raise RenderError(f"ffmpeg composite failed:\n{err[-2000:]}")

    progress(1.0, "Done")
    return out_path
