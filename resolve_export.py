#!/usr/bin/env python3
"""
resolve_export.py — DaVinci Resolve EDL + FCPXML timeline export
================================================================
Generates timeline files from a list of approved clip dicts.

Each clip dict:
    {
        "scene_id":   "S001P001",
        "scene_ar":   "الكعبة ليلاً",
        "clip_path":  "/abs/path/approved/S001/S001P001.mp4",  # must be absolute
        "duration_s": 8,
        "model":      "seedance-2.0-ref",
        "prompt":     "Wide shot of the Kaaba...",
        "notes":      "",
        "cost_usd":   1.936,
    }

Usage (CLI):
    python resolve_export.py --approved approved/ --out exports/resolve/

Imported by app.py for in-dashboard export.
"""

import argparse
import json
from datetime import datetime
from pathlib import Path
from xml.dom import minidom
from xml.etree import ElementTree as ET

from pipeline.paths import seq_id_of  # noqa: E402


# ─── Timecode helpers ────────────────────────────────────────────────────────

def _frames_to_tc(total_frames: int, fps: int) -> str:
    """Total frame count → HH:MM:SS:FF string."""
    ff       = total_frames % fps
    total_s  = total_frames // fps
    ss       = total_s % 60
    mm       = (total_s // 60) % 60
    hh       = total_s // 3600
    return f"{hh:02d}:{mm:02d}:{ss:02d}:{ff:02d}"


def _dur_str(seconds: int, fps: int) -> str:
    """Integer seconds → FCPXML rational string, e.g. '200/25s'."""
    if seconds == 0:
        return "0s"
    return f"{seconds * fps}/{fps}s"


# ─── EDL (CMX 3600) ─────────────────────────────────────────────────────────

def generate_edl(clips: list[dict], output_path: str, fps: int = 25) -> None:
    """
    Write a CMX 3600 EDL.  DaVinci Resolve: File → Import → Timeline → .edl
    """
    lines = [
        "TITLE: HIJRA VIDEO TIMELINE",
        "FCM: NON-DROP FRAME",
        "",
    ]

    rec_offset = 0  # in frames

    for i, clip in enumerate(clips, 1):
        dur_s      = int(clip["duration_s"])
        dur_frames = dur_s * fps

        src_in  = _frames_to_tc(0,              fps)
        src_out = _frames_to_tc(dur_frames,      fps)
        rec_in  = _frames_to_tc(rec_offset,      fps)
        rec_out = _frames_to_tc(rec_offset + dur_frames, fps)

        clip_name = Path(clip["clip_path"]).name
        scene_ar  = clip.get("scene_ar", "")
        model     = clip.get("model", "")
        cost      = clip.get("cost_usd", 0)

        lines += [
            f"{i:03d}  AX       V     C        "
            f"{src_in} {src_out} {rec_in} {rec_out}",
            f"* FROM CLIP NAME: {clip_name}",
            f"* SCENE {clip['scene_id']}: {scene_ar} | {model} | ${cost:.3f}",
        ]
        if clip.get("notes"):
            lines.append(f"* NOTE: {clip['notes']}")
        lines.append("")

        rec_offset += dur_frames

    Path(output_path).write_text("\n".join(lines), encoding="utf-8")


# ─── FCPXML 1.9 ─────────────────────────────────────────────────────────────

def generate_fcpxml(clips: list[dict], output_path: str,
                     fps: int = 25, width: int = 1280, height: int = 720) -> None:
    """
    Write an FCPXML 1.9 timeline.
    DaVinci Resolve: File → Import → Timeline → .fcpxml
    Final Cut Pro: File → Import → XML

    All clip paths must be ABSOLUTE for DaVinci to relink media.
    """
    total_s = sum(int(c["duration_s"]) for c in clips)

    root = ET.Element("fcpxml", version="1.9")

    # ── Resources ────────────────────────────────────────────────────────
    resources = ET.SubElement(root, "resources")
    fmt_id = "r1"
    ET.SubElement(resources, "format",
                  id=fmt_id,
                  name=f"FFVideoFormat{height}p{fps}",
                  frameDuration=f"1/{fps}s",
                  width=str(width),
                  height=str(height))

    for i, clip in enumerate(clips, 1):
        cp = Path(clip["clip_path"]).resolve()
        ET.SubElement(resources, "asset",
                      id=f"a{i}",
                      name=f"scene_{clip['scene_id']}",
                      src=cp.as_uri(),
                      start="0s",
                      duration=_dur_str(int(clip["duration_s"]), fps),
                      hasVideo="1",
                      hasAudio="0",
                      format=fmt_id)

    # ── Library → Event → Project → Sequence → Spine ─────────────────────
    lib_uri = Path(output_path).parent.resolve().as_uri() + "/"
    library  = ET.SubElement(root, "library", location=lib_uri)
    event    = ET.SubElement(library, "event", name="Hijra Video")
    project  = ET.SubElement(event, "project", name="Hijra Master Timeline")
    sequence = ET.SubElement(project, "sequence",
                              format=fmt_id,
                              duration=_dur_str(total_s, fps),
                              tcStart="0s",
                              tcFormat="NDF",
                              audioLayout="stereo",
                              audioRate="48k")
    spine = ET.SubElement(sequence, "spine")

    offset_s = 0
    for i, clip in enumerate(clips, 1):
        dur_s = int(clip["duration_s"])
        label = f"Scene {clip['scene_id']} – {clip.get('scene_ar', '')}"
        ac = ET.SubElement(spine, "asset-clip",
                           ref=f"a{i}",
                           name=label,
                           offset=_dur_str(offset_s, fps),
                           duration=_dur_str(dur_s, fps),
                           start="0s",
                           tcFormat="NDF")
        note_parts = [
            f"Scene {clip['scene_id']}",
            clip.get("model", ""),
            f"${clip.get('cost_usd', 0):.3f}",
        ]
        if clip.get("notes"):
            note_parts.append(clip["notes"])
        ET.SubElement(ac, "note").text = " | ".join(note_parts)
        offset_s += dur_s

    # ── Pretty-print ──────────────────────────────────────────────────────
    raw_xml = ET.tostring(root, encoding="unicode")
    pretty  = minidom.parseString(raw_xml).toprettyxml(indent="  ")
    # Strip extra blank lines minidom adds
    lines   = [ln for ln in pretty.splitlines() if ln.strip()]
    # Replace minidom's declaration with proper FCPXML header
    body    = "\n".join(lines[1:])  # drop minidom's <?xml...?>
    final   = '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n' + body

    Path(output_path).write_text(final, encoding="utf-8")


# ─── Manifest JSON ───────────────────────────────────────────────────────────

def generate_manifest(clips: list[dict], output_path: str) -> None:
    """
    Write a complete JSON manifest for record-keeping and traceability.
    Includes per-clip metadata: prompt, model, cost, refs, timestamps.
    """
    manifest = {
        "generated_at":     datetime.now().isoformat(),
        "total_clips":      len(clips),
        "total_duration_s": sum(int(c["duration_s"]) for c in clips),
        "total_cost_usd":   round(sum(float(c.get("cost_usd", 0)) for c in clips), 3),
        "clips":            clips,
    }
    Path(output_path).write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )


