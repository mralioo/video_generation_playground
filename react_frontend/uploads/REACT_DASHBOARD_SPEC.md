# Hijra Video Generation Dashboard — React Rebuild Spec

## Goal

Build a full-stack React + FastAPI dashboard that replaces a Streamlit app for managing an AI-generated Arabic audiobook video pipeline ("الهجريَّة — The Hijra").

The dashboard lets a director:
1. Browse sequences/plans (shots)
2. Edit prompts via a 4-step wizard
3. Generate still keyframe candidates (image models)
4. Assign keyframes to 3 slots via pick-and-place UI
5. Configure video generation settings
6. Generate videos via fal.ai API
7. Review, approve, and export clips for DaVinci Resolve
8. Use AI (OpenAI) to draft new sequences from raw Arabic text
9. Manage the project structure (add/edit/delete sequences and plans)

---

## Tech Stack

### Frontend
- **React 18** + **TypeScript**
- **Vite** (build tool)
- **Tailwind CSS v3** + **shadcn/ui** component library
- **TanStack Query v5** (server state, caching, mutations)
- **React Router v6** (client-side navigation)
- **Zustand** (lightweight client state — wizard step, picking state)
- **@dnd-kit/core** (drag-and-drop for keyframe pool)
- **react-player** (video playback)
- **axios** (HTTP client)

### Backend
- **FastAPI** (Python 3.11+)
- **uvicorn** server
- Reuse ALL existing pipeline modules: `pipeline/cascade.py`, `pipeline/compliance.py`, `pipeline/models.py`, `pipeline/schema.py`, `pipeline/paths.py`, `pipeline/assets.py`, `pipeline/ai_draft.py`
- `fal_client` Python package for fal.ai calls
- `openai` Python package for AI draft generation
- Static file serving for `refs/`, `keyframes/`, `raw_clips/`, `approved/`

### File Layout (existing, must not change)
```
/                             ← project root
├── hijra_project.json        ← Project JSON (sequences + plans + main prompt)
├── prompts/hijra_prompts.csv ← flat CSV mirror (kept in sync)
├── refs/                     ← reference image folders (by category)
│   ├── kaaba_plaza/
│   ├── mecca_streets/
│   ├── costume_arab/
│   └── ...
├── refs_index.json           ← { "relative/path.jpg": { "url": "fal-cdn-url" } }
├── keyframes/
│   └── <seq_id>/
│       ├── <plan_id>.png             ← selected BG keyframe (start_image_url)
│       ├── <plan_id>_char.png        ← selected CHAR keyframe (@Element1)
│       └── <plan_id>/
│           ├── bg/01.png … 04.png    ← BG candidates
│           └── char/01.png … 04.png  ← CHAR candidates
├── raw_clips/
│   └── <seq_id>/<plan_id>/
│       ├── <plan_id>_<model>_<ts>.mp4
│       └── <plan_id>_<model>_<ts>.json  ← generation metadata sidecar
├── approved/
│   └── <seq_id>/<plan_id>.mp4       ← approved clip (one per plan)
└── exports/
    ├── keyframes/<seq_id>/           ← auto-exported KF batches
    ├── videos/<seq_id>/              ← auto-exported video JSON sidecars
    ├── sequences/<seq_id>/           ← grouped approved clips + metadata
    └── resolve/                      ← EDL / FCPXML / manifest files
```

---

## Data Models (TypeScript interfaces)

```typescript
interface MainPrompt {
  visual_style: string;
  color_palette: string;
  negative_essentials: string;
  respect_rules: string;
  global_directives: string;
}

interface Character {
  name: string;
  restricted: boolean;
  depiction: string | null;
  role_archetype: string | null;
  attire: string | null;
  physical: string | null;
  reference_assets: string[];
}

interface Transition {
  into_plan_id: string;
  cue: string;
}

interface PlanPrompt {
  id: string;               // "S001P001"
  scene_ar: string;         // Arabic title
  tier: "A" | "B" | "C";
  priority: "hero" | "normal" | "atmosphere";
  respect_lock: boolean;
  model: string;            // key in VIDEO_MODELS
  duration: number;         // seconds
  image_path: string;       // relative path to BG keyframe
  ref_urls: string[];       // fal CDN URLs for style refs
  plan_prompt: string;
  negative_prompt: string;
  transition: Transition | null;
  restricted_figures_present: string[];
  cascade_resolved: string | null;
  notes: string;
}

interface Sequence {
  id: string;               // "S001"
  title_ar: string;
  description: string;      // English, display-only
  primary_prompt: string;   // prepended to every plan_prompt in cascade
  location: string;
  characters_present: string[];
  plans: PlanPrompt[];
}

interface Project {
  main_prompt: MainPrompt;
  characters: Character[];
  sequences: Sequence[];
}

interface VideoModel {
  label: string;
  endpoint_i2v: string;
  endpoint_t2v: string;
  endpoint_ref: string | null;
  endpoint_firstlast: string | null;
  ref_style: "image_urls" | "elements" | null;
  keyframe_param: string;
  cost_per_sec: number;
  cost_per_ref: number;
  audio_cost_per_sec: number | null;
  supports_refs: boolean;
  max_refs: number;
  supports_negative: boolean;
  default_negative_prompt: string | null;
  supports_end_frame: boolean;
  duration_type: "int" | "str";
  max_duration: number;
  extra_args: Record<string, unknown> | null;
  note: string;
}

interface ImgModel {
  label: string;
  endpoint: string;
  cost: number;
  params: Record<string, unknown>;
  supports_negative: boolean;
  supports_ref_image: boolean;
  ref_image_param: string | null;
  note: string;
}

interface GenerationRecord {
  version: number;
  scene_id: string;
  scene_ar: string;
  generated_at: string;
  model_key: string;
  model_label: string;
  endpoint: string;
  mode: "t2v" | "i2v" | "ref";
  duration_s: number;
  prompt: string;
  negative_prompt: string;
  bg_kf_path: string;
  bg_kf_url: string;
  char_kf_path: string;
  char_kf_url: string;
  transition_kf_path: string;
  transition_kf_url: string;
  ref_urls: string[];
  cost_usd: number;
  elapsed_s: number;
  output_path: string;
  output_url: string;
  args_sent: Record<string, unknown>;
  approved: boolean;
  notes: string;
}

interface ComplianceResult {
  ok: boolean;
  violations: string[];
}

interface SceneStatus {
  plan_id: string;
  has_approved: boolean;
  has_raw_clips: boolean;
  has_keyframe: boolean;
  has_candidates: boolean;
  respect_lock: boolean;
}
```

