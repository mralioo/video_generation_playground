"""
pipeline/paths.py — shared on-disk layout for plan artifacts.

Plan ids are composite: "{seq_id}P{plan_num:03d}" (e.g. "S001P001"), where
seq_id is "S{seq_num:03d}" (e.g. "S001"). All generated artifacts live in
per-sequence subfolders keyed by these ids:

  keyframes/<seq_id>/<plan_id>.png            — selected keyframe
  keyframes/<seq_id>/<plan_id>/01..04.png     — keyframe candidates
  approved/<seq_id>/<plan_id>.mp4             — approved clip
  raw_clips/<seq_id>/<plan_id>/<plan_id>_<model>_<ts>.{mp4,json}
"""

from __future__ import annotations

from pathlib import Path


def seq_id_of(plan_id: str) -> str:
    """'S001P003' -> 'S001'"""
    return plan_id.split("P")[0]


def keyframe_path(plan_id: str, root: Path = Path(".")) -> Path:
    return root / "keyframes" / seq_id_of(plan_id) / f"{plan_id}.png"


def keyframe_candidates_dir(plan_id: str, root: Path = Path(".")) -> Path:
    return root / "keyframes" / seq_id_of(plan_id) / plan_id


def approved_path(plan_id: str, root: Path = Path(".")) -> Path:
    return root / "approved" / seq_id_of(plan_id) / f"{plan_id}.mp4"


def raw_clips_dir(plan_id: str, root: Path = Path(".")) -> Path:
    return root / "raw_clips" / seq_id_of(plan_id) / plan_id


def kf_slot_candidates_dir(plan_id: str, slot: str, root: Path = Path(".")) -> Path:
    """slot: 'bg' | 'char'  → keyframes/<seq>/<plan>/bg/ or .../char/"""
    return root / "keyframes" / seq_id_of(plan_id) / plan_id / slot


def char_kf_path(plan_id: str, root: Path = Path(".")) -> Path:
    """Selected character keyframe for a plan."""
    return root / "keyframes" / seq_id_of(plan_id) / f"{plan_id}_char.png"