# ─── CLI ─────────────────────────────────────────────────────────────────────

def _collect_clips_from_approved(approved_dir: Path, raw_clips_dir: Path,
                                   csv_path: Path) -> list[dict]:
    """Scan approved/ and raw_clips/ to build clip list without the dashboard."""
    import csv as _csv
    rows = {}
    if csv_path.exists():
        with open(csv_path, encoding="utf-8") as f:
            for row in _csv.DictReader(f):
                rows[row["id"]] = row

    clips = []
    for mp4 in sorted(approved_dir.glob("*/*.mp4")):
        sid = mp4.stem
        csv_row = rows.get(sid, {})

        # Try to find matching metadata JSON
        meta = {}
        meta_dir = raw_clips_dir / seq_id_of(sid) / sid
        if meta_dir.exists():
            jsons = sorted(meta_dir.glob("*.json"), reverse=True)
            for jf in jsons:
                try:
                    candidate = json.loads(jf.read_text())
                    if candidate.get("approved"):
                        meta = candidate
                        break
                except Exception:
                    pass
            if not meta and jsons:
                try:
                    meta = json.loads(jsons[0].read_text())
                except Exception:
                    pass

        clips.append({
            "scene_id":   sid,
            "scene_ar":   csv_row.get("scene_ar", meta.get("scene_ar", "")),
            "clip_path":  str(mp4.resolve()),
            "duration_s": int(meta.get("duration_s", csv_row.get("duration", 8))),
            "model":      meta.get("model_key", csv_row.get("model", "")),
            "prompt":     meta.get("prompt", csv_row.get("prompt", ""))[:120],
            "notes":      meta.get("notes", ""),
            "cost_usd":   float(meta.get("cost_usd", 0)),
        })
    return clips


def main():
    ap = argparse.ArgumentParser(description="Export approved clips to DaVinci Resolve")
    ap.add_argument("--approved",  default="approved",          help="Path to approved/ dir")
    ap.add_argument("--raw-clips", default="raw_clips",         help="Path to raw_clips/ dir")
    ap.add_argument("--csv",       default="prompts/hijra_prompts.csv")
    ap.add_argument("--out",       default="exports/resolve",   help="Output directory")
    ap.add_argument("--fps",       type=int, default=25)
    ap.add_argument("--res",       default="1280x720",          help="WxH, e.g. 1920x1080")
    ap.add_argument("--edl",       action="store_true", default=True)
    ap.add_argument("--fcpxml",    action="store_true", default=True)
    ap.add_argument("--manifest",  action="store_true", default=True)
    args = ap.parse_args()

    approved_dir  = Path(args.approved)
    raw_clips_dir = Path(args.raw_clips)
    csv_path      = Path(args.csv)
    out_dir       = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    clips = _collect_clips_from_approved(approved_dir, raw_clips_dir, csv_path)

    if not clips:
        print(f"No approved clips found in {approved_dir}/")
        return

    w, h  = map(int, args.res.split("x"))
    ts    = datetime.now().strftime("%Y%m%d_%H%M%S")
    total_dur  = sum(c["duration_s"] for c in clips)
    total_cost = sum(c["cost_usd"] for c in clips)

    print(f"{len(clips)} approved clips — {total_dur}s — ${total_cost:.2f}")

    if args.edl:
        edl_path = out_dir / f"hijra_{ts}.edl"
        generate_edl(clips, str(edl_path), fps=args.fps)
        print(f"  EDL    → {edl_path}")

    if args.fcpxml:
        fcp_path = out_dir / f"hijra_{ts}.fcpxml"
        generate_fcpxml(clips, str(fcp_path), fps=args.fps, width=w, height=h)
        print(f"  FCPXML → {fcp_path}")

    if args.manifest:
        man_path = out_dir / f"hijra_{ts}_manifest.json"
        generate_manifest(clips, str(man_path))
        print(f"  JSON   → {man_path}")

    print("\nDaVinci Resolve: File → Import → Timeline → select .fcpxml or .edl")


if __name__ == "__main__":
    main()