---

## FastAPI Backend — All Endpoints

Base URL: `http://localhost:8000/api`

### Project & Data

```
GET  /project                    → Project (full hijra_project.json)
PUT  /project                    → Save full project JSON
GET  /project/sequences          → Sequence[]
GET  /project/sequences/{seq_id} → Sequence
GET  /project/plans              → PlanPrompt[] (flat, all sequences)
GET  /project/plans/{plan_id}    → { plan: PlanPrompt, sequence: Sequence }

PUT  /project/main_prompt        body: MainPrompt → saves to project

POST /project/sequences          body: Sequence → append new sequence
PUT  /project/sequences/{seq_id} body: Partial<Sequence> → update
DELETE /project/sequences/{seq_id}

POST /project/sequences/{seq_id}/plans    body: PlanPrompt → add plan
PUT  /project/plans/{plan_id}             body: Partial<PlanPrompt> → update
DELETE /project/plans/{plan_id}
POST /project/plans/{plan_id}/move        body: { target_seq_id: string, index?: number }
POST /project/plans/{plan_id}/reorder     body: { direction: "up" | "down" }
```

### CSV sync (always kept in sync automatically — no separate endpoint needed; the PUT /project/* endpoints write both JSON and CSV)

### Cascade & Compliance

```
GET  /cascade/{plan_id}          → { resolved: string, breakdown: CascadeLayer[] }
POST /compliance                 body: { prompt: string, respect_lock: boolean, exclude_prefix?: string }
                                 → ComplianceResult
```

`CascadeLayer`: `{ label: string, scope: string, content: string }`

### Scene Status & Artifacts

```
GET  /status/{plan_id}           → SceneStatus
GET  /status                     → SceneStatus[] (all plans)
GET  /clips/{plan_id}            → GenerationRecord[] (newest first)
PUT  /clips/{plan_id}/{filename}/notes   body: { notes: string }
POST /clips/{plan_id}/{filename}/approve → copies to approved/, updates sidecar
```

### Models Registry

```
GET  /models/video               → Record<string, VideoModel>
GET  /models/image               → Record<string, ImgModel>
GET  /models/motion_presets      → { label: string, text: string | null }[]
```

### Static Files (served directly by FastAPI)

```
GET  /files/refs/{path}          → image file from refs/
GET  /files/keyframes/{path}     → image file from keyframes/
GET  /files/raw_clips/{path}     → mp4 or json from raw_clips/
GET  /files/approved/{path}      → mp4 from approved/
GET  /files/exports/{path}       → any file from exports/
```

### Image Pool (for keyframe pick-and-place)

```
GET  /image_pool/{plan_id}
→ {
    refs: { label: string, category: string, local_path: string, url: string }[],
    candidates_bg: { path: string, url: string }[],
    candidates_char: { path: string, url: string }[],
    old_candidates: { path: string, url: string }[],
    current_bg: string | null,      // relative path to assigned BG KF file
    current_char: string | null,    // relative path to assigned CHAR KF file
    prev_plan_kf: string | null,    // relative path to preceding plan's KF
  }
```

### Keyframe Slot Assignment

```
POST /keyframes/{plan_id}/assign_bg    body: { source_path: string }
  → copies file to keyframes/<seq>/plan_id.png, updates CSV image_path
POST /keyframes/{plan_id}/assign_char  body: { source_path: string }
  → copies file to keyframes/<seq>/plan_id_char.png
POST /keyframes/{plan_id}/clear_bg
POST /keyframes/{plan_id}/clear_char
```

### Keyframe Generation (image-to-still via fal.ai)

```
POST /generate/keyframe
body: {
  plan_id: string,
  slot: "bg" | "char",
  prompt: string,
  model_key: string,           // key from IMG_MODELS
  negative_prompt?: string,
  ref_image_path?: string,     // local relative path (if model supports ref)
  n: number,                   // 1-4 candidates
}
→ {
  paths: string[],             // saved relative paths
  args_sent: Record<string, unknown>,
  endpoint: string,
  cost_usd: number,
  export_metadata_path: string,
}
```
Server-side: uploads ref image if provided, calls `fal_client.subscribe(endpoint, args)`, downloads images to `keyframes/<seq>/<plan>/bg/` or `.../char/`, saves export metadata.

### Video Generation (fal.ai)

