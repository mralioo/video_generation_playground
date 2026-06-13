# Hijra Video Project

AI-generated cinematic video companion for a 30-minute Arabic audiobook reading of the Hijra (migration of Prophet Muhammad ﷺ from Mecca to Medina). Target platform: YouTube. Generation platform: **fal.ai exclusively**.

---

## Quick start

```bash
cd ~/Desktop/hijra_project
source venv/bin/activate

# Launch the dashboard
streamlit run app.py

# Or generate keyframes from the CLI
python generate_keyframes.py --scene 008 --dry-run
python generate_keyframes.py --scene 008
```

---

## Setup

**Prerequisites:** Python 3.10+, FFmpeg, venv already created at `./venv`

```bash
source venv/bin/activate
pip install -r requirements.txt
```

**Environment — copy and fill `.env`:**
```
FAL_KEY=your_fal_api_key_here          # fal.ai → Settings → API Keys
REPLICATE_API_TOKEN=unused_for_now
GOOGLE_API_KEY=unused_for_now
```

> `.env` is gitignored and must never be committed.

---

## Project structure

```
hijra_project/
│
├── pipeline/                 # Shared library — single source of truth
│   ├── models.py             # VIDEO_MODELS, IMG_MODELS, MOTION_PRESETS
│   └── fal_utils.py          # Upload/download helpers
│
├── app.py                    # Streamlit dashboard (main UI)
├── generate_keyframes.py     # CLI: generate FLUX still candidates per scene
├── generate_hijra.py         # CLI: batch runner for all 70 scenes
├── model_test.py             # CLI: compare all video models on scene 008
├── resolve_export.py         # EDL + FCPXML + JSON manifest for DaVinci Resolve
├── assemble.py               # FFmpeg rough-cut + audio mix
├── run.sh                    # Quick launcher: ./run.sh app|keyframes|batch|test|…
│
├── prompts/
│   └── hijra_prompts.csv     # Master shot list — 70 scenes
│
├── refs/                     # Reference image collections (curated manually)
│   ├── kaaba_plaza/
│   ├── mecca_streets/
│   └── …
├── refs_prepped/             # CDN-uploaded versions (auto-managed)
├── refs_index.json           # CDN URL ↔ local path mapping
│
├── keyframes/                # Still image candidates
│   ├── 008/                  # 01.png … 04.png (FLUX candidates)
│   └── 008.png               # Promoted keyframe → used for I2V
│
├── raw_clips/                # Generated videos, one subfolder per scene
│   └── 008/
│       ├── 008_seedance-v2-ref_20260613.mp4
│       └── 008_seedance-v2-ref_20260613.json  # metadata sidecar
│
├── approved/                 # Keeper clips (moved here after review)
├── exports/resolve/          # EDL / FCPXML / manifest files
├── audio/                    # Narration + background music
├── logs/                     # JSONL generation logs
│
├── archive/                  # Superseded code (kept for reference)
│   ├── clients/              # Multi-platform wrappers (not used — fal.ai only)
│   ├── batch_pipeline.py     # Old multi-platform batch runner
│   ├── generator.py          # Old multi-platform router
│   ├── config.py             # Superseded by pipeline/models.py
│   └── …
│
├── .env                      # API keys — NEVER COMMIT
├── .gitignore
├── requirements.txt
└── venv/
```

### To add a new model
Edit **only** `pipeline/models.py` — add one entry to `VIDEO_MODELS`. All scripts (`app.py`, `generate_hijra.py`, `model_test.py`) pick it up automatically.

---

## Workflow

### 1 — Generate still keyframe candidates
```bash
python generate_keyframes.py --scene 008          # 4 FLUX Schnell candidates
python generate_keyframes.py --review 008          # open in image viewer
python generate_keyframes.py --select 008 2        # promote candidate 2
```

### 2 — Animate in the dashboard
```bash
streamlit run app.py
```
- **Browse** tab: read scene metadata, view refs
- **Generate** tab: pick model, motion preset, keyframe(s), ref images → submit
- **Review** tab: play generated clips, approve/reject
- **Export** tab: generate EDL + FCPXML for DaVinci Resolve

### 3 — Model comparison test (run once)
```bash
python model_test.py --dry-run          # cost estimate (no API calls)
python model_test.py                    # run all 7 models on scene 008
python model_test.py --models wan-v2.2,ltx-video-13b   # budget-only
```

### 4 — Export to DaVinci Resolve
```bash
python resolve_export.py --approved approved/ --out exports/resolve/
# DaVinci: File → Import → Timeline → .fcpxml or .edl
```

---

## Video model registry

