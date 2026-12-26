"""
From one shot to the next. Each transition gets both frames (uint8, BGR) and how far it is (0 … 1), and gives
one frame back. Everything moves by parts of a pixel; every edge is soft.
"""
from __future__ import annotations

from functools import lru_cache

import cv2
import numpy as np

from studio_core.motion import flash, smooth

Frame = np.ndarray


def moved(im: Frame, dx: float = 0.0, dy: float = 0.0, zoom: float = 1.0, border: int = cv2.BORDER_CONSTANT) -> Frame:
    h, w = im.shape[:2]
    m = np.float64([[zoom, 0, (w - 1) / 2 * (1 - zoom) + dx], [0, zoom, (h - 1) / 2 * (1 - zoom) + dy]])
    return cv2.warpAffine(im, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=border)


def mix(a: Frame, b: Frame, f: float) -> Frame:
    return cv2.addWeighted(a, 1 - f, b, f, 0)


def masked(a: Frame, b: Frame, m: np.ndarray) -> Frame:
    m = np.ascontiguousarray(m, dtype=np.float32)
    return cv2.blendLinear(a, b, 1 - m, m)


def revealed(a: Frame, b: Frame, order: np.ndarray, f: float, soft: float) -> Frame:
    """`order` (0 … 1) says when each point turns into the new picture."""
    return masked(a, b, np.clip((f * (1 + soft) - order) / soft, 0, 1))


