# Agent Context — Hijra Video Project

**Paste this file at the start of any new agent session.**
Last updated: 2026-06-13

---

## What this project is

An AI-generated cinematic video (target: ~30 min) to accompany an Arabic audiobook reading of the Hijra (the Prophet Muhammad ﷺ migration from Mecca to Medina, 622 CE). Published to YouTube. The pipeline is fully on **fal.ai** — no other video platform is used actively.

Working directory: `/home/alioo/Desktop/hijra_project`
Python venv: `./venv` — always `source venv/bin/activate` before running anything.
Platform: Linux, Python 3.12+, Streamlit 1.58+.

---

## File map — what each file does

### Shared library
| File | Role |
|---|---|
| `pipeline/models.py` | **Single source of truth** — VIDEO_MODELS (7), IMG_MODELS (2), MOTION_PRESETS |
| `pipeline/fal_utils.py` | `upload_local_or_url()`, `download_to()` helpers |

### Active scripts (all import from `pipeline/`)
| File | Role |
|---|---|
| `app.py` | Streamlit dashboard — main UI (~980 lines) |
| `generate_keyframes.py` | CLI: generate FLUX still candidates per scene |
| `generate_hijra.py` | CLI: batch runner for all 70 scenes from CSV |
| `model_test.py` | CLI: compare all models on scene 008 |
| `resolve_export.py` | Generate EDL + FCPXML + JSON manifest for DaVinci Resolve |
| `assemble.py` | FFmpeg rough-cut + audio mix (ready, not yet used) |
| `run.sh` | Launcher: `./run.sh app|keyframes|batch|test|export|assemble` |

### Data / config
| File | Role |
|---|---|
| `prompts/hijra_prompts.csv` | Master 70-scene shot list — single source of truth |
| `refs_index.json` | CDN URL ↔ local path mapping (built by `refs/build_refs.py`) |
| `.env` | API keys — NEVER commit |

### Archive (not used — preserved for reference)
`archive/clients/`, `archive/batch_pipeline.py`, `archive/generator.py`, `archive/config.py`, `archive/playground.py`, `archive/AI_VIDEO_WORKSPACE.md`

### Reference docs
| File | Role |
|---|---|
| `README.md` | User-facing setup + workflow |
| `AGENT_CONTEXT.md` | This file — agent handoff |
| `HIJRA_VIDEO_PLAYBOOK.md` | Production strategy, prompt formula, budget |

### To add a new model
Edit **only** `pipeline/models.py`. All scripts pick it up automatically.

---

## Architecture — how the pipeline works

```
CSV row (scene metadata)
    ↓
generate_keyframes.py     →  keyframes/<sid>/01.png … 04.png   (FLUX Schnell, ~$0.003/img)
    ↓  human review
--select <sid> N          →  keyframes/<sid>.png                (promoted keyframe)
    ↓
app.py dashboard
  ├── pick model + motion preset + duration
  ├── select keyframe candidates (checkboxes, multi-select OK)
  ├── select CDN ref images (checkboxes)
  └── generate_video()    →  raw_clips/<sid>/<sid>_<model>_<ts>.mp4
                          →  raw_clips/<sid>/<sid>_<model>_<ts>.json  (metadata sidecar)
    ↓  human approval in dashboard
approved/<sid>.mp4
    ↓
resolve_export.py         →  exports/resolve/hijra_<ts>.edl + .fcpxml + _manifest.json
    ↓
DaVinci Resolve (manual)
```

---

## Video model registry (source of truth: `VIDEO_MODELS` dict in `app.py:46`)

