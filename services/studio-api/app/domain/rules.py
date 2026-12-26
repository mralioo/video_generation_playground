"""
Domain rules for the Project aggregate — pure functions, no I/O.

  new_project          factory from a template + style preset
  sanitize_timeline    model output → valid Timeline (drops references to missing assets)
  sanitize_ops         Clip Lab plan → valid LabOp list
  remove_asset         delete an asset and every reference to it
  restore_from         checkpoint restore policy (media added since the checkpoint is kept in the bin)
  styled               append the style kit's visual prompt to a generation prompt
"""
from __future__ import annotations

from studio_core.domain import (
    ASPECTS, FITS, GRADES, MOTIONS, OVERLAY_ANIMATIONS, OVERLAY_POSITIONS, OVERLAY_STYLES, TRANSITIONS,
    AudioClip, Brief, LabOp, LabSession, OverlayClip, Project, Script, ScriptSection, Settings, StyleKit, Timeline,
    Transition, VideoClip,
)

from .presets import STYLE_PRESETS, TEMPLATES


def new_project(name: str, template: str, aspect: str) -> Project:
    tpl = TEMPLATES.get(template, TEMPLATES["blank"])
    style_key = tpl["style"]
    proj = Project(
        name=name,
        brief=Brief(template=template, target_duration=tpl["target_duration"]),
        style=StyleKit(preset=style_key, **STYLE_PRESETS[style_key]),
        settings=Settings(aspect=aspect if aspect in ASPECTS else "16:9"),
    )
    n = max(len(tpl["sections"]), 1)
    proj.script = Script(sections=[ScriptSection(title=t, duration=round(tpl["target_duration"] / n, 1))
                                   for t in tpl["sections"]])
    return proj


def remove_asset(p: Project, aid: str) -> None:
    p.assets = [x for x in p.assets if x.id != aid]
    tl = p.timeline
    tl.video = [c for c in tl.video if c.asset_id != aid]
    tl.overlays = [o for o in tl.overlays if o.asset_id != aid]
    tl.voice = [c for c in tl.voice if c.asset_id != aid]
    tl.music = [c for c in tl.music if c.asset_id != aid]
    for s in p.script.sections:
        if s.voice_asset_id == aid:
            s.voice_asset_id = None


def restore_from(current: Project, snapshot: Project) -> Project:
    """Return the project as it was at the checkpoint — but never lose media: assets created after the
    checkpoint stay in the bin (they're files on disk the user may still want)."""
    restored = snapshot.model_copy(deep=True)
    known = {a.id for a in restored.assets}
    restored.assets += [a.model_copy(deep=True) for a in current.assets if a.id not in known]
    restored.renders = current.renders
    restored.id, restored.created_at = current.id, current.created_at
    return restored


def styled(p: Project, prompt: str, apply: bool = True) -> str:
    if apply and p.style.visual_prompt and p.style.visual_prompt not in prompt:
        return f"{prompt.rstrip('. ')}. Style: {p.style.visual_prompt}"
    return prompt


def _pick(v, allowed: list[str], default: str) -> str:
    return v if v in allowed else default


