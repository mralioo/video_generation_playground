#!/usr/bin/env python3
"""
app.py — Hijra Video Generation Dashboard
==========================================
Full pipeline UI: scene browser → refs → keyframes → generation → review → export.

Run:  streamlit run app.py
"""

import csv
import json
import os
import re
import shutil
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import httpx
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

try:
    import fal_client
    FAL_AVAILABLE = True
except ImportError:
    FAL_AVAILABLE = False

from pipeline import ai_draft as _ai_draft  # noqa: E402
from pipeline import prompt_ai  # noqa: E402
from pipeline.assets import assets_to_context_block, get_ref_urls, load_assets  # noqa: E402
from pipeline.cascade import cascade_breakdown, resolve_cascade, resolve_main  # noqa: E402
from pipeline.compliance import RESTRICTED_FIGURES, check_compliance  # noqa: E402
from pipeline.models import VIDEO_MODELS, IMG_MODELS, MOTION_PRESETS  # noqa: E402
from pipeline.paths import (  # noqa: E402
    approved_path, char_kf_path, keyframe_candidates_dir, keyframe_path,
    kf_slot_candidates_dir, raw_clips_dir, seq_id_of,
)
from pipeline.schema import PlanPrompt, Project, Sequence  # noqa: E402
from migrate_csv_to_json import archive_and_reset  # noqa: E402

# ─── Paths ───────────────────────────────────────────────────────────────────
ROOT        = Path(__file__).parent
CSV_PATH    = ROOT / "prompts/hijra_prompts.csv"
PROJECT_JSON = ROOT / "hijra_project.json"
KEYFRAMES   = ROOT / "keyframes"
RAW_CLIPS   = ROOT / "raw_clips"
APPROVED    = ROOT / "approved"
REFS_DIR    = ROOT / "refs"
REFS_PREPPED = ROOT / "refs_prepped"
REFS_INDEX  = ROOT / "refs_index.json"
EXPORTS     = ROOT / "exports/resolve"
SEQ_EXPORTS = ROOT / "exports/sequences"
EXPORTS_KF  = ROOT / "exports/keyframes"
EXPORTS_VID = ROOT / "exports/videos"

for _d in [KEYFRAMES, RAW_CLIPS, APPROVED, EXPORTS, EXPORTS_KF, EXPORTS_VID]:
    _d.mkdir(parents=True, exist_ok=True)

# ─── CSV helpers ─────────────────────────────────────────────────────────────

