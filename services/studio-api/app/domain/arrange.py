"""
Gives a row of shots one style: which transition, which camera, how long. Rules only, no model and no network.

What it knows about the pictures was learned on this machine when they came in (media service, look.py):
faces, brightness, how alike two of them are, and the beats of the music.
"""
from __future__ import annotations

from typing import Literal

from studio_core.domain import Project, Timeline, Transition, video_starts

Look = Literal["smooth", "gentle", "cinematic", "lively", "classic"]

LOOKS: dict[str, dict] = {
    "smooth": {"label": "Smooth", "about": "Long soft fades, and the camera goes slowly to the faces. The best start for memories.",
               "seconds": 4.5, "turn": 1.2, "amount": 0.8, "alike": ["fade"], "other": ["fade", "fade", "blur"], "dark": "lightfade",
               "moves": ["zoom_in", "drift_right", "zoom_out", "drift_left"], "people": ["zoom_in", "zoom_out"]},
    "gentle": {"label": "Gentle", "about": "Very calm: nearly still pictures that melt into each other.",
               "seconds": 6.0, "turn": 1.8, "amount": 0.45, "alike": ["fade"], "other": ["fade"], "dark": "fade",
               "moves": ["zoom_in", "zoom_out"], "people": ["zoom_in", "zoom_out"]},
    "cinematic": {"label": "Cinematic", "about": "Slow glides, light that passes over the lens, a dark breath now and then.",
                  "seconds": 5.0, "turn": 1.4, "amount": 1.0, "alike": ["fade"], "other": ["lightleak", "blur", "fade", "lightfade", "fadeblack"], "dark": "lightfade",
                  "moves": ["drift_right", "zoom_in", "drift_left", "zoom_out"], "people": ["zoom_in", "drift_right", "zoom_out", "drift_left"]},
    "lively": {"label": "Lively", "about": "Short shots with moving changes. Good with music that has a beat.",
               "seconds": 2.6, "turn": 0.6, "amount": 1.2, "alike": ["fade", "zoomin"], "other": ["zoomin", "pushleft", "blur", "slideup", "whipleft", "smoothleft"], "dark": "lightleak",
               "moves": ["zoom_in", "pan_right", "zoom_out", "pan_left"], "people": ["zoom_in", "zoom_out"]},
    "classic": {"label": "Classic", "about": "Still pictures and a simple fade, like a slide projector.",
                "seconds": 4.0, "turn": 0.8, "amount": 0.0, "alike": ["fade"], "other": ["fade"], "dark": "fade", "moves": ["none"], "people": ["none"]},
}
SHORTEST = 1.2


def difference(a: list[int] | None, b: list[int] | None) -> float:
    """How different two pictures look: 0 the same, about 1 nothing in common."""
    if not a or not b or len(a) != len(b):
        return 0.5
    return min(1.0, sum(abs(x - y) for x, y in zip(a, b)) / len(a) / 45)


def on_the_beats(turns: list[float], beats: list[float]) -> list[float]:
    """Each change on the beat that is nearest, never two on the same one. Behind the music's end they stay."""
    out: list[float] = []
    for t in turns:
        ways = [b for b in beats if not out or b > out[-1] + SHORTEST]
        best = min(ways, key=lambda b: abs(b - t), default=None)
        out.append(best if best is not None and abs(best - t) < 2.5 else max(t, out[-1] + SHORTEST) if out else t)
    return out


def arrange(p: Project, look: str, seconds: float | None = None, beats: bool = False, ids: list[str] | None = None) -> tuple[Timeline, list[str]]:
    """A new timeline in this style; the project is not changed. `ids` limits it to some shots. Order, words and trims stay."""
    k, tl, notes = LOOKS[look], p.timeline.model_copy(deep=True), []
    chosen, clips, last = set(ids or []) or None, tl.video, ""
    each = seconds or k["seconds"]
    for n, c in enumerate(clips):
        if chosen and c.id not in chosen:
            continue
        asset = p.asset(c.asset_id)
        meta = asset.meta if asset else {}
        card = c.note == "card"                             # a title or an ending keeps its length and its camera
        if asset and asset.kind == "image" and not card:
            moves = k["people"] if meta.get("faces") else k["moves"]
            c.motion, c.motion_amount, c.duration = moves[n % len(moves)], k["amount"] or 1.0, each
            if c.fit == "fill":
                c.fit = "auto"
        elif asset and not card:
            c.motion = "none"
        if not n:
            c.transition = Transition()
            continue
        before = p.asset(clips[n - 1].asset_id)
        was = before.meta if before else {}
        if asset is None or before is None or card or clips[n - 1].note == "card":
            kind = "fade"
        elif difference(was.get("signature"), meta.get("signature")) < 0.22:
            kind = k["alike"][n % len(k["alike"])]
        elif abs(was.get("light", 0.5) - meta.get("light", 0.5)) > 0.3:
            kind = k["dark"]
        else:
            ways = [w for w in k["other"] if w != last or len(set(k["other"])) == 1]
            kind = ways[n % len(ways)]
        last = kind
        c.transition = Transition(type=kind, duration=round(min(k["turn"], c.duration * 0.45, clips[n - 1].duration * 0.45), 3))

    if beats:
        sound = next((a for m in tl.music if (a := p.asset(m.asset_id)) and a.meta.get("beats")), None)
        if not sound:
            notes.append("The music has no clear beat, or there is none yet. The lengths stayed even.")
        elif chosen:
            notes.append("The beat needs the whole film, so it was left out for the chosen shots.")
        else:
            m = next(m for m in tl.music if m.asset_id == sound.id)
            _to_beats(p, tl, [round(b - m.trim_in + m.start, 3) for b in sound.meta["beats"] if b >= m.trim_in])
            notes.append(f"The pictures change on the beat ({sound.meta.get('bpm', 0):.0f} a minute).")
    follow(p.timeline, tl)
    return tl, notes


def _to_beats(p: Project, tl: Timeline, beats: list[float]) -> None:
    """A change is felt in the middle of its transition, so the middle lies on the beat."""
    clips, starts = tl.video, video_starts(tl)
    felt = on_the_beats([s + c.transition.duration / 2 for s, c in zip(starts[1:], clips[1:])], beats)
    start = 0.0
    for turn, a, b in zip(felt, clips, clips[1:]):
        asset, long = p.asset(a.asset_id), turn + b.transition.duration / 2 - start
        if asset and asset.kind == "video" and asset.duration:
            long = min(long, asset.duration - a.trim_in)    # a video cannot be longer than it is
        a.duration = round(max(SHORTEST, long), 3)
        b.transition.duration = round(min(b.transition.duration, a.duration * 0.45, b.duration * 0.45), 3)
        start += a.duration - b.transition.duration


def follow(old: Timeline, new: Timeline) -> None:
    """Words stay with the shot they were written for, wherever it went and however long it is now."""
    was, now = video_starts(old), {c.id: (s, c.duration) for s, c in zip(video_starts(new), new.video)}
    for o in new.overlays:
        n = max((i for i, s in enumerate(was) if s <= o.start + 0.01), default=None)
        if n is None or old.video[n].id not in now:
            continue
        c, (start, long) = old.video[n], now[old.video[n].id]
        if o.start > was[n] + c.duration + 0.01:
            continue                                        # behind the last shot: it belongs to none
        into = min(o.start - was[n], long * 0.4)
        whole = o.duration >= (c.duration - (o.start - was[n])) * 0.6
        o.start = round(start + into, 3)
        o.duration = round(max(0.8, long - into - 0.6) if whole and o.duration <= c.duration + 0.01 else o.duration, 3)
