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

from pipeline.models import VIDEO_MODELS, IMG_MODELS, MOTION_PRESETS  # noqa: E402

# ─── Paths ───────────────────────────────────────────────────────────────────
ROOT        = Path(__file__).parent
CSV_PATH    = ROOT / "prompts/hijra_prompts.csv"
KEYFRAMES   = ROOT / "keyframes"
RAW_CLIPS   = ROOT / "raw_clips"
APPROVED    = ROOT / "approved"
REFS_DIR    = ROOT / "refs"
REFS_PREPPED = ROOT / "refs_prepped"
REFS_INDEX  = ROOT / "refs_index.json"
EXPORTS     = ROOT / "exports/resolve"

for _d in [KEYFRAMES, RAW_CLIPS, APPROVED, EXPORTS]:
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
    sid = row["id"].zfill(3)
    icons = []
    if (APPROVED / f"{sid}.mp4").exists():
        icons.append("✅")
    else:
        raw_dir = RAW_CLIPS / sid
        if raw_dir.exists() and any(raw_dir.glob("*.mp4")):
            icons.append("🎬")
    kf = KEYFRAMES / f"{sid}.png"
    cands_dir = KEYFRAMES / sid
    if kf.exists():
        icons.append("🖼")
    elif cands_dir.exists() and any(cands_dir.glob("*.png")):
        icons.append("📷")
    if row.get("respect_lock", "no") == "yes":
        icons.append("🔒")
    return " ".join(icons) if icons else "⬜"


# ─── Metadata helpers ────────────────────────────────────────────────────────

def get_clip_records(scene_id: str) -> list[dict]:
    d = RAW_CLIPS / scene_id.zfill(3)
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
    sid = record["scene_id"].zfill(3)
    d = RAW_CLIPS / sid
    d.mkdir(parents=True, exist_ok=True)
    stem = Path(record["output_path"]).stem
    jpath = d / f"{stem}.json"
    jpath.write_text(json.dumps(record, indent=2, ensure_ascii=False))
    return jpath


def approve_clip(record: dict) -> Path:
    sid = record["scene_id"].zfill(3)
    src = Path(record["output_path"])
    dst = APPROVED / f"{sid}.mp4"
    shutil.copy2(src, dst)
    record["approved"] = True
    save_metadata(record)
    return dst


# ─── Generation helpers ──────────────────────────────────────────────────────

def _strip_camera(prompt: str) -> str:
    p = re.sub(r"Camera:\s*[^.!?]+[.!?]?", "", prompt, flags=re.IGNORECASE)
    return re.sub(r"\s{2,}", " ", p).strip()


def fal_upload_path(path: Path) -> str:
    return fal_client.upload_file(str(path))


def generate_keyframe_candidates(scene_id: str, prompt: str, negative: str,
                                   model_key: str, n: int) -> list[Path]:
    p = _strip_camera(prompt)
    if not p.endswith("."):
        p += "."
    p += " Dramatic cinematic still frame, sharp focus, no motion blur, photorealistic."

    spec = IMG_MODELS[model_key]
    args: dict = {"prompt": p, "num_images": n, **spec["params"]}
    if negative:
        args["negative_prompt"] = negative

    result = fal_client.subscribe(spec["endpoint"], arguments=args)

    out_dir = KEYFRAMES / scene_id.zfill(3)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for i, img in enumerate(result.get("images", []), 1):
        dest = out_dir / f"{i:02d}.png"
        dest.write_bytes(httpx.get(img["url"], timeout=60).content)
        paths.append(dest)
    return paths