| Key | Endpoint | $/s | 8s cost | Use for |
|---|---|---|---|---|
| `seedance-v1.5-fast` | `bytedance/seedance-1.5/fast/image-to-video` | $0.022 | $0.18 | Default — all Tier A & B-roll |
| `seedance-v2-ref` | `bytedance/seedance-2.0/fast/reference-to-video` | $0.242 | $1.94 | Hero scenes + style refs (up to 9 imgs) |
| `seedance-v2-norefs` | same model, ref mode off | $0.242 | $1.94 | Quality baseline (ablation) |
| `kling-fast` | `fal-ai/kling-video/v2.6/pro/image-to-video` | $0.112 | $0.90 | Scenes with human faces/crowds |
| `veo-3.1` | `fal-ai/veo3.1/image-to-video` | $0.030 | $0.24 | Scenes needing ambient audio |
| `wan-v2.2` | `fal-ai/wan/v2.2-a14b/image-to-video` | $0.060 | $0.48 | Budget bulk scenes (580p) |
| `ltx-video-13b` | `fal-ai/ltx-video-13b-distilled` | ~flat | ~$0.04 | Cheapest; environment/B-roll |

---

## The CSV schema (`prompts/hijra_prompts.csv`)

| Column | Description |
|---|---|
| `id` | Scene number, 001–070 |
| `scene_ar` | Arabic scene title |
| `image_path` | Path to approved keyframe (set by `--select`) |
| `ref_urls` | Pipe-separated CDN URLs for style reference images |
| `prompt` | English video generation prompt |
| `negative_prompt` | Exclusion list (used by Kling, Veo only) |
| `model` | Default model key for this scene |
| `duration` | Clip duration in seconds (8 or 10) |
| `priority` | `hero` / `normal` / `atmosphere` |
| `respect_lock` | `yes` = keyframe mandatory, T2V blocked |
| `tier` | `A` (primary) / `B` (extension) / `C` (atmosphere) |
| `notes` | Director notes |

---

## Respect & sensitivity constraints

These rules are **non-negotiable** and enforced in code (`respect_lock` column):

1. **The Prophet ﷺ is the camera** — first-person POV, no visible face, ever.
2. No reference image or generated frame may show the face of النبي ﷺ or the main companions (Abu Bakr, Ali, Umar, Uthman, Bilal, Khadijah, Aisha).
3. `respect_lock=yes` scenes block T2V in the dashboard; a human-approved keyframe is required before any animation.
4. Never animate a non-compliant keyframe "hoping the video fixes it."
5. Persecution scenes (27–29, 31, 39): implied violence only — raised implement, cut to reaction, no impact shown.
6. Scene 28 (استشهاد سمية): show raised spear → cut to sky/fade. Never the impact.

---

## Budget projection

| Item | Count | Model | Est. cost |
|---|---|---|---|
| FLUX keyframe candidates (4/scene) | 280 imgs | FLUX Schnell | ~$0.84 |
| Tier A primary clips | 70 × 8s | Seedance 1.5 | ~$12 |
| Iteration tax (~40% reruns) | 28 × 8s | Seedance 1.5 | ~$5 |
| Hero scenes (upgraded) | 10 × 8s | Seedance 2.0 ref | ~$19 |
| Tier B extensions | 15 × 8s | Seedance 1.5 | ~$3 |
| Tier C atmosphere pool | 15 × 10s | Seedance 1.5 | ~$3.50 |
| Model tests | 7 clips | mixed | ~$5.36 |
| **Total** | ~145 clips | | **~$49** |

---

## Metadata sidecar format

Every generated `.mp4` gets a `.json` sidecar in the same folder:

```json
{
  "version": 1,
  "scene_id": "008",
  "scene_ar": "الكعبة ليلاً",
  "generated_at": "2026-06-13T12:00:00",
  "model_key": "seedance-v2-ref",
  "endpoint": "bytedance/seedance-2.0/fast/reference-to-video",
  "mode": "ref",
  "duration_s": 8,
  "prompt": "…",
  "negative_prompt": "",
  "keyframe_path": "keyframes/008.png",
  "ref_urls": ["https://…"],
  "cost_usd": 1.936,
  "elapsed_s": 42.3,
  "video_url": "https://…",
  "approved": false
}
```

---

## Key decisions & rationale

- **I2V as default** (not T2V): cheaper to reject a still than a video; enforces respect compliance deterministically.
- **fal.ai only**: simplest billing, best Seedance 2.0 reference-to-video support.
- **English prompts**: all 70 prompts are in English — measurably better model adherence than Arabic prompts.
- **Slow motion only**: every prompt uses slow camera/subject movement so clips can be retimed ±25% in the edit without artifacts.
- **DaVinci Resolve for edit**: EDL + FCPXML export built-in; final audio mix done there.
