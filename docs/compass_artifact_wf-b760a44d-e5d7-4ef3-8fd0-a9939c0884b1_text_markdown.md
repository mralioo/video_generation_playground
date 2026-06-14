# Hijra Video Project — Implementation Strategy: Sequence→Plan Hierarchy, LLM Prompt Layer, I2V Enforcement & Two-Track Character Service

## TL;DR
- All four features are technically sound and align with 2025–2026 best practice, but the existing model registry needs correction before any code is written: **there is no Seedance 1.5 "fast" image-to-video tier on fal.ai and the $0.022/s figure is wrong** — the cheapest I2V workhorse is `fal-ai/bytedance/seedance/v1/pro/fast/image-to-video` (~$0.243 per 1080p 5-second clip).
- Adopt a structured **JSON Sequence→Plan→Scene model with a three-layer cascade** (Main rules → Sequence primary → Plan), resolve the cascade at generation time in Python (not stored flattened), enforce respect rules in code as a hard gate independent of the LLM, and use **OpenAI Structured Outputs (strict JSON schema) with gpt-5.4 / gpt-5.4-mini** for prompt refinement and expansion.
- Keyframe-first (I2V) should remain the canonical, enforced pipeline; chain last-frame keyframes for continuity, use a two-track FLUX character service (symbolic-only for the Prophet ﷺ and main companions; full visualization for all others), and gate every generation on a deterministic compliance check.

## Key Findings

1. **The cascade architecture matches the research consensus.** Multi-shot AI video systems in 2025–2026 converge on exactly the user's design: a global/story description + per-shot captions + reference images, with a keyframe-then-I2V paradigm for consistency. For example, VideoGen-of-Thought (VGoT), arXiv:2412.02259 (TCL Research), decomposes generation into four modules — "Script Generation… Keyframe Generation… Shot-Level Video Generation… Smoothing Mechanism" — with keyframes "generated using a text-to-image diffusion model conditioned with identity-preserving (IP) embeddings." OneStory, MultiShotMaster (CVPR 2026) and FilmWeaver follow the same global-context + per-shot-caption + keyframe-conditioning pattern. The user's Main→Sequence→Plan hierarchy is a clean, production-grade instance of this pattern.

2. **The model registry in the spec contains several inaccuracies that materially affect cost and code.** Most importantly the default workhorse endpoint and price are wrong (details in section A).

3. **OpenAI Structured Outputs is the correct mechanism for reliable prompt expansion** — per OpenAI's "Introducing Structured Outputs in the API" (Aug 6, 2024), "our new model gpt-4o-2024-08-06 with Structured Outputs scores a perfect 100%. In comparison, gpt-4-0613 scores less than 40%" on complex JSON-schema following (function calling ≈86%). But it does NOT guarantee the respect constraints are honored; constraint enforcement must be a separate deterministic code layer plus an output validator.

4. **Seedance does not expose a `negative_prompt` parameter on fal**; Kling and Veo do. This affects which model carries respect-critical "no face / no figure" negatives.

5. **Keyframe-first + last-frame chaining is the most reliable continuity technique available**, but "perceptual continuity" (recognizable, not pixel-identical) is the realistic target across 70 scenes; character drift must be managed with reference sheets, seed locking and per-shot QA.

## Details

### A. Validated & corrected fal.ai model registry (verified on fal.ai, June 2026)

