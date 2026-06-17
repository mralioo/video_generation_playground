# Hijra Video Pipeline

AI-generated cinematic video companion for a 30-minute Arabic audiobook reading of the Hijra (migration of Prophet Muhammad ﷺ from Mecca to Medina). Target platform: YouTube. Generation platform: **fal.ai exclusively**.

---

## Prerequisites

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (Mac / Windows / Linux)
- API keys: **fal.ai** (required) + **OpenAI** (optional — for AI prompt drafting)

---

## Quick start

```bash
# 1. Clone the repo
git clone <repo-url>
cd video_generation_playground

# 2. Create .env with your keys
cp .env.example .env     # then edit .env

# 3. Start the stack
./run.sh up
# or: docker compose up -d

# 4. Open the dashboard
open http://localhost:3000
```

> Everything runs inside Docker — no Python venv or local installs required.

---

## Configuration

Create `.env` in the project root:

```env
FAL_KEY=your_fal_api_key_here        # fal.ai → Settings → API Keys
OPENAI_KEY=your_openai_key_here      # optional — enables AI Draft + AI project generation
```

> `.env` is gitignored. Never commit it.

---

## Docker stack

| Container | Port | Role |
|---|---|---|
| `hijra-frontend` | 3000 | nginx serving React dashboard + proxying `/api/` and `/static/` |
| `hijra-backend` | 8000 (internal) | FastAPI — data, job queue, fal.ai calls |

```bash
./run.sh up          # start
./run.sh down        # stop
./run.sh build       # rebuild after code changes
./run.sh logs        # tail logs
./run.sh shell       # bash in backend container
```

---

## Dashboard tour

Navigate with the sidebar (or keys **1–4**):

### 1 — Plan
Per-shot wizard for the selected plan. Five steps:

| Step | What you do |
|---|---|
| **1 · AI Draft** | Paste a rough idea or leave blank → AI polishes the plan prompt |
| **2 · Prompt** | Edit MAIN / Sequence / Plan prompts and preview the cascade |
| **3 · Keyframe** | Generate still BG + CHAR candidates with any image model, drag into slots |
| **4 · Settings** | Pick video model, duration, camera motion, reference images |
| **5 · Generate** | Final check + submit to fal.ai, track job progress |

Pick a plan from the **sequence list in the sidebar**. Use **Back / Next** to move through steps; nothing is sent to fal.ai until you click **Generate** in step 5.

### 2 — Assets
Character and place asset library. For each asset you can:
- Create an asset with name, description, type (character / place), tags
- Generate a reference image via any image model (with optional reference upload)
- Generated images appear automatically in the Keyframe image pool

### 3 — Export
Download approved clips and generate a **DaVinci Resolve** timeline (EDL + FCPXML).

### 4 — Manage
- **Generate project from brief**: paste a treatment → OpenAI generates sequences + plans
- **Archive & reset**: backs up current project to `.legacy.json` and clears plans
- Edit metadata: sequence/plan titles, descriptions, locations

---

## 5-step wizard — detailed

### Step 3 · Keyframe

Two generate panels (BG / CHAR) at the bottom of the page:
- Pick an **image model** and set how many candidates to generate (1–4)
- Edit the prompt (pre-filled from the plan prompt)
- Click **Generate** — candidates appear in the image pool under `bg candidates` / `char candidates` folders