@st.cache_data(ttl=20)
def load_csv() -> list[dict]:
    if not CSV_PATH.exists():
        return []
    with open(CSV_PATH, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def save_csv(rows: list[dict]):
    fieldnames = list(rows[0].keys())
    with open(CSV_PATH, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)
    st.cache_data.clear()


# ─── Cascade project (hijra_project.json) helpers ───────────────────────────

@st.cache_data(ttl=20)
def load_project() -> Project | None:
    if not PROJECT_JSON.exists():
        return None
    return Project.model_validate_json(PROJECT_JSON.read_text(encoding="utf-8"))


def save_project(project: Project):
    PROJECT_JSON.write_text(project.model_dump_json(indent=2), encoding="utf-8")
    st.cache_data.clear()


# ─── Refs helpers ────────────────────────────────────────────────────────────

@st.cache_data(ttl=60)
def load_refs_index() -> dict:
    if not REFS_INDEX.exists():
        return {}
    return json.loads(REFS_INDEX.read_text())


def url_to_local(cdn_url: str, refs_idx: dict) -> Path | None:
    """Reverse-map fal CDN URL → local refs/... path."""
    for key, val in refs_idx.items():
        if val.get("url") == cdn_url:
            for base in [REFS_DIR, REFS_PREPPED]:
                p = base / key
                if p.exists():
                    return p
    return None


# ─── Scene status ────────────────────────────────────────────────────────────

def scene_status(row: dict) -> str:
    sid = row["id"]
    icons = []
    if approved_path(sid, ROOT).exists():
        icons.append("✅")
    else:
        raw_dir = raw_clips_dir(sid, ROOT)
        if raw_dir.exists() and any(raw_dir.glob("*.mp4")):
            icons.append("🎬")
    kf = keyframe_path(sid, ROOT)
    cands_dir = keyframe_candidates_dir(sid, ROOT)
    if kf.exists():
        icons.append("🖼")
    elif cands_dir.exists() and any(cands_dir.glob("*.png")):
        icons.append("📷")
    if row.get("respect_lock", "no") == "yes":
        icons.append("🔒")
    return " ".join(icons) if icons else "⬜"


# ─── Metadata helpers ────────────────────────────────────────────────────────

def get_clip_records(plan_id: str) -> list[dict]:
    d = raw_clips_dir(plan_id, ROOT)
    if not d.exists():
        return []
    records = []
    for jf in sorted(d.glob("*.json"), reverse=True):
        try:
            records.append(json.loads(jf.read_text()))
        except Exception:
            pass
    return records


def save_metadata(record: dict) -> Path:
    sid = record["scene_id"]
    d = raw_clips_dir(sid, ROOT)
    d.mkdir(parents=True, exist_ok=True)
    stem = Path(record["output_path"]).stem
    jpath = d / f"{stem}.json"
    payload = json.dumps(record, indent=2, ensure_ascii=False)
    jpath.write_text(payload)
    # Mirror to exports/videos/ for cost tracking and post-review
    exp_dir = EXPORTS_VID / seq_id_of(sid)
    exp_dir.mkdir(parents=True, exist_ok=True)
    (exp_dir / f"{stem}.json").write_text(payload)
    return jpath


def save_keyframe_export(scene_id: str, scene_ar: str, model_key: str,
                          prompt: str, negative: str,
                          n_requested: int, paths: list[Path]) -> Path:
    spec = IMG_MODELS[model_key]
    seq_id = seq_id_of(scene_id)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    record = {
        "version": 1,
        "type": "keyframe_batch",
        "scene_id": scene_id,
        "seq_id": seq_id,
        "scene_ar": scene_ar,
        "generated_at": datetime.now().isoformat(),
        "model_key": model_key,
        "model_label": spec["label"],
        "n_requested": n_requested,
        "n_saved": len(paths),
        "prompt": prompt,
        "negative_prompt": negative,
        "cost_usd": round(spec["cost"] * len(paths), 4),
        "candidates": [str(p.relative_to(ROOT)) for p in paths],
    }
    out_dir = EXPORTS_KF / seq_id
    out_dir.mkdir(parents=True, exist_ok=True)
    # Copy candidate PNGs alongside metadata
    cands_dir = out_dir / f"{scene_id}_{ts}"
    cands_dir.mkdir(parents=True, exist_ok=True)
    for p in paths:
        shutil.copy2(p, cands_dir / p.name)
    record["candidates_export_dir"] = str(cands_dir.relative_to(ROOT))
    jpath = out_dir / f"{scene_id}_{model_key}_{ts}.json"
    jpath.write_text(json.dumps(record, indent=2, ensure_ascii=False))
    return jpath


def approve_clip(record: dict) -> Path:
    sid = record["scene_id"]
    src = Path(record["output_path"])
    dst = approved_path(sid, ROOT)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    record["approved"] = True
    save_metadata(record)
    return dst


def export_by_sequence(project: Project, all_rows: list[dict]) -> int:
    """
    Mirror the Sequence -> Plan grouping on disk under exports/sequences/<seq_id>/:
      - <plan_id>.mp4    copy of approved/<plan_id>.mp4 (if approved)
      - <plan_id>.json   that plan's generation metadata sidecar (if any)
      - sequence.json    sequence-level metadata: resolved prompts + plan status

    Sequences with no approved clips are skipped. Returns the number of
    sequences written.
    """
    rows_by_id = {r["id"]: r for r in all_rows}
    main = project.main_prompt
    n = 0

    for sequence in project.sequences:
        plans_meta = []
        any_clip = False
        for plan in sequence.plans:
            pid = plan.id
            approved_clip = approved_path(pid, ROOT)
            records = get_clip_records(pid)
            meta = next((r for r in records if r.get("approved")), records[0] if records else {})

            plan_entry = {
                "plan_id": pid,
                "tier": plan.tier,
                "priority": plan.priority,
                "respect_lock": plan.respect_lock or rows_by_id.get(pid, {}).get("respect_lock") == "yes",
                "resolved_prompt": resolve_cascade(plan, sequence, main),
                "model": meta.get("model_key", rows_by_id.get(pid, {}).get("model", "")),
                "duration_s": meta.get("duration_s", rows_by_id.get(pid, {}).get("duration", "")),
                "cost_usd": meta.get("cost_usd", 0),
                "approved_clip": "",
                "generation_metadata": meta,
            }

            if approved_clip.exists():
                seq_dir = SEQ_EXPORTS / sequence.id
                seq_dir.mkdir(parents=True, exist_ok=True)
                dest = seq_dir / f"{pid}.mp4"
                shutil.copy2(approved_clip, dest)
                plan_entry["approved_clip"] = str(dest.relative_to(ROOT))
                any_clip = True
                if meta:
                    (seq_dir / f"{pid}.json").write_text(
                        json.dumps(meta, indent=2, ensure_ascii=False))

            plans_meta.append(plan_entry)

        if not any_clip:
            continue

        seq_dir = SEQ_EXPORTS / sequence.id
        seq_dir.mkdir(parents=True, exist_ok=True)
        sequence_record = {
            "sequence_id": sequence.id,
            "title_ar": sequence.title_ar,
            "location": sequence.location,
            "primary_prompt": sequence.primary_prompt,
            "characters_present": sequence.characters_present,
            "plan_count": sequence.plan_count,
            "plans": plans_meta,
            "exported_at": datetime.now().isoformat(),
        }
        (seq_dir / "sequence.json").write_text(
            json.dumps(sequence_record, indent=2, ensure_ascii=False))
        n += 1

    return n


# ─── Generation helpers ──────────────────────────────────────────────────────

def _strip_camera(prompt: str) -> str:
    p = re.sub(r"Camera:\s*[^.!?]+[.!?]?", "", prompt, flags=re.IGNORECASE)
    return re.sub(r"\s{2,}", " ", p).strip()


def fal_upload_path(path: Path) -> str:
    return fal_client.upload_file(path)


def generate_slot_image(
    scene_id: str,
    slot: str,          # "bg" | "char"
    prompt: str,
    model_key: str,
    negative: str = "",
    ref_image_path: Path | None = None,
    n: int = 2,
) -> tuple[list[Path], dict]:
    """
    Generate N still-image candidates for one keyframe slot.
    Returns (saved_paths, args_sent) so the caller can display the request.

    slot "bg"   — empty background/place scene (no people).
    slot "char" — character portrait in the described act.
    ref_image_path — optional local file to upload as image reference (bg slot only).
    """
    p = _strip_camera(prompt)
    if not p.endswith("."):
        p += "."
    p += " Dramatic cinematic still frame, sharp focus, no motion blur, photorealistic."

    spec = IMG_MODELS[model_key]
    args: dict = {"prompt": p, **spec["params"]}

    # Recraft uses "size" not num_images; batch not supported there
    if "size" not in spec["params"]:
        args["num_images"] = n

    if negative and spec.get("supports_negative"):
        args["negative_prompt"] = negative

    # Upload and attach reference image if model supports it
    if ref_image_path and ref_image_path.exists() and spec.get("supports_ref_image"):
        ref_url = fal_upload_path(ref_image_path)
        args[spec["ref_image_param"]] = ref_url

    result = fal_client.subscribe(spec["endpoint"], arguments=args)

    images = result.get("images") or []
    out_dir = kf_slot_candidates_dir(scene_id, slot, ROOT)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for i, img in enumerate(images, 1):
        url = img.get("url") or img.get("image", {}).get("url", "")
        if not url:
            continue
        dest = out_dir / f"{i:02d}.png"
        dest.write_bytes(httpx.get(url, timeout=60).content)
        paths.append(dest)
    return paths, args


def generate_video(scene_row: dict, model_key: str, duration: int,
                   prompt: str, negative: str,
                   keyframe_path: Path | None,
                   extra_keyframe_paths: list[Path],
                   ref_urls: list[str],
                   char_kf_path: Path | None = None,
                   transition_kf_path: Path | None = None) -> dict:
    """
    keyframe_path        — BG starting frame (start_image_url / slot 0), or None for T2V.
    extra_keyframe_paths — legacy; unused in 3-slot mode (kept for API compat).
    ref_urls             — CDN ref URLs already selected by the user.
    char_kf_path         — character portrait keyframe → @Element1 (match appearance/clothing).
    transition_kf_path   — final frame of preceding plan → @Element2 (visual continuity).
    """
    spec = VIDEO_MODELS[model_key]
    sid  = scene_row["id"]
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    ref_style   = spec.get("ref_style")       # None | "image_urls" | "elements"
    kf_param    = spec.get("keyframe_param", "image_url")

    # Upload BG (starting frame)
    keyframe_url: str | None = None
    if keyframe_path and keyframe_path.exists():
        with st.spinner("Uploading background keyframe…"):
            keyframe_url = fal_upload_path(keyframe_path)

    # Upload character portrait ref (@Element1)
    char_kf_url: str | None = None
    if char_kf_path and char_kf_path.exists() and spec["supports_refs"]:
        with st.spinner("Uploading character keyframe…"):
            char_kf_url = fal_upload_path(char_kf_path)

    # Upload transition keyframe (@Element2 — previous plan's last frame)
    transition_kf_url: str | None = None
    if transition_kf_path and transition_kf_path.exists() and spec["supports_refs"]:
        with st.spinner("Uploading transition keyframe (previous plan)…"):
            transition_kf_url = fal_upload_path(transition_kf_path)

    # Effective refs: char first (@Element1), transition second (@Element2), then CDN refs
    if spec["supports_refs"]:
        effective_refs = (
            ([char_kf_url] if char_kf_url else [])
            + ([transition_kf_url] if transition_kf_url else [])
            + ref_urls
        )
    else:
        effective_refs = []

    # Choose endpoint + build args based on ref_style
    if ref_style == "image_urls" and effective_refs:
        endpoint = spec["endpoint_ref"]
        image_urls = ([keyframe_url] + effective_refs)[:9] if keyframe_url else effective_refs[:9]
        annotation = _ref_annotation(ref_style, keyframe_url, effective_refs,
                                     char_kf_url, transition_kf_url)
        args: dict = {
            "prompt": prompt + annotation,
            "duration": spec["duration_type"](duration),
            "image_urls": image_urls,
            "resolution": "720p",
            "aspect_ratio": "16:9",
            "generate_audio": False,
        }
        mode = "ref"
    elif ref_style == "elements" and effective_refs:
        endpoint = spec["endpoint_ref"] or spec["endpoint_i2v"]
        clipped_refs = effective_refs[:spec["max_refs"]]
        annotation = _ref_annotation(ref_style, keyframe_url, clipped_refs,
                                     char_kf_url, transition_kf_url)
        args = {
            "prompt": prompt + annotation,
            "duration": spec["duration_type"](duration),
            "generate_audio": False,
            "elements": [{"reference_image_urls": clipped_refs}],
        }
        if keyframe_url:
            args[kf_param] = keyframe_url
        mode = "ref"
    elif keyframe_url:
        endpoint = spec["endpoint_i2v"]
        args = {"prompt": prompt, "duration": spec["duration_type"](duration),
                kf_param: keyframe_url}
        mode = "i2v"
    else:
        endpoint = spec["endpoint_t2v"]
        args = {"prompt": prompt, "duration": spec["duration_type"](duration)}
        mode = "t2v"

    if negative and spec["supports_negative"]:
        args["negative_prompt"] = negative

    if spec.get("extra_args"):
        args.update(spec["extra_args"])

    cost = round(spec["cost_per_sec"] * duration, 3)
    t0 = time.time()
    result = fal_client.subscribe(endpoint, arguments=args)
    elapsed = round(time.time() - t0, 1)

    video_url = (result.get("video") or {}).get("url") or result.get("url", "")

    out_dir = raw_clips_dir(sid, ROOT)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{sid}_{model_key}_{timestamp}.mp4"
    out_path.write_bytes(httpx.get(video_url, timeout=300).content)

    exp_vid_dir = EXPORTS_VID / seq_id_of(sid)
    exp_vid_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(out_path, exp_vid_dir / out_path.name)

    record = {
        "version": 1,
        "scene_id": sid,
        "scene_ar": scene_row.get("scene_ar", ""),
        "generated_at": datetime.now().isoformat(),
        "model_key": model_key,
        "model_label": spec["label"],
        "endpoint": endpoint,
        "mode": mode,
        "duration_s": duration,
        "prompt": prompt,
        "negative_prompt": negative,
        "bg_kf_path": str(keyframe_path) if keyframe_path else "",
        "bg_kf_url": keyframe_url or "",
        "char_kf_path": str(char_kf_path) if char_kf_path else "",
        "char_kf_url": char_kf_url or "",
        "transition_kf_path": str(transition_kf_path) if transition_kf_path else "",
        "transition_kf_url": transition_kf_url or "",
        "ref_urls": effective_refs,
        "cost_usd": cost,
        "elapsed_s": elapsed,
        "output_path": str(out_path),
        "output_url": video_url,
        "args_sent": args,
        "approved": False,
        "notes": "",
    }
    save_metadata(record)
    return record


# ─── Transition / ref-annotation helpers ────────────────────────────────────

def _prev_plan_keyframe(sid: str, sequence: Sequence) -> Path | None:
    """Return the selected keyframe of the plan immediately before sid in the sequence."""
    plan_ids = [p.id for p in sequence.plans]
    try:
        idx = plan_ids.index(sid)
    except ValueError:
        return None
    if idx == 0:
        return None
    kf = keyframe_path(plan_ids[idx - 1], ROOT)
    return kf if kf.exists() else None


def _ref_annotation(ref_style: str, keyframe_url: str | None,
                     effective_refs: list[str],
                     char_kf_url: str | None,
                     transition_kf_url: str | None) -> str:
    """
    Build the @ImageN / @ElementN annotation appended to the prompt.

    image_urls style: @Image1 = KF start frame, @Image2+ = effective_refs
    elements style:   @Element1 = char portrait, @Element2 = transition frame, etc.
    """
    if not effective_refs:
        return ""
    parts: list[str] = []
    if ref_style == "image_urls":
        slot = 1
        if keyframe_url:
            parts.append(f"@Image{slot} is the background starting frame of this shot")
            slot += 1
        for url in effective_refs:
            if char_kf_url and url == char_kf_url:
                parts.append(
                    f"@Image{slot} is the character portrait"
                    " — match this character's appearance and clothing exactly"
                )
            elif transition_kf_url and url == transition_kf_url:
                parts.append(
                    f"@Image{slot} is the final frame of the preceding shot"
                    " — ensure seamless visual continuity from it"
                )
            else:
                parts.append(f"@Image{slot} is a visual style reference")
            slot += 1
    elif ref_style == "elements":
        for slot, url in enumerate(effective_refs, start=1):
            if char_kf_url and url == char_kf_url:
                parts.append(
                    f"@Element{slot} is the character portrait"
                    " — match this character's appearance and clothing exactly"
                )
            elif transition_kf_url and url == transition_kf_url:
                parts.append(
                    f"@Element{slot} is the final frame of the preceding shot"
                    " — ensure seamless visual continuity from it"
                )
            else:
                parts.append(f"@Element{slot} is a visual style reference")
    return (". " + ". ".join(parts) + ".") if parts else ""


# ─── CSV → PlanPrompt recovery ───────────────────────────────────────────────

def _plan_from_csv_row(row: dict) -> PlanPrompt:
    ref_urls = [u.strip() for u in (row.get("ref_urls", "") or "").split("|") if u.strip()]
    return PlanPrompt(
        id=row["id"],
        scene_ar=row.get("scene_ar", ""),
        tier=row.get("tier", "A") or "A",
        priority=row.get("priority", "normal") or "normal",
        respect_lock=row.get("respect_lock", "no").lower() == "yes",
        model=row.get("model", "kling-fast") or "kling-fast",
        duration=int(row.get("duration", 8) or 8),
        image_path=row.get("image_path", ""),
        ref_urls=ref_urls,
        plan_prompt=row.get("prompt", ""),
        negative_prompt=row.get("negative_prompt", ""),
        notes=row.get("notes", ""),
    )


def _recover_orphaned_plans(project: Project, all_rows: list[dict]) -> bool:
    """
    If CSV rows have IDs that aren't in any project sequence, reconstruct
    the missing sequences by grouping rows by their S### prefix.
    Returns True if project was modified and saved.
    """
    project_plan_ids = {p.id for _, p in project.all_plans()}
    orphans = [r for r in all_rows if r["id"] not in project_plan_ids]
    if not orphans:
        return False

    seq_map: dict[str, list[dict]] = defaultdict(list)
    for row in orphans:
        m = re.match(r"^(S\d+)P", row["id"])
        seq_map[m.group(1) if m else "S_UNKNOWN"].append(row)

    existing = {s.id: s for s in project.sequences}
    for seq_id, rows in sorted(seq_map.items()):
        if seq_id in existing:
            have = {p.id for p in existing[seq_id].plans}
            for row in rows:
                if row["id"] not in have:
                    existing[seq_id].plans.append(_plan_from_csv_row(row))
        else:
            new_seq = Sequence(
                id=seq_id,
                plans=[_plan_from_csv_row(r) for r in rows],
            )
            project.sequences.append(new_seq)

    save_project(project)
    return True


# ─── Sidebar ─────────────────────────────────────────────────────────────────

def render_sidebar(project: Project | None, rows: list[dict]) -> dict | None:
    rows_by_id = {r["id"]: r for r in rows}

    # Stats bar
    n_approved = sum(1 for r in rows if approved_path(r["id"], ROOT).exists())
    n_kf = sum(1 for r in rows if keyframe_path(r["id"], ROOT).exists())
    st.sidebar.caption(f"✅ {n_approved}/{len(rows)} approved  🖼 {n_kf}/{len(rows)} keyframes")

    filter_opt = st.sidebar.selectbox(
        "Filter",
        [f"All ({len(rows)})", "No keyframe", "Has keyframe", "Approved ✅",
         "Respect lock 🔒", "Tier A", "Tier B", "Tier C"],
        label_visibility="collapsed",
        key="sidebar_filter",
    )

    filtered = rows
    if filter_opt == "No keyframe":
        filtered = [r for r in rows if not keyframe_path(r["id"], ROOT).exists()]
    elif filter_opt == "Has keyframe":
        filtered = [r for r in rows if keyframe_path(r["id"], ROOT).exists()]
    elif filter_opt == "Approved ✅":
        filtered = [r for r in rows if approved_path(r["id"], ROOT).exists()]
    elif filter_opt == "Respect lock 🔒":
        filtered = [r for r in rows if r.get("respect_lock", "no") == "yes"]
    elif filter_opt in ("Tier A", "Tier B", "Tier C"):
        t = filter_opt.split()[1]
        filtered = [r for r in rows if r.get("tier", "") == t]

    filtered_ids = {r["id"] for r in filtered}
    if not filtered_ids:
        st.sidebar.info("No scenes match filter.")
        return None

    # Group filtered plan ids by sequence, preserving project order. Without
    # a loaded project (hijra_project.json missing), fall back to one flat
    # pseudo-sequence over all filtered rows.
    seq_groups: list[tuple[str, str, list[str]]] = []
    if project is not None:
        for seq in project.sequences:
            plan_ids = [p.id for p in seq.plans if p.id in filtered_ids]
            if plan_ids:
                seq_groups.append((seq.id, seq.title_ar, plan_ids))
    else:
        seq_groups.append(("All", "", [r["id"] for r in filtered]))

    if not seq_groups:
        st.sidebar.info("No scenes match filter.")
        return None

    seq_ids = [s for s, _, _ in seq_groups]
    seq_meta = {s: (title, plan_ids) for s, title, plan_ids in seq_groups}

    # "Jump to sibling plan" — set both widget keys before instantiating them.
    jump_to = st.session_state.pop("jump_to_id", None)
    if jump_to:
        target_seq = seq_id_of(jump_to) if project is not None else "All"
        if target_seq in seq_meta and jump_to in seq_meta[target_seq][1]:
            st.session_state["sel_seq_id"] = target_seq
            st.session_state[f"sel_plan_id_{target_seq}"] = jump_to

    if st.session_state.get("sel_seq_id") not in seq_ids:
        st.session_state["sel_seq_id"] = seq_ids[0]

    def _seq_label(s: str) -> str:
        title, plan_ids = seq_meta[s]
        n_done = sum(1 for pid in plan_ids if approved_path(pid, ROOT).exists())
        title_part = f" — {title[:18]}" if title else ""
        return f"{s}{title_part}  ({n_done}/{len(plan_ids)})"

    sel_seq_id = st.sidebar.selectbox(
        "Sequence", seq_ids, format_func=_seq_label, key="sel_seq_id",
    )

    _, plan_ids = seq_meta[sel_seq_id]
    plan_key = f"sel_plan_id_{sel_seq_id}"
    if st.session_state.get(plan_key) not in plan_ids:
        st.session_state[plan_key] = plan_ids[0]

    def _plan_label(pid: str) -> str:
        r = rows_by_id[pid]
        return f"{pid}  {scene_status(r)}  {r.get('scene_ar', '')[:18]}"

    sel_plan_id = st.sidebar.radio(
        "Plan", plan_ids, format_func=_plan_label, key=plan_key,
    )

    return rows_by_id.get(sel_plan_id)


# ─── Tab: Plan (wizard) ──────────────────────────────────────────────────────

WIZARD_STEPS = ["📝 Prompt", "🖼 Keyframe", "⚙️ Video settings", "✅ Review & generate"]


def _render_sequence_header(sid: str, row: dict, project: Project,
                             sequence: Sequence, plan):
    """
    One-time-per-plan info card: sequence grouping (plan count, characters,
    location), this plan's metadata (Arabic title, tier, duration, priority,
    respect lock, notes), sibling-plan navigation, and pipeline progress.
    Shown once above the wizard so the wizard steps don't repeat it.
    """
    title = f" — {sequence.title_ar}" if sequence.title_ar else ""
    st.subheader(f"Sequence `{sequence.id}`{title}")

    info_bits = [f"{sequence.plan_count} plan(s)"]
    if sequence.location:
        info_bits.append(f"📍 {sequence.location}")
    if sequence.characters_present:
        info_bits.append(f"👤 {', '.join(sequence.characters_present)}")
    st.caption("  ·  ".join(info_bits))

    if sequence.description:
        st.markdown(f"*{sequence.description}*")

    st.markdown(
        f'<p style="font-size:1.3em;direction:rtl;text-align:right;margin:0.2em 0">'
        f'{plan.scene_ar}</p>',
        unsafe_allow_html=True,
    )

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Tier", plan.tier)
    c2.metric("Duration", f"{plan.duration}s")
    c3.metric("Priority", plan.priority)
    locked = plan.respect_lock or row.get("respect_lock", "no") == "yes"
    c4.metric("Respect lock", "🔒 Yes" if locked else "Open")

    if plan.notes:
        st.info(plan.notes)

    if sequence.plan_count > 1:
        n_kf = sum(1 for p in sequence.plans if keyframe_path(p.id, ROOT).exists())
        n_approved = sum(1 for p in sequence.plans if approved_path(p.id, ROOT).exists())
        st.caption(f"Sequence progress: {n_kf}/{sequence.plan_count} keyframes  ·  "
                   f"{n_approved}/{sequence.plan_count} approved clips")
        nav_cols = st.columns(sequence.plan_count)
        for c, p in zip(nav_cols, sequence.plans):
            with c:
                is_current = p.id == plan.id
                if st.button(
                    f"{'➡ ' if is_current else ''}Plan {p.id}",
                    key=f"seqjump_{sid}_{p.id}",
                    type="primary" if is_current else "secondary",
                    use_container_width=True,
                    disabled=is_current,
                ):
                    st.session_state["jump_to_id"] = p.id
                    st.rerun()


def _step_prompt(sid: str, row: dict, project: Project, sequence: Sequence, plan, main):
    # ── MAIN prompt (shared across all sequences/plans) ──────────────────
    with st.expander("🌐 MAIN prompt (shared visual style + respect rules — applies to every plan)"):
        m_visual = st.text_area("visual_style", main.visual_style, height=70, key=f"main_vs_{sid}")
        m_color = st.text_area("color_palette", main.color_palette, height=50, key=f"main_cp_{sid}")
        m_neg = st.text_area("negative_essentials", main.negative_essentials, height=50, key=f"main_neg_{sid}")
        m_global = st.text_area("global_directives", main.global_directives, height=50,
                                  key=f"main_gd_{sid}",
                                  help="Intentionally empty — a global directive (e.g. slow-motion-only) "
                                       "changes every plan's resolved prompt.")
        m_respect = st.text_area("respect_rules", main.respect_rules, height=140, key=f"main_rr_{sid}")
        if st.button("💾 Save MAIN prompt", key=f"savemain_{sid}"):
            main.visual_style = m_visual
            main.color_palette = m_color
            main.negative_essentials = m_neg
            main.global_directives = m_global
            main.respect_rules = m_respect
            save_project(project)
            st.toast("MAIN prompt saved to hijra_project.json", icon="💾")
            st.rerun()

    # ── Sequence primary prompt ───────────────────────────────────────────
    st.subheader("Sequence primary prompt")
    st.caption(
        "Shared scene-setting for all plans in this sequence. Empty by default — "
        "an empty primary_prompt means resolve_cascade() == MAIN + plan_prompt "
        "(no change to today's generation content)."
    )
    seq_primary = st.text_area("Sequence.primary_prompt", sequence.primary_prompt, height=100,
                                 key=f"seqprimary_{sid}", label_visibility="collapsed")
    if st.button("💾 Save sequence prompt", key=f"saveseq_{sid}"):
        sequence.primary_prompt = seq_primary
        save_project(project)
        st.toast(f"Sequence {sequence.id} primary_prompt saved", icon="💾")
        st.rerun()

    # ── Plan prompt ────────────────────────────────────────────────────────
    st.subheader(f"Plan `{plan.id}` prompt")
    plan_prompt_text = st.text_area("Plan.plan_prompt", plan.plan_prompt, height=160,
                                      key=f"planprompt_{sid}", label_visibility="collapsed")
    if st.button("💾 Save plan prompt", key=f"saveplan_{sid}"):
        plan.plan_prompt = plan_prompt_text
        save_project(project)
        st.toast(f"Plan {plan.id} plan_prompt saved", icon="💾")
        st.rerun()

    # ── Resolved cascade ───────────────────────────────────────────────────
    st.subheader("Resolved cascade")
    resolved = resolve_cascade(plan, sequence, main)

    with st.expander("How this prompt is built", expanded=False):
        st.caption("FINAL_PROMPT = MAIN (visual style + respect rules) "
                   "+ sequence context + this shot (+ transition cue)")
        for layer in cascade_breakdown(plan, sequence, main):
            st.markdown(f"**{layer['label']}** — _{layer['scope']}_")
            st.text(layer["content"])

    st.text_area("Final resolved prompt — this is what gets sent to the video model",
                  resolved, height=180, key=f"resolved_{sid}", disabled=True)

    locked = plan.respect_lock or row.get("respect_lock", "no") == "yes"
    compliance = check_compliance(resolved, locked, exclude_prefix=resolve_main(main))
    if compliance.ok:
        if locked:
            st.success("✅ Compliance check passed (respect_lock rules)")
    else:
        for v in compliance.violations:
            st.error(f"⚠ Compliance: {v}")

    c1, c2 = st.columns(2)
    with c1:
        if st.button("➡ Use resolved cascade as video prompt", key=f"applyresolved_{sid}",
                      use_container_width=True):
            plan.cascade_resolved = resolved
            save_project(project)
            rows_all = load_csv()
            for r in rows_all:
                if r["id"] == sid:
                    r["prompt"] = resolved
            save_csv(rows_all)
            st.toast("Applied — used as the starting prompt in the Video settings step.", icon="✅")
            st.rerun()

    with c2:
        if prompt_ai.OPENAI_AVAILABLE:
            if st.button("✨ Refine with AI", key=f"airefine_{sid}", use_container_width=True):
                with st.spinner("Calling OpenAI…"):
                    try:
                        st.session_state[f"polished_{sid}"] = prompt_ai.polish_prompt(resolved)
                    except Exception as e:
                        st.error(f"AI refine failed: {e}")
        else:
            st.caption("ℹ Set `OPENAI_KEY` in `.env` to enable AI prompt refinement (see README).")

    polished = st.session_state.get(f"polished_{sid}")
    if polished:
        st.text_area("AI-polished prompt", polished, height=160, key=f"polished_view_{sid}")
        if st.button("➡ Use AI-polished prompt as video prompt", key=f"applypolished_{sid}"):
            plan.cascade_resolved = polished
            save_project(project)
            rows_all = load_csv()
            for r in rows_all:
                if r["id"] == sid:
                    r["prompt"] = polished
            save_csv(rows_all)
            del st.session_state[f"polished_{sid}"]
            st.toast("Applied AI-polished prompt to CSV `prompt`.", icon="✅")
            st.rerun()


# ─── Tab: References ─────────────────────────────────────────────────────────

def tab_refs(row: dict, refs_idx: dict):
    ref_str = row.get("ref_urls", "").strip()

    if not ref_str:
        st.info("No references assigned. Run `python refs/build_refs.py --inject` to populate.")
        return

    ref_urls = [u.strip() for u in ref_str.split("|") if u.strip()]
    st.write(f"**{len(ref_urls)} reference assets** assigned to this scene")

    imgs, vids, unresolved = [], [], []
    for url in ref_urls:
        local = url_to_local(url, refs_idx)
        if local:
            (vids if local.suffix.lower() == ".mp4" else imgs).append((url, local))
        else:
            unresolved.append(url)

    if imgs:
        st.subheader(f"Images ({len(imgs)})")
        cols = st.columns(min(4, len(imgs)))
        for i, (url, lp) in enumerate(imgs):
            with cols[i % 4]:
                st.image(str(lp), width="stretch",
                          caption=f"{lp.parent.name}/{lp.name}")

    if vids:
        st.subheader(f"Video refs ({len(vids)})")
        for url, lp in vids:
            st.video(str(lp))
            st.caption(lp.name)

    if unresolved:
        with st.expander(f"⚠ {len(unresolved)} CDN-only refs (local file not found)"):
            for u in unresolved:
                st.code(u[:80])
            st.caption("Run `build_refs.py --prep` to download and prep locally.")


# ─── Wizard step 2: Keyframe ─────────────────────────────────────────────────

def _available_keyframes(sid: str) -> list[tuple[str, Path]]:
    kf_selected = keyframe_path(sid, ROOT)
    cands_dir = keyframe_candidates_dir(sid, ROOT)
    candidates = sorted(cands_dir.glob("*.png")) if cands_dir.exists() else []
    avail: list[tuple[str, Path]] = []
    if kf_selected.exists():
        avail.append(("✅ Selected", kf_selected))
    for i, cp in enumerate(candidates, 1):
        avail.append((f"#{i}", cp))
    return avail


def _image_pool(sid: str) -> list[tuple[str, Path]]:
    """All assignable images: refs/ subfolders + slot candidates + old-style candidates."""
    imgs: list[tuple[str, Path]] = []
    refs_root = ROOT / "refs"
    if refs_root.exists():
        for folder in sorted(refs_root.iterdir()):
            if folder.is_dir() and not folder.name.startswith("."):
                for img in sorted(folder.glob("*.jpg")) + sorted(folder.glob("*.png")) \
                           + sorted(folder.glob("*.webp")):
                    imgs.append((f"refs · {folder.name}", img))
    for slot in ("bg", "char"):
        cands = kf_slot_candidates_dir(sid, slot, ROOT)
        if cands.exists():
            for img in sorted(cands.glob("*.png")) + sorted(cands.glob("*.jpg")) \
                       + sorted(cands.glob("*.webp")):
                imgs.append((f"kf · {slot}", img))
    old_cands = keyframe_candidates_dir(sid, ROOT)
    if old_cands.exists():
        for img in sorted(old_cands.glob("*.png")):
            imgs.append(("kf · candidates", img))
    return imgs


def _slot_zone(sid: str, slot: str, title: str, api_role: str,
               current: Path | None, picking: str) -> None:
    """Render one slot drop zone. Handles Place / Clear / show image."""
    st.markdown(f"**{title}**")
    st.caption(f"`{api_role}`")
    if current and current.exists():
        st.image(str(current), use_container_width=True)
        st.caption(f"`{current.name}`")
    else:
        st.markdown(
            "<div style='border:2px dashed #555;border-radius:8px;"
            "height:140px;display:flex;align-items:center;"
            "justify-content:center;color:#888'>empty</div>",
            unsafe_allow_html=True,
        )
    if picking:
        if st.button(f"⬇ Place here", key=f"place_{slot}_{sid}",
                     use_container_width=True, type="primary"):
            p = Path(picking)
            dst_map = {"bg": keyframe_path(sid, ROOT), "char": char_kf_path(sid, ROOT)}
            if slot in dst_map:
                dst = dst_map[slot]
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, dst)
                st.session_state[f"kf_slot_{slot}_{sid}"] = str(dst)
                if slot == "bg":
                    rows_all = load_csv()
                    for r in rows_all:
                        if r["id"] == sid:
                            r["image_path"] = str(dst.relative_to(ROOT))
                    save_csv(rows_all)
            else:
                st.session_state[f"kf_slot_{slot}_{sid}"] = picking
            st.session_state[f"kf_picking_{sid}"] = ""
            st.rerun()
    else:
        if current and st.button("✕ Clear", key=f"clear_{slot}_{sid}",
                                  use_container_width=True):
            st.session_state[f"kf_slot_{slot}_{sid}"] = ""
            st.rerun()