def generate_video(scene_row: dict, model_key: str, duration: int,
                   prompt: str, negative: str,
                   keyframe_path: Path | None,
                   extra_keyframe_paths: list[Path],
                   ref_urls: list[str]) -> dict:
    """
    keyframe_path        — starting frame (slot 0), or None for T2V.
    extra_keyframe_paths — additional keyframes used as style refs (slots 1-n, ref mode only).
    ref_urls             — CDN ref URLs already selected by the user (fill remaining slots).
    """
    spec = VIDEO_MODELS[model_key]
    sid  = scene_row["id"].zfill(3)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    # Upload starting keyframe
    keyframe_url: str | None = None
    if keyframe_path and keyframe_path.exists():
        with st.spinner("Uploading keyframe…"):
            keyframe_url = fal_upload_path(keyframe_path)

    # Upload extra keyframes (ref mode only)
    extra_kf_urls: list[str] = []
    if extra_keyframe_paths and spec["supports_refs"]:
        with st.spinner(f"Uploading {len(extra_keyframe_paths)} extra keyframe(s)…"):
            for ekp in extra_keyframe_paths:
                if ekp.exists():
                    extra_kf_urls.append(fal_upload_path(ekp))

    # Effective refs: extra KFs first (closest to keyframe style), then CDN refs
    effective_refs = (extra_kf_urls + ref_urls) if spec["supports_refs"] else []

    # Choose endpoint
    if spec["endpoint_ref"] and effective_refs:
        endpoint = spec["endpoint_ref"]
        image_urls = ([keyframe_url] + effective_refs)[:9] if keyframe_url else effective_refs[:9]
        args: dict = {
            "prompt": prompt + " @Image1 defines visual style and lighting.",
            "duration": spec["duration_type"](duration),
            "image_urls": image_urls,
            "resolution": "720p",
            "aspect_ratio": "16:9",
            "generate_audio": False,
        }
        mode = "ref"
    elif keyframe_url:
        endpoint = spec["endpoint_i2v"]
        args = {"prompt": prompt, "duration": spec["duration_type"](duration),
                "image_url": keyframe_url}
        mode = "i2v"
    else:
        endpoint = spec["endpoint_t2v"]
        args = {"prompt": prompt, "duration": spec["duration_type"](duration)}
        mode = "t2v"

    if negative and spec["supports_negative"]:
        args["negative_prompt"] = negative

    # Model-specific extra parameters (e.g. resolution for Wan 2.2)
    if spec.get("extra_args"):
        args.update(spec["extra_args"])

    cost = round(spec["cost_per_sec"] * duration, 3)
    t0 = time.time()
    result = fal_client.subscribe(endpoint, arguments=args)
    elapsed = round(time.time() - t0, 1)

    video_url = (result.get("video") or {}).get("url") or result.get("url", "")

    out_dir = RAW_CLIPS / sid
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{sid}_{model_key}_{timestamp}.mp4"
    out_path.write_bytes(httpx.get(video_url, timeout=300).content)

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
        "keyframe_path": str(keyframe_path) if keyframe_path else "",
        "keyframe_url": keyframe_url or "",
        "extra_keyframe_paths": [str(p) for p in extra_keyframe_paths],
        "ref_urls": effective_refs,
        "cost_usd": cost,
        "elapsed_s": elapsed,
        "output_path": str(out_path),
        "output_url": video_url,
        "approved": False,
        "notes": "",
    }
    save_metadata(record)
    return record


# ─── Sidebar ─────────────────────────────────────────────────────────────────

def render_sidebar(rows: list[dict]) -> dict | None:
    st.sidebar.title("🎬 Hijra Dashboard")

    # Stats bar
    n_approved = sum(1 for r in rows if (APPROVED / f"{r['id'].zfill(3)}.mp4").exists())
    n_kf = sum(1 for r in rows if (KEYFRAMES / f"{r['id'].zfill(3)}.png").exists())
    st.sidebar.caption(f"✅ {n_approved}/70 approved  🖼 {n_kf}/70 keyframes")

    filter_opt = st.sidebar.selectbox(
        "Filter",
        ["All (70)", "No keyframe", "Has keyframe", "Approved ✅",
         "Respect lock 🔒", "Tier A", "Tier B", "Tier C"],
        label_visibility="collapsed",
    )

    filtered = rows
    if filter_opt == "No keyframe":
        filtered = [r for r in rows if not (KEYFRAMES / f"{r['id'].zfill(3)}.png").exists()]
    elif filter_opt == "Has keyframe":
        filtered = [r for r in rows if (KEYFRAMES / f"{r['id'].zfill(3)}.png").exists()]
    elif filter_opt == "Approved ✅":
        filtered = [r for r in rows if (APPROVED / f"{r['id'].zfill(3)}.mp4").exists()]
    elif filter_opt == "Respect lock 🔒":
        filtered = [r for r in rows if r.get("respect_lock", "no") == "yes"]
    elif filter_opt in ("Tier A", "Tier B", "Tier C"):
        t = filter_opt.split()[1]
        filtered = [r for r in rows if r.get("tier", "") == t]

    options = []
    for r in filtered:
        sid = r["id"].zfill(3)
        name = r.get("scene_ar", "")[:22]
        status = scene_status(r)
        options.append(f"{sid}  {status}  {name}")

    if not options:
        st.sidebar.info("No scenes match filter.")
        return None

    prev = st.session_state.get("selected_label")
    idx = options.index(prev) if prev in options else 0

    sel = st.sidebar.radio("Scenes", options, index=idx, label_visibility="collapsed")
    st.session_state["selected_label"] = sel

    sel_id = sel[:3]
    for r in rows:
        if r["id"].zfill(3) == sel_id:
            return r
    return None