| Role | Endpoint ID (verified) | Verified price | Negative prompt? | Notes |
|---|---|---|---|---|
| **Cheapest B-roll / workhorse I2V** | `fal-ai/bytedance/seedance/v1/pro/fast/image-to-video` | ~$0.243 per 1080p 5s clip; $1.0 / 1M tokens | No param | This is the real cheap default. The spec's "seedance-1.5-fast … $0.022/s" endpoint **does not exist**. |
| **Primary I2V w/ native audio + end-frame** | `fal-ai/bytedance/seedance/v1.5/pro/image-to-video` | ~$0.26 per 720p 5s w/ audio; $2.4/1M tokens audio-on, $1.2/1M audio-off | No param | 720p max; start+end frame; `generate_audio` default true. **No "fast" tier exists for v1.5.** |
| **Reference-to-video (character consistency)** | `bytedance/seedance-2.0/fast/reference-to-video` | $0.2419/s @720p (×0.6 if video inputs → ~$0.145/s) | No param | Up to 9 images + 3 videos + 3 audio, **total ≤12 files**; tag refs as `@Image1`/`@Video1`/`@Audio1`; native audio; 720p max on fast. |
| **Best human-face realism + negatives** | `fal-ai/kling-video/v3/pro/image-to-video` | $0.112/s (audio off) / $0.168/s (audio on) | Yes (default "blur, distort, and low quality"), + `cfg_scale`, + `elements`/`multi_prompt` | `start_image_url`/`end_image_url`; elements tagged `@Element1`; structured multi-shot via `multi_prompt`. |
| **Synchronized audio + first/last frame** | `fal-ai/veo3.1/image-to-video`, `fal-ai/veo3.1/first-last-frame-to-video`, `fal-ai/veo3.1/reference-to-video` | $0.20/s (no audio) / $0.40/s (audio) @720–1080p | Yes | Up to 3 reference images; 4/6/8s clips. |
| **Keyframe still generation** | `fal-ai/flux/schnell` | ~$0.003 / megapixel | n/a (gen) | 1–4 steps. Use FLUX.1 Kontext for reference-driven character-consistency edits. |

All calls use `fal_client.subscribe(endpoint, arguments={...})`; `@fal-ai/serverless-client` is deprecated in favor of `@fal-ai/client` (JS) / `fal_client` (Python). For 70 scenes use the queue API (`fal_client.submit` + webhook) rather than blocking subscribe.

**Recommendation:** Make `seedance/v1/pro/fast` the default atmosphere/B-roll workhorse (tier C), `seedance/v1.5/pro` the primary I2V for hero/normal scenes needing native audio and end-frame control (tier A/B), `kling-video/v3/pro` for any scene where a fully-visualized non-restricted human face must read realistically AND where the respect `negative_prompt` matters, `seedance-2.0/fast/reference-to-video` for sequences requiring strong character consistency via reference images, and Veo 3.1 first-last-frame for deliberate transition shots.

### B. Feature 1 — Sequence → Plan → Scene hierarchy and cascade prompt design

The cascade resolves at generation time by concatenating three layers in a fixed order (this order also maximizes OpenAI prompt-cache hits, since the stable Main prompt sits first):

```
FINAL_PROMPT =
  [MAIN]      global rules: visual style, color palette, respect do/don't clause, slow-motion-only directive, negatives
  + [SEQUENCE] shared location, character(s) present, story-arc context, "this is plan k of N"
  + [PLAN]     this shot's specific subject + action + camera + the transition cue into the next plan
```

Best-practice rules drawn from the Seedance/Kling/Veo prompting guides, applied to each layer:
- **Lead with camera, one primary camera move per shot**, add pacing words ("slow", "smooth", "stable") — directly supports the slow-motion-only strategy. (Seedance guides warn that conflicting camera moves or the word "fast" cause jitter.)
- **For I2V, do NOT re-describe the subject's appearance** (the keyframe already defines it); focus the Plan prompt on motion + camera + audio. Include "preserve composition and colors" for Seedance.
- **Name characters/objects/environments consistently across plans in a sequence** to carry continuity (Seedance and Kling both reward this; Kling 3.0 specifically rewards defining core subjects at the start and keeping descriptions consistent across shots).
- **Transition prompts** use match-action cues ("continues stepping into light", "camera cuts back to…") and shared/last-frame keyframes between consecutive plans.

#### Worked example — Sequence S07 "The Cave of Thawr" (الغار)

**MAIN prompt (injected verbatim into every plan):**
> Cinematic historical epic, 8K, photorealistic, human-like, volumetric lighting, natural movement. Warm and earthy tones: dusty browns, sandy beiges, muted terracotta. Slow-motion only; all action unfolds at reduced speed so the clip can be retimed in the edit. RESPECT RULES (mandatory): The Prophet Muhammad ﷺ is the camera — strict first-person POV, his face/silhouette/recognizable figure must NEVER appear. Abu Bakr is shown only from behind, as shadow, or via hands/clothing — never his face. No modern objects, no electricity, no logos, no text, no distorted bodies, no cartoon/anime styles, no on-screen violence.