def _step_keyframe(sid: str, row: dict, plan, sequence: Sequence):
    """
    Pick-and-place keyframe assignment:
    1. Image pool  — all refs/ images + generated candidates, small thumbnails
    2. Click image → "carrying" state
    3. Click slot  → places image into BG / CHAR / PREV slot
    4. Generate    — collapsed panels to create new candidates (added to pool)
    """
    locked = plan.respect_lock or row.get("respect_lock", "no") == "yes"
    if locked:
        st.warning("🔒 **respect_lock** — approved keyframe required before animation.")

    fal_key     = os.getenv("FAL_KEY", "")
    base_prompt = plan.cascade_resolved or row.get("prompt", "")
    negative    = row.get("negative_prompt", "")
    clean       = _strip_camera(base_prompt)

    bg_prompt = (
        clean.split(".")[0] + ". "
        "Empty scene, no people, no characters, no figures. "
        "Cinematic wide establishing shot. "
        "Dramatic natural lighting, photorealistic environment."
    )
    char_prompt = (
        clean + " "
        "Close-up cinematic portrait. "
        "Character shown from behind or as silhouette per respect rules. "
        "Dramatic lighting, photorealistic."
    )

    # ── Resolve current slot assignments ──────────────────────────────────
    _bg_file   = keyframe_path(sid, ROOT)
    _char_file = char_kf_path(sid, ROOT)
    _bg_ss     = st.session_state.get(f"kf_slot_bg_{sid}", "")
    _char_ss   = st.session_state.get(f"kf_slot_char_{sid}", "")
    bg_current: Path | None   = (Path(_bg_ss) if _bg_ss and Path(_bg_ss).exists()
                                  else (_bg_file if _bg_file.exists() else None))
    char_current: Path | None = (Path(_char_ss) if _char_ss and Path(_char_ss).exists()
                                  else (_char_file if _char_file.exists() else None))
    prev_kf = _prev_plan_keyframe(sid, sequence)
    picking = st.session_state.get(f"kf_picking_{sid}", "")

    # ── Carrying banner ────────────────────────────────────────────────────
    if picking and Path(picking).exists():
        bc1, bc2 = st.columns([1, 6])
        bc1.image(str(picking), width=80)
        bc2.info(f"**Carrying:** `{Path(picking).name}`  —  click a slot below to place it, "
                 f"or click another image to switch.")
        if bc2.button("✕ Cancel", key=f"cancel_pick_{sid}"):
            st.session_state[f"kf_picking_{sid}"] = ""
            st.rerun()
    else:
        st.caption("👇 Click any image below to pick it up, then click a slot to place it.")

    # ── 3 slot zones ──────────────────────────────────────────────────────
    z1, z2, z3 = st.columns(3)
    with z1:
        _slot_zone(sid, "bg",   "🏛 BACKGROUND / PLACE", "start_image_url",
                   bg_current,   picking)
    with z2:
        _slot_zone(sid, "char", "👤 CHARACTER & ACT",    "@Element1",
                   char_current, picking)
    with z3:
        st.markdown("**⬅ PREVIOUS PLAN FRAME**")
        st.caption("`@Element2` — visual continuity bridge")
        if prev_kf:
            st.image(str(prev_kf), use_container_width=True)
            st.caption(f"`{prev_kf.name}`")
            st.checkbox(
                "Include for transition",
                value=st.session_state.get(f"use_trans_{sid}", False),
                key=f"use_trans_{sid}",
            )
        else:
            st.markdown(
                "<div style='border:2px dashed #555;border-radius:8px;"
                "height:140px;display:flex;align-items:center;"
                "justify-content:center;color:#888'>auto — no preceding plan</div>",
                unsafe_allow_html=True,
            )

    st.divider()

    # ── Image pool ─────────────────────────────────────────────────────────
    pool = _image_pool(sid)
    if pool:
        # Group by category label
        from itertools import groupby
        pool_by_cat: dict[str, list[tuple[str, Path]]] = {}
        for label, path in pool:
            pool_by_cat.setdefault(label, []).append((label, path))

        st.markdown("#### 🖼 Image pool — click to pick, then place into a slot")
        for cat, items in pool_by_cat.items():
            with st.expander(f"**{cat}** ({len(items)} images)", expanded=True):
                n_cols = min(8, len(items))
                cols = st.columns(n_cols)
                for i, (_, img_path) in enumerate(items):
                    with cols[i % n_cols]:
                        is_picked = str(img_path) == picking
                        if is_picked:
                            st.markdown(
                                "<div style='border:3px solid #22c55e;"
                                "border-radius:6px;padding:2px'>",
                                unsafe_allow_html=True,
                            )
                        st.image(str(img_path), use_container_width=True,
                                  caption=img_path.stem[:14])
                        if is_picked:
                            st.markdown("</div>", unsafe_allow_html=True)
                        btn_lbl  = "✓ picked" if is_picked else "pick"
                        btn_type = "primary" if is_picked else "secondary"
                        if st.button(btn_lbl, key=f"pick_{sid}_{cat}_{i}",
                                     use_container_width=True, type=btn_type):
                            st.session_state[f"kf_picking_{sid}"] = (
                                "" if is_picked else str(img_path)
                            )
                            st.rerun()
    else:
        st.info("No images in pool yet — generate candidates below or add images to `refs/`.")

    st.divider()

    # ── Generate panels (collapsed by default) ────────────────────────────
    with st.expander("🎨 Generate BACKGROUND / PLACE candidates", expanded=False):
        st.caption("Empty scene, no people → feeds BG slot.")
        refs_idx     = load_refs_index()
        ref_str      = row.get("ref_urls", "").strip()
        ref_urls_all = [u.strip() for u in ref_str.split("|") if u.strip()] if ref_str else []
        bg_ref_path: Path | None = None
        if ref_urls_all:
            ref_labels = ["None"] + [
                (url_to_local(u, refs_idx).name if url_to_local(u, refs_idx) else f"CDN {i+1}")
                for i, u in enumerate(ref_urls_all)
            ]
            ref_sel = st.selectbox("Location reference image", ref_labels,
                                    key=f"bg_ref_sel_{sid}")
            if ref_sel != "None":
                ref_idx = ref_labels.index(ref_sel) - 1
                local   = url_to_local(ref_urls_all[ref_idx], refs_idx)
                if local and local.exists():
                    bg_ref_path = local
                    st.image(str(local), width=120, caption="Location ref")
        _gen_candidates_ui(sid, "bg", bg_prompt, negative, bg_ref_path, fal_key)

    with st.expander("🎨 Generate CHARACTER & ACT candidates", expanded=False):
        st.caption("Character portrait in the described action → feeds CHAR slot.")
        _gen_candidates_ui(sid, "char", char_prompt, negative, None, fal_key)