# ─── Tab: Scene ──────────────────────────────────────────────────────────────

def tab_scene(row: dict):
    sid = row["id"].zfill(3)
    col1, col2, col3 = st.columns([3, 1, 1])
    with col1:
        st.markdown(
            f'<p style="font-size:1.5em;direction:rtl;text-align:right;margin:0">'
            f'{row.get("scene_ar","")}</p>',
            unsafe_allow_html=True,
        )
    with col2:
        st.metric("Tier", row.get("tier", "?"))
        st.metric("Duration", f"{row.get('duration','?')}s")
    with col3:
        st.metric("Priority", row.get("priority", "?"))
        locked = row.get("respect_lock", "no") == "yes"
        if locked:
            st.error("🔒 Locked")
        else:
            st.success("✓ Open")

    st.divider()
    st.caption(f"Model: `{row.get('model','?')}`   Tier: {row.get('tier','?')}")
    st.text_area("Prompt (video)", row.get("prompt", ""), height=200,
                  key=f"p_{sid}", disabled=True)
    if row.get("negative_prompt"):
        st.text_area("Negative", row.get("negative_prompt", ""), height=80,
                      key=f"n_{sid}", disabled=True)
    if row.get("ref_urls"):
        st.caption(f"Refs: {len(row['ref_urls'].split('|'))} assets assigned")
    if row.get("notes"):
        st.info(row["notes"])


# ─── Tab: References ─────────────────────────────────────────────────────────

def tab_refs(row: dict, refs_idx: dict):
    sid = row["id"].zfill(3)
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


# ─── Tab: Keyframes ──────────────────────────────────────────────────────────

def tab_keyframes(row: dict):
    sid = row["id"].zfill(3)
    kf_selected = KEYFRAMES / f"{sid}.png"
    cands_dir   = KEYFRAMES / sid
    candidates  = sorted(cands_dir.glob("*.png")) if cands_dir.exists() else []

    # Selected keyframe display
    if kf_selected.exists():
        st.success("Current selected keyframe:")
        st.image(str(kf_selected), width="stretch")
        st.caption(str(kf_selected.relative_to(ROOT)))
    else:
        st.warning("No keyframe selected yet — generate candidates below.")

    st.divider()

    # Generate candidates
    with st.expander("⚙️ Generate new candidates", expanded=not bool(candidates)):
        kf_model = st.selectbox(
            "Image model",
            list(IMG_MODELS.keys()),
            format_func=lambda k: IMG_MODELS[k]["label"],
            key=f"kfm_{sid}",
        )
        n_cands = st.slider("Number of candidates", 1, 4, 4, key=f"nc_{sid}")
        cost_est = IMG_MODELS[kf_model]["cost"] * n_cands
        st.caption(f"Estimated cost: ~${cost_est:.3f}")

        fal_key = os.getenv("FAL_KEY", "")
        if not FAL_AVAILABLE:
            st.error("fal_client not installed.")
        elif not fal_key or fal_key.startswith("your_"):
            st.error("FAL_KEY not set in .env")
        else:
            if st.button(f"🎨 Generate {n_cands} candidates", key=f"gkf_{sid}",
                          type="primary"):
                with st.spinner(f"Generating {n_cands} images via {IMG_MODELS[kf_model]['label']}…"):
                    try:
                        os.environ["FAL_KEY"] = fal_key
                        paths = generate_keyframe_candidates(
                            sid,
                            row.get("prompt", ""),
                            row.get("negative_prompt", ""),
                            kf_model, n_cands,
                        )
                        st.success(f"✓ {len(paths)} candidates generated")
                        st.rerun()
                    except Exception as e:
                        st.error(f"Generation failed: {e}")

    # Display candidates with select buttons
    if candidates:
        st.subheader(f"Candidates ({len(candidates)})")
        cols = st.columns(min(4, len(candidates)))
        for i, cp in enumerate(candidates):
            with cols[i % 4]:
                st.image(str(cp), width="stretch",
                          caption=f"#{i+1}  ({cp.stat().st_size // 1024} KB)")
                if st.button(f"✓ Use #{i+1}", key=f"sk_{sid}_{i}",
                              use_container_width=True):
                    shutil.copy2(cp, kf_selected)
                    # Update CSV image_path
                    rows_all = load_csv()
                    for r in rows_all:
                        if r["id"].zfill(3) == sid:
                            r["image_path"] = str(kf_selected.relative_to(ROOT))
                    save_csv(rows_all)
                    st.success(f"Keyframe #{i+1} selected and CSV updated.")
                    st.rerun()


