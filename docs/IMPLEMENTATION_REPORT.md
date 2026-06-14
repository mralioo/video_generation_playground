# Implementation Report — Registry Fix, Compliance Gate, JSON Cascade Foundation, OpenAI Scaffold

Date: 2026-06-14
Source: `compass_artifact_wf-b760a44d-e5d7-4ef3-8fd0-a9939c0884b1_text_markdown.md`
(7-phase strategy doc, fal.ai/OpenAI registry audit, June 2026)

Scope agreed for this session: **"Core + foundation"** — registry corrections,
deterministic compliance gate, I2V-only enforcement, JSON Sequence→Plan
cascade + migration (CSV stays canonical and keeps working), and an
OpenAI prompt-refinement scaffold left disabled. Explicitly deferred:
two-track character-consistency service, full Streamlit sequence-tree UI,
and the doc's "slow-motion only" MAIN-prompt rewrite (a creative-content
decision across all 70 prompts).

---

## 1. Model registry corrections (`pipeline/models.py`)

Two existing entries were **materially wrong** and have been corrected
in place (keys unchanged, so the 70-row CSV keeps working unmodified):

| Key | Field | Before | After | Why |
|---|---|---|---|---|
| `seedance-v1.5-fast` | `endpoint_i2v` | `bytedance/seedance-1.5/fast/image-to-video` | `fal-ai/bytedance/seedance/v1/pro/fast/image-to-video` | Old endpoint does not exist on fal.ai |
| `seedance-v1.5-fast` | `cost_per_sec` | $0.022 | $0.0486 | Matches the corrected (real) endpoint's pricing |
| `veo-3.1` | `cost_per_sec` | $0.030 | $0.20 (no audio) | Was **~6.7x underpriced** — doc-verified $0.20/s, $0.40/s with native audio |
| `kling-fast` | `endpoint_i2v`/`endpoint_t2v` | `fal-ai/kling-video/v2.6/pro/...` | `fal-ai/kling-video/v3/pro/...` | Bumped to current major version per audit |
| `seedance-v2-ref`/`-norefs` | `cost_per_sec` | $0.242 | $0.2419 | Precision correction to doc-verified rate |

One new entry was added: **`seedance-v1.5-pro`**
(`fal-ai/bytedance/seedance/v1.5/pro/image-to-video`, $0.052/s, supports
end-frame + native audio, 720p) — the doc's recommended primary I2V tier for
hero/normal scenes. Not yet referenced by any CSV row (opt-in).

All entries also gained new capability fields (additive, no breaking
changes to existing `spec["..."]` lookups): `endpoint_firstlast`,
`audio_cost_per_sec`, `max_refs`, `max_videos`, `default_negative_prompt`,
`supports_end_frame`.

**Effect on cost preview** — `python generate_hijra.py --csv
prompts/hijra_prompts.csv --dry-run` for all 70 scenes now reports
**$63.00** total (was understated before, dominated by the Veo correction
and the Seedance 1.5 fast correction).

---

## 2. Deterministic compliance gate (`pipeline/compliance.py`)

New module — **the LLM is never the compliance authority**. Two checks:

- `check_compliance(prompt, respect_lock)` — flags:
  - any of the 8 restricted figures (Prophet Muhammad ﷺ, Abu Bakr, Ali, Umar,
    Uthman, Bilal, Khadijah, Aisha) mentioned **without** a nearby symbolic
    qualifier (from behind / shadow / hands / clothing / silhouette / POV /
    "never visible" / "out of frame" / ...)
  - any face-violation language (`face`, `faces`, `portrait`, `looks at
    camera`, `facial expression`, ...) in a `respect_lock=true` prompt
- `assert_keyframe_required(respect_lock, keyframe)` — raises
  `ComplianceError` if a `respect_lock=yes` scene has no approved keyframe.

### Bug found and fixed during verification

`_name_positions()` originally matched figure names as **bare substrings**
(`re.escape(name)` with no word boundaries), so `"Ali"` matched inside
`"Photorealistic"` (`re-ALI-stic`). This produced **22 false-positive
"restricted figure 'Ali'" violations** out of 34 total when scanning the CSV.
Fixed by requiring `\b...\b` word boundaries in both `_name_positions()` and
the auto-detection of `restricted_figures_present`. All 8 pytest cases still
pass after the fix.

### Findings on the existing CSV (`python compliance_check.py prompts/hijra_prompts.csv`)

After the fix: **12 of 70 scenes** (all `respect_lock=yes`) contain face
language (`face`/`faces`) and are flagged:

```
017, 021, 023, 032, 039, 040, 047, 050, 053, 057, 062, 063
```

Spot-checked examples — these are **pre-existing prompt-wording issues
surfaced by the new gate**, not regressions:

- `017`: "...their faces soften into warm respectful smiles..." (background
  extras, likely fine, but worth confirming no restricted figure is in frame)