```
POST /generate/video
body: {
  plan_id: string,
  model_key: string,
  duration: number,
  prompt: string,
  negative_prompt?: string,
  bg_kf_path?: string,         // relative path — BG slot → start_image_url
  char_kf_path?: string,       // relative path — CHAR slot → @Element1
  transition_kf_path?: string, // relative path — PREV slot → @Element2
  ref_urls?: string[],         // CDN URLs for additional style refs
}
→ GenerationRecord
```

Server-side logic:
1. Upload BG, CHAR, PREV keyframes to fal.ai CDN via `fal_client.upload_file()`
2. Build `effective_refs = [char_kf_url?, transition_kf_url?, ...ref_urls]`
3. Build `_ref_annotation()` string — per-slot @ElementN descriptions:
   - char URL → `@ElementN is the character portrait — match appearance and clothing exactly`
   - transition URL → `@ElementN is the final frame of the preceding shot — ensure seamless visual continuity`
   - other → `@ElementN is a visual style reference`
4. Choose endpoint + build args:
   - `elements` ref_style (Kling): `{ start_image_url: bg_url, elements: [{ reference_image_urls: effective_refs }], prompt: prompt + annotation }`
   - `image_urls` ref_style (Seedance 2): `{ image_urls: [bg_url, ...effective_refs], prompt: prompt + annotation }`
   - i2v fallback: `{ image_url: bg_url, prompt }`
   - t2v fallback: `{ prompt }`
5. Download MP4, save to `raw_clips/<seq>/<plan>/`, auto-copy to `exports/videos/<seq>/`
6. Save JSON sidecar alongside MP4
7. Return `GenerationRecord`

**This endpoint is long-running (1–5 min). Use SSE or polling:**
```
POST /generate/video        → { job_id: string }
GET  /generate/video/{job_id}/status → { status: "pending"|"running"|"done"|"error", result?: GenerationRecord, error?: string }
```
Use Server-Sent Events (SSE) or 2-second polling from the frontend.

### Refs Index

```
GET  /refs                   → { categories: { name: string, images: { path: string, url: string }[] }[] }
GET  /refs/index             → raw refs_index.json object
```

### AI Draft (OpenAI)

```
POST /ai/generate_sequence
body: { draft_text: string }
→ SequenceDraft (see schema below)

POST /ai/polish_plan_prompt
body: { plan_prompt: string, respect_lock: boolean, sequence_primary: string }
→ { polished: string }
```

`SequenceDraft`:
```typescript
interface SequenceDraft {
  title_ar: string;
  description: string;
  primary_prompt: string;
  location_asset_id: string;
  characters_present: string[];
  plans: PlanDraft[];
}

interface PlanDraft {
  scene_ar: string;
  plan_prompt: string;
  tier: "A" | "B" | "C";
  priority: "hero" | "normal" | "atmosphere";
  duration: 6 | 8 | 10;
  model: string;
  respect_lock: boolean;
  asset_ids: string[];
  restricted_figures_present: string[];
  notes: string;
}
```

### Assets Catalog

```
GET  /assets                 → { asset_id, type, name_en, name_ar, description, ref_categories }[]
GET  /assets/{asset_id}/refs → string[] (CDN URLs for this asset's images)
```

### Export

```
POST /export/edl             body: { fps: number }         → file download (EDL)
POST /export/fcpxml          body: { fps: number, width: number, height: number } → file download
POST /export/manifest        → file download (JSON manifest)
POST /export/by_sequence     → { sequences_exported: number }
```

### Project Archive

```
POST /project/archive        → { backup_json: string, backup_csv: string }
  Archives hijra_project.json → hijra_project.legacy.json, resets to empty sequences.
```

---

## Frontend Routes & Pages

```
/                → redirect → /plan
/plan            → Plan page (scene browser + wizard)
/plan/:planId    → Plan page with specific plan selected
/ai-draft        → AI Draft page
/export          → Export page
/manage          → Manage page
```

---

## Layout

### App Shell
- **Left sidebar** (240px, fixed):
  - Logo: "🎬 Hijra Dashboard"
  - Nav links: 📋 Plan | ✨ AI Draft | 🎬 Export | 🛠 Manage
  - Scene list (only shown on Plan page): collapsible groups by sequence, each plan shows status icons + Arabic title
- **Main content area**: fills remaining width
- Dark theme (`bg-zinc-900`, `text-zinc-100`)

### Sidebar Scene List (Plan page)
Grouped by Sequence. Each sequence header shows `seq.id` + `seq.title_ar` (RTL). Each plan row shows:
- Status icons: ✅ (approved) | 🎬 (raw clip) | 🖼 (keyframe) | 📷 (candidates) | 🔒 (respect_lock)
- Arabic title (RTL text)
- Clicking → navigates to `/plan/:planId`

---

## Plan Page — 4-Step Wizard

When a plan is selected, show a horizontal step indicator: `[1 Prompt] [2 Keyframe] [3 Settings] [4 Generate]`. Below: the current step content. Footer: `← Back` and `Next →` buttons.

Auto-save prompt step when navigating away: write MAIN / sequence / plan text edits to API.

### Step 1 — Prompt

Three collapsible "cascade layer" panels:

**MAIN prompt** (global — applies to all plans):
- Editable fields: `visual_style`, `color_palette`, `negative_essentials`, `respect_rules`, `global_directives`
- Save button → PUT /project/main_prompt

