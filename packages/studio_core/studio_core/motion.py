"""
How the camera moves over a shot — pure functions, shared by the renderer and mirrored in the frontend
(services/frontend/motion.jsx). Nothing is rounded to whole pixels here or in the renderer: rounding is
what made slow zooms shake.

A view is (zoom, x, y): how much closer than the full frame, and the middle of what is seen (0 … 1).
"""
from __future__ import annotations

import math

ZOOM = 0.18          # how much closer a zoom gets at amount 1
PAN = 0.15           # how much closer a pan stays, so there is room to move
SOFT = 0.22          # share of the shot in which the camera gets going, and comes to rest
MAX_AMOUNT = 2.0


def ease(p: float) -> float:
    """Even speed in the middle, a soft start and a soft end."""
    p = min(1.0, max(0.0, p))
    top = 1 / (1 - SOFT)
    if p < SOFT:
        return top * p * p / (2 * SOFT)
    if p > 1 - SOFT:
        return 1 - top * (1 - p) ** 2 / (2 * SOFT)
    return top * (p - SOFT / 2)


def largest(motion: str, amount: float = 1.0) -> float:
    """The closest this motion ever gets: the renderer keeps that much sharpness in hand."""
    if motion == "none":
        return 1.0
    return 1 + (PAN if motion.startswith("pan_") else ZOOM) * min(MAX_AMOUNT, max(0.0, amount))


def _inside(x: float, zoom: float) -> float:
    half = 0.5 / zoom
    return min(1 - half, max(half, x))


def view(motion: str, p: float, amount: float = 1.0, focus: tuple[float, float] | list[float] | None = None) -> tuple[float, float, float]:
    near = largest(motion, amount)
    if near <= 1:
        return 1.0, 0.5, 0.5
    fx, fy = focus or (0.5, 0.5)
    e, room = ease(p), (1 - 1 / near) / 2
    kind, _, way = motion.partition("_")

    if kind == "pan":
        x, y = _inside(fx, near), _inside(fy, near)
        go = {"left": (1 - 2 * e, 0), "right": (2 * e - 1, 0), "up": (0, 1 - 2 * e), "down": (0, 2 * e - 1)}[way]
        return near, 0.5 + go[0] * room if way in ("left", "right") else x, 0.5 + go[1] * room if way in ("up", "down") else y

    if kind == "drift":      # a little closer while gliding aside
        zoom = near ** (0.45 + 0.55 * e)
        half = (1 - 1 / zoom) / 2
        dx, dy = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}[way]
        glide = (2 * e - 1) * 0.85
        x, y = _inside(fx, zoom), _inside(fy, zoom)
        return zoom, 0.5 + dx * glide * half if dx else x, 0.5 + dy * glide * half if dy else y

    # zoom_in, zoom_out, and both to the left or right. The same ratio in every moment looks like an even speed.
    way = way.split("_")
    if way[0] == "out":
        e = 1 - e
    zoom = near ** e
    side = way[1] if len(way) > 1 else ""
    ex = 0.5 + {"left": -0.5, "right": 0.5}[side] * room if side else _inside(fx, near)
    ey = 0.5 if side and not focus else _inside(fy, near)
    part = (1 - 1 / zoom) / (1 - 1 / near)      # one point of the picture stays where it is
    return zoom, 0.5 + (ex - 0.5) * part, 0.5 + (ey - 0.5) * part


def crop_window(w: int, h: int, ratio: float, focus: tuple[float, float] | list[float] | None = None) -> tuple[float, float, float, float]:
    """The largest part (x, y, w, h) of a picture with this ratio, around what matters."""
    fx, fy = focus or (0.5, 0.5)
    cw, ch = (h * ratio, float(h)) if w / h > ratio else (float(w), w / ratio)
    return min(w - cw, max(0.0, fx * w - cw / 2)), min(h - ch, max(0.0, fy * h - ch / 2)), cw, ch


def shows_whole(fit: str, w: int, h: int, ratio: float) -> bool:
    """Whether the picture stands whole on a blurred ground. "auto" does so when filling would cut off more than a third."""
    if fit != "auto":
        return fit == "whole"
    have = w / h
    return 1 - min(have, ratio) / max(have, ratio) > 0.34


def smooth(f: float) -> float:
    f = min(1.0, max(0.0, f))
    return f * f * (3 - 2 * f)


def flash(f: float) -> float:
    """0 at both ends, 1 in the middle."""
    return math.sin(math.pi * min(1.0, max(0.0, f)))
