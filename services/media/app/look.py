"""
What can be learned from a file on this machine alone, without a model of an outside service:

  picture   where the faces are (so the camera goes to them and no crop cuts them), when it was taken,
            how bright it is, how sharp, and a small signature to tell how alike two pictures are
  sound     where the beats are, so that pictures can change on them
"""
from __future__ import annotations

import subprocess
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from .compose import read_picture

VERSION = 1             # raise it when there is more to learn: assets are looked at again when they are next arranged
RATE, HOP = 22050, 512
LONGEST = 15 * 60       # seconds of music that are listened to


@lru_cache(maxsize=1)
def _finders():
    return [cv2.CascadeClassifier(cv2.data.haarcascades + f) for f in ("haarcascade_frontalface_alt2.xml", "haarcascade_profileface.xml")]


def _overlap(a, b) -> float:
    x, y = max(a[0], b[0]), max(a[1], b[1])
    w, h = min(a[0] + a[2], b[0] + b[2]) - x, min(a[1] + a[3], b[1] + b[3]) - y
    return max(0, w) * max(0, h) / min(a[2] * a[3], b[2] * b[3])


def faces(grey: np.ndarray) -> list[tuple[int, int, int, int]]:
    front, side = _finders()
    least, even = max(24, min(grey.shape) // 22), cv2.equalizeHist(grey)
    found = [tuple(map(int, f)) for f in front.detectMultiScale(even, 1.1, 5, minSize=(least, least))]
    w = grey.shape[1]
    for im, back in ((even, False), (cv2.flip(even, 1), True)):
        for x, y, fw, fh in side.detectMultiScale(im, 1.1, 7, minSize=(least, least)):
            f = (int(w - x - fw if back else x), int(y), int(fw), int(fh))
            if all(_overlap(f, g) < 0.3 for g in found):
                found.append(f)
    if not found:
        return []
    largest = max(f[2] for f in found)
    return [f for f in found if f[2] > largest * 0.4]       # tiny ones beside a large face are mostly mistakes


def taken_at(path: Path) -> str | None:
    try:
        with Image.open(path) as im:
            exif = im.getexif()
            said = exif.get_ifd(0x8769).get(0x9003) or exif.get(0x0132)
        day, _, time = str(said).strip("\x00 ").partition(" ")
        day = day.replace(":", "-")
        return f"{day}T{time}" if len(day) == 10 and day[:4].isdigit() and day[:4] != "0000" else None
    except Exception:  # noqa: BLE001  a picture without a date is no fault
        return None


def picture(path: Path) -> dict:
    im = read_picture(path)
    k = min(1.0, 960 / max(im.shape[:2]))
    im = cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else im
    grey = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
    h, w = grey.shape
    out: dict = {"look": VERSION, "light": round(float(grey.mean()) / 255, 3), "sharp": round(float(cv2.Laplacian(grey, cv2.CV_64F).var()), 1),
                 "signature": [int(v) for v in cv2.resize(cv2.cvtColor(im, cv2.COLOR_BGR2LAB), (4, 4), interpolation=cv2.INTER_AREA).ravel()]}
    if day := taken_at(path):
        out["taken_at"] = day
    if seen := faces(grey):
        size = sum(f[2] * f[3] for f in seen)
        x = sum((f[0] + f[2] / 2) * f[2] * f[3] for f in seen) / size
        y = sum((f[1] + f[3] / 2) * f[2] * f[3] for f in seen) / size
        out |= {"faces": len(seen), "focus": [round(x / w, 3), round(y / h, 3)]}
    return out


def _heard(path: Path) -> np.ndarray:
    r = subprocess.run(["ffmpeg", "-v", "error", "-t", str(LONGEST), "-i", str(path), "-vn", "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"], capture_output=True, timeout=300)
    return np.frombuffer(r.stdout, np.float32)


def beats(wave: np.ndarray) -> dict:
    """Beat tracking by dynamic programming (D. Ellis, 2007): beats lie on strong onsets and keep an even distance."""
    n = 1024
    if len(wave) < RATE * 4 or float(np.abs(wave).max()) < 1e-3:
        return {}
    window = np.hanning(n).astype(np.float32)
    count = 1 + (len(wave) - n) // HOP
    onset, before = np.zeros(count, np.float32), None
    for a in range(0, count, 2048):     # in pieces, so that long music needs little memory
        at = np.arange(a, min(count, a + 2048))
        mag = np.log1p(30 * np.abs(np.fft.rfft(wave[at[:, None] * HOP + np.arange(n)] * window, axis=1)))[:, :400]
        rows = np.vstack([mag[:1] if before is None else before, mag])
        onset[at] = np.maximum(0, np.diff(rows, axis=0)).sum(1)
        before = mag[-1:]
    onset -= np.convolve(onset, np.ones(43) / 43, "same")
    onset = np.maximum(0, onset)
    if (spread := float(onset.std())) < 1e-6:
        return {}
    onset = np.convolve(onset / spread, np.hanning(7) / np.hanning(7).sum(), "same")
    rate = RATE / HOP
    lags = np.arange(int(rate * 60 / 190), int(rate * 60 / 55) + 1)
    strength = np.array([float(np.dot(onset[:-lag], onset[lag:])) / (count - lag) for lag in lags])
    likely = strength * np.exp(-0.5 * (np.log2(60 * rate / lags / 110) / 0.9) ** 2)
    period = int(lags[int(likely.argmax())])
    steps = np.arange(period // 2, 2 * period + 1)
    cost = -100 * np.log(steps / period) ** 2
    score, came = onset.astype(np.float64), np.full(count, -1)
    for t in range(int(steps[-1]), count):
        ways = score[t - steps] + cost
        best = int(ways.argmax())
        if ways[best] > 0:
            score[t] += ways[best]
            came[t] = t - steps[best]
    t = count - period + int(score[count - period:].argmax())
    track = []
    while t >= 0:
        track.append(t)
        t = came[t]
    times = [round(float((t * HOP + n / 2) / RATE), 3) for t in reversed(track)]
    if len(times) < 4:
        return {}
    return {"beats": times, "bpm": round(60 / float(np.median(np.diff(times))), 1)}


def learn(path: Path, kind: str) -> dict:
    """Best effort: a file that cannot be looked at is still a file of the project."""
    try:
        if kind == "image":
            return picture(path)
        if kind == "audio":
            return {"look": VERSION} | beats(_heard(path))
    except Exception as error:  # noqa: BLE001
        return {"look": VERSION, "look_error": str(error)[:200]}
    return {"look": VERSION}