```python
"seedance-v1.5-fast"  → bytedance/seedance-1.5/fast/image-to-video      $0.022/s  no refs
"seedance-v2-ref"     → bytedance/seedance-2.0/fast/reference-to-video   $0.242/s  refs=True (up to 9 imgs)
"seedance-v2-norefs"  → same model, ref mode off                          $0.242/s  no refs
"kling-fast"          → fal-ai/kling-video/v2.6/pro/image-to-video        $0.112/s  supports negative prompt
"veo-3.1"             → fal-ai/veo3.1/image-to-video                      $0.030/s  native audio
"wan-v2.2"            → fal-ai/wan/v2.2-a14b/image-to-video               $0.060/s  580p, extra_args={"resolution":"580p"}
"ltx-video-13b"       → fal-ai/ltx-video-13b-distilled                    ~$0.04/video flat
```

Each entry has: `label`, `endpoint_i2v`, `endpoint_t2v`, `endpoint_ref`, `cost_per_sec`, `supports_refs`, `supports_negative`, `duration_type` (int or str), `max_duration`, optional `extra_args`.

---

## CSV schema (`prompts/hijra_prompts.csv`)

```
id, scene_ar, image_path, ref_urls (pipe-sep CDN URLs), prompt (English),
negative_prompt, model, duration, priority, respect_lock, tier, notes
```

- `respect_lock=yes` → T2V blocked in dashboard; keyframe required
- `tier`: A (primary), B (extension), C (atmosphere)
- `priority`: hero / normal / atmosphere
- All 70 prompts use English — better model adherence than Arabic prompts

---

## Sensitivity constraints — HARD RULES

These are enforced in code and must never be relaxed:

1. **The Prophet ﷺ is the camera.** First-person POV only. No face, silhouette, or recognizable figure representing النبي ﷺ may appear in any frame.
2. No face of the main companions (Abu Bakr, Ali, Umar, Uthman, Bilal, Khadijah, Aisha) in any reference image or generated frame.
3. `respect_lock=yes` in CSV → dashboard blocks T2V; Generate button is disabled until a keyframe is selected and approved by human.
4. Never animate a non-compliant keyframe. Reject it and regenerate.
5. Persecution scenes (27–29, 31, 39): implied only. Raised implement → reaction shot → cut. No impact shown.
6. Scene 28 (استشهاد سمية): raised spear → cut to sky. No impact. Ever.

---

## Coding preferences & patterns

### What the user wants
- Single fal.ai platform only (no Replicate, no direct Kling API, no MiniMax)
- Streamlit for UI — no React, no separate frontend
- DaVinci Resolve for final edit — dashboard generates EDL/FCPXML
- Everything logged as JSON sidecar alongside the .mp4
- Cost estimates always shown before any API call

### How code is structured
- `VIDEO_MODELS` dict is the registry — add new models here, functions read from it
- `generate_video()` in `app.py` is the single codepath for all video generation
- `extra_args` field in model spec is merged into fal API args automatically
- Motion text is stripped/replaced cleanly with `re.sub(r"Camera:\s*[^.!?]+[.!?]?", "", prompt)`
- Multi-keyframe selection: first checked = slot 0 (starting frame), rest = style refs in slots 1-8
- `MOTION_PRESETS` key includes preset name so Streamlit resets the field when preset changes

### Streamlit version notes (1.58+)
- `st.image(path, width="stretch")` — NOT `use_container_width=True` (deprecated Dec 2025)
- `use_container_width=True` is still valid on `st.dataframe`, `st.button`, etc. — only deprecated for `st.image`
- Keyframe thumbnail grid: use `cols[j % n_cols]` not `cols[j]` — avoids IndexError when >n_cols images

### Python conventions used
- Path objects throughout (`Path(__file__).parent`, not `os.path`)
- `fal_client.subscribe(endpoint, arguments=args)` for all API calls
- `fal_client.upload_file(str(path))` for local file uploads
- Rich console for all CLI output (`rich.console.Console`, `rich.table.Table`)
- dotenv loaded at top of every script

### Things to avoid
- Do not add Replicate, Kling direct API, or MiniMax integrations — fal.ai only
- Do not commit `.env`
- Do not add error handling for impossible cases or internal paths — only validate at system boundaries
- Do not add default comments explaining what code does — only comment non-obvious WHY
- Do not use `use_container_width=True` in `st.image` calls