def _gen_candidates_ui(sid: str, slot: str, prompt: str, negative: str,
                        ref_image_path: Path | None, fal_key: str):
    """Compact generate UI inside an expander — no slot assignment (pool handles it)."""
    import pandas as pd

    model_keys = list(IMG_MODELS.keys())
    def_model  = "nano-banana-pro" if "nano-banana-pro" in model_keys else model_keys[0]
    c1, c2, c3, c4 = st.columns([3, 1, 1, 2])
    with c1:
        model_key = st.selectbox("Model", model_keys,
                                  index=model_keys.index(def_model),
                                  format_func=lambda k: IMG_MODELS[k]["label"],
                                  key=f"kfm_{slot}_{sid}",
                                  label_visibility="collapsed")
    with c2:
        n_cands = st.number_input("N", 1, 4, 2, key=f"nc_{slot}_{sid}",
                                   label_visibility="collapsed")
    with c3:
        spec = IMG_MODELS[model_key]
        st.caption(f"~${spec['cost'] * n_cands:.3f}")
    with c4:
        do_gen = False
        if FAL_AVAILABLE and fal_key and not fal_key.startswith("your_"):
            do_gen = st.button(f"🎨 Generate", key=f"gkf_{slot}_{sid}",
                               type="primary", use_container_width=True)
        else:
            st.error("FAL_KEY missing")

    if ref_image_path and ref_image_path.exists():
        st.caption(f"🖼 Ref: `{ref_image_path.name}`" +
                   ("" if spec.get("supports_ref_image")
                    else " ⚠ (model ignores ref — prompt only)"))

    with st.expander("📝 Prompt", expanded=False):
        st.text_area("", prompt, height=80, disabled=True, key=f"kfprompt_{slot}_{sid}")

    if do_gen:
        ref_path = (ref_image_path if ref_image_path and ref_image_path.exists()
                    and spec.get("supports_ref_image") else None)
        with st.spinner("Generating…"):
            try:
                os.environ["FAL_KEY"] = fal_key
                paths, args_sent = generate_slot_image(
                    sid, slot, prompt, model_key, negative, ref_path, int(n_cands),
                )
                if paths:
                    save_keyframe_export(sid, "", model_key, prompt, negative,
                                         int(n_cands), paths)
                st.session_state[f"kf_last_request_{slot}_{sid}"] = {
                    "endpoint": IMG_MODELS[model_key]["endpoint"], "args": args_sent,
                }
                st.toast(f"✓ {len(paths)} candidates — pick from pool above", icon="🎨")
                st.rerun()
            except Exception as e:
                st.error(f"Generation failed: {e}")

    last_req = st.session_state.get(f"kf_last_request_{slot}_{sid}")
    if last_req:
        with st.expander("📤 Last API request", expanded=False):
            st.markdown(f"**Endpoint:** `{last_req['endpoint']}`")
            st.json(last_req["args"])


def _keyframe_selection_state(sid: str, avail_kfs: list[tuple[str, Path]]) -> tuple[Path | None, list[Path]]:
    """Read keyframe checkbox state (default: unchecked) without rendering anything."""
    checked = [path for j, (_, path) in enumerate(avail_kfs)
               if st.session_state.get(f"kfcheck_{sid}_{j}", False)]
    if not checked:
        return None, []
    return checked[0], checked[1:]


def _ref_selection_state(sid: str, ref_urls_all: list[str], max_refs: int) -> list[str]:
    """Read reference checkbox state (default: unchecked) without rendering anything."""
    selected = [u for i, u in enumerate(ref_urls_all)
                if st.session_state.get(f"refsel_{sid}_{i}", False)]
    return selected[:max_refs]


# ─── Wizard step 3: Video settings ───────────────────────────────────────────

def _step_video_settings(sid: str, row: dict, plan, main, locked: bool):
    model_keys = list(VIDEO_MODELS.keys())
    plan_model = row.get("model", "kling-fast")
    if plan_model not in VIDEO_MODELS:
        plan_model = model_keys[0]
    refs_idx = load_refs_index()

    # ── Model comparison table ────────────────────────────────────────────
    with st.expander("📊 Model comparison — click to pick", expanded=False):
        import pandas as pd
        tbl = []
        for k, v in VIDEO_MODELS.items():
            ref_style = v.get("ref_style") or "—"
            audio = f"${v['audio_cost_per_sec']:.3f}/s" if v["audio_cost_per_sec"] else "—"
            tbl.append({
                "Key": k,
                "Model": v["label"].split("(")[0].strip(),
                "$/s": f"${v['cost_per_sec']:.4f}",
                "$/8s": f"${v['cost_per_sec']*8:.3f}",
                "$/10s": f"${v['cost_per_sec']*10:.3f}",
                "Max s": v["max_duration"],
                "Refs": f"✓ {v['max_refs']} ({ref_style})" if v["supports_refs"] else "—",
                "Neg": "✓" if v["supports_negative"] else "—",
                "End frame": "✓" if v["supports_end_frame"] else "—",
                "Audio": audio,
            })
        st.dataframe(pd.DataFrame(tbl), use_container_width=True, hide_index=True)

    # ── Model + Duration ──────────────────────────────────────────────────
    st.subheader("Model & duration")

    # Seed session state from plan on first visit; preserve user choice across steps.
    if f"vm_{sid}" not in st.session_state:
        st.session_state[f"vm_{sid}"] = plan_model

    c1, c2 = st.columns(2)
    with c1:
        model_key = st.selectbox(
            "Model",
            model_keys,
            format_func=lambda k: VIDEO_MODELS[k]["label"],
            key=f"vm_{sid}",
        )
    supports_refs = VIDEO_MODELS[model_key]["supports_refs"]
    with c2:
        max_dur = VIDEO_MODELS[model_key]["max_duration"]
        plan_dur = min(int(row.get("duration", 8)), max_dur)
        if f"vd_{sid}" not in st.session_state:
            st.session_state[f"vd_{sid}"] = plan_dur
        # Clamp stored value when user switches to a model with lower max_dur
        if st.session_state.get(f"vd_{sid}", plan_dur) > max_dur:
            st.session_state[f"vd_{sid}"] = max_dur
        duration = st.slider("Duration (s)", 4, max_dur, key=f"vd_{sid}")

    cost_est = round(VIDEO_MODELS[model_key]["cost_per_sec"] * duration, 3)
    ref_note = ""
    if supports_refs:
        cost_per_ref = VIDEO_MODELS[model_key].get("cost_per_ref", 0.0)
        ref_style_lbl = {"image_urls": "image_urls", "elements": "elements (@Element1)"}.get(
            VIDEO_MODELS[model_key].get("ref_style", ""), "")
        ref_note = (
            f"  ·  refs: **+${cost_per_ref:.2f}/file** (included in base rate)"
            f"  ·  style: `{ref_style_lbl}`"
        )
    st.caption(f"Estimated cost: **${cost_est:.3f}**{ref_note}")

    # Save model + duration back to plan/CSV so next visit remembers the choice
    if model_key != plan_model or duration != int(row.get("duration", 8)):
        if st.button("💾 Save model + duration as plan default", key=f"save_model_{sid}"):
            rows_all = load_csv()
            for r in rows_all:
                if r["id"] == sid:
                    r["model"] = model_key
                    r["duration"] = duration
            save_csv(rows_all)
            _proj = load_project()
            if _proj:
                for _seq in _proj.sequences:
                    for _p in _seq.plans:
                        if _p.id == sid:
                            _p.model = model_key
                            _p.duration = duration
                save_project(_proj)
            st.toast(f"Plan {sid}: model={model_key}, duration={duration}s saved.", icon="💾")
            st.rerun()

    # ── Prompt ────────────────────────────────────────────────────────────
    st.subheader("Prompt")
    default_prompt = plan.cascade_resolved or row.get("prompt", "")
    base_prompt = st.text_area(
        "Base prompt (camera instructions will be replaced by Motion below; "
        "defaults to the resolved cascade prompt from the Prompt step)",
        default_prompt, height=160, key=f"vp_{sid}",
    )
    st.text_area("Negative prompt", row.get("negative_prompt", ""),
                  height=70, key=f"vn_{sid}")

    # ── Motion ───────────────────────────────────────────────────────────
    st.subheader("Motion")
    preset_labels = [mp[0] for mp in MOTION_PRESETS]
    chosen_preset = st.selectbox(
        "Camera motion preset",
        preset_labels,
        key=f"mpreset_{sid}",
        label_visibility="collapsed",
    )
    preset_text = next((mp[1] for mp in MOTION_PRESETS if mp[0] == chosen_preset), "")

    if preset_text is None:
        # "Custom…" option — free text
        motion_text = st.text_input(
            "Custom camera instruction",
            placeholder="Camera: slow pan across the valley…",
            key=f"motion_custom_{sid}",
        )
    else:
        # Editable field pre-filled with preset; key includes preset name so it
        # resets to the preset default whenever the user picks a different preset.
        safe_key = chosen_preset.replace(" ", "_").replace("→", "").replace("—", "")[:24]
        motion_text = st.text_input(
            "Motion instruction (editable)",
            value=preset_text,
            key=f"mt_{sid}_{safe_key}",
            label_visibility="collapsed",
        )

    # Build final prompt: strip any existing Camera: line, then append motion
    base_prompt = base_prompt or ""
    final_prompt = re.sub(r"Camera:\s*[^.!?]+[.!?]?", "",
                           base_prompt, flags=re.IGNORECASE).strip()
    if not final_prompt.endswith("."):
        final_prompt += "."
    if motion_text.strip():
        final_prompt = f"{final_prompt} {motion_text.strip()}"

    # Final prompt is consumed by the Review & generate step — persist it.
    st.session_state[f"final_prompt_{sid}"] = final_prompt
    with st.expander("Preview final prompt"):
        st.text(final_prompt)

    # Deterministic compliance gate (pipeline/compliance.py) — quick badge
    # here; the full violation list (if any) is shown in Review & generate.
    compliance = check_compliance(final_prompt, locked, exclude_prefix=resolve_main(main))
    if compliance.ok:
        st.caption("✓ Compliance OK")
    else:
        st.caption(f"⚠ {len(compliance.violations)} compliance issue(s) — details in Review & generate")

    # ── Keyframe picker (multi-select) ───────────────────────────────────
    st.subheader("Keyframes for this generation")

    avail_kfs = _available_keyframes(sid)

    if locked and not avail_kfs:
        st.error("🔒 This plan requires a keyframe. Go back to the **Keyframe** step to generate one.")

    keyframe_for_gen: Path | None = None
    extra_kf_paths:   list[Path]  = []

    if not avail_kfs:
        st.caption("No keyframes yet — go back to the **Keyframe** step, or continue for text-to-video.")
    else:
        if supports_refs:
            st.caption(
                "✓ Check all frames you like — "
                "**first checked** = starting frame, "
                "**extra checked** = style references fed to Seedance 2.0."
            )
        else:
            st.caption("**First checked** = starting frame (extras ignored for non-ref models).")

        # Thumbnail grid — checkboxes, all default ON
        n_cols = min(5, len(avail_kfs))
        cols   = st.columns(n_cols)
        checked_kfs: list[Path] = []

        for j, (lbl, path) in enumerate(avail_kfs):
            with cols[j % n_cols]:
                st.image(str(path), width="stretch")
                if st.checkbox(lbl, value=False, key=f"kfcheck_{sid}_{j}"):
                    checked_kfs.append(path)

        if checked_kfs:
            keyframe_for_gen = checked_kfs[0]
            extra_kf_paths   = checked_kfs[1:]
            slots_used       = 1 + len(extra_kf_paths)
            msg = f"Starting frame: `{keyframe_for_gen.name}`"
            if extra_kf_paths:
                msg += f" + {len(extra_kf_paths)} extra keyframe(s) as style refs"
            st.caption(msg)
        else:
            if locked:
                st.error("🔒 Select at least one keyframe for this locked scene.")
            st.caption("Nothing checked → text-to-video mode.")

    # ── Reference images ─────────────────────────────────────────────────
    st.subheader("Reference images")

    ref_str      = row.get("ref_urls", "").strip()
    ref_urls_all = [u.strip() for u in ref_str.split("|") if u.strip()] if ref_str else []

    selected_ref_urls: list[str] = []

    if not supports_refs:
        ref_models = [k for k, v in VIDEO_MODELS.items() if v["supports_refs"]]
        st.caption(
            f"ℹ Current model (`{model_key}`) does not support reference images. "
            f"Switch to: {', '.join(f'`{k}`' for k in ref_models)}."
        )
    elif not ref_urls_all:
        st.caption("No refs assigned to this scene. Run `build_refs.py --inject` to populate.")
    else:
        # Slot budget: KF=slot 0, extra KFs=slots 1..n, CDN refs fill the rest
        # (hard-capped at 2 — more refs slow down generation with little
        # quality benefit for this model).
        slots_used = (1 if keyframe_for_gen else 0) + len(extra_kf_paths)
        max_refs   = min(2, max(0, 9 - slots_used))
        st.caption(
            f"{len(ref_urls_all)} refs available — "
            f"check the ones to include (max **{max_refs}** with current keyframe setting)"
        )

        n_cols = min(4, len(ref_urls_all))
        grid_cols = st.columns(n_cols)

        for i, url in enumerate(ref_urls_all):
            local = url_to_local(url, refs_idx)
            with grid_cols[i % n_cols]:
                if local and local.exists():
                    st.image(str(local), width="stretch",
                              caption=local.parent.name)
                else:
                    st.caption(f"Ref {i + 1}\n(CDN only)")
                checked = st.checkbox(
                    "Include",
                    value=False,
                    key=f"refsel_{sid}_{i}",
                    label_visibility="collapsed",
                )
                if checked:
                    selected_ref_urls.append(url)

        n_sel = len(selected_ref_urls)
        if n_sel > max_refs:
            st.warning(f"⚠ {n_sel} selected but max is {max_refs} — first {max_refs} will be used.")
            selected_ref_urls = selected_ref_urls[:max_refs]
        else:
            st.caption(f"**{n_sel}** of {len(ref_urls_all)} refs selected")

    if locked:
        st.warning("🔒 **respect_lock** — a keyframe is required before this scene can be animated.")

    st.caption("Continue to **Review & generate** to confirm everything before the API call.")