**Sequence context** `{sequence.id} — {sequence.title_ar}`:
- Editable: `primary_prompt` (shared scene-setting for this sequence's plans)
- Display: `description`, `location`, `characters_present`
- Save button → PUT /project/sequences/{seq_id}

**This plan** `{plan.id} — {plan.scene_ar}`:
- Editable: `plan_prompt` (this shot's content)
- Save button → PUT /project/plans/{plan_id}

**Cascade preview** (collapsed by default):
- GET /cascade/{plan_id} → show labeled layers in a stack (Visual style / Respect rules / Sequence context / This shot)
- Full resolved prompt at bottom (read-only textarea)

**Compliance badge**:
- Live: as user types in plan_prompt, call POST /compliance with the plan_prompt only (not full cascade) to show pass/fail inline
- Full check on Next click with resolved cascade

**AI Polish** (if OPENAI_KEY set):
- "✨ Polish with AI" button → POST /ai/polish_plan_prompt → show diff, "Use polished" / "Discard" buttons

---

### Step 2 — Keyframe

**State management:** Zustand store for this plan:
```typescript
interface KeyframeState {
  pickedImagePath: string | null;   // currently "carried" image path
  bgSlot: string | null;            // assigned BG keyframe path
  charSlot: string | null;          // assigned CHAR keyframe path
  useTransition: boolean;
}
```

Load image pool: GET /image_pool/{plan_id}

#### Slot Overview (3 columns, always visible at top)

Three slot cards side by side:

```
┌─────────────────────┐  ┌─────────────────────┐  ┌─────────────────────┐
│  🏛 BG / PLACE      │  │  👤 CHARACTER & ACT │  │  ⬅ PREV PLAN FRAME │
│  start_image_url    │  │  @Element1          │  │  @Element2          │
│                     │  │                     │  │                     │
│  [image or dashed   │  │  [image or dashed   │  │  [auto-fetched KF   │
│   empty box]        │  │   empty box]        │  │   or "no prev plan"]│
│                     │  │                     │  │                     │
│  [Place here btn]   │  │  [Place here btn]   │  │  ☐ Include for      │
│  (when carrying)    │  │  (when carrying)    │  │     transition       │
│  [Clear btn]        │  │  [Clear btn]        │  │                     │
│  (when assigned)    │  │  (when assigned)    │  │                     │
└─────────────────────┘  └─────────────────────┘  └─────────────────────┘
```

- When `pickedImagePath` is set: show green "carrying" banner at top with thumbnail + path + Cancel button. Each slot shows green "⬇ Place here" button.
- When slot is assigned: show image, slot label, file name, and "✕ Clear" button.
- BG slot "Place here": POST /keyframes/{plan_id}/assign_bg then refresh pool.
- CHAR slot "Place here": POST /keyframes/{plan_id}/assign_char then refresh pool.
- PREV slot: not assignable, auto-fetched. Shows checkbox "Include for transition" (stored in Zustand).

#### Image Pool

Below slot overview. Load from GET /image_pool/{plan_id}.

**Group by category** (refs · kaaba_plaza, refs · mecca_streets, kf · bg, kf · char, etc.).
Each group: expandable section with a grid of thumbnails (8 per row on wide screens, responsive).

Each image card:
- Thumbnail `~96px × 72px`, `object-cover`, rounded
- Caption: filename (truncated to 12 chars)
- Green outline + checkmark overlay when this image is `pickedImagePath`
- Click: set `pickedImagePath` in Zustand (toggle off if already picked)

Support `@dnd-kit` drag-and-drop: dragging an image card to a slot zone triggers the assign POST.

#### Generate Panels (collapsible, below pool)

Two collapsible panels: "🎨 Generate BACKGROUND / PLACE" and "🎨 Generate CHARACTER & ACT".

Each panel:
- **Location ref picker** (BG only): dropdown from plan's `ref_urls` (show thumbnail + name)
- **Model picker**: dropdown from GET /models/image, shows label + cost
- **N candidates**: number input 1–4
- **Cost estimate**: `n × model.cost`
- **Prompt preview** (collapsible): the slot-specific prompt text
- **Generate button**: POST /generate/keyframe with slot-specific prompt
  - Show spinner while running
  - On success: refetch image pool — new candidates appear automatically
- **Last API request** (collapsible): show endpoint + JSON args from last generation

Slot-specific prompts (computed in backend endpoint, returned in image pool response):
- BG: `{first_sentence_of_plan_prompt}. Empty scene, no people. Cinematic wide establishing shot. Dramatic natural lighting, photorealistic environment. Dramatic cinematic still frame, sharp focus, no motion blur, photorealistic.`
- CHAR: `{clean_plan_prompt} Close-up cinematic portrait. Character shown from behind or as silhouette per respect rules. Dramatic lighting, photorealistic. Dramatic cinematic still frame...`

---

### Step 3 — Video Settings

**Model picker**: dropdown from GET /models/video
- Shows label, cost/s estimate
- Kling v3 Pro (`kling-fast`) is default

**Duration slider**: 4 to `model.max_duration`, default 8. Cost estimate updates live.

**Base prompt**: large editable textarea pre-filled with cascade-resolved prompt (from GET /cascade/{plan_id}).

**Camera motion preset**: dropdown of 16 presets + "Custom". Appends `Camera: {text}.` to prompt. Final prompt = base prompt (camera-stripped) + motion instruction.

**Final prompt preview**: read-only, shows the exact text that will be sent. Compliance badge shown live.

**Negative prompt**: textarea.

**Reference images** (only if model.supports_refs):
- Show plan's ref_urls as thumbnails. Each has a checkbox to include.
- Badge shows slot budget: `{slots_used} / 9 refs used (bg + char + transition + cdn_refs)`

**Save settings button** → PUT /project/plans/{plan_id} with updated model and duration.

---

### Step 4 — Review & Generate

**Summary bar**: Model | Duration | Est. cost (3 metric cards)

**Final prompt**: read-only, full resolved prompt with motion instruction (from wizard state). Full compliance check shown.

**Keyframe slots** (3 columns, same visual as Step 2 overview but read-only, no pick interaction):
- BG slot: shows assigned image or "none (text-to-video mode)"
- CHAR slot: shows assigned image or "none"
- PREV slot: shows prev plan KF if `useTransition` is enabled, else "disabled"

**Mode indicator**: `Will call: ref | i2v | t2v | keyframe: ✓/— | char ref (@Elem1): ✓/— | transition (@Elem2): ✓/— | CDN refs: N`

**API request preview** (collapsible): shows exact endpoint + JSON body that will be sent. Uses placeholder strings for image URLs since they're uploaded at generation time:
```json
{
  "prompt": "...[full prompt with @ElementN annotations]...",
  "duration": "8",
  "start_image_url": "<bg_kf_url>",
  "elements": [{ "reference_image_urls": ["<char_kf_portrait>", "<transition_kf_prev_plan>"] }],
  "generate_audio": false
}
```

**Generate button**: large primary button "🚀 Generate video"
- Disabled if: (respect_lock && no bg_kf) OR compliance violations exist
- On click: POST /generate/video → returns `{ job_id }`
- Poll GET /generate/video/{job_id}/status every 2 seconds
- Show progress indicator with elapsed time
- On success: toast "✓ Generation done — Xs — $Y.ZZZ → filename.mp4", then refetch clips

---

## Results Section (below wizard on Plan page)

Always shown below the wizard. Shows all `GenerationRecord[]` for the current plan.

**Approved clip** (if exists): large video player with green header "✅ Approved clip".

**All generations** (collapsible list, newest first): each item shows:
- Filename, model, mode (t2v/i2v/ref), duration, cost, timestamp
- Expand → video player + metadata table (model, mode, duration, cost, generated_at, elapsed, refs used, keyframe, endpoint, file path)
- "Prompt used" collapse
- "📤 API request sent" collapse → JSON
- Notes text input (auto-saved on blur → PUT /clips/{plan_id}/{filename}/notes)
- "✅ Approve this clip" button → POST /clips/{plan_id}/{filename}/approve → refetch
- "⬇ Download" button

---

## AI Draft Page (`/ai-draft`)

**Asset catalog panel** (collapsible): table of all assets from GET /assets.

**Draft input**: large textarea (RTL placeholder: Arabic). Label: "Paste scene-beat draft text (Arabic or mixed)"

**Generate sequence button** → POST /ai/generate_sequence with draft_text. Shows spinner. On success, show review form below.

**Review & edit form** (appears after generation):

Sequence-level:
- `title_ar` text input (RTL)
- `description` textarea
- `primary_prompt` textarea — note: "IS prepended to every plan prompt"
- `location_asset_id` dropdown (place assets from GET /assets)
- `characters_present` multiselect (character assets)

Plans section (expandable cards, one per plan):
- `scene_ar` input
- `plan_prompt` large textarea
- `tier` select (A/B/C), `priority` select, `duration` select (6/8/10), `model` select
- `respect_lock` checkbox
- `asset_ids` multiselect (from GET /assets)
- Compliance badge (live, POST /compliance)
- "✨ Polish with AI" → POST /ai/polish_plan_prompt → show diff inline → "Use polished" / "Discard"
- `notes` input
- Remove plan button

"➕ Add blank plan" button.

"✅ Confirm & save as new sequence" → builds Sequence + PlanPrompt[] from form values, POST /project/sequences. Clears draft.

"🗑 Discard draft" button.

**Danger zone** (collapsible):
- Warning text
- "I understand" checkbox
- "🗑 Archive & reset" → POST /project/archive → clears project sequences

---

## Export Page (`/export`)

Load all approved clips (server returns them from GET /status, filter has_approved=true, then load metadata).

If none: "No approved clips yet."

**Stats**: 3 metric cards — Approved clips count | Total duration (Xs = Xm Xs) | Total cost ($X.XX)

**Table**: Scene ID | Arabic (truncated) | Duration | Model | Cost | Notes

**Export options**: FPS selector (25/24/30), Resolution selector (1280×720 / 1920×1080)

**Export buttons**:
- "📄 Export EDL" → POST /export/edl + download file
- "🎞 Export FCPXML" → POST /export/fcpxml + download file
- "📋 Export manifest JSON" → POST /export/manifest + download file

**Export by sequence**: shows N/M sequences ready. "📦 Export approved clips grouped by sequence" → POST /export/by_sequence → shows success count.

**DaVinci Resolve import instructions** (static markdown).

---

## Manage Page (`/manage`)

### MAIN Prompt
Editable form for all MainPrompt fields. Save → PUT /project/main_prompt.

### Sequences & Plans (tree view)

For each Sequence:
- Header row: ID | Arabic title | plan count | edit fields (title_ar, description, primary_prompt, location, characters_present) | Save | Delete sequence
- Plans table within each sequence. Each plan row:
  - `scene_ar`, `tier`, `priority`, `duration`, `model`, `respect_lock`, `notes`
  - Edit inline, Save → PUT /project/plans/{plan_id}
  - Reorder: ↑ / ↓ buttons → POST /project/plans/{plan_id}/reorder
  - Move to other sequence: dropdown + confirm → POST /project/plans/{plan_id}/move
  - Delete: POST /project/plans/{plan_id} DELETE (with confirmation dialog)
- "➕ Add new plan" form at bottom of each sequence

### New Sequence
Form: title_ar, description, primary_prompt, location. Submit → POST /project/sequences.

---

## Compliance Logic (implemented in backend)

`POST /compliance` body: `{ prompt, respect_lock, exclude_prefix? }`

Rules (regex, deterministic — same as `pipeline/compliance.py`):

**RESTRICTED_FIGURES**: `["Prophet", "Muhammad", "Abu Bakr", "Ali", "Umar", "Uthman", "Bilal", "Khadijah", "Aisha"]`

**FACE_VIOLATION_PATTERNS** (any match in a `respect_lock=true` prompt is a violation):
- `/\bface\b/i`
- `/\bfaces\b/i`
- `/\blooks? at (?:the )?camera\b/i`
- `/\bportrait\b/i`
- `/\bclose-?up on (?:his|her|their) (?:eyes|face)\b/i`
- `/\bvisible face\b/i`
- `/\bfacial expression\b/i`

**SYMBOLIC_QUALIFIERS**: if a restricted figure is mentioned without one of these in the surrounding 60-char window → violation:
`from behind | shadow | silhouette | hands? | clothing | robe | cloak | POV | point.of.view | unseen | never (visible|shown) | out of frame | off-frame | implied | back (of|to) (the )?camera`

---

## Cascade Resolution (implemented in backend)

`GET /cascade/{plan_id}` calls Python `resolve_cascade(plan, sequence, main)`:

```
FINAL = visual_style + " " + color_palette + " " + global_directives
      + " " + respect_rules + " Avoid: " + negative_essentials
      + " " + sequence.primary_prompt
      + " " + plan.plan_prompt
      + " " + (plan.transition.cue if transition else "")
```

Returns both the full resolved string AND labeled breakdown:
```typescript
[
  { label: "Visual style & palette", scope: "every plan", content: "..." },
  { label: "Respect rules", scope: "mandatory", content: "..." },
  { label: "Sequence context", scope: "shared by N plans", content: "..." },
  { label: "This shot", scope: "unique to plan_id", content: "..." },
  { label: "Transition", scope: "cue into plan_id", content: "..." },
]
```
Empty-content layers are omitted.

---

## Reference Annotation Logic (for video generation prompt)

When building the video API call, the backend appends @ElementN descriptions to the prompt.

For `elements` ref_style (Kling v3 Pro — the default):
```python
effective_refs = [char_kf_url, transition_kf_url, ...ref_urls]  # only non-null
elements = [{ "reference_image_urls": effective_refs[:5] }]

annotations = []
for i, url in enumerate(effective_refs, 1):
    if url == char_kf_url:
        annotations.append(f"@Element{i} is the character portrait — match this character's appearance and clothing exactly")
    elif url == transition_kf_url:
        annotations.append(f"@Element{i} is the final frame of the preceding shot — ensure seamless visual continuity from it")
    else:
        annotations.append(f"@Element{i} is a visual style reference")

final_prompt = plan_prompt + (". " + ". ".join(annotations) + "." if annotations else "")
```

For `image_urls` ref_style (Seedance 2):
```python
image_urls = [bg_kf_url, char_kf_url, transition_kf_url, ...ref_urls]  # only non-null, max 9
annotations = []
slot = 1
if bg_kf_url:
    annotations.append(f"@Image{slot} is the background starting frame of this shot"); slot += 1
for url in effective_refs:
    if url == char_kf_url:
        annotations.append(f"@Image{slot} is the character portrait — match appearance and clothing exactly")
    elif url == transition_kf_url:
        annotations.append(f"@Image{slot} is the final frame of the preceding shot — ensure seamless continuity")
    else:
        annotations.append(f"@Image{slot} is a visual style reference")
    slot += 1
```

---

## Auto-Export on Generation

Every generation (image or video) auto-saves to `exports/`:

**Keyframe batch**: save JSON to `exports/keyframes/<seq_id>/<plan_id>_<model>_<ts>.json` + copy PNGs to `exports/keyframes/<seq_id>/<plan_id>_<ts>/`.

**Video**: save JSON sidecar to `exports/videos/<seq_id>/<stem>.json` + copy MP4 to same dir. No manual trigger needed.

---

## Scene Status Icon Logic

For each plan, derive status from filesystem:
```
✅ → approved/<seq_id>/<plan_id>.mp4 exists
🎬 → raw_clips/<seq_id>/<plan_id>/*.mp4 exists (and not approved)
🖼 → keyframes/<seq_id>/<plan_id>.png exists (BG selected)
📷 → keyframes/<seq_id>/<plan_id>/bg/*.png OR old-style /*.png exist (candidates only)
🔒 → plan.respect_lock === true
```

---

## Video Generation Flow (detailed)

`POST /generate/video` returns `{ job_id }` immediately. Background task:

1. Upload BG KF: `fal_client.upload_file(bg_kf_path)` → `bg_kf_url`
2. Upload CHAR KF: `fal_client.upload_file(char_kf_path)` → `char_kf_url`
3. Upload transition KF: `fal_client.upload_file(transition_kf_path)` → `trans_kf_url`
4. Build `effective_refs = [char_kf_url?, trans_kf_url?, ...ref_urls]`
5. Select endpoint based on `ref_style` and whether refs exist (see logic above)
6. Call `fal_client.subscribe(endpoint, args)` (blocking, 1–5 min)
7. Download MP4 from `result['video']['url']` → `raw_clips/<seq>/<plan>/<plan>_<model>_<ts>.mp4`
8. Copy MP4 to `exports/videos/<seq>/`
9. Write JSON sidecar with full GenerationRecord
10. Update job status to "done"

Poll endpoint every 2s from frontend. Show elapsed timer. On "done": display toast + refetch clips.

---

## Image Generation Flow (keyframe)

`POST /generate/keyframe` (synchronous, ~10–30s):

1. Build prompt: strip camera instructions (`Camera: ...` regex), append still-frame suffix
2. Build args from `IMG_MODELS[model_key]`: `{ prompt, **spec.params, num_images: n }`
3. If `ref_image_path` provided and `spec.supports_ref_image`: upload → add `spec.ref_image_param: ref_url`
4. Call `fal_client.subscribe(spec.endpoint, args)`
5. Download result images to `keyframes/<seq>/<plan>/<slot>/01.png … NN.png`
6. Save export metadata JSON + copy PNGs to `exports/keyframes/<seq>/`
7. Return paths + args_sent

---

## fal.ai Client Configuration

Set `FAL_KEY` env var. All fal.ai calls use the Python `fal_client` package:
```python
import fal_client
result = fal_client.subscribe(endpoint, arguments=args)
cdn_url = fal_client.upload_file(local_path)
```

**Image endpoints** (from IMG_MODELS):
- `fal-ai/nano-banana-pro` — Gemini 3 Pro ($0.15/img) — default for keyframes
- `fal-ai/nano-banana-2` — Gemini 3.1 Flash ($0.08/img)
- `fal-ai/flux-pro/v1/kontext` — FLUX Kontext ($0.04/img, ref-image support)
- `fal-ai/flux-pro/v1.1-ultra` — FLUX Ultra ($0.06/img)
- `fal-ai/flux-pro/v1.1` — FLUX Pro ($0.05/img)
- `fal-ai/recraft/v3/text-to-image` — Recraft V3 ($0.04/img)
- `fal-ai/flux/schnell` — FLUX Schnell ($0.003/img, draft only)

**Video endpoints** (from VIDEO_MODELS, all `fal-ai/*` or `bytedance/*`):
- `kling-fast` (default): `fal-ai/kling-video/v3/pro/image-to-video` — $0.112/s, 15s max, elements refs
- `seedance-v1.5-fast`: `fal-ai/bytedance/seedance/v1/pro/fast/image-to-video` — $0.0486/s
- `seedance-v1.5-pro`: `fal-ai/bytedance/seedance/v1.5/pro/image-to-video` — $0.052/s
- `seedance-v2-ref`: `bytedance/seedance-2.0/fast/reference-to-video` — $0.2419/s, image_urls refs
- `wan-v2.2`: `fal-ai/wan/v2.2-a14b/image-to-video` — $0.06/s, negatives + end-frame
- `veo-3.1`: `fal-ai/veo3.1/image-to-video` — $0.20/s
- `ltx-video-13b`: `fal-ai/ltx-video-13b-distilled` — ~$0.04 flat

---

## OpenAI Integration

Set `OPENAI_KEY` env var. Uses `openai` Python package with `client.chat.completions.parse()` for structured outputs (model: `gpt-4.1`).

`POST /ai/generate_sequence`:
- System prompt includes MAIN visual style + respect rules + asset catalog context block
- User message: raw draft text
- response_format: `SequenceDraft` Pydantic model
- Compliance self-healing: up to 2 retries if any plan prompt has compliance violations
- Returns SequenceDraft JSON

`POST /ai/polish_plan_prompt`:
- Task: polish single plan_prompt, keep concise/cinematic
- Returns plain text (polished prompt string)

---

## Environment Variables

Backend (`.env`):
```
FAL_KEY=key_...
OPENAI_KEY=sk-...
OPENAI_MODEL=gpt-4.1
```

Frontend (`.env.local`):
```
VITE_API_BASE_URL=http://localhost:8000/api
```

---

## Project Setup Commands

```bash
# Backend
pip install fastapi uvicorn python-multipart fal-client openai pydantic httpx python-dotenv
uvicorn server:app --reload --port 8000

# Frontend
npm create vite@latest hijra-dashboard -- --template react-ts
cd hijra-dashboard
npm install @tanstack/react-query react-router-dom zustand @dnd-kit/core @dnd-kit/sortable axios react-player tailwindcss @shadcn/ui
npm run dev
```

---

## Key UX Details

1. **Arabic text**: use `dir="rtl"` on all Arabic fields. `font-family: 'Noto Naskh Arabic', serif` for Arabic content.
2. **Respect lock warning**: red banner at top of any locked plan's wizard.
3. **Compliance badge**: green ✅ / red ⚠ inline, shown after every prompt text edit (debounced 300ms).
4. **Cost display**: always shown in USD to 3 decimal places.
5. **Plan ID format**: `S{seq_num:03d}P{plan_num:03d}` — e.g. `S001P003`. `seq_id = plan_id.split("P")[0]`.
6. **Auto-save**: prompt edits auto-save when navigating away from Step 1 (on Next/Back click).
7. **No manual export button**: videos and keyframes auto-save to `exports/` on generation.
8. **Toast notifications**: success/error toasts on all mutations (generation, save, approve, etc.).
9. **Video player**: use `react-player` with `url={/files/raw_clips/...}` for local mp4 files.
10. **Image serving**: all images served via `/files/{subpath}` FastAPI static route. Use `<img src="/api/files/keyframes/S001/S001P001.png">` pattern.
11. **Long-running jobs**: video generation is async (1–5 min). Show progress modal with elapsed timer + cancel option. Poll every 2s.
12. **Session persistence**: wizard step, slot assignments, and `useTransition` preference stored in localStorage keyed by plan_id.

---

## Backend `server.py` Key Structure

```python
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
import asyncio
from pathlib import Path

# Import existing pipeline modules unchanged:
from pipeline.cascade import resolve_cascade, cascade_breakdown, resolve_main
from pipeline.compliance import check_compliance, RESTRICTED_FIGURES
from pipeline.models import VIDEO_MODELS, IMG_MODELS, MOTION_PRESETS
from pipeline.schema import Project, Sequence, PlanPrompt, MainPrompt
from pipeline.paths import keyframe_path, char_kf_path, kf_slot_candidates_dir, ...
from pipeline.assets import load_assets, get_ref_urls, assets_to_context_block
from pipeline import ai_draft as _ai_draft

app = FastAPI(title="Hijra Dashboard API")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

ROOT = Path(__file__).parent

# Serve static files
app.mount("/api/files/refs", StaticFiles(directory=ROOT / "refs"), name="refs")
app.mount("/api/files/keyframes", StaticFiles(directory=ROOT / "keyframes"), name="keyframes")
app.mount("/api/files/raw_clips", StaticFiles(directory=ROOT / "raw_clips"), name="raw_clips")
app.mount("/api/files/approved", StaticFiles(directory=ROOT / "approved"), name="approved")
app.mount("/api/files/exports", StaticFiles(directory=ROOT / "exports"), name="exports")

# Background job registry
jobs: dict[str, dict] = {}

# ... all route handlers
```

---

## File: `backend/server.py` must implement all endpoints above. Organize routes into files:
- `routes/project.py` — project CRUD
- `routes/cascade.py` — cascade + compliance
- `routes/keyframes.py` — slot assignment + image generation
- `routes/video.py` — video generation (async job)
- `routes/export.py` — EDL/FCPXML/manifest
- `routes/ai.py` — OpenAI draft + polish
- `routes/assets.py` — asset catalog
- `routes/refs.py` — refs index

All routes prefixed `/api`.

---

## File: Frontend `src/` structure

```
src/
├── api/              ← axios API functions (one file per route group)
│   ├── project.ts
│   ├── cascade.ts
│   ├── keyframes.ts
│   ├── video.ts
│   ├── export.ts
│   └── ai.ts
├── components/
│   ├── layout/
│   │   ├── AppShell.tsx         ← sidebar + main area
│   │   └── SceneList.tsx        ← grouped plan list in sidebar
│   ├── wizard/
│   │   ├── WizardNav.tsx        ← step indicator + back/next
│   │   ├── StepPrompt.tsx
│   │   ├── StepKeyframe.tsx
│   │   ├── StepSettings.tsx
│   │   └── StepGenerate.tsx
│   ├── keyframe/
│   │   ├── SlotOverview.tsx     ← 3 slot cards
│   │   ├── SlotCard.tsx
│   │   ├── ImagePool.tsx        ← grouped thumbnails
│   │   ├── ImageThumbnail.tsx   ← draggable
│   │   └── GeneratePanel.tsx
│   ├── results/
│   │   ├── ResultsList.tsx
│   │   └── ClipCard.tsx
│   └── shared/
│       ├── ComplianceBadge.tsx
│       ├── CascadePreview.tsx
│       ├── ApiRequestPreview.tsx
│       └── VideoPlayer.tsx
├── pages/
│   ├── PlanPage.tsx
│   ├── AiDraftPage.tsx
│   ├── ExportPage.tsx
│   └── ManagePage.tsx
├── store/
│   ├── keyframeStore.ts     ← Zustand: picking state, slot assignments per plan
│   └── wizardStore.ts       ← Zustand: wizard step per plan
└── types/
    └── index.ts             ← all TypeScript interfaces from §Data Models
```

---

## Drag-and-Drop (dnd-kit)

```typescript
// ImageThumbnail.tsx
import { useDraggable } from '@dnd-kit/core';
const { attributes, listeners, setNodeRef, transform } = useDraggable({
  id: imagePath,
  data: { path: imagePath },
});

// SlotCard.tsx
import { useDroppable } from '@dnd-kit/core';
const { isOver, setNodeRef } = useDroppable({ id: slotName });

// StepKeyframe.tsx
import { DndContext, DragEndEvent } from '@dnd-kit/core';
function handleDragEnd(event: DragEndEvent) {
  const { active, over } = event;
  if (!over) return;
  const imagePath = active.data.current?.path;
  const slot = over.id as "bg" | "char";
  assignToSlot(slot, imagePath);  // POST /keyframes/{plan_id}/assign_{slot}
}
```

Pick-and-click also works as fallback: click image → sets `pickedImagePath` in Zustand → click "Place here" on slot.

---

## Error Handling

- All API errors display as toast notifications with the error message
- Failed video generation shows full error in a modal
- Compliance violations shown inline with red badges — never block UI, only disable Generate button
- Missing FAL_KEY: show banner at top of keyframe/generate steps

---

This spec covers 100% of functionality from the Streamlit app with proper React patterns. Implement backend and frontend as two separate processes. Use the existing `pipeline/` Python modules unchanged in the FastAPI backend.