# ─── Tab: Generate Video ─────────────────────────────────────────────────────

def tab_generate(row: dict):
    sid        = row["id"].zfill(3)
    csv_model  = row.get("model", "seedance-v1.5-fast")
    csv_dur    = min(int(row.get("duration", 8)), 10)
    refs_idx   = load_refs_index()
    locked     = row.get("respect_lock", "no") == "yes"

    # ── Model + Duration ──────────────────────────────────────────────────
    st.subheader("Model & duration")
    c1, c2 = st.columns(2)
    with c1:
        model_key = st.selectbox(
            "Model",
            list(VIDEO_MODELS.keys()),
            index=list(VIDEO_MODELS.keys()).index(csv_model) if csv_model in VIDEO_MODELS else 0,
            format_func=lambda k: VIDEO_MODELS[k]["label"],
            key=f"vm_{sid}",
        )
    supports_refs = VIDEO_MODELS[model_key]["supports_refs"]
    with c2:
        max_dur  = VIDEO_MODELS[model_key]["max_duration"]
        duration = st.slider("Duration (s)", 4, max_dur,
                              min(csv_dur, max_dur), key=f"vd_{sid}")
    cost_est = round(VIDEO_MODELS[model_key]["cost_per_sec"] * duration, 3)
    st.caption(f"Estimated cost: **${cost_est:.3f}**")

    # ── Prompt ────────────────────────────────────────────────────────────
    st.subheader("Prompt")
    base_prompt = st.text_area(
        "Base prompt (camera instructions will be replaced by Motion below)",
        row.get("prompt", ""), height=160, key=f"vp_{sid}",
    )
    negative = st.text_area("Negative prompt", row.get("negative_prompt", ""),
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
    final_prompt = re.sub(r"Camera:\s*[^.!?]+[.!?]?", "",
                           base_prompt, flags=re.IGNORECASE).strip()
    if not final_prompt.endswith("."):
        final_prompt += "."
    if motion_text.strip():
        final_prompt = f"{final_prompt} {motion_text.strip()}"

    with st.expander("Preview final prompt"):
        st.text(final_prompt)

    # ── Keyframe picker (multi-select) ───────────────────────────────────
    st.subheader("Keyframes")

    kf_selected = KEYFRAMES / f"{sid}.png"
    cands_dir   = KEYFRAMES / sid
    candidates  = sorted(cands_dir.glob("*.png")) if cands_dir.exists() else []

    # All available keyframe images
    avail_kfs: list[tuple[str, Path]] = []
    if kf_selected.exists():
        avail_kfs.append(("✅ Selected", kf_selected))
    for i, cp in enumerate(candidates, 1):
        avail_kfs.append((f"#{i}", cp))

    if locked and not avail_kfs:
        st.error("🔒 This scene requires a keyframe. Generate one in the **Keyframes** tab first.")
        return

    keyframe_for_gen: Path | None = None
    extra_kf_paths:   list[Path]  = []

    if not avail_kfs:
        st.caption("No keyframes yet — go to **Keyframes** tab to generate candidates. Will use text-to-video.")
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
                if st.checkbox(lbl, value=True, key=f"kfcheck_{sid}_{j}"):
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
                return
            st.caption("Nothing checked → text-to-video mode.")

    # ── Reference images ─────────────────────────────────────────────────
    st.subheader("Reference images")

    ref_str      = row.get("ref_urls", "").strip()
    ref_urls_all = [u.strip() for u in ref_str.split("|") if u.strip()] if ref_str else []

    selected_ref_urls: list[str] = []

    if not supports_refs:
        st.caption(
            f"ℹ Reference conditioning requires **seedance-v2-ref**. "
            f"Current model ({model_key}) does not support refs — they will be ignored."
        )
    elif not ref_urls_all:
        st.caption("No refs assigned to this scene. Run `build_refs.py --inject` to populate.")
    else:
        # Slot budget: KF=slot 0, extra KFs=slots 1..n, CDN refs fill the rest (max 9 total)
        slots_used = (1 if keyframe_for_gen else 0) + len(extra_kf_paths)
        max_refs   = max(0, 9 - slots_used)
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
                    value=True,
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

    # ── Gate + Generate ───────────────────────────────────────────────────
    if locked:
        st.warning("🔒 **respect_lock** — keyframe is required before animating this scene.")

    st.divider()

    fal_key = os.getenv("FAL_KEY", "")
    if not FAL_AVAILABLE:
        st.error("fal_client not installed. Activate venv.")
        return
    if not fal_key or fal_key.startswith("your_"):
        st.error("FAL_KEY not configured in .env")
        return

    n_extra_kf = len(extra_kf_paths)
    mode_preview = (
        "ref"  if (supports_refs and (selected_ref_urls or n_extra_kf > 0)) else
        "i2v"  if keyframe_for_gen else
        "t2v"
    )
    st.caption(
        f"Will call: **{mode_preview}**  |  "
        f"keyframe: {'yes' if keyframe_for_gen else 'none'}  |  "
        f"extra KFs as refs: {n_extra_kf}  |  "
        f"CDN refs: {len(selected_ref_urls)}"
    )

    if st.button("🚀 Generate video", type="primary",
                  use_container_width=True, key=f"gv_{sid}"):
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
                    keyframe_path=keyframe_for_gen,
                    extra_keyframe_paths=extra_kf_paths,
                    ref_urls=selected_ref_urls,
                )
                st.success(
                    f"✓ {record['elapsed_s']}s  —  ${record['cost_usd']:.3f}  "
                    f"→ `{Path(record['output_path']).name}`"
                )
                st.rerun()
            except Exception as e:
                st.error(f"Generation failed: {e}")