---

## Current state (as of 2026-06-13)

### Done
- [x] `prompts/hijra_prompts.csv` — all 70 scenes with prompts, refs, respect_lock
- [x] Reference images uploaded to fal CDN for: kaaba_plaza, mecca_streets, env_desert, env_mountain_cave, costume_arab, costume_abyssinian, tents_bedouin
- [x] `refs_index.json` — CDN URL ↔ local path index built
- [x] `generate_keyframes.py` — full CLI for FLUX still generation + review + select
- [x] `app.py` — full Streamlit dashboard with Browse/Generate/Review/Export tabs
- [x] `resolve_export.py` — EDL + FCPXML + manifest generation
- [x] `model_test.py` — 7-model comparison script with dry-run
- [x] Motion presets (16 presets + Custom) in Generate tab
- [x] Multi-keyframe selection with per-image checkboxes
- [x] Ref image selection with per-image checkboxes and slot budget arithmetic
- [x] Metadata JSON sidecar on every generation
- [x] Video models: Seedance 1.5, Seedance 2.0 (ref + norefs), Kling, Veo 3.1, Wan 2.2, LTX Video 13B

### Pending / not started
- [ ] fal.ai billing — user must add payment method at fal.ai/dashboard → Billing before any generation
- [ ] Keyframe generation — no scenes have been generated yet (waiting on billing)
- [ ] Model comparison test — run `python model_test.py` on scene 008 once billing active (~$5.36 for all 7)
- [ ] Ref categories still empty: `animals/`, `night_moonlight/`, `motion/` — user downloads manually
- [ ] Audio narration — not yet recorded; TTS scratch track recommended first
- [ ] Tier B extension clips — generate after Tier A pilot approved
- [ ] Tier C atmosphere pool — 15 reusable B-roll clips, generate last

---

## Key fal.ai API patterns

```python
import fal_client, os
os.environ["FAL_KEY"] = "..."   # must be set before any call

# Image generation (FLUX)
result = fal_client.subscribe("fal-ai/flux/schnell", arguments={
    "prompt": "...",
    "num_images": 4,
    "image_size": "landscape_16_9",
    "num_inference_steps": 4,
})
urls = [img["url"] for img in result["images"]]

# Upload local file
cdn_url = fal_client.upload_file("/abs/path/to/image.png")

# I2V (image-to-video)
result = fal_client.subscribe("bytedance/seedance-1.5/fast/image-to-video", arguments={
    "prompt": "...",
    "image_url": cdn_url,
    "duration": 8,   # int for Seedance 1.5, str for others
})
video_url = result["video"]["url"]

# Seedance 2.0 reference-to-video (up to 9 images)
result = fal_client.subscribe("bytedance/seedance-2.0/fast/reference-to-video", arguments={
    "prompt": "... @Image1 defines architecture and lighting style.",
    "image_urls": [keyframe_url, ref1_url, ref2_url],   # slot 0 = start frame
    "duration": "8",
    "resolution": "720p",
    "aspect_ratio": "16:9",
    "generate_audio": False,
})
```

---

## Environment variables required

```bash
FAL_KEY=<from fal.ai dashboard>        # REQUIRED for generation
REPLICATE_API_TOKEN=unused
GOOGLE_API_KEY=unused
KLING_ACCESS_KEY=unused
KLING_SECRET_KEY=unused
```

Stored in `.env` (gitignored). Loaded with `python-dotenv` at the top of every script.

---

## Running the project

```bash
cd /home/alioo/Desktop/hijra_project
source venv/bin/activate

streamlit run app.py                                      # dashboard
python generate_keyframes.py --scene 008 --dry-run        # cost check
python generate_keyframes.py --scene 008                  # generate stills
python generate_keyframes.py --select 008 2               # approve candidate 2
python model_test.py --dry-run                            # 7-model cost table
python model_test.py --models wan-v2.2,ltx-video-13b      # budget test only
python resolve_export.py --approved approved/             # DaVinci export
```
