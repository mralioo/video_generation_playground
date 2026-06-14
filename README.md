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
python generate_keyframes.py --scene S001P001 --dry-run
python generate_keyframes.py --scene S001P001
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
│   ├── fal_utils.py          # Upload/download helpers
│   ├── schema.py             # Pydantic Project/Sequence/PlanPrompt JSON schema
│   ├── cascade.py            # resolve_cascade(): MAIN + sequence + plan prompt
│   ├── compliance.py         # Deterministic respect-rule compliance gate
│   └── prompt_ai.py           # OpenAI Structured-Outputs prompt layer (opt-in)
│
├── app.py                    # Streamlit dashboard (main UI)
├── generate_keyframes.py     # CLI: generate FLUX still candidates per scene
├── generate_hijra.py         # CLI: batch runner for all 70 scenes (I2V-only)
├── model_test.py             # CLI: compare all video models on scene 008
├── resolve_export.py         # EDL + FCPXML + JSON manifest for DaVinci Resolve
├── assemble.py               # FFmpeg rough-cut + audio mix
├── migrate_csv_to_json.py    # CSV ↔ hijra_project.json migration / export
├── compliance_check.py       # CLI: scan a CSV for respect-rule violations
├── hijra_project.json        # Generated — Sequence→Plan cascade project file
├── run.sh                    # Quick launcher: ./run.sh app|keyframes|batch|test|migrate|…
├── tests/                    # pytest — cascade + compliance + migration round-trip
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
├── keyframes/                # Still image candidates, nested per sequence
│   └── S001/
│       ├── S001P001/         # 01.png … 04.png (FLUX candidates)
│       └── S001P001.png       # Promoted keyframe → used for I2V
│
├── raw_clips/                # Generated videos, nested per sequence/plan
│   └── S001/
│       └── S001P001/
│           ├── S001P001_seedance-v2-ref_20260613_120000.mp4
│           └── S001P001_seedance-v2-ref_20260613_120000.json  # metadata sidecar
│
├── approved/                 # Keeper clips (moved here after review)
│   └── S001/
│       └── S001P001.mp4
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

### ID scheme

Every sequence has an id `S{NNN}` (`S001`..`S018`, sequential per
`NARRATIVE_SEQUENCES`), and every plan within a sequence has a composite id
`{seq_id}P{NNN}` (e.g. `S001P001`, `S001P002`, ...). This composite plan id is
the single canonical id used everywhere — the CSV `id` column, `image_path`,
`hijra_project.json`, on-disk artifact paths, the dashboard sidebar, and every
CLI `--scene`/`--scenes`/`--only`/`--review`/`--select` argument.
`pipeline/paths.py` is the single source of truth for deriving on-disk paths
from a plan id (`keyframe_path`, `keyframe_candidates_dir`, `approved_path`,
`raw_clips_dir`, `seq_id_of`).

