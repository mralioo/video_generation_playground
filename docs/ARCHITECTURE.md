# Montage Studio — Architecture

## Bounded contexts → services

```
                    ┌──────────── frontend (nginx, React UMD) ────────────┐
                    │   /api/studio/*  /static/studio/*                   │
                    ▼                                                     │
   ┌──────────────────────────── studio-api ─────────────────────────────┐
   │ Production (Project aggregate) · Asset Library · History · Crew     │──── postgres
   │ application/  domain/  infrastructure/  api/   (+ /internal for     │
   │ services: progress callbacks, agent tools, run events)              │
   └──┬──────────┬────────────┬───────────┬────────────┬─────────────────┘
      ▼          ▼            ▼           ▼            ▼
    media    generation     voice      motion       agents ──(tools: /internal/*)──▶ studio-api
   (ffmpeg)  (fal/OpenAI)  (Gradium…) (Chromium)   (OpenWorker harness: Claude / GPT)
                    all share the media volume  /data/projects/<pid>/{assets,thumbs,renders}
```

* **studio-api** is the only service that owns state. It holds the Project aggregate, stored as one JSONB
  document per project. Writes take a row lock (`SELECT … FOR UPDATE`) and bump `version`.
* The **workers** (media, generation, voice, motion) are stateless. Each gets a request contract
  (`WorkerRequest`: `project_id`, `job_id`, `callback_url`, `credentials`) and returns a result contract,
  or `422 WorkerFailure`. While it runs it POSTs `Progress` to `callback_url`.
* **agents** is stateless too. It never touches the database or the media files. Everything its agents do
  goes through typed tools that call `studio-api /internal/*`. So every agent write is validated by the
  same domain rules as a user edit: timeline sanitising, keeping voice links, filling only empty brief fields.

## Published language (contracts)

`packages/studio_core` is the shared kernel:

| Module | Contents |
|---|---|
| `domain.py` | Project, Asset (+ `origin`, `notes`, `AssetAnalysis`), ProjectContext, Brief, StyleKit, Script, Timeline, Render, Settings |
| `contracts.py` | per-service requests/results, agent contracts (`WorkflowRunRequest`, `AgentEvent`, `Critique`, `WorkflowRunResult`), agent write payloads (`ContextUpdate`, `AssetAnalysisUpdate`, `ScriptUpdate`, `TimelineUpdate`, `MotionCreate`) |
| `storage.py` | shared-volume layout. Contracts only carry project-relative paths. |
| `keys.py` | provider keys: per-request credentials > Keys page (Postgres) > env |
| `worker.py` | FastAPI worker scaffold: health, error mapping, background job + progress |

`make contracts` exports JSON Schemas to `contracts/schema/`. The Node services (motion, agents) validate
every request and every agent tool call against them with Ajv (`packages/studio_js`). `CONTRACTS_VERSION`
is reported by each service's `/health`.

## Database (studio-api)

| Table | Purpose |
|---|---|
| `projects` | Project aggregate (JSONB) + version |
| `checkpoints` | full project snapshots: `manual`, `agent` (before/after each run and step), `render`, `restore` |
| `event_log` | structured log of jobs, agent steps, tool calls, critiques, restores and errors (filterable in History) |
| `jobs` | background jobs with progress and result. Jobs still running at startup are marked interrupted. |
| `agent_runs` | workflow runs: options, status, current step, result, `checkpoint_id` (the state before the run) |
| `products` | final videos, each pinned to the checkpoint that produced it. One per project can be `is_final`. |
| `app_settings` | API keys entered in the UI |

**Restore** replaces the brief, style, script, context, timeline and settings with the snapshot's. It keeps
every asset and render added since, so no media is lost. It always saves a "Before restoring …" checkpoint first.

## Agent crew (services/agents)

The crew runs on the OpenWorker harness SDK. There is one harness per process, restarted when the keys change.
Each role is an agent definition with its own instructions (`src/prompts/*.md`), its own tools and a model
picked per role. The model comes from project settings or run options, and falls back to the other provider
when a key is missing.

| Role | Tools |
|---|---|
| context_analyst | `get_project_digest`, `list_context_files`, `read_context_file`, `save_project_context` |
| asset_analyst | `list_assets`, `view_asset` (image, or a video contact sheet), `save_asset_analysis` |
| scriptwriter | `get_project_digest`, `view_asset`, `save_script` |
| director | `get_project_digest`, `list_assets`, `view_asset`, `save_timeline` |
| motion_designer | `get_project_digest`, `view_asset`, `preview_motion`, `submit_motion` |
| critic | `get_project_digest`, `view_asset`, `preview_candidate_motion`, `submit_critique` |

**Workflows** are steps ordered in code. Inside a step, a maker and the critic run a refine loop. The critic
scores 1–10 and returns issues and directions. The maker revises until the score reaches the threshold or
the rounds run out. Long operations (voice-over, motion render, draft render) are workflow steps, not tools,
because harness tool calls time out at about 70 s.

| Workflow | Steps |
|---|---|
| `understand_context` | context analyst |
| `analyze_assets` | asset analyst, batches of 5 |
| `write_script` | scriptwriter ⇄ critic |
| `direct_cut` | director ⇄ critic |
| `motion_graphics` | designer ⇄ critic (looking at preview frames) → render → timeline |
| `full_pipeline` | context → assets → script → voice-over → motion → cut → draft render |

Events (`run_started`, `step_started`, `tool`, `message`, `critique`, `usage`, `warning`, `step_finished`,
`run_finished`) are streamed to `studio-api /internal/runs/{id}/events` → `event_log`. The Crew page polls them.

## Motion graphics (services/motion)

The motion designer writes one self-contained HTML document, animated with CSS keyframes or the
Web Animations API. The renderer pauses `document.getAnimations()` and seeks every animation to each frame
time. It also calls `window.__seek(t)` for canvas or JS-driven parts. Screenshots are piped to ffmpeg, so the
result is frame-exact and deterministic: no realtime capture and no dropped frames. `asset:<asset-id>` URLs
are turned into data URIs by studio-api, which lets graphics use bin images (videos → poster frame).
The source HTML is saved next to the MP4 and can be edited later in Create › Motion graphics.

## Source material

* **Context folder** (`CONTEXT_DIR`, read-only): files are listed in priority order (README and docs first)
  and read in 40k-character pages.
* **Intake** (`INTAKE_DIR`, read-only): batch folders. Notes come from `manifest.csv|json|yaml`, from
  sidecars `<file>.md|txt` (a `source:` line becomes the source) and from batch notes
  `SOURCES.md|README.md|NOTES.md`. Imported files are copied and deduplicated per project. See
  `intake/README.md`.