def soft_blur(im: Frame, sigma: float) -> Frame:
    if sigma < 0.3:
        return im
    h, w = im.shape[:2]
    n = 4 if sigma > 14 else 2 if sigma > 5 else 1       # a strong blur needs no small detail
    small = cv2.resize(im, (max(1, w // n), max(1, h // n)), interpolation=cv2.INTER_AREA) if n > 1 else im
    small = cv2.GaussianBlur(small, (0, 0), sigma / n)
    return cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR) if n > 1 else small


@lru_cache(maxsize=8)
def _field(kind: str, w: int, h: int) -> np.ndarray:
    x, y = np.meshgrid(np.linspace(0, 1, w, dtype=np.float32), np.linspace(0, 1, h, dtype=np.float32))
    if kind == "x":
        return x
    if kind == "y":
        return y
    if kind == "diagonal":
        return (x + y) / 2
    if kind == "circle":
        r = np.hypot((x - 0.5) * w, (y - 0.5) * h)
        return r / r.max()
    if kind == "clock":
        return (np.arctan2((x - 0.5) * w, -(y - 0.5) * h) / (2 * np.pi)) % 1
    if kind == "grain":     # clouds of several sizes, evenly spread over 0 … 1
        rng, out = np.random.default_rng(7), np.zeros((h, w), np.float32)
        for cells, weight in ((6, 1.0), (14, 0.6), (40, 0.35)):
            out += weight * cv2.resize(rng.random((cells, cells), dtype=np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
        ranks = np.searchsorted(np.sort(out[::8, ::8].ravel()), out.ravel()).reshape(h, w)
        return (ranks / ranks.max()).astype(np.float32)
    raise KeyError(kind)


def _to_colour(value: int):
    def way(a: Frame, b: Frame, f: float) -> Frame:
        s = smooth(f)
        im, part = (a, 1 - 2 * s) if s < 0.5 else (b, 2 * s - 1)
        return cv2.addWeighted(im, part, np.full_like(im, value), 1 - part, 0)
    return way


def _blur(a: Frame, b: Frame, f: float) -> Frame:
    s = smooth(f)
    sigma = flash(f) * a.shape[0] * 0.028
    return mix(soft_blur(a, sigma), soft_blur(b, sigma), s)


def _through(a: Frame, b: Frame, f: float) -> Frame:
    """The camera goes on into the picture and comes out in the next one."""
    s = smooth(f)
    return mix(moved(a, zoom=1 + 0.55 * s), moved(b, zoom=1.3 - 0.3 * s), smooth((f - 0.2) / 0.6))


def _back(a: Frame, b: Frame, f: float) -> Frame:
    """The new picture settles back into its place over the old one."""
    return mix(a, moved(b, zoom=1.35 - 0.35 * smooth(f)), smooth(f / 0.8))


def _push(dx: int, dy: int, whip: bool = False):
    def way(a: Frame, b: Frame, f: float) -> Frame:
        h, w = a.shape[:2]
        s = smooth(smooth(f)) if whip else smooth(f)
        x, y = dx * s * w, dy * s * h
        out = cv2.add(moved(a, x, y), moved(b, x - dx * w, y - dy * h))
        if whip:
            k = flash(f) ** 2 * w * 0.05
            if k > 1:
                n = int(k) + 1
                line = np.ones((1, 2 * n + 1), np.float32)
                line[0, 0] = line[0, -1] = k - int(k)      # grows by parts of a pixel too
                out = cv2.filter2D(out, -1, line / line.sum(), borderType=cv2.BORDER_REPLICATE)
        return out
    return way


def _slide(dx: int, dy: int):
    """The new picture glides over the old one, which gives way more slowly and darkens."""
    def way(a: Frame, b: Frame, f: float) -> Frame:
        h, w = a.shape[:2]
        s = smooth(f)
        under = cv2.convertScaleAbs(moved(a, dx * s * w * 0.28, dy * s * h * 0.28, border=cv2.BORDER_REPLICATE), alpha=1 - 0.45 * s)
        x, y = dx * (s - 1) * w, dy * (s - 1) * h
        return masked(under, moved(b, x, y, border=cv2.BORDER_REPLICATE), moved(np.ones((h, w), np.float32), x, y))
    return way


def _wipe(field: str, back: bool, soft: float):
    def way(a: Frame, b: Frame, f: float) -> Frame:
        order = _field(field, a.shape[1], a.shape[0])
        return revealed(a, b, 1 - order if back else order, smooth(f), soft)
    return way


def _light(a: Frame, b: Frame, f: float) -> Frame:
    """The bright parts of the new picture appear first."""
    grey = cv2.cvtColor(cv2.resize(b, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    order = cv2.resize(cv2.GaussianBlur(grey, (0, 0), max(1.0, grey.shape[0] * 0.02)), (a.shape[1], a.shape[0])).astype(np.float32) / 255
    return revealed(a, b, 1 - order, smooth(f), 0.7)


def _leak(a: Frame, b: Frame, f: float) -> Frame:
    """A warm light passes over the lens while one picture turns into the next."""
    h, w = a.shape[:2]
    x, y = _field("x", w // 8 + 1, h // 8 + 1), _field("y", w // 8 + 1, h // 8 + 1)
    glow = np.exp(-(((x + 0.25 * y) - (1.6 * f - 0.15)) / 0.28) ** 2) * flash(f) * 0.85
    light = cv2.resize(glow[..., None] * np.float32([70, 150, 255]), (w, h), interpolation=cv2.INTER_LINEAR)
    base = mix(a, b, smooth(f)).astype(np.float32)
    return (255 - (255 - base) * (255 - light) / 255).clip(0, 255).astype(np.uint8)


def _pixels(a: Frame, b: Frame, f: float) -> Frame:
    h, w = a.shape[:2]
    im = mix(a, b, smooth((f - 0.3) / 0.4))
    n = max(1, round(flash(f) * h / 22))
    if n < 2:
        return im
    small = cv2.resize(im, (max(1, w // n), max(1, h // n)), interpolation=cv2.INTER_AREA)
    return cv2.resize(small, (w, h), interpolation=cv2.INTER_NEAREST)


WAYS = {
    "fade": lambda a, b, f: mix(a, b, smooth(f)),
    "dissolve": lambda a, b, f: revealed(a, b, _field("grain", a.shape[1], a.shape[0]), smooth(f), 0.55),
    "lightfade": _light, "blur": _blur, "lightleak": _leak,
    "fadeblack": _to_colour(0), "fadewhite": _to_colour(255),
    "zoomin": _through, "zoomout": _back,
    "pushleft": _push(-1, 0), "pushright": _push(1, 0), "pushup": _push(0, -1), "pushdown": _push(0, 1),
    "whipleft": _push(-1, 0, True), "whipright": _push(1, 0, True),
    "slideleft": _slide(-1, 0), "slideright": _slide(1, 0), "slideup": _slide(0, -1), "slidedown": _slide(0, 1),
    "wipeleft": _wipe("x", True, 0.06), "wiperight": _wipe("x", False, 0.06),
    "wipeup": _wipe("y", True, 0.06), "wipedown": _wipe("y", False, 0.06),
    "smoothleft": _wipe("x", True, 0.5), "smoothright": _wipe("x", False, 0.5), "diagonal": _wipe("diagonal", False, 0.35),
    "circleopen": _wipe("circle", False, 0.12), "circleclose": _wipe("circle", True, 0.12), "radial": _wipe("clock", False, 0.06),
    "pixelize": _pixels,
}


def between(kind: str, a: Frame, b: Frame, f: float) -> Frame:
    if f <= 0:
        return a
    if f >= 1:
        return b
    return WAYS.get(kind, WAYS["fade"])(a, b, f)