> **Known caveat:** `refs/build_refs.py` (offline reference-curation tool, not
> in the dashboard's live path) and `refs_map.csv`'s `scene_id` column still
> use the old zero-padded `"001".."070"` ids and do **not** match the new
> composite plan ids. Re-keying `refs_map.csv` to composite ids is a follow-up
> task before `--inject` is run again.

### To add a new model
Edit **only** `pipeline/models.py` — add one entry to `VIDEO_MODELS`. All scripts (`app.py`, `generate_hijra.py`, `model_test.py`) pick it up automatically.

---

## Workflow

### 1 — Generate still keyframe candidates
```bash
python generate_keyframes.py --scene S001P001          # 4 FLUX Schnell candidates
python generate_keyframes.py --review S001P001          # open in image viewer
python generate_keyframes.py --select S001P001 2        # promote candidate 2
```

### 2 — Animate in the dashboard
```bash
streamlit run app.py
```
- **📋 Plan** tab: a 4-step wizard per plan — **Prompt** (edit MAIN/sequence/plan
  cascade, view the resolved prompt) → **Keyframe** (generate/select a still) →
  **Video settings** (model, duration, motion, keyframe(s) + refs) →
  **Review & generate** (final read-only check, compliance gate, then submit).
  Use **Next / Back** to move between steps; nothing is sent to fal.ai until
  you click **Generate** on the Review step. A sequence header above the
  wizard shows the plan count, main characters, location, and lets you jump
  between sibling plans in the same sequence.
- **🖼 References** tab: view reference images/videos assigned to this scene
- **▶️ Results** tab: play generated clips, approve/reject
- **🎬 Export** tab: generate EDL + FCPXML for DaVinci Resolve
- **🗂 Manage** tab: create new sequences/plans and edit existing ones —
  `title_ar`, `location`, `description`, `primary_prompt`,
  `characters_present` per sequence; per-plan `scene_ar`, `tier`, `priority`,
  `duration`, `model`, `respect_lock`, `notes`, reordering, moving between
  sequences, and deleting. Edits write to `hijra_project.json` and sync to
  `prompts/hijra_prompts.csv` so the rest of the dashboard sees them
  immediately.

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

Corrected June 2026 against fal.ai — see `pipeline/models.py` docstring and
`IMPLEMENTATION_REPORT.md` for the before/after audit (two entries were
materially wrong: a non-existent Seedance endpoint, and Veo 3.1 priced ~6.7x
too cheap).

| Key | Endpoint (I2V) | $/s | 8s cost | Use for |
|---|---|---|---|---|
| `seedance-v1.5-fast` | `fal-ai/bytedance/seedance/v1/pro/fast/image-to-video` | $0.0486 | $0.39 | Default — all Tier A & B-roll |
| `seedance-v1.5-pro` | `fal-ai/bytedance/seedance/v1.5/pro/image-to-video` | $0.052 | $0.42 | Hero/normal — end-frame control + native audio |
| `seedance-v2-ref` | `bytedance/seedance-2.0/fast/reference-to-video` | $0.2419 | $1.94 | Hero scenes + style refs (up to 9 imgs) |
| `seedance-v2-norefs` | same model, ref mode off | $0.2419 | $1.94 | Quality baseline (ablation) |
| `kling-fast` | `fal-ai/kling-video/v3/pro/image-to-video` | $0.112 | $0.90 | Scenes with human faces/crowds |
| `veo-3.1` | `fal-ai/veo3.1/image-to-video` | $0.20 ($0.40 w/ audio) | $1.60 | Scenes needing ambient audio |
| `wan-v2.2` | `fal-ai/wan/v2.2-a14b/image-to-video` | $0.060 | $0.48 | Budget bulk scenes (580p) |
| `ltx-video-13b` | `fal-ai/ltx-video-13b-distilled` | $0.004 | ~$0.03 | Cheapest; environment/B-roll |

---

## JSON cascade architecture (`hijra_project.json`)

The CSV remains the canonical 70-scene data entry point, but every scene's
final prompt can now also be expressed as a **Sequence → Plan cascade**:

```
FINAL_PROMPT = MAIN (visual_style + color_palette + global_directives
                      + respect_rules + negative_essentials)
             + SEQUENCE.primary_prompt
             + PLAN.plan_prompt
             + transition cue (if any)
```

- `pipeline/schema.py` — Pydantic models: `Project`, `MainPrompt`, `Character`,
  `Sequence` (`id`, `title_ar`, `description`, `primary_prompt`, `location`,
  `characters_present`, `plans`, `plan_count`), `PlanPrompt`, `Transition`.
  `Sequence.description` is a display-only English narrative summary of the
  beat (never part of `resolve_cascade()`); `Sequence.primary_prompt` is a
  short shared scene-setting line that *is* part of the cascade.
- `pipeline/cascade.py` — `resolve_cascade(plan, sequence, main)` resolves the
  final prompt string at generation time (never stored flattened).
  `cascade_breakdown(plan, sequence, main)` returns the same layers split out
  and labeled for the dashboard's "How this prompt is built" view — it does
  not change what's sent to the model.
- `migrate_csv_to_json.py` — converts `prompts/hijra_prompts.csv` →
  `hijra_project.json`. Rows are grouped into `Sequence`s using
  `NARRATIVE_SEQUENCES`, a fixed list of narrative beats covering the 70-scene
  Hijra storyline (each beat = one or more consecutive shots sharing a
  location/story moment), each with a curated `description` and
  `primary_prompt`. On the current CSV this produces **18 sequences
  (17 multi-plan)**. Each `Sequence.location` is a short display-only
  place/setting summary, and `Sequence.characters_present` is the union of
  restricted figures (from `pipeline.compliance.RESTRICTED_FIGURES`) and a
  small `EXTRA_CHARACTERS` map of named non-restricted characters pulled from
  `notes` — neither affects `resolve_cascade()`.

```bash
./run.sh migrate                                  # CSV -> hijra_project.json
./run.sh export-csv prompts/hijra_prompts_exported.csv   # JSON -> flat CSV (cascade-resolved)
```

`resolve_cascade()` for every plan = `MAIN + SEQUENCE.primary_prompt +
plan_prompt` — the existing CSV prompt plus the MAIN visual-style/respect-
rules prefix and the sequence's shared scene-setting line.
`check_compliance()` strips the MAIN prefix (`exclude_prefix=resolve_main(main)`)
before scanning, so it only flags real issues in the sequence/plan content.
`export_flat_csv()` writes the resolved prompt back into the legacy 12-column
CSV format so `generate_keyframes.py` / `generate_hijra.py` /
`resolve_export.py` keep working unchanged. The **🗂 Manage** tab in the
dashboard is the easiest way to create/edit sequences and plans — it keeps
`hijra_project.json` and the CSV in sync automatically.

---

## Compliance gate (`pipeline/compliance.py`)

A **deterministic, code-level** gate — never the LLM — checks every prompt
before generation:

- `check_compliance(prompt, respect_lock)` — flags any of the 8 restricted
  figures (Prophet Muhammad ﷺ + Abu Bakr, Ali, Umar, Uthman, Bilal, Khadijah,
  Aisha) mentioned without a nearby symbolic qualifier (from behind / shadow /
  hands / clothing / silhouette / POV), and flags face-violation language
  ("face", "looks at camera", "portrait", …) when `respect_lock=true`.
- `assert_keyframe_required(respect_lock, keyframe)` — raises
  `ComplianceError` if a `respect_lock=yes` scene has no approved keyframe.

```bash
./run.sh compliance                       # scan prompts/hijra_prompts.csv
./run.sh compliance prompts/other.csv     # scan a different CSV
```

This is wired into `generate_hijra.py` (every scene is checked before
submission — violations are skipped and logged, batch continues) and shown as
an informational badge in the dashboard's "Preview final prompt" expander.

> Running `./run.sh compliance` against the current `prompts/hijra_prompts.csv`
> flags 27/70 scenes (mostly "Ali"/"face" mentioned without a symbolic
> qualifier in `respect_lock=yes` prompts). These are **pre-existing prompt
> wording issues surfaced by the new gate**, not regressions — see
> `IMPLEMENTATION_REPORT.md` for the full list. Recommended fix: add
> "from behind" / "hands only" / "POV" language to those prompts before
> generating those scenes.

---

## I2V-only canonical pipeline

`generate_hijra.py` now **requires an approved keyframe for every scene by
default**. A scene with no `image_path` is skipped with an `I2V_ONLY` error
unless `--allow-t2v` is passed — and `respect_lock=yes` scenes are **never**
allowed text-to-video, even with that flag (enforced by
`assert_keyframe_required`).

```bash
python generate_hijra.py --csv prompts/hijra_prompts.csv --dry-run   # cost + skip preview
python generate_hijra.py --csv prompts/hijra_prompts.csv --allow-t2v # non-canonical testing only
```

---

## OpenAI prompt-refinement layer (optional, off by default)

`pipeline/prompt_ai.py` adds an OpenAI Structured-Outputs layer that expands a
`Sequence`'s plans into refined, cascade-ready prompts (`expand_sequence()`)
and polishes/translates single prompts (`polish_prompt()`). It is **disabled
by default**:

```python
OPENAI_AVAILABLE = bool(os.getenv("OPENAI_KEY"))  # False unless set
```

To enable: set `OPENAI_KEY=...` in `.env` (and optionally `OPENAI_MODEL`,
default `gpt-5.4-mini`, and `OPENAI_POLISH_MODEL`, default `gpt-4.1-mini`).
The LLM is never the compliance authority — every `final_prompt` it returns is
re-checked with `pipeline.compliance.check_compliance()`; violations trigger a
self-healing re-ask (up to 2 retries), and persistent violations are tagged
`MANUAL_REVIEW_REQUIRED` rather than shipped silently. Not yet wired into the
Streamlit UI (importable module only — see `IMPLEMENTATION_REPORT.md` for
deferred work).

---

## The CSV schema (`prompts/hijra_prompts.csv`)

| Column | Description |
|---|---|
| `id` | Composite plan id, e.g. `S001P001` (see "ID scheme" above) |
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
  "scene_id": "S001P001",
  "scene_ar": "الكعبة ليلاً",
  "generated_at": "2026-06-13T12:00:00",
  "model_key": "seedance-v2-ref",
  "endpoint": "bytedance/seedance-2.0/fast/reference-to-video",
  "mode": "ref",
  "duration_s": 8,
  "prompt": "…",
  "negative_prompt": "",
  "keyframe_path": "keyframes/S001/S001P001.png",
  "ref_urls": ["https://…"],
  "cost_usd": 1.936,
  "elapsed_s": 42.3,
  "video_url": "https://…",
  "approved": false
}
```

---

## Key decisions & rationale

- **I2V as default** (not T2V): cheaper to reject a still than a video; enforces respect compliance deterministically. Now hard-enforced in `generate_hijra.py` — see "I2V-only canonical pipeline" above.
- **fal.ai only**: simplest billing, best Seedance 2.0 reference-to-video support.
- **English prompts**: all 70 prompts are in English — measurably better model adherence than Arabic prompts.
- **Slow motion only**: every prompt uses slow camera/subject movement so clips can be retimed ±25% in the edit without artifacts.
- **DaVinci Resolve for edit**: EDL + FCPXML export built-in; final audio mix done there.
- **JSON cascade over flat CSV**: `hijra_project.json` lets respect-rules/style live in one `MainPrompt` instead of being copy-pasted into all 70 rows, while `export_flat_csv()` keeps the CSV-based scripts working unchanged.
- **Compliance gate is deterministic code, not the LLM**: `pipeline/compliance.py` is the single source of truth for respect-rule enforcement; the optional OpenAI layer is re-checked against it, never trusted on its own.

---

## Running tests

```bash
python -m pytest tests/ -v
```
