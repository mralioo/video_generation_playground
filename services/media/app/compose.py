"""
The main track, frame by frame.

ffmpeg's zoompan cuts its window at whole pixels, so a slow zoom jumps back and forth: it shakes
(ffmpeg ticket 4298, open since 2015). Here every frame is placed at the exact part of a pixel.
Only the shots that can be seen are in memory, so a film may have hundreds of them.
"""
from __future__ import annotations

import math
import os
import subprocess
from collections import deque
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

from studio_core import motion
from studio_core import storage as store
from studio_core.domain import Asset, Project, VideoClip, video_starts
from studio_core.worker import WorkerError

from .transitions import between

Image.MAX_IMAGE_PIXELS = 250_000_000

GRADE_FILTERS = {
    "none": "",
    "warm": "colorbalance=rs=0.06:gs=0.02:bs=-0.06,eq=saturation=1.08",
    "cool": "colorbalance=rs=-0.05:bs=0.07,eq=saturation=0.95",
    "mono": "hue=s=0,eq=contrast=1.08",
    "cinematic": "eq=contrast=1.08:saturation=0.9:gamma=0.97,colorbalance=rs=0.03:bs=0.04:rh=0.04:bh=-0.03",
    "vivid": "eq=saturation=1.3:contrast=1.05",
    "fade": "eq=contrast=0.88:brightness=0.03:saturation=0.85",
    "noir": "hue=s=0,eq=contrast=1.35:brightness=-0.03",
}
VIGNETTE = {"cinematic": math.pi / 5, "noir": math.pi / 4}     # it belongs to the frame, so it does not move with the picture
MAKERS = max(2, min(6, (os.cpu_count() or 4) // 2))              # frames made at the same time
WHOLE = 0.86                                                  # of the frame, for a picture on a blurred ground


@lru_cache(maxsize=4)
def _vignette(angle: float, w: int, h: int) -> np.ndarray:
    x, y = np.meshgrid(np.arange(w) - w / 2, np.arange(h) - h / 2)
    d = np.hypot(x, y) / math.hypot(w / 2, h / 2)
    return np.repeat((np.cos(angle * d) ** 4).astype(np.float32)[..., None], 3, axis=2)


def _graded(im: np.ndarray, grade: str) -> np.ndarray:
    if not (vf := GRADE_FILTERS.get(grade, "")):
        return im
    h, w = im.shape[:2]
    r = subprocess.run(["ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}", "-i", "-",
                        "-vf", f"{vf},format=bgr24", "-f", "rawvideo", "-"], input=im.tobytes(), capture_output=True)
    if r.returncode or len(r.stdout) != w * h * 3:
        raise WorkerError(f"colour grade {grade} failed: {r.stderr.decode(errors='replace')[-400:]}")
    return np.frombuffer(r.stdout, np.uint8).reshape(h, w, 3)


def _resized(im: np.ndarray, w: int, h: int) -> np.ndarray:
    if im.shape[1] == w and im.shape[0] == h:
        return im
    return cv2.resize(im, (w, h), interpolation=cv2.INTER_AREA if w < im.shape[1] else cv2.INTER_CUBIC)


def _colour(value: str) -> tuple[int, int, int]:
    v = (value or "").strip().lstrip("#")
    v = "".join(c * 2 for c in v) if len(v) == 3 else v
    try:
        n = int(v, 16) if len(v) == 6 else 0x0B0F19
    except ValueError:
        n = 0x0B0F19
    return n & 255, n >> 8 & 255, n >> 16 & 255


def read_picture(path: Path) -> np.ndarray:
    """Turned the way the camera was held; see-through parts become black."""
    try:
        with Image.open(path) as opened:
            im = ImageOps.exif_transpose(opened)
            if im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info:
                im = im.convert("RGBA")
                im = Image.alpha_composite(Image.new("RGBA", im.size, (0, 0, 0, 255)), im)
            return cv2.cvtColor(np.asarray(im.convert("RGB")), cv2.COLOR_RGB2BGR)
    except (OSError, ValueError, Image.DecompressionBombError) as error:
        raise WorkerError(f"{path.name} cannot be read as a picture") from error


class Still:
    """One picture under a moving camera."""

    def __init__(self, path: Path, clip: VideoClip, focus, grade: str, W: int, H: int):
        im = read_picture(path)
        h, w = im.shape[:2]
        near = motion.largest(clip.motion, clip.motion_amount)
        cw, ch = math.ceil(W * near), math.ceil(H * near)      # sharp at the closest point, and not larger than that
        focus = tuple(focus) if focus else None
        if motion.shows_whole(clip.fit, w, h, W / H):
            x, y, bw, bh = motion.crop_window(w, h, W / H, focus)
            ground = _resized(im[int(y):int(y + bh), int(x):int(x + bw)], max(2, cw // 8), max(2, ch // 8))
            ground = cv2.convertScaleAbs(cv2.resize(cv2.GaussianBlur(ground, (0, 0), ch / 8 * 0.045), (cw, ch), interpolation=cv2.INTER_CUBIC), alpha=0.55)
            k = min(cw * WHOLE / w, ch * WHOLE / h)
            pw, ph = max(2, round(w * k)), max(2, round(h * k))
            left, top = (cw - pw) // 2, (ch - ph) // 2
            ground[top:top + ph, left:left + pw] = _resized(im, pw, ph)
            self.canvas = ground
            self.focus = ((left + focus[0] * pw) / cw, (top + focus[1] * ph) / ch) if focus else None
        else:
            x, y, bw, bh = motion.crop_window(w, h, W / H, focus)
            x0, y0 = int(round(x)), int(round(y))
            self.canvas = _resized(im[y0:min(h, y0 + max(1, round(bh))), x0:min(w, x0 + max(1, round(bw)))], cw, ch)
            self.focus = ((focus[0] * w - x) / bw, (focus[1] * h - y) / bh) if focus else None
        self.canvas = _graded(self.canvas, grade)
        self.clip, self.W, self.H = clip, W, H

    def frame(self, p: float) -> Callable[[], np.ndarray]:
        if self.clip.motion == "none":
            return lambda: _resized(self.canvas, self.W, self.H)
        return lambda: seen(self.canvas, motion.view(self.clip.motion, p, self.clip.motion_amount, self.focus), self.W, self.H)

    def close(self) -> None:
        pass


def seen(canvas: np.ndarray, where: tuple[float, float, float], W: int, H: int) -> np.ndarray:
    """The part of the picture the camera looks at. Pixels count from their middle, hence the halves."""
    zoom, x, y = where
    h, w = canvas.shape[:2]
    sx, sy = w / (W * zoom), h / (H * zoom)
    m = np.float64([[sx, 0, x * w - (W / 2) * sx + sx / 2 - 0.5], [0, sy, y * h - (H / 2) * sy + sy / 2 - 0.5]])
    return cv2.warpAffine(canvas, m, (W, H), flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)


class Card:
    def __init__(self, clip: VideoClip, grade: str, W: int, H: int):
        self.im = _graded(np.full((H, W, 3), _colour(clip.color), np.uint8), grade)

    def frame(self, _: float) -> Callable[[], np.ndarray]:
        return lambda: self.im

    def close(self) -> None:
        pass


class Moving:
    """A video, read piece by piece. Its last picture stays when it is shorter than its place."""

    def __init__(self, path: Path, clip: VideoClip, asset: Asset, focus, grade: str, W: int, H: int, fps: int):
        near = motion.largest(clip.motion, clip.motion_amount)
        self.w, self.h = math.ceil(W * near / 2) * 2, math.ceil(H * near / 2) * 2
        self.clip, self.W, self.H, self.focus = clip, W, H, None
        w, h = self.w, self.h
        if motion.shows_whole(clip.fit, asset.width or W, asset.height or H, W / H):
            iw, ih = round(w * WHOLE / 2) * 2, round(h * WHOLE / 2) * 2
            vf = (f"split[g][p];[g]scale={w // 8}:{h // 8}:force_original_aspect_ratio=increase,crop={w // 8}:{h // 8},gblur=sigma={h / 8 * 0.045:.2f},"
                  f"scale={w}:{h},eq=brightness=-0.12:contrast=0.7[ground];[p]scale={iw}:{ih}:force_original_aspect_ratio=decrease:force_divisible_by=2[front];"
                  f"[ground][front]overlay=(W-w)/2:(H-h)/2")
        else:
            fx, fy = focus or (0.5, 0.5)
            vf = f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h}:x='clip(iw*{fx:.4f}-ow/2,0,iw-ow)':y='clip(ih*{fy:.4f}-oh/2,0,ih-oh)'"
        vf = f"fps={fps},{vf}" + (f",{g}" if (g := GRADE_FILTERS.get(grade, "")) else "") + ",format=bgr24"
        self.run = subprocess.Popen(["ffmpeg", "-v", "error", "-ss", f"{clip.trim_in:.3f}", "-t", f"{clip.duration + 0.5:.3f}", "-i", str(path), "-an", "-sn", "-filter_complex", vf,
                                     "-f", "rawvideo", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        self.last, self.name = None, path.name

    def frame(self, p: float) -> Callable[[], np.ndarray]:
        size = self.w * self.h * 3
        data = self.run.stdout.read(size) if self.run.stdout and not self.run.stdout.closed else b""
        if len(data) == size:
            self.last = np.frombuffer(data, np.uint8).reshape(self.h, self.w, 3)
        elif self.last is None:
            raise WorkerError(f"{self.name} cannot be read as a video at {self.clip.trim_in:.1f} s")
        if self.clip.motion == "none":
            return lambda im=self.last: im
        return lambda im=self.last: seen(im, motion.view(self.clip.motion, p, self.clip.motion_amount), self.W, self.H)

    def close(self) -> None:
        self.run.kill()
        if self.run.stdout:
            self.run.stdout.close()
        self.run.wait()


def layer(proj: Project, clip: VideoClip, W: int, H: int, fps: int):
    grade = clip.grade or proj.style.grade or "none"
    asset = proj.asset(clip.asset_id)
    if asset is None:
        return Card(clip, grade, W, H)
    path = store.abs_path(proj.id, asset.path)
    if not path.exists():
        raise WorkerError(f"the file of “{asset.name}” is missing")
    focus = clip.focus or asset.meta.get("focus")
    if asset.kind == "image":
        return Still(path, clip, focus, grade, W, H)
    return Moving(path, clip, asset, focus, grade, W, H, fps)


def frames(proj: Project, W: int, H: int, fps: int, total: float) -> Iterator[np.ndarray]:
    """Every frame of the main track in order, held at its end until `total`. Several are made at the same time."""
    with ThreadPoolExecutor(MAKERS) as pool:
        plan, made = _plan(proj, W, H, fps, total, pool), deque()
        try:
            for work in plan:
                made.append(pool.submit(work))
                if len(made) > MAKERS * 2:
                    yield made.popleft().result()
            while made:
                yield made.popleft().result()
        finally:
            for one in made:
                one.cancel()
            plan.close()


def _plan(proj: Project, W: int, H: int, fps: int, total: float, pool: ThreadPoolExecutor) -> Iterator[Callable[[], np.ndarray]]:
    """What to do for each frame. Videos are read here, in their order; the rest of the work can be done in any."""
    clips, begin = proj.timeline.video, video_starts(proj.timeline)
    end = [s + c.duration for s, c in zip(begin, clips, strict=True)]
    open_, now, last = {}, 0, None

    def ahead(i: int) -> None:
        if i < len(clips) and i not in open_:
            open_[i] = pool.submit(layer, proj, clips[i], W, H, fps)

    def shot(i: int, t: float) -> Callable[[], np.ndarray]:
        ahead(i)
        im = open_[i].result().frame((t - begin[i]) / clips[i].duration)
        angle = VIGNETTE.get(clips[i].grade or proj.style.grade or "none")
        return (lambda: cv2.multiply(im(), _vignette(angle, W, H), dtype=cv2.CV_8U)) if angle else im

    def change(kind: str, a: Callable, b: Callable, f: float) -> Callable[[], np.ndarray]:
        return lambda: between(kind, a(), b(), f)

    try:
        for k in range(max(1, round(total * fps))):
            t = k / fps + 1e-6
            while now + 1 < len(clips) and t >= begin[now + 1]:
                now += 1
            ahead(now)
            ahead(now + 1)
            for i in [i for i in open_ if i < now - 1 or (i < now and t >= end[i])]:
                open_.pop(i).result().close()
            if t < end[now] or last is None:
                last = shot(now, t)
                over = end[now - 1] - begin[now] if now else 0.0
                if over > 0.01 and t < end[now - 1]:
                    last = change(clips[now].transition.type, shot(now - 1, t), last, (t - begin[now]) / over)
            yield last
    finally:
        for one in open_.values():
            if not one.cancel() and not one.exception():
                one.result().close()


__all__ = ["GRADE_FILTERS", "VIGNETTE", "frames", "layer", "read_picture", "seen"]