Image pool (top of page) shows:
1. **Generated keyframe candidates** (current plan) — highlighted, auto-opens after generation
2. **Asset images** (characters + places from Assets page)
3. **Static refs/** folders (manually curated reference images)

Drag or carry-click any image into one of three slots:
- **BG / Place** (`start_image_url`) — scene background / establishing frame
- **Character** (`@Element1`) — character portrait for identity reference
- **Prev frame** (`@Element2`) — last frame of preceding shot for transition continuity (auto-filled or drag to override)

### Step 4 · Settings

- Select **video model** (model limits max refs automatically)
- Set **duration** and **camera motion preset**
- Pick **reference images**: choose from generated candidates + asset images
  - Click **BG** / **CH** below any thumbnail to assign it as a keyframe slot
  - Click the thumbnail itself to add it as an extra ref (up to model max)

### Step 5 · Generate

Preview the assembled API request, check compliance badge, click **Generate video**. A timer runs while the job is in progress. On completion the clip appears in the Results section at the bottom.

---

## Project data — `hijra_project.json`

All sequences and plans are stored in `hijra_project.json` at the repo root. The structure:

```
Project
└── MainPrompt          — visual style, colour palette, respect rules, global directives
└── Sequence[]
    ├── id, title_ar, description, location, primary_prompt
    └── PlanPrompt[]
        ├── id, scene_ar, tier, priority, duration, model
        ├── plan_prompt
        └── respect_lock (bool)
```

### Cascade architecture

Every prompt sent to fal.ai is assembled at generation time:

```
FINAL_PROMPT = MAIN.visual_style + MAIN.color_palette + MAIN.global_directives
             + MAIN.respect_rules + MAIN.negative_essentials
             + Sequence.primary_prompt
             + Plan.plan_prompt
             + transition cue (if any)
```

Edit any layer in **Step 2 · Prompt** — changes take effect immediately.

---

## Adding reference images

Place images in `refs/<folder-name>/`. The backend scans `refs/` on startup and exposes all subdirectories as pools in the keyframe step.

```
refs/
├── kaaba_plaza/          # environment refs
│   ├── 01.jpg
│   └── 02.jpg
├── mecca_streets/
└── costumes/             # character clothing refs
```

Sub-folders starting with `costume` are treated as character-tone images.

---

## Video models

Configured in `pipeline/models.py`. Add a new entry there and it appears everywhere automatically.

| Key | Use for | $/s | Max refs |
|---|---|---|---|
| `seedance-v1.5-fast` | Default — all Tier A + B-roll | $0.049 | — |
| `seedance-v1.5-pro` | Hero shots (end-frame control, native audio) | $0.052 | — |
| `seedance-v2-ref` | Hero + style refs (up to 9 images) | $0.242 | 9 |
| `kling-fast` | Human figures / crowds (Kling v3 Pro) | $0.112 | 3 |
| `veo-3.1` | Ambient audio scenes | $0.20 | — |
| `wan-v2.2` | Budget bulk scenes (580p) | $0.060 | — |
| `ltx-video-13b` | Cheapest; environment / B-roll | $0.004 | — |

### Kling reference images (elements API)

Kling uses `elements[0]` — requires **both** `frontal_image_url` (character identity) **and** `reference_image_urls` (style refs). Max 3 refs total. The pipeline assigns:
- `frontal_image_url` = character keyframe (or first extra ref)
- `reference_image_urls` = remaining refs

---

## Image models (for keyframe generation)

Configured in `pipeline/models.py` under `IMG_MODELS`.

| Key | Model | $/img |
|---|---|---|
| `nano-banana-pro` | Google Gemini 3 Pro Image | $0.03 |
| `nano-banana-2` | Imagen 3 | $0.04 |
| `flux-kontext` | FLUX Kontext Pro | $0.04 |
| `flux-pro-ultra` | FLUX 1.1 Pro Ultra | $0.06 |
| `flux-pro` | FLUX 1.1 Pro | $0.05 |
| `recraft-v3` | Recraft v3 | $0.04 |
| `flux-schnell` | FLUX Schnell (fastest/cheapest) | $0.003 |

---

## Compliance gate

`pipeline/compliance.py` — deterministic, code-level check on every prompt **before** generation. Never delegated to the LLM.

Flags:
- Any of the 8 restricted figures (Prophet Muhammad ﷺ, Abu Bakr, Ali, Umar, Uthman, Bilal, Khadijah, Aisha) without a nearby symbolic qualifier (from behind / shadow / hands / clothing / silhouette / POV)
- Face-violation language when `respect_lock=true`

**Respect rules (non-negotiable):**
1. The Prophet ﷺ is the camera — first-person POV, no visible face, ever
2. No generated frame may show the face of any restricted figure
3. `respect_lock=true` shots require a keyframe before animation — T2V blocked
4. Persecution scenes: implied violence only (raised implement → cut; no impact shown)

The compliance badge is visible in **Step 2 · Prompt** and **Step 5 · Generate**.

---

## File structure

```
.
├── backend/
│   ├── server.py             # FastAPI — all API endpoints, job queue
│   ├── requirements.txt      # Python deps
│   └── Dockerfile
│
├── react_frontend/
│   ├── Hijra Dashboard.html  # Entry point — loads all JSX scripts
│   ├── data.jsx              # Boot loader — fetches all HIJRA global data
│   ├── ui.jsx                # Shared UI primitives + ErrorBoundary
│   ├── shell.jsx             # Sidebar, topbar, nav
│   ├── tweaks-panel.jsx      # Tweaks panel (accent, density, kfMode)
│   ├── app.jsx               # Root app, PlanPage wizard state
│   ├── wizard.jsx            # Steps 0–3 (AI Draft, Prompt, Settings)
│   ├── keyframe.jsx          # Step 2 — keyframe slots + image pool + generate
│   ├── results.jsx           # Step 4 (Generate) + clip results list
│   ├── pages.jsx             # Assets, Export, Manage pages
│   ├── nginx.conf
│   └── Dockerfile
│
├── pipeline/
│   ├── models.py             # VIDEO_MODELS, IMG_MODELS, MOTION_PRESETS
│   ├── schema.py             # Pydantic: Project, Sequence, PlanPrompt, etc.
│   ├── cascade.py            # resolve_cascade() — assemble final prompt
│   ├── compliance.py         # check_compliance() — respect-rule gate
│   ├── fal_utils.py          # upload_local_or_url(), download_to()
│   ├── ai_draft.py           # AI sequence generation from brief (OpenAI)
│   ├── prompt_ai.py          # OpenAI prompt-refinement layer (optional)
│   ├── assets.py             # Asset catalog loader (for AI context)
│   ├── assets.csv            # Static asset catalog
│   └── paths.py              # Path helpers: seq_id_of(), keyframe_path(), …
│
├── tests/
│   └── test_cascade_compliance.py
│
├── refs/                     # Reference images (curated manually)
│   └── <folder>/             # Each subfolder = one pool in the keyframe picker
│
├── keyframes/                # Generated still candidates + selected frames
│   └── <seq_id>/<plan_id>/
│       ├── bg/               # BG slot candidates (01.png, 02.png, …)
│       ├── char/             # CHAR slot candidates
│       └── slots.json        # Saved slot assignments (bg, char, prevOverride)
│
├── raw_clips/                # Generated video clips + JSON sidecars
├── approved/                 # Keeper clips
├── exports/resolve/          # EDL / FCPXML / JSON manifest
├── prompts/                  # Legacy CSV data (reference)
├── archive/                  # Superseded scripts (Streamlit era)
├── docs/                     # Design docs and playbooks
│
├── hijra_project.json        # Main project data (sequences + plans)
├── assets.json               # Asset library (characters + places with images)
├── docker-compose.yml
├── Makefile
├── run.sh
└── .env                      # API keys — NEVER COMMIT
```

---

## Development

Edit frontend files → rebuild:
```bash
docker compose build frontend && docker compose up -d
```

Edit backend files → rebuild:
```bash
docker compose build backend && docker compose up -d
```

Or rebuild everything:
```bash
./run.sh build && ./run.sh up
```

Backend logs (includes fal.ai call details + errors):
```bash
./run.sh logs
# or
docker compose logs -f backend
```

Frontend errors are logged to `debug_frontend.log` in the repo root (captured from `window.onerror`).

---

## Post-production

After generating and approving clips:

```bash
# Generate DaVinci Resolve timeline
python resolve_export.py --approved approved/ --out exports/resolve/
# Import exports/resolve/hijra_timeline.fcpxml in DaVinci Resolve

# FFmpeg rough assembly (no narration)
python assemble.py

# With narration + music
python assemble.py --narration audio/narration.wav --music audio/bg_music.mp3 --output exports/final.mp4
```

---

## Budget estimate

| Item | Count | Model | Est. cost |
|---|---|---|---|
| Keyframe candidates (3/plan) | ~210 | FLUX Schnell | ~$0.63 |
| Tier A clips | 70 × 8s | Seedance 1.5 | ~$27 |
| Hero scenes | 10 × 8s | Seedance 2.0 ref | ~$19 |
| Tier B/C | 30 × 8s | Seedance 1.5 | ~$12 |
| Reruns (~30%) | ~30 clips | mixed | ~$7 |
| **Total** | ~140 clips | | **~$66** |

---

## Running tests

```bash
python -m pytest tests/ -v
```