# ─── Wizard step 4: Review & generate ──────────────────────────────────────

def _step_review_generate(sid: str, row: dict, plan, sequence: Sequence, main, locked: bool):
    refs_idx = load_refs_index()

    model_key = st.session_state.get(f"vm_{sid}", row.get("model", "kling-fast"))
    if model_key not in VIDEO_MODELS:
        model_key = "kling-fast"
    duration = st.session_state.get(f"vd_{sid}", min(int(row.get("duration", 8)), 10))
    final_prompt = st.session_state.get(f"final_prompt_{sid}") or resolve_cascade(plan, sequence, main)
    negative = st.session_state.get(f"vn_{sid}", row.get("negative_prompt", ""))
    supports_refs = VIDEO_MODELS[model_key]["supports_refs"]

    # ── Summary ──────────────────────────────────────────────────────────
    st.subheader("Summary")
    c1, c2, c3 = st.columns(3)
    c1.metric("Model", VIDEO_MODELS[model_key]["label"].split("(")[0].strip())
    c2.metric("Duration", f"{duration}s")
    cost_est = round(VIDEO_MODELS[model_key]["cost_per_sec"] * duration, 3)
    c3.metric("Est. cost", f"${cost_est:.3f}")
    if VIDEO_MODELS[model_key]["supports_refs"]:
        cost_per_ref = VIDEO_MODELS[model_key].get("cost_per_ref", 0.0)
        ref_style_lbl = {"image_urls": "image_urls", "elements": "elements"}.get(
            VIDEO_MODELS[model_key].get("ref_style", ""), "")
        st.caption(
            f"Ref images: **+${cost_per_ref:.2f}/file** (included in base rate)  "
            f"·  API style: `{ref_style_lbl}`  "
            f"·  max refs: {VIDEO_MODELS[model_key]['max_refs']}"
        )

    seq_bits = [f"{sequence.plan_count} plan(s)"]
    if sequence.location:
        seq_bits.append(f"📍 {sequence.location}")
    if sequence.characters_present:
        seq_bits.append(f"👤 {', '.join(sequence.characters_present)}")
    st.caption(f"Sequence `{sequence.id}`  ·  " + "  ·  ".join(seq_bits))

    # ── Final prompt ─────────────────────────────────────────────────────
    st.subheader("Final prompt")
    st.text_area("This exact text will be sent to the video model",
                  final_prompt, height=160, key=f"reviewprompt_{sid}", disabled=True)
    if negative.strip():
        st.caption(f"Negative prompt: {negative}")

    compliance = check_compliance(final_prompt, locked, exclude_prefix=resolve_main(main))
    if compliance.ok:
        st.success("✅ Compliance check passed")
    else:
        for v in compliance.violations:
            st.error(f"⚠ {v}")

    # ── 3-slot keyframe system ────────────────────────────────────────────────
    # Read slots from session state (set by _step_keyframe) falling back to files
    _bg_kf_file   = keyframe_path(sid, ROOT)
    _char_kf_file = char_kf_path(sid, ROOT)
    bg_kf: Path | None = (
        st.session_state.get(f"kf_slot_bg_{sid}")
        or (_bg_kf_file if _bg_kf_file.exists() else None)
    )
    char_kf: Path | None = (
        st.session_state.get(f"kf_slot_char_{sid}")
        or (_char_kf_file if _char_kf_file.exists() else None)
    )
    prev_kf = _prev_plan_keyframe(sid, sequence) if supports_refs else None

    st.subheader("Keyframe slots")
    slot_col1, slot_col2, slot_col3 = st.columns(3)

    with slot_col1:
        st.markdown("**BG / Place** *(start_image_url)*")
        if bg_kf and bg_kf.exists():
            st.image(str(bg_kf), use_container_width=True)
            st.caption(f"`{bg_kf.name}`")
        else:
            if locked:
                st.error("🔒 Required — go back to **Keyframe** step.")
            else:
                st.caption("None → text-to-video mode.")

    with slot_col2:
        st.markdown("**Character & Act** *(@Element1)*")
        if char_kf and char_kf.exists():
            st.image(str(char_kf), use_container_width=True)
            st.caption(f"`{char_kf.name}`")
        else:
            st.caption("None — go back to **Keyframe** to generate character portrait.")

    with slot_col3:
        st.markdown("**Prev Plan Frame** *(@Element2)*")
        if prev_kf:
            st.image(str(prev_kf), use_container_width=True)
            use_transition = st.checkbox(
                "Include for transition",
                value=st.session_state.get(f"use_trans_{sid}", False),
                key=f"use_trans_{sid}",
            )
            if use_transition:
                st.caption("Will be sent as @Element2 — model bridges from this frame.")
            else:
                st.caption("Disabled — check to enable visual continuity bridging.")
        else:
            use_transition = False
            st.caption("No previous plan keyframe found.")

    # ── Reference images (from Video settings checkboxes) ────────────────────
    ref_str = row.get("ref_urls", "").strip()
    ref_urls_all = [u.strip() for u in ref_str.split("|") if u.strip()] if ref_str else []
    slots_used = (1 if bg_kf else 0) + (1 if char_kf else 0) + (1 if use_transition else 0)
    max_refs = min(2, max(0, 9 - slots_used))
    selected_ref_urls = _ref_selection_state(sid, ref_urls_all, max_refs) if supports_refs else []

    if supports_refs and selected_ref_urls:
        st.subheader("Reference images")
        n_cols = min(4, len(selected_ref_urls))
        grid_cols = st.columns(n_cols)
        for i, url in enumerate(selected_ref_urls):
            local = url_to_local(url, refs_idx)
            with grid_cols[i % n_cols]:
                if local and local.exists():
                    st.image(str(local), use_container_width=True, caption=local.parent.name)
                else:
                    st.caption(f"Ref {i + 1} (CDN only)")

    ref_style = VIDEO_MODELS[model_key].get("ref_style")
    kf_param  = VIDEO_MODELS[model_key].get("keyframe_param", "image_url")
    mode_preview = (
        "ref" if (supports_refs and (char_kf or use_transition or selected_ref_urls)) else
        "i2v" if bg_kf else
        "t2v"
    )
    st.caption(
        f"Will call: **{mode_preview}**  |  "
        f"bg frame: {'✓' if bg_kf else '—'}  |  "
        f"char ref (@Elem1): {'✓' if char_kf else '—'}  |  "
        f"transition (@Elem2): {'✓' if use_transition else '—'}  |  "
        f"CDN refs: {len(selected_ref_urls)}"
    )

    # ── Request overview ──────────────────────────────────────────────────
    with st.expander("🔍 API request preview", expanded=False):
        # Mirrors generate_video() ref ordering: char first (@Elem1), transition second (@Elem2), CDN refs
        CHAR_PLACEHOLDER  = "<char_kf_portrait>"
        TRANS_PLACEHOLDER = "<transition_kf_prev_plan>"
        effective_refs_preview: list[str] = []
        if supports_refs:
            if char_kf:
                effective_refs_preview.append(CHAR_PLACEHOLDER)
            if use_transition:
                effective_refs_preview.append(TRANS_PLACEHOLDER)
            effective_refs_preview.extend(selected_ref_urls)
        kf_placeholder = "<bg_kf_url>" if bg_kf else None
        char_ph = CHAR_PLACEHOLDER if char_kf else None
        trans_ph = TRANS_PLACEHOLDER if use_transition else None
        annotation_preview = _ref_annotation(
            ref_style or "",
            kf_placeholder,
            effective_refs_preview,
            char_ph,
            trans_ph,
        )
        if ref_style == "image_urls" and effective_refs_preview:
            ep = VIDEO_MODELS[model_key]["endpoint_ref"]
            preview_args = {
                "prompt": final_prompt + annotation_preview,
                "duration": VIDEO_MODELS[model_key]["duration_type"](duration),
                "image_urls": (
                    ([kf_placeholder] + effective_refs_preview)[:9]
                    if bg_kf else effective_refs_preview[:9]
                ),
                "resolution": "720p",
                "aspect_ratio": "16:9",
                "generate_audio": False,
            }
        elif ref_style == "elements" and effective_refs_preview:
            ep = VIDEO_MODELS[model_key]["endpoint_ref"] or VIDEO_MODELS[model_key]["endpoint_i2v"]
            clipped = effective_refs_preview[:VIDEO_MODELS[model_key]["max_refs"]]
            annotation_preview = _ref_annotation(ref_style, kf_placeholder, clipped,
                                                  char_ph, trans_ph)
            preview_args = {
                "prompt": final_prompt + annotation_preview,
                "duration": VIDEO_MODELS[model_key]["duration_type"](duration),
                "generate_audio": False,
                "elements": [{"reference_image_urls": clipped}],
            }
            if bg_kf:
                preview_args[kf_param] = kf_placeholder
        elif bg_kf:
            ep = VIDEO_MODELS[model_key]["endpoint_i2v"]
            preview_args = {
                "prompt": final_prompt,
                "duration": VIDEO_MODELS[model_key]["duration_type"](duration),
                kf_param: kf_placeholder,
            }
        else:
            ep = VIDEO_MODELS[model_key]["endpoint_t2v"]
            preview_args = {
                "prompt": final_prompt,
                "duration": VIDEO_MODELS[model_key]["duration_type"](duration),
            }
        if negative and VIDEO_MODELS[model_key]["supports_negative"]:
            preview_args["negative_prompt"] = negative
        if VIDEO_MODELS[model_key].get("extra_args"):
            preview_args.update(VIDEO_MODELS[model_key]["extra_args"])

        st.markdown(f"**Endpoint:** `{ep}`")
        st.json(preview_args)

    # ── Generate ─────────────────────────────────────────────────────────
    st.divider()

    fal_key = os.getenv("FAL_KEY", "")
    if not FAL_AVAILABLE:
        st.error("fal_client not installed. Activate venv.")
        return
    if not fal_key or fal_key.startswith("your_"):
        st.error("FAL_KEY not configured in .env")
        return

    disable_gen = (locked and bg_kf is None) or not compliance.ok
    if disable_gen and locked and bg_kf is None:
        st.warning("🔒 Generate is disabled until a BG keyframe is assigned for this respect_lock scene.")
    elif disable_gen:
        st.warning("⚠ Generate is disabled until the compliance issues above are resolved.")

    if st.button("🚀 Generate video", type="primary",
                  use_container_width=True, key=f"gv_{sid}", disabled=disable_gen):
        os.environ["FAL_KEY"] = fal_key
        label = VIDEO_MODELS[model_key]["label"].split("(")[0].strip()
        with st.spinner(f"Generating {duration}s clip with {label}…  (1–3 min)"):
            try:
                record = generate_video(
                    scene_row=row,
                    model_key=model_key,
                    duration=duration,
                    prompt=final_prompt,
                    negative=negative,
                    keyframe_path=bg_kf,
                    extra_keyframe_paths=[],
                    ref_urls=selected_ref_urls,
                    char_kf_path=char_kf,
                    transition_kf_path=prev_kf if use_transition else None,
                )
                st.toast(
                    f"✓ Generation done — {record['elapsed_s']}s  —  ${record['cost_usd']:.3f}  "
                    f"→ `{Path(record['output_path']).name}`",
                    icon="🎬",
                )
                st.rerun()
            except Exception as e:
                st.error(f"Generation failed: {e}")