- `021`: "All faces indistinct at distance." (likely fine — "indistinct" is
  the intent, but the gate can't parse that nuance)
- `040`: "...face contorted in mockery, shouts at the viewer..." (an
  antagonist extra — likely fine)
- `053`: "...her face brightens into a delighted laugh..." — worth checking
  which character this refers to

**Recommendation**: review these 12 prompts and either (a) confirm the face
shown is a non-restricted extra and add a brief note, or (b) reword to avoid
"face" language entirely. This is flagged as future work, not blocking.

---

## 3. I2V-only canonical pipeline (`generate_hijra.py`)

- **Default behavior is now I2V-only for every scene** (not just
  `respect_lock=yes`): a scene with no approved keyframe is skipped with an
  `I2V_ONLY` error.
- New `--allow-t2v` flag is an explicit, logged, non-canonical escape hatch
  for early testing. `respect_lock=yes` scenes are **never** allowed t2v,
  even with `--allow-t2v` — enforced by `assert_keyframe_required()`
  regardless of the flag.
- Every prompt is run through `check_compliance()` before submission;
  violations are skipped (logged to the JSONL log) and the batch continues.
- Negative-prompt fallback: `row["negative_prompt"]` if set, else
  `spec["default_negative_prompt"]` (e.g. Kling's `"blur, distort, and low
  quality"`).
- Dry-run cost preview now reports two separate lists: respect-locked scenes
  missing keyframes (always skipped) and all scenes missing keyframes
  (skipped under default I2V-only mode).

Verified (`--dry-run --pilot`, first 10 scenes): **$10.80** estimated cost,
1 respect-locked scene (009) and all 10 scenes flagged as keyframe-missing
(expected — no keyframes generated yet, billing pending per
`AGENT_CONTEXT.md`).

---

## 4. JSON Sequence→Plan cascade (`pipeline/schema.py`, `pipeline/cascade.py`)

New Pydantic schema (`Project`, `MainPrompt`, `Character`, `Sequence`,
`PlanPrompt`, `Transition`) and resolver:

```
FINAL_PROMPT = resolve_cascade(plan, sequence, main)
             = MAIN(visual_style + color_palette + global_directives
                     + respect_rules + "Avoid: " + negative_essentials)
             + SEQUENCE.primary_prompt
             + PLAN.plan_prompt
             + transition.cue (if any)
```

`MainPrompt.respect_rules` carries the canonical English phrasing of the
"Sensitivity constraints — HARD RULES" from `AGENT_CONTEXT.md` (Prophet ﷺ as
camera/POV-only, companions shown only from behind/shadow/hands, persecution
scenes implied-only). `MainPrompt.global_directives` is **intentionally left
empty** — the doc's "slow-motion only" global directive would change the
content of all 70 prompts and is deferred as a creative decision.

The cascade is **resolved at generation time, never stored flattened** —
`PlanPrompt.cascade_resolved` stays `None` in the migrated JSON.

---

## 5. Migration (`migrate_csv_to_json.py`)

- `migrate(csv_path, json_path)`: reads the 70-row CSV, builds one
  `PlanPrompt` per row (unchanged `plan_prompt` = existing CSV `prompt`),
  groups consecutive rows into multi-plan `Sequence`s via **Jaccard
  similarity on the `notes` column** (threshold 0.3, generic tokenizer +
  stopword list, no curated keywords).
- `export_flat_csv(project, csv_path)`: flattens every plan back to the
  legacy 12-column CSV with `prompt = resolve_cascade(...)`, so
  `generate_keyframes.py` / `generate_hijra.py` / `resolve_export.py` work
  unchanged against the exported CSV.

### Result on the current CSV

```
$ python migrate_csv_to_json.py
Migrated 70 plans into 70 sequences (0 multi-plan) → hijra_project.json
```

**0 multi-plan sequences is expected**, not a bug — the `notes` column
contains 70 unique one-line director notes with max pairwise Jaccard
similarity 0.111 (below the 0.3 threshold), so each plan gets its own
singleton sequence with empty `primary_prompt`. Because
`resolve_cascade()` with empty `primary_prompt` is a no-op, **today's
generation content is unchanged** (`resolve_cascade(plan) == MAIN +
plan_prompt`, i.e. the existing prompt plus the new MAIN respect-rules/
visual-style prefix).

### Round-trip verification

```
$ python migrate_csv_to_json.py --export-csv-only prompts/hijra_prompts_exported.csv
Exported 70 plans → prompts/hijra_prompts_exported.csv
```

`wc -l` on both CSVs: 71 lines each (70 rows + header); `id` column ordering
matches — formalized as `tests/test_cascade_compliance.py::
test_export_flat_csv_round_trip`.

**Future work**: curate `hijra_project.json` by hand — group related plans
into multi-plan sequences per location/scene-block and write non-empty
`Sequence.primary_prompt` text (shared scene-setting that today is
duplicated across each plan's `plan_prompt`).

---

## 6. OpenAI prompt-refinement scaffold (`pipeline/prompt_ai.py`)

Disabled by default: `OPENAI_AVAILABLE = bool(os.getenv("OPENAI_KEY")) and
<openai package importable>`. Currently `False` (`.env`'s `OPENAI_KEY` is
empty).

- `expand_sequence(sequence, main)` — `client.chat.completions.parse(...,
  response_format=SequenceExpansion)` (model `gpt-5.4-mini` by default,
  override via `OPENAI_MODEL`). System prompt is byte-stable (embeds
  `main.respect_rules` verbatim) for prompt-cache efficiency.
- **Self-healing**: every returned `final_prompt` is re-checked with
  `check_compliance()`. On violation, re-asks with the violation list
  appended (up to 2 retries); if still violating, the plan is tagged
  `MANUAL_REVIEW_REQUIRED` rather than shipped silently.
- `polish_prompt(text)` — single-prompt polish/translate helper (model
  `gpt-4.1-mini` by default, override via `OPENAI_POLISH_MODEL`).
- Both raise `RuntimeError` with a clear message if `OPENAI_AVAILABLE` is
  `False`.

**To enable**: set `OPENAI_KEY=...` in `.env` (already gitignored). Not
wired into the Streamlit UI this session — importable module only.

---

## 7. Dashboard (`app.py`)

Added an informational compliance badge next to the existing "Preview final
prompt" expander: `check_compliance(final_prompt, locked)` — green success
message if a `respect_lock` scene passes, red error per violation if not.
No buttons are disabled (the hard gate is in `generate_hijra.py`).

---

## 8. Tests (`tests/test_cascade_compliance.py`)

8 pytest cases, all passing:

```
$ python -m pytest tests/ -v
test_resolve_cascade_contains_main_respect_rules   PASSED
test_resolve_cascade_empty_sequence_is_noop        PASSED
test_check_compliance_flags_face_violation         PASSED
test_check_compliance_passes_symbolic_depiction    PASSED
test_check_compliance_skipped_when_not_locked      PASSED
test_assert_keyframe_required_raises_without_keyframe PASSED
test_assert_keyframe_required_ok_with_keyframe     PASSED
test_export_flat_csv_round_trip                    PASSED
8 passed
```

---

## 9. CLI / run.sh / requirements.txt

- New `compliance_check.py <csv>` — prints violation report, exit 1 if any
  found (CI-friendly).
- `requirements.txt`: added `pydantic>=2.9`, `pytest`, `openai`.
- `run.sh`: new commands `migrate`, `export-csv <path>`, `compliance [csv]`.

---

## 10. Files added / changed

**New:**
`pipeline/schema.py`, `pipeline/cascade.py`, `pipeline/compliance.py`,
`pipeline/prompt_ai.py`, `migrate_csv_to_json.py`, `compliance_check.py`,
`hijra_project.json`, `prompts/hijra_prompts_exported.csv` (verification
artifact), `tests/test_cascade_compliance.py`, `tests/__init__.py`,
`IMPLEMENTATION_REPORT.md`.

**Changed:**
`pipeline/models.py` (registry corrections), `generate_hijra.py` (I2V-only +
compliance gate), `app.py` (compliance badge), `requirements.txt`, `run.sh`,
`README.md`, `AGENT_CONTEXT.md`.

(Docker/Make files — `Dockerfile`, `docker-compose.yml`, `Makefile`,
`.dockerignore` — were added in a prior step of this session, unrelated to
the strategy-doc work.)

---

## 11. Verification run (this session)

| Step | Result |
|---|---|
| `python -m pytest tests/ -v` | 8 passed |
| `python migrate_csv_to_json.py` | 70 plans → 70 singleton sequences → `hijra_project.json` |
| `python migrate_csv_to_json.py --export-csv-only prompts/hijra_prompts_exported.csv` | 70 rows, same `id` order as source CSV |
| `python generate_hijra.py --csv prompts/hijra_prompts.csv --dry-run --pilot` | $10.80 / 10 scenes, correct skip warnings |
| `python generate_hijra.py --csv prompts/hijra_prompts.csv --dry-run` | $63.00 / 70 scenes (reflects corrected registry) |
| `python compliance_check.py prompts/hijra_prompts.csv` | 12/70 scenes flagged (face language) — see §2 |
| `streamlit run app.py` | Not run — `streamlit` not installed in this session's shell (no `./venv`); `python -m py_compile app.py` passes. Run via `make deploy` or `./run.sh app` to smoke-test the UI + new compliance badge. |

---

## 12. Deferred work (not in this session's scope)

- Two-track character-consistency service (doc's character-reference
  pipeline for visual continuity across scenes).
- Full Streamlit sequence-tree UI for editing `hijra_project.json` directly.
- "Slow-motion only" `MainPrompt.global_directives` — a content rewrite
  across all 70 `plan_prompt`s; creative decision, not a code task.
- Curating `hijra_project.json` into real multi-plan sequences with non-empty
  `primary_prompt` (currently 70 singletons, see §5).
- Wiring `pipeline/prompt_ai.py` into the Streamlit UI; enabling it requires
  setting `OPENAI_KEY`.
- Reviewing/rewording the 12 prompts flagged by `compliance_check.py` (§2).
- Last-frame chaining via `endpoint_firstlast` (Seedance 1.5 Pro / Veo 3.1) —
  registry fields added as foundation, not wired into `generate_hijra.py`.
