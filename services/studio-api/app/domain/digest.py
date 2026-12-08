"""Plain-text views of the aggregate for language models (brain prompts and agent tools)."""
from __future__ import annotations

from studio_core.domain import Asset, Project, timeline_duration, video_starts


def asset_line(a: Asset) -> str:
    line = f"[{a.id}] kind={a.kind} name=\"{a.name}\" source={a.source}"
    if a.duration:
        line += f" duration={a.duration:.1f}s"
    if a.width and a.height:
        line += f" size={a.width}x{a.height}"
    if a.role:
        line += f" role={a.role}"
    if a.origin:
        line += f"\n    origin: {a.origin[:300]}"
    if a.notes:
        line += f"\n    user notes: {a.notes[:800]}"
    if a.description:
        line += f"\n    description: {a.description[:600]}"
    if a.analysis:
        an = a.analysis
        line += f"\n    analysis: {an.summary[:400]} | quality {an.quality}/5"
        if an.mood:
            line += f" | mood {an.mood}"
        if an.shot_type:
            line += f" | {an.shot_type}"
        if an.usable_ranges:
            line += " | usable " + ", ".join(f"{r.start:.1f}-{r.end:.1f}s ({r.why[:60]})" for r in an.usable_ranges[:5])
        if an.suggested_uses:
            line += f" | uses: {', '.join(an.suggested_uses[:5])}"
        if an.issues:
            line += f" | issues: {', '.join(an.issues[:5])}"
        if an.rights_note:
            line += f" | rights: {an.rights_note[:160]}"
    if a.meta.get("prompt"):
        line += f"\n    generated from prompt: {a.meta['prompt'][:300]}"
    if a.meta.get("motion"):
        line += f"\n    motion graphic: {a.meta['motion'].get('kind')} — {a.meta['motion'].get('title', '')}"
    if a.kind == "audio" and a.meta.get("text"):
        line += f"\n    spoken text: {a.meta['text'][:600]}"
    if a.kind == "text" and a.text:
        line += f"\n    content: {a.text[:1500]}"
    return line


def context_text(p: Project) -> str:
    c = p.context
    if not (c.description or c.done_so_far or c.key_facts):
        return ""
    out = [f"PROJECT CONTEXT (from the linked project folder):\n{c.description}"]
    if c.done_so_far:
        out.append(f"Done so far: {c.done_so_far}")
    if c.key_facts:
        out.append("Key facts:\n" + "\n".join(f"- {k}" for k in c.key_facts[:30]))
    if c.audience:
        out.append(f"Audience: {c.audience}")
    if c.tone:
        out.append(f"Tone: {c.tone}")
    return "\n".join(out)


def brief_text(p: Project) -> str:
    b = p.brief
    return "\n".join(x for x in [
        f"Template: {b.template}   Target length: {b.target_duration:.0f}s   Aspect: {p.settings.aspect}",
        f"Product / subject: {b.product}" if b.product else "", f"Problem: {b.problem}" if b.problem else "",
        f"Solution: {b.solution}" if b.solution else "", f"Audience: {b.audience}" if b.audience else "",
        f"Key points: {b.key_points}" if b.key_points else "",
        f"Call to action: {b.call_to_action}" if b.call_to_action else "", f"Extra: {b.extra}" if b.extra else "",
    ] if x)


def style_text(p: Project) -> str:
    s = p.style
    return (f"Mood: {s.mood}\nPalette: {', '.join(s.palette)}\nFont: {s.font}\nGrade: {s.grade}\n"
            f"Motion language: {s.motion_language}\nPacing: {s.pacing}\nVisual prompt: {s.visual_prompt}"
            + (f"\nNotes: {s.notes}" if s.notes else ""))


def script_text(p: Project) -> str:
    if not p.script.sections:
        return "(no script yet)"
    out = [f"Title: {p.script.title}  Logline: {p.script.logline}"]
    for s in p.script.sections:
        out.append(f"[{s.id}] {s.title} ({s.duration:.0f}s) voice_asset={s.voice_asset_id or '-'}\n"
                   f"   VO: {s.voiceover}\n   On screen: {s.on_screen_text}\n   Visual: {s.visual}")
    return "\n".join(out)


def timeline_text(p: Project) -> str:
    tl = p.timeline
    if not (tl.video or tl.overlays or tl.voice or tl.music):
        return "(timeline empty)"
    starts = video_starts(tl)
    out = [f"Total {timeline_duration(p):.1f}s. Director summary: {tl.director_summary}"]
    for c, t in zip(tl.video, starts):
        out.append(f"V1 {t:6.2f}s +{c.duration:.2f}s {c.asset_id or 'colour ' + c.color} motion={c.motion} "
                   f"tr={c.transition.type}/{c.transition.duration} {c.label}")
    for o in tl.overlays:
        out.append(f"T1 {o.start:6.2f}s +{o.duration:.2f}s {o.type} {o.style} '{o.text[:60]}' {o.asset_id or ''}")
    for a in tl.voice:
        out.append(f"A1 {a.start:6.2f}s voice {a.asset_id}")
    for a in tl.music:
        out.append(f"A2 {a.start:6.2f}s music {a.asset_id} vol={a.volume}")
    return "\n".join(out)


def project_digest(p: Project) -> str:
    parts = [f"PROJECT {p.id}: {p.name}", context_text(p), "BRIEF:\n" + brief_text(p), "STYLE:\n" + style_text(p),
             "SCRIPT:\n" + script_text(p),
             "ASSETS:\n" + ("\n".join(asset_line(a) for a in p.assets) or "(asset bin is empty)"),
             "TIMELINE:\n" + timeline_text(p)]
    return "\n\n".join(x for x in parts if x)