def _autosave_prompt_step(sid: str, project: Project, main, sequence: Sequence, plan) -> None:
    """
    Persist any unsaved edits made on the Prompt step (MAIN / sequence /
    plan prompt text areas) before navigating to another step — previously
    these were only written to hijra_project.json by their own explicit
    "💾 Save" button, so edits left unsaved were silently lost on Next/Back.
    """
    changed = False
    for attr, key in (
        ("visual_style", f"main_vs_{sid}"),
        ("color_palette", f"main_cp_{sid}"),
        ("negative_essentials", f"main_neg_{sid}"),
        ("global_directives", f"main_gd_{sid}"),
        ("respect_rules", f"main_rr_{sid}"),
    ):
        val = st.session_state.get(key)
        if val is not None and val != getattr(main, attr):
            setattr(main, attr, val)
            changed = True

    seq_val = st.session_state.get(f"seqprimary_{sid}")
    if seq_val is not None and seq_val != sequence.primary_prompt:
        sequence.primary_prompt = seq_val
        changed = True

    plan_val = st.session_state.get(f"planprompt_{sid}")
    if plan_val is not None and plan_val != plan.plan_prompt:
        plan.plan_prompt = plan_val
        changed = True

    if changed:
        save_project(project)
        st.toast("Auto-saved prompt edits", icon="💾")


# ─── Tab: Plan — wizard dispatcher ──────────────────────────────────────────

def tab_plan(row: dict, project: Project | None):
    sid = row["id"]

    if project is None:
        st.error("`hijra_project.json` not found — run `python migrate_csv_to_json.py` first.")
        return

    sequence, plan = None, None
    for seq in project.sequences:
        for p in seq.plans:
            if p.id == sid:
                sequence, plan = seq, p
                break
        if plan:
            break

    if plan is None or sequence is None:
        st.error(f"Plan {sid} not found in hijra_project.json — re-run `python migrate_csv_to_json.py`.")
        return

    main = project.main_prompt
    locked = plan.respect_lock or row.get("respect_lock", "no") == "yes"

    _render_sequence_header(sid, row, project, sequence, plan)
    st.divider()

    step_key = f"wizard_step_{sid}"
    step = st.session_state.get(step_key, 1)

    nav_cols = st.columns(len(WIZARD_STEPS))
    for i, (c, label) in enumerate(zip(nav_cols, WIZARD_STEPS), start=1):
        with c:
            if i < step:
                st.markdown(f"<div style='text-align:center;color:#888'>✅ {label}</div>",
                             unsafe_allow_html=True)
            elif i == step:
                st.markdown(f"<div style='text-align:center;font-weight:bold'>▶ {label}</div>",
                             unsafe_allow_html=True)
            else:
                st.markdown(f"<div style='text-align:center;color:#bbb'>{label}</div>",
                             unsafe_allow_html=True)

    st.divider()

    if step == 1:
        _step_prompt(sid, row, project, sequence, plan, main)
    elif step == 2:
        _step_keyframe(sid, row, plan, sequence)
    elif step == 3:
        _step_video_settings(sid, row, plan, main, locked)
    else:
        _step_review_generate(sid, row, plan, sequence, main, locked)

    st.divider()
    back_col, _, next_col = st.columns([1, 2, 1])
    with back_col:
        if step > 1 and st.button("⬅ Back", key=f"wizback_{sid}", use_container_width=True):
            st.session_state[step_key] = step - 1  # set BEFORE any side effects
            # autosave only when returning to prompt step so edits aren't lost
            if step == 2:
                _autosave_prompt_step(sid, project, main, sequence, plan)
            st.rerun()
    with next_col:
        if step < len(WIZARD_STEPS) and st.button("Next ➡", key=f"wiznext_{sid}",
                                                     type="primary", use_container_width=True):
            st.session_state[step_key] = step + 1  # set BEFORE any side effects
            # autosave only when leaving the prompt step (step 1 is the only editable one)
            if step == 1:
                _autosave_prompt_step(sid, project, main, sequence, plan)
            st.rerun()


# ─── Tab: Results ────────────────────────────────────────────────────────────

def tab_results(row: dict):
    sid = row["id"]
    records = get_clip_records(sid)

    approved_clip_path = approved_path(sid, ROOT)
    if approved_clip_path.exists():
        st.success("✅ **Approved clip**")
        st.video(str(approved_clip_path))
        st.caption(str(approved_clip_path.relative_to(ROOT)))
        st.divider()

    if not records:
        st.info("No generated clips yet — use the Generate tab.")
        return

    st.subheader(f"All generations for scene {sid}  ({len(records)})")

    for i, rec in enumerate(records):
        clip_path = Path(rec["output_path"])
        badge = "✅ " if rec.get("approved") else ""
        header = (
            f"{badge}{clip_path.name}   "
            f"{rec.get('model_key','')} | {rec.get('mode','')} | "
            f"{rec['duration_s']}s | ${rec['cost_usd']:.3f}"
        )
        with st.expander(header, expanded=(i == 0)):
            if clip_path.exists():
                st.video(str(clip_path))
            else:
                st.warning(f"File not found: `{clip_path}`")

            c1, c2 = st.columns(2)
            with c1:
                st.markdown(f"**Model:** {rec.get('model_label','')}")
                st.markdown(f"**Mode:** `{rec.get('mode','?')}`")
                st.markdown(f"**Duration:** {rec.get('duration_s','?')}s")
                st.markdown(f"**Cost:** ${rec.get('cost_usd', 0):.3f}")
                st.markdown(f"**Generated:** {rec.get('generated_at','?')[:16]}")
                st.markdown(f"**Elapsed:** {rec.get('elapsed_s','?')}s")
            with c2:
                refs = rec.get("ref_urls", [])
                st.markdown(f"**Refs used:** {len(refs)}")
                kf = rec.get("keyframe_path", "")
                st.markdown(f"**Keyframe:** `{Path(kf).name if kf else 'none'}`")
                st.markdown(f"**Endpoint:** `{rec.get('endpoint','')}`")
                st.code(str(clip_path), language=None)

            with st.expander("Prompt used"):
                st.text(rec.get("prompt", ""))

            if rec.get("args_sent"):
                with st.expander("📤 API request sent"):
                    st.markdown(f"**Endpoint:** `{rec.get('endpoint', '')}`")
                    st.json(rec["args_sent"])

            # Notes field (auto-save on change)
            notes_key = f"notes_{sid}_{i}"
            new_notes = st.text_input("Notes", value=rec.get("notes", ""),
                                        placeholder="Add notes…",
                                        key=notes_key,
                                        label_visibility="collapsed")
            if new_notes != rec.get("notes", ""):
                rec["notes"] = new_notes
                save_metadata(rec)

            # Actions
            ac1, ac2 = st.columns(2)
            with ac1:
                if not rec.get("approved") and clip_path.exists():
                    if st.button("✅ Approve this clip", key=f"ap_{sid}_{i}",
                                  use_container_width=True, type="primary"):
                        approve_clip(rec)
                        st.toast(f"Approved → approved/{sid}.mp4", icon="✅")
                        st.rerun()
            with ac2:
                if clip_path.exists():
                    with open(clip_path, "rb") as f:
                        st.download_button(
                            "⬇ Download", f.read(),
                            file_name=clip_path.name, mime="video/mp4",
                            key=f"dl_{sid}_{i}", use_container_width=True,
                        )


# ─── Tab: Export to DaVinci Resolve ─────────────────────────────────────────

def tab_export(all_rows: list[dict], project: Project | None):
    try:
        from resolve_export import generate_edl, generate_fcpxml, generate_manifest
    except ImportError as e:
        st.error(f"resolve_export.py not found: {e}")
        return

    st.subheader("Approved clips for DaVinci Resolve export")

    approved_clips = []
    for row in all_rows:
        sid = row["id"]
        ap = approved_path(sid, ROOT)
        if ap.exists():
            records = get_clip_records(sid)
            # Find the approved record; fall back to the newest record or CSV values
            meta = next((r for r in records if r.get("approved")), records[0] if records else {})
            approved_clips.append({
                "scene_id": sid,
                "scene_ar": row.get("scene_ar", ""),
                "clip_path": str(ap.resolve()),
                "duration_s": int(meta.get("duration_s", row.get("duration", 8))),
                "model": meta.get("model_key", row.get("model", "")),
                "prompt": meta.get("prompt", row.get("prompt", ""))[:120],
                "notes": meta.get("notes", ""),
                "cost_usd": float(meta.get("cost_usd", 0)),
            })

    if not approved_clips:
        st.info("No approved clips yet. Approve clips in the **Results** tab first.")
        return

    total_dur  = sum(c["duration_s"] for c in approved_clips)
    total_cost = sum(c["cost_usd"] for c in approved_clips)

    st.metric("Approved clips", len(approved_clips))
    st.metric("Total duration", f"{total_dur}s  ({total_dur//60}m {total_dur%60}s)")
    st.metric("Total cost", f"${total_cost:.2f}")

    import pandas as pd
    df = pd.DataFrame([{
        "Scene": c["scene_id"],
        "Arabic (short)": c["scene_ar"][:28],
        "Dur": f"{c['duration_s']}s",
        "Model": c["model"],
        "Cost": f"${c['cost_usd']:.3f}",
        "Notes": c["notes"][:30],
    } for c in approved_clips])
    st.dataframe(df, use_container_width=True, hide_index=True)

    st.divider()
    st.subheader("Export options")

    c1, c2 = st.columns(2)
    with c1:
        fps = st.selectbox("Timeline FPS", [25, 24, 30], index=0)
    with c2:
        res = st.selectbox("Resolution", ["1280x720", "1920x1080"], index=0)

    w, h = map(int, res.split("x"))
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")

    b1, b2, b3 = st.columns(3)

    with b1:
        if st.button("📄 Export EDL", use_container_width=True):
            out = EXPORTS / f"hijra_{ts}.edl"
            generate_edl(approved_clips, str(out), fps=fps)
            st.success(f"EDL → {out.name}")
            with open(out) as f:
                st.download_button("⬇ Download EDL", f.read(),
                                    file_name=out.name, mime="text/plain",
                                    key="dl_edl")

    with b2:
        if st.button("🎞 Export FCPXML", use_container_width=True):
            out = EXPORTS / f"hijra_{ts}.fcpxml"
            generate_fcpxml(approved_clips, str(out), fps=fps, width=w, height=h)
            st.success(f"FCPXML → {out.name}")
            with open(out) as f:
                st.download_button("⬇ Download FCPXML", f.read(),
                                    file_name=out.name, mime="application/xml",
                                    key="dl_fcpxml")

    with b3:
        if st.button("📋 Export manifest JSON", use_container_width=True):
            out = EXPORTS / f"hijra_{ts}_manifest.json"
            generate_manifest(approved_clips, str(out))
            st.success(f"Manifest → {out.name}")
            with open(out) as f:
                st.download_button("⬇ Download JSON", f.read(),
                                    file_name=out.name, mime="application/json",
                                    key="dl_manifest")

    st.divider()
    st.subheader("Export by sequence (grouped folders + metadata)")
    st.caption(
        "Mirrors the Sequence → Plan structure from `hijra_project.json` on disk: "
        "`exports/sequences/<seq_id>/<plan_id>.mp4` + `<plan_id>.json` (generation "
        "metadata) + `sequence.json` (resolved prompts, plan status)."
    )
    if project is None:
        st.info("`hijra_project.json` not found — run `./run.sh migrate` first.")
    else:
        n_seq_ready = sum(
            1 for seq in project.sequences
            if any(approved_path(p.id, ROOT).exists() for p in seq.plans)
        )
        st.caption(f"{n_seq_ready}/{len(project.sequences)} sequences have at least one approved clip.")
        if st.button("📦 Export approved clips grouped by sequence", use_container_width=True):
            n = export_by_sequence(project, all_rows)
            if n:
                st.success(f"Exported {n} sequence(s) → `{SEQ_EXPORTS.relative_to(ROOT)}/`")
            else:
                st.warning("No approved clips found to export.")

    st.divider()
    st.subheader("DaVinci Resolve import instructions")
    st.markdown("""
1. **Open DaVinci Resolve** → File → Import → Timeline…
2. Select the `.fcpxml` file (richer metadata) or `.edl` (simpler, fallback).
3. DaVinci will create an **offline timeline** — clips show as "Media Offline" until relinking.
4. **Relink media:** Right-click any offline clip → Force Conform / Reconform from Bin.
   All clips are in `approved/` — point DaVinci at that folder.
5. Add your **narration audio** and **music** on new tracks.
6. Color grade, then **Deliver** → H.264 / H.265 for YouTube.

> The manifest JSON contains the full generation log (prompt, model, cost, refs used)
> for every approved clip — keep it alongside the project for traceability.
""")