**SEQUENCE S07 primary prompt:**
> Location: the interior and mouth of the Cave of Thawr at night turning to dawn, rough rock walls, a low cave opening. Characters present: the Prophet ﷺ (POV camera) and Abu Bakr (from behind / hands only). Story arc across 4 plans: the two take refuge → a spider weaves a web across the entrance → a dove nests at the mouth → pursuers arrive outside and turn away, deceived by the untouched web. Maintain consistent rock texture, natural moonlight, and palette across all 4 plans.

**Plans, cascaded final prompts, and transitions:**

- **Plan S07-P1 (hero, respect_lock=yes).** Keyframe: POV looking out from inside the dark cave toward a moonlit opening, a weathered hand (Abu Bakr's) resting on the rock at frame edge. Final prompt = MAIN + SEQUENCE + *"Slow first-person POV from inside the cave; the camera settles low and still as a weathered hand at the frame's edge steadies against the rock. Faint moonlight breathes at the cave mouth. Slow, near-static motion. Ambient: wind, distant night insects."* **Transition into P2:** *"Hold on the cave mouth; a thin glint of silk begins to catch the moonlight at the opening — match cut to the web forming."*

- **Plan S07-P2 (normal).** Keyframe: macro of a spider spinning a web across the cave entrance, moonlight behind. Final prompt = MAIN + SEQUENCE + *"Macro slow-motion: a spider draws a single silk thread across the cave mouth, web expanding strand by strand, backlit by cool moonlight against warm rock. Camera holds, almost still. No people."* **Transition into P3:** *"Camera tilts up a few degrees from the completed web to a ledge at the cave mouth where a dove alights."*

- **Plan S07-P3 (atmosphere).** Keyframe: a dove settling onto a rock ledge at the cave mouth at first light. Final prompt = MAIN + SEQUENCE + *"A dove settles onto the rock ledge and folds its wings; sky behind shifts from deep blue to pale dawn gold. Very slow movement, gentle feathers. Ambient: soft cooing, dawn birds."* **Transition into P4:** *"Beyond the web and dove, blurred shapes of figures appear outside — rack focus from the dove to the silhouettes beyond."*

- **Plan S07-P4 (hero, respect_lock=yes).** Keyframe: POV from inside, the web and dove sharp in foreground, out-of-focus pursuer silhouettes outside turning away. Final prompt = MAIN + SEQUENCE + *"First-person POV held low; foreground web and dove in focus, out-of-focus silhouettes of pursuers outside pause, gesture, and turn away. No faces, no contact, no violence. Slow, breath-held stillness. Ambient: muffled distant voices receding."* (Implied-only; pursuers never enter, no impact shown — satisfies the persecution rule: raised-tension → reaction → cut.)

This demonstrates seamless storytelling: each plan inherits the same palette/rules, the sequence supplies the shared cave + arc, and each transition cue is honored by a shared last-frame keyframe handed to the next plan.

### C. Feature 2 — OpenAI prompt-refinement & expansion layer

**Models (verified June 2026 pricing).** Use a tiered routing strategy:
- **Expansion (sequence → N plan prompts + transitions): `gpt-5.4`** ($2.50/1M input, $15/1M output) — the recommended production workhorse with a 1M-token context window; or `gpt-5.4-mini` ($0.75/$4.50) for routine sequences.
- **On-demand polish/translate of a single human prompt: `gpt-5.4-mini`** or `gpt-4.1-mini` ($0.40/$1.60) — cheap, fast, schema-reliable.
- Reserve `gpt-5.5` ($5/$30) only if eval shows the cheaper models drift on respect compliance.
- **Structured Outputs** (`response_format={"type":"json_schema", strict:true}`) is supported on gpt-4o-2024-08-06 and later, including the full GPT-5.x family (gpt-5.4-mini and later); define schemas with Pydantic. Always check `message.refusal` before parsing — refusals are a first-class failure mode.

**Cost is negligible at this scale.** 70 scenes × a few thousand tokens of expansion is well under $1 per full-film pass on gpt-5.4-mini. Per OpenAI's "Prompt Caching in the API," "API calls to supported models will automatically benefit from Prompt Caching on prompts longer than 1,024 tokens," with "a 50% discount," and the API "caches the longest prefix of a prompt that has been previously computed, starting at 1,024 tokens and increasing in 128-token increments." Keeping the Main prompt first as a stable, byte-identical prefix therefore earns the discount automatically.

**System-prompt design ("prompt engineer" assistant).** The system prompt should: (1) state the role (expert cinematic video-prompt engineer for Seedance/Kling/Veo I2V); (2) embed the MAIN respect rules verbatim as hard constraints with explicit "you must never output …" language; (3) give the model the target model's prompt grammar (camera-first, one move, slow-motion, no subject re-description for I2V); (4) require output strictly in the provided JSON schema. Keep this system prompt byte-stable across calls for caching.

**Structured-output schema for expansion (Pydantic sketch):**
```python
class Transition(BaseModel):
    into_plan_id: str
    cue: str                       # match-action / camera cue
class PlanPrompt(BaseModel):
    plan_id: str
    tier: Literal["A","B","C"]
    priority: Literal["hero","normal","atmosphere"]
    respect_lock: bool
    subject_motion: str            # NO appearance re-description for I2V
    camera: str                    # one primary move
    audio: str
    final_prompt: str              # the cascaded, model-ready English prompt
    transition: Transition | None
    restricted_figures_present: list[str]   # forces compliance review
class SequenceExpansion(BaseModel):
    sequence_id: str
    plans: list[PlanPrompt]
```

**Enforcing respect constraints in LLM output (defense in depth — the LLM is NOT trusted as the gate):**
1. **Input layer:** respect rules embedded in system prompt + injected MAIN clause.
2. **Schema layer:** `restricted_figures_present` and `respect_lock` are required fields, forcing the model to declare them.
3. **Output validator (deterministic code):** regex/keyword scan of every `final_prompt` for face-implying tokens ("face", "looks at camera", "portrait", named companions without a "from behind/shadow/hands/clothing" qualifier); if a restricted figure is present without a symbolic qualifier, the plan is rejected and re-asked (self-healing loop). Industry guardrail practice combines input filtering, schema-constrained output and output validation in layers — the standard recommendation is that "system prompts are not guardrails," so a deterministic code gate is mandatory rather than relying on instructions alone. *(The specific "60–70% / 99%" bypass-rate figures sometimes cited for layered guardrails are vendor estimates, not peer-reviewed results — treat as directional only.)*
4. **Pipeline gate (Feature 3):** `respect_lock=yes` blocks text-to-video and requires a human-approved keyframe regardless of what the LLM produced.

### D. Feature 3 — Image-to-video enforcement (canonical pipeline)

Validated as the correct canonical approach. Keyframe-first is cheaper to reject (a still vs a video) and enforces respect-compliance deterministically — the research literature's "keyframe conditioning paradigm" (generate keyframe → I2V → concatenate) is the dominant production pattern and underlies VGoT, OneStory, Mora, MovieAgent and VideoStudio.

**Enforcement in code:**
- `generate_hijra.py` must refuse to call any text-to-video endpoint; the only video entry point takes an `image_url` (an approved keyframe).
- `respect_lock=yes` → assert an approved keyframe exists; raise if missing. Never animate a non-compliant keyframe.
- **Continuity via last-frame chaining:** after a plan's clip is approved, extract its last *clean* frame (avoid the motion-blurred literal last frame) and offer it as the `start_image_url`/first-frame for the next consecutive plan (or as a Seedance/Veo end-frame to hit a target composition). Best practice from 2026 continuity guides: re-anchor on a fresh hero keyframe every 3–4 chained extensions to stop drift accumulation.
- Use **start+end frame control** (Seedance 1.5/2.0 `end_image_url`; Veo 3.1 first-last-frame; Kling `end_image_url`) for transition shots where the landing composition matters.

### E. Feature 4 — Two-track character-consistency service

**Track 1 — Restricted figures (Prophet ﷺ + Abu Bakr, Ali, Umar, Uthman, Bilal, Khadijah, Aisha): SYMBOLIC-ONLY, no face ever.** The service must NOT generate a face reference sheet for these. Instead it generates a **symbolic reference set**: hands (with attire detail), clothing/robe textures, silhouettes, from-behind framings, shadow shapes. These become the reusable references. For the Prophet ﷺ specifically, the canonical representation is the first-person POV camera — so his "reference" is a camera/lens behavior spec, not a figure.

**Track 2 — All other characters: FULL visualization.** Standard character-consistency workflow:
- Generate a **character reference sheet** with FLUX (front / 3⁄4 / profile / back) from the structured character description (Name, Role & Archetype, Physical Attributes, Attire & Accessories, Lighting & Visual Style + the universal modifiers).
- Maintain consistency across the film via: **FLUX.1 Kontext** (Black Forest Labs, arXiv:2506.15742) for reference-driven, multi-turn character edits — per Together.ai's evaluation it "reduces identity drift by up to 40% compared to prior models in multimodal benchmarks," measured via AuraFace-embedding cosine similarity; **seed locking**; consistent verbal descriptors in every prompt; and the **Seedance 2.0 reference-to-video `@Image1` workflow** (up to 9 reference images) or **Kling `elements` (`@Element1`)** to inject the locked character into video.
- Reality check: current models target **perceptual continuity, not pixel-identical** faces; expect small variation and QA each shot with a face-embedding similarity check. A cosine similarity ≥ ~0.85 against the hero reference is a workable accept threshold, mirroring the Face Consistency Benchmark (FCB; Podstawski, Kudelska & Wang, arXiv:2505.11425, TCL Research Europe, presented at PP-RAI 2025, Katowice), which scores identity via face-recognition embeddings (VGG-Face, Facenet, Facenet512, ArcFace, SFace, GhostFaceNet via the DeepFace library) and cosine similarity.

**Two-track enforcement in code:** the character service reads a `restricted: bool` flag per character. If `restricted=true`, the only allowed generation mode is symbolic (hands/clothing/silhouette/back/shadow) and the output is tagged so downstream keyframe generation can never request a face. A non-restricted character routes to the full reference-sheet pipeline.

### F. Migration plan — flat CSV → structured JSON

**Target JSON schema (project file, e.g. `hijra_project.json`):**
```json
{
  "main_prompt": {
    "visual_style": "Cinematic historical epic, 8K, photorealistic, human-like, volumetric lighting, natural movement",
    "color_palette": "Warm and earthy tones, dusty browns, sandy beiges, muted terracotta",
    "negative_essentials": "No modern objects, no electricity, no logos, no distorted bodies, no cartoon/anime styles",
    "respect_rules": "…full do/don't clause (Prophet=POV camera, companions symbolic-only, implied violence only)…",
    "global_directives": "slow-motion only; English prompts; retime ±25% in edit"
  },
  "characters": [
    {"name":"Abu Bakr","restricted":true,"depiction":"from-behind|shadow|hands|clothing",
     "role_archetype":"…","attire":"…","reference_assets":["cdn://…"]},
    {"name":"Suraqa ibn Malik","restricted":false,"role_archetype":"pursuer on horseback",
     "physical":"…","attire":"…","reference_sheet":["cdn://front","cdn://side","cdn://back"]}
  ],
  "sequences": [
    {
      "id":"S07","title_ar":"الغار","primary_prompt":"…cave of Thawr shared location/arc/character context…",
      "location":"Cave of Thawr","characters_present":["prophet_pov","Abu Bakr"],
      "plan_count":4,
      "plans": [
        {
          "id":"S07-P1","scene_ar":"…","tier":"A","priority":"hero","respect_lock":true,
          "model":"fal-ai/bytedance/seedance/v1.5/pro/image-to-video",
          "duration":8,"image_path":"approved/S07-P1.png","ref_urls":["cdn://…"],
          "plan_prompt":"…shot-specific motion+camera+audio…",
          "negative_prompt":"",
          "transition":{"into_plan_id":"S07-P2","cue":"match cut to web forming"},
          "restricted_figures_present":["Abu Bakr"],
          "cascade_resolved":null,
          "notes":"…"
        }
      ]
    }
  ]
}
```

**Cascade resolution is computed, not stored.** A `resolve_cascade(plan)` function concatenates `main_prompt` + parent `sequence.primary_prompt` + `plan.plan_prompt` (+ transition cue) at generation time, writing the result into the JSON metadata sidecar of each generated mp4 (and optionally caching into `cascade_resolved` for the dashboard). Storing it computed-on-demand keeps a single source of truth and lets a Main-rule edit propagate to all 70 plans instantly.

**Backward compatibility / coexistence with existing pipeline:**
- Provide `export_flat_csv(project_json) → prompts/hijra_prompts.csv` that flattens each plan to the legacy columns (`id` = `S07-P1`, `scene_ar`, `image_path`, `ref_urls`, `prompt` = `cascade_resolved`, `negative_prompt`, `model`, `duration`, `priority`, `respect_lock`, `tier`, `notes`). This lets `generate_keyframes.py`, `generate_hijra.py` and `resolve_export.py` keep running unchanged during migration.
- One-time `migrate_csv_to_json.py`: read the 70-row CSV, group rows into sequences (heuristic or manual mapping), lift shared text into sequence primary prompts, and emit the JSON. Keep the CSV as a generated artifact, not the source, after cut-over.
- JSON metadata sidecars per mp4 stay as-is but gain `sequence_id`, `plan_id`, `cascade_resolved`, `model`, `seed`, `respect_lock`, `keyframe_hash`.
- `app.py` Streamlit dashboard gains a Sequence tree view (sequence → plans), per-plan cascade preview, the OpenAI "expand sequence" and "polish prompt" buttons, the compliance-check status badge, and the keyframe approve/reject gate.

**Implementation phases (for the coding agent):**
1. **Phase 0 — Registry fix:** update the model registry constants to the verified endpoints/prices above; add a `models.py` with per-endpoint capability flags (`supports_negative_prompt`, `supports_end_frame`, `max_refs`, `audio`).
2. **Phase 1 — JSON schema + Pydantic models + migration script + `export_flat_csv`** (keeps old pipeline alive).
3. **Phase 2 — `resolve_cascade()` + metadata sidecar extension + unit tests** (assert MAIN rules present in every resolved prompt).
4. **Phase 3 — Respect/compliance gate module** (`compliance.py`): deterministic validator + the keyframe-required gate; wire into `generate_hijra.py` so text-to-video is unreachable.
5. **Phase 4 — OpenAI layer** (`prompt_ai.py`): Structured Outputs expand + polish + translate, system-prompt with embedded rules, output validator with self-healing re-ask, prompt-cache-friendly ordering.
6. **Phase 5 — Two-track character service** (`characters.py`): restricted→symbolic, others→FLUX reference sheet; seed locking; reference-asset registry feeding Seedance `@Image1` / Kling `elements`.
7. **Phase 6 — Last-frame chaining utility + Streamlit sequence tree + approve/reject UI + DaVinci EDL/FCPXML export unchanged.**
8. **Phase 7 — QA: face-embedding similarity check, per-clip cost logging, batch via fal queue+webhooks.**

## Recommendations

1. **Fix the registry first (Phase 0) before writing feature code.** The wrong default endpoint/price will otherwise propagate into the cost model and the agent's generation calls. Default workhorse = `seedance/v1/pro/fast`; primary = `seedance/v1.5/pro`; faces-with-negatives = `kling-video/v3/pro`.
2. **Treat the LLM as an assistant, never as the safety gate.** Ship the deterministic `compliance.py` gate in the same PR as the OpenAI layer; do not enable LLM expansion in production until the output validator + keyframe gate are passing tests.
3. **Resolve the cascade at runtime, not at storage time** — single source of truth, instant propagation of Main-rule edits, and stable-prefix ordering for prompt caching.
4. **Use start/end-frame + last-frame chaining for every consecutive plan pair**, re-anchoring on a fresh hero keyframe every 3–4 plans to bound drift.
5. **Two-track character service is non-negotiable:** restricted figures get a symbolic asset set only; assert `restricted` in code so a face keyframe for the Prophet ﷺ or main companions is impossible to request.
6. **Benchmarks that change the plan:**
   - If per-shot face-similarity drops below ~0.85 (cosine, FCB-style embeddings) for non-restricted recurring characters, switch that character to Seedance 2.0 reference-to-video (`@Image1`) or Kling `elements`.
   - If cascade prompts exceed model context or degrade adherence, move shared text out of the per-plan prompt and rely on the keyframe + a shorter motion-only plan prompt.
   - If the OpenAI respect-violation rate in validation exceeds ~2%, escalate the expansion model from gpt-5.4-mini to gpt-5.4 and tighten the output validator.

## Caveats

- **Endpoint IDs and prices evolve.** All figures verified on fal.ai and OpenAI in June 2026; re-confirm before contracts. Note fal's own reference-to-video page shows a minor internal price inconsistency ($0.0112 vs $0.014 per 1,000 tokens) — budget on the higher figure.
- **Seedance has no structured `negative_prompt` field on fal.** Respect-critical negatives ("no face, no figure") on Seedance must be written into the prompt text and backstopped by the keyframe; for hard negative enforcement prefer Kling/Veo, or rely on the approved keyframe (which is the real guarantee).
- **Reference-tag notation is inconsistent across fal pages** (`@Image1` in docs/code vs `[Image1]` in some playground defaults); standardize on `@Image1`/`@Video1`/`@Audio1` per fal's documented convention and test on a throwaway clip.
- **Character drift across 70 scenes is a real risk** — models reconstruct identity per shot; target perceptual continuity and QA each clip rather than expecting pixel-identical faces.
- **Structured Outputs can itself be a safety attack surface** (constrained decoding can suppress refusals, per arXiv:2503.24191); keep the deterministic output validator independent of the schema layer.
- The layered-guardrail effectiveness percentages occasionally cited in vendor blogs are not peer-reviewed; rely on your own validation-set measurements before trusting any catch-rate number.
- This document concerns production tooling only; the respect/sensitivity constraints are the product's defining requirement and every phase above is gated on them.

## Sources / references (best-practices findings)
- **Multi-shot / long-form AI video & narrative consistency:** VideoGen-of-Thought / VGoT (arXiv:2412.02259); OneStory (arXiv:2512.07802); MultiShotMaster (CVPR 2026 / AAAI CVM 2026); FilmWeaver (arXiv:2512.11274); MSVBench (arXiv:2602.23969); NVIDIA "Video Storyboarding" (ICCV GenAI-for-Storytelling 2025).
- **Cascading / hierarchical prompt architecture & LLM-assisted prompt expansion:** HiPrompt (arXiv:2409.02919); Prompt-A-Video (arXiv:2412.15156); "LLMs Meet Multimodal Generation" survey (arXiv:2405.19334); TTOM (arXiv:2510.07940); LoCoT2V-Bench (arXiv:2510.26412).
- **Video-model prompting guides:** fal "Kling 3.0 Prompting Guide"; fal "Seedance 1.5 User Guide" and "Seedance 2.0 vs Kling 3.0"; Google Cloud "Ultimate prompting guide for Veo 3.1"; image2video.org / seedance2.ai / imagine.art Seedance guides.
- **Character consistency:** FLUX.1 Kontext (arXiv:2506.15742; Together.ai evaluation); Face Consistency Benchmark / FCB (arXiv:2505.11425); Mickmumpitz FLUX consistent-character ComfyUI workflows; 2026 continuity/last-frame-chaining guides (Kittl, Magic Hour, Vertical Motion).
- **fal.ai API capabilities, endpoint IDs & pricing:** fal.ai model pages for Seedance 1.0 Pro Fast, Seedance 1.5 Pro, Seedance 2.0 fast reference-to-video, Kling v3 Pro, Veo 3.1 (image-to-video / first-last-frame / reference-to-video), FLUX.1 [schnell] (all verified June 2026).
- **OpenAI structured outputs, caching & model pricing:** OpenAI "Introducing Structured Outputs in the API" (Aug 6, 2024) and Structured Outputs guide; OpenAI "Prompt Caching in the API" and Prompt Caching guide/cookbook; OpenAI API pricing page (GPT-5.4 / 5.4-mini / 5.5 / 4.1-mini, verified June 2026).
- **LLM guardrails / constraint enforcement:** OWASP-style layered guardrail guides (orq.ai, kalviumlabs.ai); "Output Constraints as Attack Surface" (arXiv:2503.24191); Guardrails AI / RAIL.