def sanitize_timeline(p: Project, data: dict) -> tuple[Timeline, list[str]]:
    """Turn model output into a valid Timeline; drop anything that references missing assets."""
    warnings: list[str] = []
    kinds = {a.id: a for a in p.assets}

    video: list[VideoClip] = []
    for c in data.get("video", []) or []:
        aid = c.get("asset_id")
        if aid and (aid not in kinds or kinds[aid].kind not in ("image", "video")):
            warnings.append(f"dropped video clip with unknown/invalid asset {aid}")
            continue
        dur = max(0.5, float(c.get("duration") or 3))
        trim = max(0.0, float(c.get("trim_in") or 0))
        if aid and kinds[aid].kind == "video" and kinds[aid].duration:
            trim = min(trim, max(0.0, kinds[aid].duration - 0.5))
        tr = c.get("transition") or {}
        ttype = _pick(tr.get("type"), TRANSITIONS, "cut")
        video.append(VideoClip(
            asset_id=aid, color=c.get("color") or "#0B0F19", duration=round(dur, 3), trim_in=round(trim, 3),
            motion=_pick(c.get("motion"), MOTIONS, "none"), fit=_pick(c.get("fit"), FITS, "auto"),
            motion_amount=max(0.0, min(2.0, float(c.get("motion_amount") if c.get("motion_amount") is not None else 1.0))),
            grade=c.get("grade") if c.get("grade") in GRADES else None,
            transition=Transition(type=ttype, duration=0.0 if ttype == "cut" else min(2.0, float(tr.get("duration") or 0.5))),
            label=str(c.get("label", ""))[:80], note=str(c.get("note", ""))[:400],
        ))

    overlays: list[OverlayClip] = []
    for o in data.get("overlays", []) or []:
        typ = "image" if o.get("type") == "image" else "text"
        aid = o.get("asset_id")
        if typ == "image" and (not aid or aid not in kinds or kinds[aid].kind != "image"):
            warnings.append(f"dropped image overlay with invalid asset {aid}")
            continue
        if typ == "text" and not str(o.get("text", "")).strip():
            continue
        overlays.append(OverlayClip(
            type=typ, start=max(0.0, float(o.get("start") or 0)), duration=max(0.3, float(o.get("duration") or 2.5)),
            text=str(o.get("text", ""))[:300], asset_id=aid if typ == "image" else None,
            style=_pick(o.get("style"), OVERLAY_STYLES, "title"),
            position=_pick(o.get("position"), OVERLAY_POSITIONS, "center"),
            animation=_pick(o.get("animation"), OVERLAY_ANIMATIONS, "fade"),
            color=o.get("color") or None, scale=float(o.get("scale") or 1.0), note=str(o.get("note", ""))[:400],
        ))

    def audio_list(key: str) -> list[AudioClip]:
        out = []
        for a in data.get(key, []) or []:
            aid = a.get("asset_id")
            if not aid or aid not in kinds or kinds[aid].kind != "audio":
                warnings.append(f"dropped {key} clip with invalid asset {aid}")
                continue
            out.append(AudioClip(
                asset_id=aid, start=max(0.0, float(a.get("start") or 0)),
                duration=float(a["duration"]) if a.get("duration") else None,
                trim_in=max(0.0, float(a.get("trim_in") or 0)),
                volume=max(0.0, min(2.0, float(a.get("volume") if a.get("volume") is not None else 1.0))),
                fade_in=float(a.get("fade_in") or 0), fade_out=float(a.get("fade_out") or 0),
                duck=bool(a.get("duck", True)), note=str(a.get("note", ""))[:400],
            ))
        return out

    tl = Timeline(video=video, overlays=overlays, voice=audio_list("voice"), music=audio_list("music"),
                  director_summary=str(data.get("summary", ""))[:2000])
    if not video:
        warnings.append("director returned no main-track clips")
    return tl, warnings



def sanitize_ops(proj: Project, sess: LabSession, raw: list) -> list[LabOp]:
    out = []
    for s in raw or []:
        if not isinstance(s, dict):
            continue
        src_id = s.get("source_asset_id") or None
        src = proj.asset(src_id or sess.asset_id)
        if not src or src.kind != "video":
            continue
        dur = src.duration or 0
        start = max(0.0, float(s.get("start") or 0))
        end = min(float(s.get("end") or dur), dur) if dur else float(s.get("end") or start + 1)
        if end - start < 0.1:
            continue
        out.append(LabOp(
            source_asset_id=src_id, start=round(start, 3), end=round(end, 3),
            speed=max(0.25, min(4.0, float(s.get("speed") or 1))), reverse=bool(s.get("reverse")),
            motion=s.get("motion") if s.get("motion") in MOTIONS else "none",
            grade=s.get("grade") if s.get("grade") in GRADES else None,
            text=str(s.get("text") or "")[:200],
            text_style=s.get("text_style") if s.get("text_style") in OVERLAY_STYLES else "title",
            text_position=s.get("text_position") if s.get("text_position") in OVERLAY_POSITIONS else "center",
            freeze=max(0.0, min(10.0, float(s.get("freeze") or 0))), mute=bool(s.get("mute")),
            note=str(s.get("note") or "")[:300],
        ))
    return out