# ─── Tab: Manage (create/edit sequences & plans) ─────────────────────────────

def _next_plan_id(sequence: Sequence) -> str:
    return f"{sequence.id}P{sequence.plan_count + 1:03d}"


def _next_sequence_id(project: Project) -> str:
    return f"S{len(project.sequences) + 1:03d}"


def _csv_row_for_plan(plan: PlanPrompt, sequence: Sequence, main) -> dict:
    return {
        "id": plan.id,
        "scene_ar": plan.scene_ar,
        "image_path": plan.image_path,
        "ref_urls": "|".join(plan.ref_urls),
        "prompt": resolve_cascade(plan, sequence, main),
        "negative_prompt": plan.negative_prompt,
        "model": plan.model,
        "duration": plan.duration,
        "priority": plan.priority,
        "respect_lock": "yes" if plan.respect_lock else "no",
        "tier": plan.tier,
        "notes": plan.notes,
    }


def _sync_plan_metadata_to_csv(rows: list[dict], plan: PlanPrompt) -> None:
    """Push a plan's metadata fields (not `prompt`) into its existing CSV row."""
    for r in rows:
        if r["id"] == plan.id:
            r["scene_ar"] = plan.scene_ar
            r["tier"] = plan.tier
            r["priority"] = plan.priority
            r["duration"] = plan.duration
            r["model"] = plan.model
            r["respect_lock"] = "yes" if plan.respect_lock else "no"
            r["notes"] = plan.notes
            return


def _remove_csv_row(rows: list[dict], plan_id: str) -> None:
    rows[:] = [r for r in rows if r["id"] != plan_id]


def tab_manage(project: Project | None, all_rows: list[dict]):
    if project is None:
        st.error("`hijra_project.json` not found — run `python migrate_csv_to_json.py` first.")
        return

    main = project.main_prompt

    st.caption(
        "Create and edit **sequences** (narrative beats) and **plans** (individual shots). "
        "Saving writes to `hijra_project.json`; new or edited plans also sync to "
        "`prompts/hijra_prompts.csv` so the rest of the dashboard (sidebar, wizard, keyframes, "
        "video generation) picks them up immediately."
    )

    # ── New sequence ─────────────────────────────────────────────────────────
    with st.expander("➕ New sequence"):
        new_seq_id = _next_sequence_id(project)
        st.caption(f"Will be assigned id `{new_seq_id}`")
        with st.form("new_sequence_form", clear_on_submit=True):
            ntitle = st.text_input("title_ar (Arabic title)")
            nloc = st.text_input("location (display-only)")
            ndesc = st.text_area("description — English narrative summary (display-only)", height=70)
            nprimary = st.text_area(
                "primary_prompt — English, shared scene-setting context "
                "(part of resolve_cascade(); shared by every plan in this sequence)",
                height=100,
            )
            nchars = st.text_input("characters_present (comma-separated, display-only)")
            if st.form_submit_button("Create sequence"):
                project.sequences.append(Sequence(
                    id=new_seq_id,
                    title_ar=ntitle,
                    location=nloc,
                    description=ndesc,
                    primary_prompt=nprimary,
                    characters_present=[c.strip() for c in nchars.split(",") if c.strip()],
                ))
                save_project(project)
                st.toast(f"Sequence `{new_seq_id}` created.", icon="✅")
                st.rerun()

    st.divider()

    # ── Existing sequences ──────────────────────────────────────────────────
    for seq in project.sequences:
        with st.expander(f"`{seq.id}` — {seq.title_ar or '(no title)'}  ·  {seq.plan_count} plan(s)"):
            title_ar = st.text_input("title_ar", seq.title_ar, key=f"mgr_title_{seq.id}")
            c1, c2 = st.columns(2)
            with c1:
                location = st.text_input("location (display-only)", seq.location, key=f"mgr_loc_{seq.id}")
                chars = st.text_input("characters_present (comma-separated, display-only)",
                                        ", ".join(seq.characters_present), key=f"mgr_chars_{seq.id}")
            with c2:
                description = st.text_area("description — English narrative summary (display-only)",
                                             seq.description, height=100, key=f"mgr_desc_{seq.id}")
            primary_prompt = st.text_area(
                "primary_prompt — shared scene-setting context (part of resolve_cascade())",
                seq.primary_prompt, height=100, key=f"mgr_primary_{seq.id}",
            )

            bcol1, bcol2 = st.columns(2)
            with bcol1:
                if st.button("💾 Save sequence", key=f"mgr_save_{seq.id}", use_container_width=True):
                    seq.title_ar = title_ar
                    seq.location = location
                    seq.description = description
                    seq.primary_prompt = primary_prompt
                    seq.characters_present = [c.strip() for c in chars.split(",") if c.strip()]
                    save_project(project)
                    st.toast(f"Sequence `{seq.id}` saved.", icon="💾")
                    st.rerun()
            with bcol2:
                if seq.plan_count == 0:
                    if st.button("🗑 Delete empty sequence", key=f"mgr_delseq_{seq.id}", use_container_width=True):
                        project.sequences.remove(seq)
                        save_project(project)
                        st.toast(f"Deleted `{seq.id}`.", icon="🗑")
                        st.rerun()
                else:
                    st.caption(f"Move or delete all {seq.plan_count} plan(s) before this sequence can be deleted.")

            # ── Plans in this sequence ───────────────────────────────────────
            st.markdown("**Plans**")
            other_seq_ids = [s.id for s in project.sequences if s.id != seq.id]

            for i, plan in enumerate(seq.plans):
                with st.expander(f"`{plan.id}` — {plan.scene_ar[:40] or '(untitled)'}"):
                    e1, e2 = st.columns(2)
                    with e1:
                        scene_ar = st.text_input("scene_ar", plan.scene_ar, key=f"mgr_scene_{plan.id}")
                        tier_opts = ["A", "B", "C"]
                        tier = st.selectbox("tier", tier_opts,
                                              index=tier_opts.index(plan.tier) if plan.tier in tier_opts else 0,
                                              key=f"mgr_tier_{plan.id}")
                        pri_opts = ["hero", "normal", "atmosphere"]
                        priority = st.selectbox("priority", pri_opts,
                                                  index=pri_opts.index(plan.priority) if plan.priority in pri_opts else 1,
                                                  key=f"mgr_pri_{plan.id}")
                    with e2:
                        _max_dur = max(v["max_duration"] for v in VIDEO_MODELS.values())
                        duration = st.number_input("duration (s)", 4, _max_dur,
                                                    min(plan.duration, _max_dur),
                                                    key=f"mgr_dur_{plan.id}")
                        model_keys = list(VIDEO_MODELS.keys())
                        model = st.selectbox("model", model_keys,
                                               index=model_keys.index(plan.model) if plan.model in model_keys else 0,
                                               key=f"mgr_model_{plan.id}")
                        respect_lock = st.checkbox("respect_lock", plan.respect_lock, key=f"mgr_lock_{plan.id}")
                    notes = st.text_area("notes", plan.notes, height=60, key=f"mgr_notes_{plan.id}")

                    ac1, ac2, ac3 = st.columns(3)
                    with ac1:
                        if st.button("💾 Save", key=f"mgr_saveplan_{plan.id}", use_container_width=True):
                            plan.scene_ar = scene_ar
                            plan.tier = tier
                            plan.priority = priority
                            plan.duration = int(duration)
                            plan.model = model
                            plan.respect_lock = respect_lock
                            plan.notes = notes
                            save_project(project)
                            _sync_plan_metadata_to_csv(all_rows, plan)
                            save_csv(all_rows)
                            st.toast(f"Plan `{plan.id}` saved.", icon="💾")
                            st.rerun()
                    with ac2:
                        if i > 0 or i < len(seq.plans) - 1:
                            move_dir = st.selectbox(
                                "Reorder", ["—", "⬆ Move up", "⬇ Move down"],
                                key=f"mgr_reorder_{plan.id}", label_visibility="collapsed",
                            )
                            if move_dir == "⬆ Move up" and i > 0:
                                seq.plans[i - 1], seq.plans[i] = seq.plans[i], seq.plans[i - 1]
                                save_project(project)
                                st.toast(f"Plan `{plan.id}` moved up.", icon="↕")
                                st.rerun()
                            elif move_dir == "⬇ Move down" and i < len(seq.plans) - 1:
                                seq.plans[i + 1], seq.plans[i] = seq.plans[i], seq.plans[i + 1]
                                save_project(project)
                                st.toast(f"Plan `{plan.id}` moved down.", icon="↕")
                                st.rerun()
                    with ac3:
                        if other_seq_ids:
                            target = st.selectbox("Move to sequence", other_seq_ids,
                                                    key=f"mgr_moveto_{plan.id}", label_visibility="collapsed")
                            if st.button(f"➡ Move to {target}", key=f"mgr_move_{plan.id}", use_container_width=True):
                                seq.plans.remove(plan)
                                dest = next(s for s in project.sequences if s.id == target)
                                dest.plans.append(plan)
                                save_project(project)
                                st.toast(f"Moved `{plan.id}` → `{target}`.", icon="➡")
                                st.rerun()

                    st.divider()
                    if st.button(f"🗑 Delete plan `{plan.id}`", key=f"mgr_delplan_{plan.id}"):
                        seq.plans.remove(plan)
                        save_project(project)
                        _remove_csv_row(all_rows, plan.id)
                        save_csv(all_rows)
                        st.toast(f"Deleted plan `{plan.id}` from project and CSV.", icon="🗑")
                        st.rerun()

            # ── New plan in this sequence ────────────────────────────────────
            with st.form(f"mgr_newplan_{seq.id}", clear_on_submit=True):
                new_id = _next_plan_id(seq)
                st.markdown(f"**Add new plan to `{seq.id}`** — will be assigned id `{new_id}`")
                p_scene_ar = st.text_input("scene_ar (Arabic title)", key=f"mgr_np_scene_{seq.id}")
                p_prompt = st.text_area("plan_prompt (English, this shot's content)", height=100,
                                          key=f"mgr_np_prompt_{seq.id}")
                pc1, pc2, pc3, pc4 = st.columns(4)
                with pc1:
                    p_tier = st.selectbox("tier", ["A", "B", "C"], key=f"mgr_np_tier_{seq.id}")
                with pc2:
                    p_priority = st.selectbox("priority", ["hero", "normal", "atmosphere"], index=1,
                                                key=f"mgr_np_pri_{seq.id}")
                with pc3:
                    _max_dur = max(v["max_duration"] for v in VIDEO_MODELS.values())
                    p_duration = st.number_input("duration (s)", 4, _max_dur, 8, key=f"mgr_np_dur_{seq.id}")
                with pc4:
                    p_lock = st.checkbox("respect_lock", key=f"mgr_np_lock_{seq.id}")
                p_notes = st.text_input("notes", key=f"mgr_np_notes_{seq.id}")

                if st.form_submit_button("➕ Add plan"):
                    new_plan = PlanPrompt(
                        id=new_id,
                        scene_ar=p_scene_ar,
                        tier=p_tier,
                        priority=p_priority,
                        respect_lock=p_lock,
                        duration=int(p_duration),
                        image_path=f"keyframes/{seq.id}/{new_id}.png",
                        plan_prompt=p_prompt,
                        notes=p_notes,
                        restricted_figures_present=[
                            fig for fig in RESTRICTED_FIGURES
                            if re.search(r"\b" + re.escape(fig) + r"\b", p_prompt, re.IGNORECASE)
                        ],
                    )
                    seq.plans.append(new_plan)
                    save_project(project)

                    all_rows.append(_csv_row_for_plan(new_plan, seq, main))
                    save_csv(all_rows)

                    st.toast(f"Plan `{new_id}` added to `{seq.id}` and synced to CSV.", icon="➕")
                    st.rerun()


# ─── Tab: AI Draft ──────────────────────────────────────────────────────────