# ─── Tab: Results ────────────────────────────────────────────────────────────

def tab_results(row: dict):
    sid = row["id"].zfill(3)
    records = get_clip_records(sid)

    approved_path = APPROVED / f"{sid}.mp4"
    if approved_path.exists():
        st.success("✅ **Approved clip**")
        st.video(str(approved_path))
        st.caption(str(approved_path.relative_to(ROOT)))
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
                        st.success(f"Approved → approved/{sid}.mp4")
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

def tab_export(all_rows: list[dict]):
    try:
        from resolve_export import generate_edl, generate_fcpxml, generate_manifest
    except ImportError as e:
        st.error(f"resolve_export.py not found: {e}")
        return

    st.subheader("Approved clips for DaVinci Resolve export")

    approved_clips = []
    for row in all_rows:
        sid = row["id"].zfill(3)
        ap = APPROVED / f"{sid}.mp4"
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
    if not all_rows:
        st.error(f"CSV not found: {CSV_PATH}")
        st.stop()

    refs_idx = load_refs_index()
    selected = render_sidebar(all_rows)

    if selected is None:
        st.info("Select a scene from the sidebar.")
        st.stop()

    sid = selected["id"].zfill(3)
    status = scene_status(selected)

    st.markdown(
        f"### Scene {sid} &nbsp; {status} &nbsp; "
        f'<span style="direction:rtl;font-size:0.85em;">{selected.get("scene_ar","")}</span>',
        unsafe_allow_html=True,
    )

    tabs = st.tabs([
        "📄 Scene",
        "🖼 References",
        "🎯 Keyframes",
        "🚀 Generate",
        "▶️ Results",
        "🎬 Export",
    ])

    with tabs[0]:
        tab_scene(selected)
    with tabs[1]:
        tab_refs(selected, refs_idx)
    with tabs[2]:
        tab_keyframes(selected)
    with tabs[3]:
        tab_generate(selected)
    with tabs[4]:
        tab_results(selected)
    with tabs[5]:
        tab_export(all_rows)


if __name__ == "__main__":
    main()