def tab_ai_draft(project: Project | None, all_rows: list[dict], refs_idx: dict):
    st.subheader("✨ AI-Assisted Sequence Generation")
    st.caption(
        "Paste a raw scene-beat draft (Arabic or mixed) from the book author. "
        "OpenAI generates a structured Sequence + Plans using the asset catalog. "
        "Review and edit before confirming."
    )

    if project is None:
        st.error("`hijra_project.json` not found — run `python migrate_csv_to_json.py` first.")
        return

    # ── Asset catalog preview ─────────────────────────────────────────────────
    with st.expander("📋 Visual asset catalog", expanded=False):
        assets = load_assets()
        if assets:
            st.dataframe(
                assets,
                use_container_width=True,
                hide_index=True,
                column_order=["asset_id", "type", "name_en", "name_ar", "description", "ref_categories"],
            )
        with st.expander("Raw context block sent to AI", expanded=False):
            st.code(assets_to_context_block(), language=None)

    # ── Draft input ───────────────────────────────────────────────────────────
    st.markdown("**Paste scene-beat draft text:**")
    draft_text = st.text_area(
        "Draft text (Arabic or mixed)",
        height=200,
        key="ai_draft_input",
        label_visibility="collapsed",
        placeholder="الصق هنا نص المقطع من الكتاب… (Arabic scene description from the book author)",
    )

    col_gen, col_clear = st.columns([2, 1])
    with col_gen:
        if not _ai_draft.OPENAI_AVAILABLE:
            st.info("ℹ Set `OPENAI_KEY` in `.env` to enable AI generation.")
            gen_disabled = True
        else:
            gen_disabled = False
        if st.button("✨ Generate sequence", disabled=gen_disabled or not draft_text.strip(),
                     use_container_width=True, type="primary"):
            with st.spinner("Calling OpenAI…"):
                try:
                    result = _ai_draft.generate_sequence_from_draft(
                        draft_text.strip(), project.main_prompt
                    )
                    st.session_state["ai_draft"] = result.model_dump()
                    st.success("Draft generated — review and edit below, then confirm.")
                except Exception as e:
                    st.error(f"Generation failed: {e}")
    with col_clear:
        if st.button("🗑 Discard draft", use_container_width=True,
                     disabled="ai_draft" not in st.session_state):
            st.session_state.pop("ai_draft", None)
            st.rerun()

    # ── Review / edit ─────────────────────────────────────────────────────────
    draft = st.session_state.get("ai_draft")
    if not draft:
        st.divider()
        st.caption("No draft yet — paste text above and click Generate.")
    else:
        st.divider()
        st.markdown("#### Review & edit generated sequence")

        all_assets = load_assets()
        all_asset_ids = [r["asset_id"] for r in all_assets]
        place_ids = [r["asset_id"] for r in all_assets if r["type"] == "place"]
        char_ids = [r["asset_id"] for r in all_assets if r["type"] == "character"]

        # ── Sequence-level fields ──────────────────────────────────────────────
        c1, c2 = st.columns(2)
        with c1:
            st.text_input("title_ar (Arabic title)", value=draft.get("title_ar", ""),
                          key="ad_seq_title_ar")
            loc_default = draft.get("location_asset_id", place_ids[0] if place_ids else "")
            loc_idx = place_ids.index(loc_default) if loc_default in place_ids else 0
            st.selectbox("Primary location", place_ids, index=loc_idx, key="ad_seq_location")
        with c2:
            st.text_area("description (English narrative summary — display only)",
                         value=draft.get("description", ""), height=90, key="ad_seq_desc")

        st.text_area(
            "primary_prompt (shared scene-setting context — IS prepended to every plan prompt)",
            value=draft.get("primary_prompt", ""), height=80, key="ad_seq_primary",
        )

        ai_chars = draft.get("characters_present", [])
        valid_chars = [c for c in ai_chars if c in char_ids]
        st.multiselect("characters_present", char_ids, default=valid_chars, key="ad_seq_chars")

        # ── Plans ─────────────────────────────────────────────────────────────
        st.markdown(f"**Plans ({len(draft.get('plans', []))} shots)**")

        model_keys = list(VIDEO_MODELS.keys())
        plans = draft.get("plans", [])

        for i, p in enumerate(plans):
            with st.expander(f"Plan {i+1}: {p.get('scene_ar', '(untitled)')}", expanded=i == 0):
                pa, pb = st.columns(2)
                with pa:
                    st.text_input("scene_ar", value=p.get("scene_ar", ""),
                                  key=f"ad_p{i}_scene_ar")
                    tier_opts = ["A", "B", "C"]
                    t_def = p.get("tier", "A")
                    st.selectbox("tier", tier_opts,
                                 index=tier_opts.index(t_def) if t_def in tier_opts else 0,
                                 key=f"ad_p{i}_tier")
                    pri_opts = ["hero", "normal", "atmosphere"]
                    pr_def = p.get("priority", "normal")
                    st.selectbox("priority", pri_opts,
                                 index=pri_opts.index(pr_def) if pr_def in pri_opts else 1,
                                 key=f"ad_p{i}_priority")
                with pb:
                    dur_def = p.get("duration", 8)
                    st.selectbox("duration (s)", [6, 8, 10],
                                 index=[6, 8, 10].index(dur_def) if dur_def in [6, 8, 10] else 1,
                                 key=f"ad_p{i}_duration")
                    m_def = p.get("model", "kling-fast")
                    st.selectbox("model", model_keys,
                                 index=model_keys.index(m_def) if m_def in model_keys else 0,
                                 key=f"ad_p{i}_model")
                    st.checkbox("respect_lock", value=bool(p.get("respect_lock")),
                                key=f"ad_p{i}_lock")

                st.text_area("plan_prompt (this shot's cinematic English content)",
                             value=p.get("plan_prompt", ""), height=120, key=f"ad_p{i}_prompt")

                # ── AI polish for this plan prompt ──────────────────────────
                polish_key = f"ad_p{i}_polished"
                if _ai_draft.OPENAI_AVAILABLE:
                    pcol1, pcol2 = st.columns([2, 1])
                    with pcol1:
                        if st.button("✨ Polish prompt with AI", key=f"ad_p{i}_polish_btn",
                                     use_container_width=True):
                            current_prompt = st.session_state.get(
                                f"ad_p{i}_prompt", p.get("plan_prompt", ""))
                            is_locked = st.session_state.get(
                                f"ad_p{i}_lock", p.get("respect_lock", False))
                            seq_primary = st.session_state.get(
                                "ad_seq_primary", draft.get("primary_prompt", ""))
                            with st.spinner("Polishing…"):
                                try:
                                    polished = _ai_draft.polish_plan_prompt(
                                        current_prompt, is_locked,
                                        seq_primary, project.main_prompt,
                                    )
                                    st.session_state[polish_key] = polished
                                    st.rerun()
                                except Exception as e:
                                    st.error(f"Polish failed: {e}")

                    polished_txt = st.session_state.get(polish_key)
                    if polished_txt:
                        st.text_area("✨ AI-polished version",
                                     polished_txt, height=100,
                                     key=f"ad_p{i}_polish_view",
                                     disabled=True)
                        ac1, ac2 = st.columns(2)
                        with ac1:
                            if st.button("✓ Use polished", key=f"ad_p{i}_apply",
                                         use_container_width=True, type="primary"):
                                draft["plans"][i]["plan_prompt"] = polished_txt
                                st.session_state["ai_draft"] = draft
                                st.session_state[f"ad_p{i}_prompt"] = polished_txt
                                st.session_state.pop(polish_key, None)
                                st.rerun()
                        with ac2:
                            if st.button("✗ Discard", key=f"ad_p{i}_discard_polish",
                                         use_container_width=True):
                                st.session_state.pop(polish_key, None)
                                st.rerun()

                ai_asset_ids = [a for a in p.get("asset_ids", []) if a in all_asset_ids]
                st.multiselect("asset_ids (reference images for generation)",
                               all_asset_ids, default=ai_asset_ids, key=f"ad_p{i}_assets")

                st.text_input("notes", value=p.get("notes", ""), key=f"ad_p{i}_notes")

                # Compliance badge
                plan_prompt_txt = st.session_state.get(f"ad_p{i}_prompt", p.get("plan_prompt", ""))
                is_locked = st.session_state.get(f"ad_p{i}_lock", p.get("respect_lock", False))
                comp = check_compliance(plan_prompt_txt, is_locked)
                if comp.ok:
                    st.success("✅ Compliance OK", icon="✅")
                else:
                    for v in comp.violations:
                        st.error(f"⚠ {v}")
                if "MANUAL_REVIEW_REQUIRED" in p.get("restricted_figures_present", []):
                    st.warning("⚠ MANUAL_REVIEW_REQUIRED — AI could not auto-fix compliance.")

                if st.button(f"🗑 Remove plan {i+1}", key=f"ad_remove_{i}"):
                    draft["plans"].pop(i)
                    st.session_state["ai_draft"] = draft
                    st.rerun()

        if st.button("➕ Add blank plan", key="ad_add_plan"):
            new_seq_id_preview = _next_sequence_id(project)
            draft["plans"].append({
                "scene_ar": "", "plan_prompt": "", "tier": "A",
                "priority": "normal", "duration": 8,
                "model": "kling-fast", "respect_lock": False,
                "asset_ids": [], "restricted_figures_present": [], "notes": "",
            })
            st.session_state["ai_draft"] = draft
            st.rerun()

        st.divider()

        # ── Confirm & save ─────────────────────────────────────────────────────
        if st.button("✅ Confirm & save as new sequence", type="primary",
                     use_container_width=True):
            main_prompt = project.main_prompt
            seq_id = _next_sequence_id(project)

            # Collect sequence-level widget values
            new_seq = Sequence(
                id=seq_id,
                title_ar=st.session_state.get("ad_seq_title_ar", draft.get("title_ar", "")),
                description=st.session_state.get("ad_seq_desc", draft.get("description", "")),
                primary_prompt=st.session_state.get("ad_seq_primary", draft.get("primary_prompt", "")),
                location=st.session_state.get("ad_seq_location", ""),
                characters_present=st.session_state.get("ad_seq_chars", []),
            )

            plans_data = draft.get("plans", [])
            for plan_num, p in enumerate(plans_data, start=1):
                plan_id = f"{seq_id}P{plan_num:03d}"
                plan_prompt_text = st.session_state.get(f"ad_p{plan_num-1}_prompt",
                                                         p.get("plan_prompt", ""))
                asset_ids_sel = st.session_state.get(f"ad_p{plan_num-1}_assets",
                                                      p.get("asset_ids", []))
                new_plan = PlanPrompt(
                    id=plan_id,
                    scene_ar=st.session_state.get(f"ad_p{plan_num-1}_scene_ar",
                                                   p.get("scene_ar", "")),
                    tier=st.session_state.get(f"ad_p{plan_num-1}_tier", p.get("tier", "A")),
                    priority=st.session_state.get(f"ad_p{plan_num-1}_priority",
                                                   p.get("priority", "normal")),
                    duration=int(st.session_state.get(f"ad_p{plan_num-1}_duration",
                                                       p.get("duration", 8))),
                    model=st.session_state.get(f"ad_p{plan_num-1}_model",
                                                p.get("model", "kling-fast")),
                    respect_lock=bool(st.session_state.get(f"ad_p{plan_num-1}_lock",
                                                            p.get("respect_lock", False))),
                    image_path=f"keyframes/{seq_id}/{plan_id}.png",
                    ref_urls=get_ref_urls(asset_ids_sel),
                    plan_prompt=plan_prompt_text,
                    notes=st.session_state.get(f"ad_p{plan_num-1}_notes", p.get("notes", "")),
                    restricted_figures_present=[
                        fig for fig in RESTRICTED_FIGURES
                        if re.search(r"\b" + re.escape(fig) + r"\b",
                                     plan_prompt_text, re.IGNORECASE)
                    ],
                )
                new_seq.plans.append(new_plan)
                all_rows.append(_csv_row_for_plan(new_plan, new_seq, main_prompt))

            project.sequences.append(new_seq)
            save_project(project)
            save_csv(all_rows)
            st.session_state.pop("ai_draft", None)
            st.toast(f"Sequence `{seq_id}` with {len(new_seq.plans)} plan(s) saved.", icon="✅")
            st.rerun()

    # ── Danger zone ───────────────────────────────────────────────────────────
    st.divider()
    with st.expander("🗑 Archive & reset project"):
        st.warning(
            "This will copy `hijra_project.json` → `hijra_project.legacy.json` and "
            "`hijra_prompts.csv` → `hijra_prompts.legacy.csv`, then reset the live "
            "project to empty sequences. On-disk artifacts (keyframes, clips) are NOT deleted."
        )
        confirmed = st.checkbox(
            "I understand — archive existing sequences and start fresh",
            key="archive_confirm",
        )
        if st.button("🗑 Archive & reset", disabled=not confirmed, type="primary"):
            try:
                bk_json, bk_csv = archive_and_reset(
                    str(ROOT / "hijra_project.json"),
                    str(ROOT / "prompts/hijra_prompts.csv"),
                )
                st.cache_data.clear()
                st.session_state.pop("ai_draft", None)
                st.success(f"Archived → `{bk_json.name}` / `{bk_csv.name}`. Project reset.")
                st.rerun()
            except Exception as e:
                st.error(f"Archive failed: {e}")


# ─── Main ────────────────────────────────────────────────────────────────────

def main():
    st.set_page_config(
        page_title="Hijra Video Dashboard",
        page_icon="🎬",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    st.markdown("""
    <style>
      .rtl { direction: rtl; text-align: right; }
      div[data-testid="stMetricValue"] { font-size: 1.1em !important; }
    </style>
    """, unsafe_allow_html=True)

    all_rows = load_csv()
    refs_idx = load_refs_index()
    project = load_project()

    # Auto-recover if CSV has plan IDs not present in any project sequence
    if project is not None and all_rows:
        if _recover_orphaned_plans(project, all_rows):
            st.rerun()

    # ── Sidebar page navigation ───────────────────────────────────────────────
    st.sidebar.title("🎬 Hijra Dashboard")
    page = st.sidebar.radio(
        "page_nav",
        ["📋 Plan", "✨ AI Draft", "🎬 Export", "🛠 Manage"],
        key="main_page",
        label_visibility="collapsed",
    )
    st.sidebar.divider()

    # ── Non-plan pages (no scene selection needed) ────────────────────────────
    if page == "✨ AI Draft":
        tab_ai_draft(project, all_rows, refs_idx)
        return

    if page == "🎬 Export":
        tab_export(all_rows, project)
        return

    if page == "🛠 Manage":
        tab_manage(project, all_rows)
        return

    # ── Plan page ─────────────────────────────────────────────────────────────
    if not all_rows:
        st.info("No scenes yet — go to **✨ AI Draft** to generate your first sequence.")
        return

    selected = render_sidebar(project, all_rows)

    if selected is None:
        st.info("Select a scene from the sidebar.")
        return

    sid = selected["id"]
    status = scene_status(selected)
    st.markdown(f"### Plan {sid} &nbsp; {status}")

    # Refs overview (collapsible, non-blocking)
    ref_str = selected.get("ref_urls", "").strip()
    if ref_str:
        with st.expander(f"🖼 References ({len([u for u in ref_str.split('|') if u.strip()])})"):
            tab_refs(selected, refs_idx)

    tab_plan(selected, project)

    st.divider()
    tab_results(selected)


if __name__ == "__main__":
    main()
