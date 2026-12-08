// Workflow engine. Code decides the order of steps (deterministic harness); agents do the creative work
// inside each step, and a critic agent drives refine loops (maker ⇄ critic) until the score clears the
// threshold or the round budget runs out. Every step reports AgentEvents and leaves a checkpoint.
import { getJson, postJson, validate } from "@montage/studio-js";
import { acquire, agentFor, ensureHarness, release, resolveModel } from "./crew.mjs";
import { SESSIONS } from "./tools.mjs";

const headers = () => (process.env.INTERNAL_TOKEN ? { "x-internal-token": process.env.INTERNAL_TOKEN } : {});
const ASPECT = { "16:9": [1920, 1080], "9:16": [1080, 1920], "1:1": [1080, 1080], "4:5": [1080, 1350] };
export const RUNS = new Map();

class RunContext {
  constructor(req) {
    this.req = req;
    this.runId = req.run_id;
    this.projectId = req.project_id;
    this.studioUrl = req.studio_url.replace(/\/$/, "");
    this.options = req.options;
    this.cancelled = false;
    this.sessions = new Set();
    this.usage = { input_tokens: 0, output_tokens: 0, cached_input_tokens: 0, model_calls: 0 };
    this.steps = [];
    this.state = { critique: null, motion: null, saved: {}, analysed: new Set() };
    this.canvas = { width: 1920, height: 1080, fps: 30 };
    this.models = {};
    this.status = "running";
  }

  modelFor(role) { return this.models[role]?.model ?? "?"; }

  emit(type, message = "", data = {}, extra = {}) {
    const ev = validate("AgentEvent", { run_id: this.runId, project_id: this.projectId, type, message: String(message).slice(0, 4000),
      data, agent: extra.agent ?? "", step: extra.step ?? this.step ?? "" });
    postJson(`${this.studioUrl}/internal/runs/${this.runId}/events`, ev, { headers: headers(), timeoutMs: 10000 })
      .catch((e) => console.warn("event post failed:", e.message));
  }

  studio(path) { return `${this.studioUrl}/internal/projects/${this.projectId}${path}`; }
  async project() { return getJson(this.studio(""), { headers: headers() }); }
  async checkpoint(label, step) {
    const cp = await postJson(this.studio("/checkpoints"), { label, step, run_id: this.runId }, { headers: headers() });
    this.emit("checkpoint", label, { checkpoint_id: cp.id });
  }
  check() { if (this.cancelled) throw Object.assign(new Error("run cancelled"), { cancelled: true }); }
}

// ── one agent task ───────────────────────────────────────────────────────────

/** Name the harness call that failed — HarnessError messages are deliberately generic. */
async function stage(what, fn) {
  try { return await fn(); }
  catch (e) { e.message = `${what}: ${e.message}`; throw e; }
}

async function task(ctx, role, prompt, session = null) {
  ctx.check();
  const hs = await ensureHarness(ctx.req.credentials);
  const m = ctx.models[role];
  const agent = agentFor(hs, role, m.provider, m.model);
  if (!session) {
    session = await stage("open session", () => agent.newSession({ name: `${ctx.runId}:${role}` }));
    SESSIONS.set(session.id, { ctx, role });
    ctx.sessions.add(session);
  }
  const run = await stage("send", () => session.send(prompt, { instructionAddendum: `Canvas ${ctx.canvas.width}x${ctx.canvas.height} @ ${ctx.canvas.fps}fps. Run ${ctx.runId}.` }));
  let text = "";
  for await (const ev of run.events()) {
    const s = ev.summary;
    if (!s) continue;
    if (s.type === "tool_started") ctx.emit("tool", `${role} → ${(s.qualifiedName ?? s.tool).replace(/^studio\w*\./, "")}`, { tool: s.qualifiedName ?? s.tool }, { agent: role });
    else if (s.type === "model_usage") {
      ctx.usage.input_tokens += s.inputTokens ?? 0; ctx.usage.output_tokens += s.outputTokens ?? 0;
      ctx.usage.cached_input_tokens += s.cachedInputTokens ?? 0; ctx.usage.model_calls += 1;
    } else if (s.type === "message") text = s.text ?? text;
    else if (s.type === "provider_error") ctx.emit("warning", `${role}: provider error`, { detail: s }, { agent: role });
  }
  const result = await run.result();
  if (result.status !== "completed") {
    const why = result.failure ?? result.providerError?.category ?? result.limitReached?.reason ?? result.status;
    throw new Error(`${role} did not finish (${result.status}): ${typeof why === "string" ? why : JSON.stringify(why)}`);
  }
  const out = result.finalOutput ?? text;
  if (out) ctx.emit("message", out.slice(0, 1500), {}, { agent: role });
  return { session, output: out };
}

// ── maker ⇄ critic refine loop ───────────────────────────────────────────────

async function refine(ctx, step, maker, makerPrompt, reviewBrief, { savedKey } = {}) {
  ctx.step = step;
  ctx.emit("step_started", `${step}: ${maker} drafting`, { maker }, { agent: maker });
  let { session } = await task(ctx, maker, makerPrompt);
  if (savedKey && !ctx.state.saved[savedKey] && savedKey !== "motion") {
    ({ session } = await task(ctx, maker, `You did not save your work. Call the save tool for your task now.`, session));
  }
  if (savedKey === "motion" && !ctx.state.motion) {
    ({ session } = await task(ctx, maker, "You did not submit the motion graphic. Call submit_motion now.", session));
  }
  let critic = null, score = null, rounds = 1;
  for (let r = 1; r <= Math.max(0, ctx.options.rounds); r++) {
    ctx.check();
    ctx.state.critique = null;
    const ask = `Review round ${r}. ${reviewBrief}\nApproval threshold: ${ctx.options.threshold}/10.` +
      (ctx.req.instruction ? `\nUser instruction for this run: ${ctx.req.instruction}` : "");
    ({ session: critic } = await task(ctx, "critic", ask, critic));
    if (!ctx.state.critique) await task(ctx, "critic", "You must finish by calling submit_critique now.", critic);
    const c = ctx.state.critique;
    if (!c) { ctx.emit("warning", "critic did not submit a critique, so the draft was accepted", {}, { agent: "critic" }); break; }
    score = c.score;
    ctx.emit("critique", `${c.verdict} · ${c.score}/10 — ${c.issues.slice(0, 3).join(" · ")}`, c, { agent: "critic" });
    if (c.verdict === "approve" || c.score >= ctx.options.threshold) break;
    rounds++;
    await ctx.checkpoint(`${step} · draft ${r} (critic ${c.score}/10)`, step);
    const fix = `The critic reviewed your work (score ${c.score}/10). Revise it and save again.\n` +
      `Issues:\n${c.issues.map((i) => `- ${i}`).join("\n")}\nDirections:\n${c.directions}\n` +
      `Keep: ${c.strengths.join("; ") || "-"}`;
    ({ session } = await task(ctx, maker, fix, session));
  }
  const res = { step, agent: maker, status: "completed", rounds, score, summary: score ? `critic ${score}/10 after ${rounds} round(s)` : "done" };
  ctx.steps.push(res);
  ctx.emit("step_finished", `${step} ✓ ${res.summary}`, res, { agent: maker });
  await ctx.checkpoint(`After ${step}`, step);
  return res;
}

async function single(ctx, step, role, prompt) {
  ctx.step = step;
  ctx.emit("step_started", `${step}: ${role}`, {}, { agent: role });
  const { output } = await task(ctx, role, prompt);
  const res = { step, agent: role, status: "completed", rounds: 1, score: null, summary: (output ?? "").slice(0, 300) };
  ctx.steps.push(res);
  ctx.emit("step_finished", `${step} ✓`, res, { agent: role });
  await ctx.checkpoint(`After ${step}`, step);
  return res;
}

// ── steps ────────────────────────────────────────────────────────────────────

const userLine = (ctx) => (ctx.req.instruction ? `\nUser instruction: ${ctx.req.instruction}` : "");

async function understandContext(ctx) {
  return single(ctx, "understand_context", "context_analyst",
    `Read the linked project folder and save the project context and brief.${userLine(ctx)}`);
}

async function analyzeAssets(ctx) {
  const proj = await ctx.project();
  const ids = ctx.options.asset_ids ?? proj.assets.filter((a) => !a.analysis && ["image", "video", "audio"].includes(a.kind)).map((a) => a.id);
  if (!ids.length) {
    const res = { step: "analyze_assets", agent: "asset_analyst", status: "skipped", rounds: 0, score: null, summary: "nothing to analyse" };
    ctx.steps.push(res); ctx.emit("step_finished", "analyze_assets: nothing new to analyse", res);
    return res;
  }
  ctx.step = "analyze_assets";
  ctx.emit("step_started", `analyze_assets: ${ids.length} asset(s)`, { asset_ids: ids }, { agent: "asset_analyst" });
  const BATCH = 5;
  for (let i = 0; i < ids.length; i += BATCH) {
    const batch = ids.slice(i, i + BATCH);
    const { session } = await task(ctx, "asset_analyst",
      `Analyse these assets and save an analysis for each: ${batch.join(", ")}.${userLine(ctx)}`);
    const missing = batch.filter((id) => !ctx.state.analysed.has(id));
    if (missing.length) await task(ctx, "asset_analyst", `You still need to save analyses for: ${missing.join(", ")}.`, session);
  }
  const res = { step: "analyze_assets", agent: "asset_analyst", status: "completed", rounds: 1, score: null,
    summary: `${ctx.state.analysed.size}/${ids.length} analysed` };
  ctx.steps.push(res);
  ctx.emit("step_finished", `analyze_assets ✓ ${res.summary}`, res, { agent: "asset_analyst" });
  await ctx.checkpoint("After analyze_assets", "analyze_assets");
  return res;
}

async function writeScript(ctx) {
  ctx.state.saved.script = false;
  return refine(ctx, "write_script", "scriptwriter",
    `Write the script for this project (read the digest first) and save it.${userLine(ctx)}`,
    "Review the saved SCRIPT (get_project_digest). Check the hook, structure, facts, VO length against section durations, on-screen text and asset choices.",
    { savedKey: "script" });
}

async function voiceOver(ctx) {
  ctx.step = "voice_over";
  ctx.emit("step_started", "voice_over: generating narration for every script section");
  const r = await postJson(ctx.studio("/voice"), {}, { headers: headers(), timeoutMs: 1800000 });
  const res = { step: "voice_over", agent: "voice", status: "completed", rounds: 1, score: null, summary: `${r.assets.length} voice clip(s)` };
  ctx.steps.push(res);
  ctx.emit("step_finished", `voice_over ✓ ${res.summary}`, res);
  return res;
}

async function motionGraphics(ctx) {
  let items = ctx.options.motion ?? [];
  if (!items.length) {
    const p = await ctx.project();
    const title = p.script?.title || p.brief?.product || p.name;
    items = [
      { kind: "title_card", brief: `Title reveal for "${title}". ${p.script?.logline ?? ""}`, duration: 4, add_to_timeline: false },
      { kind: "end_card", brief: `End card: ${title}, call to action "${p.brief?.call_to_action || "Learn more"}"`, duration: 4, add_to_timeline: false },
    ];
  }
  const made = [];
  for (const [i, item] of items.entries()) {
    ctx.state.motion = null;
    const step = `motion_${i + 1}_${item.kind}`;
    await refine(ctx, step, "motion_designer",
      `Design a ${item.kind} motion graphic, ${item.duration}s long. Brief: ${item.brief}\nUse the project's style kit (read the digest).${userLine(ctx)}`,
      `Review the submitted motion graphic (${item.kind}, brief: ${item.brief}). Use preview_candidate_motion at several times, including the start, the entrances and the final hold. Check legibility, timing, style-kit fit and polish.`,
      { savedKey: "motion" });
    if (!ctx.state.motion) continue;
    ctx.emit("tool", `rendering ${item.kind}…`, { kind: item.kind });
    const r = await postJson(ctx.studio("/motion"), { spec: ctx.state.motion.spec, name: ctx.state.motion.name,
      add_to_timeline: !!item.add_to_timeline }, { headers: headers(), timeoutMs: 900000 });
    made.push(r.asset.id);
    ctx.emit("step_finished", `${item.kind} rendered → ${r.asset.name}`, { asset_id: r.asset.id }, { agent: "motion_designer" });
  }
  return made;
}

async function directCut(ctx) {
  ctx.state.saved.timeline = false;
  return refine(ctx, "direct_cut", "director",
    `Cut the montage: build the full timeline from the assets, the script (with its voice-over assets) and any motion graphics, then save it.${userLine(ctx)}`,
    "Review the saved TIMELINE against the script and brief (get_project_digest shows it with timings). Check the hook, pacing, cutting on the VO, shot choice and quality, overlay text, total duration and the ending.",
    { savedKey: "timeline" });
}

async function renderDraft(ctx) {
  ctx.step = "render";
  ctx.emit("step_started", "render: draft render of the cut");
  const r = await postJson(ctx.studio("/render"), { quality: "draft", run_id: ctx.runId }, { headers: headers(), timeoutMs: 1800000 });
  const res = { step: "render", agent: "media", status: "completed", rounds: 1, score: null, summary: `draft ${r.duration?.toFixed?.(1)}s → ${r.path}` };
  ctx.steps.push(res);
  ctx.emit("step_finished", `render ✓ ${res.summary}`, { ...res, render_id: r.id });
  return res;
}

const WORKFLOWS = {
  understand_context: understandContext,
  analyze_assets: analyzeAssets,
  write_script: writeScript,
  direct_cut: directCut,
  motion_graphics: motionGraphics,
  full_pipeline: async (ctx) => {
    const p = await ctx.project();
    try { await understandContext(ctx); } catch (e) {
      if (e.cancelled) throw e;
      ctx.emit("warning", `context step skipped: ${e.message}`);
    }
    await analyzeAssets(ctx);
    await writeScript(ctx);
    if (ctx.options.voice !== false) {
      try { await voiceOver(ctx); } catch (e) { if (e.cancelled) throw e; ctx.emit("warning", `voice-over skipped: ${e.message}`); }
    }
    try { await motionGraphics(ctx); } catch (e) { if (e.cancelled) throw e; ctx.emit("warning", `motion graphics skipped: ${e.message}`); }
    await directCut(ctx);
    if (ctx.options.render !== false) await renderDraft(ctx);
    return p;
  },
};

export const WORKFLOW_NAMES = Object.keys(WORKFLOWS);

// ── run lifecycle ────────────────────────────────────────────────────────────

export async function startRun(body) {
  const req = validate("WorkflowRunRequest", body);
  if (!WORKFLOWS[req.workflow]) throw Object.assign(new Error(`unknown workflow ${req.workflow}`), { status: 422 });
  const ctx = new RunContext(req);
  RUNS.set(ctx.runId, ctx);
  (async () => {
    acquire();
    let result;
    try {
      const hs = await ensureHarness(req.credentials);
      const proj = await ctx.project();
      const [w, h] = ASPECT[proj.settings.aspect] ?? ASPECT["16:9"];
      ctx.canvas = { width: w, height: h, fps: proj.settings.fps || 30 };
      for (const [role, model] of Object.entries(req.options.models ?? {})) {
        ctx.models[role] = resolveModel(hs, model);
        if (ctx.models[role].fallback) ctx.emit("warning", `${role}: no key for ${model}, using ${ctx.models[role].model}`);
      }
      for (const role of ["context_analyst", "asset_analyst", "scriptwriter", "director", "motion_designer", "critic"]) {
        ctx.models[role] ??= resolveModel(hs, "claude-opus-5-5");
      }
      ctx.emit("run_started", `${req.workflow} started`, { models: Object.fromEntries(Object.entries(ctx.models).map(([r, m]) => [r, m.model])) });
      await WORKFLOWS[req.workflow](ctx);
      result = { run_id: ctx.runId, status: "completed", steps: ctx.steps, usage: ctx.usage,
        summary: ctx.steps.map((s) => `${s.step}: ${s.summary}`).join(" · ").slice(0, 2000) };
    } catch (e) {
      const cancelled = e.cancelled || ctx.cancelled;
      if (!cancelled) console.error(e);
      ctx.emit(cancelled ? "warning" : "error", cancelled ? "run cancelled" : e.message);
      result = { run_id: ctx.runId, status: cancelled ? "cancelled" : "failed", steps: ctx.steps, usage: ctx.usage,
        error: cancelled ? null : e.message, summary: cancelled ? "cancelled" : `failed: ${e.message}`.slice(0, 2000) };
    } finally {
      release();
      for (const s of ctx.sessions) { SESSIONS.delete(s.id); s.close().catch(() => {}); }
      ctx.status = result?.status ?? "failed";
    }
    ctx.emit("run_finished", result.summary, { status: result.status, usage: ctx.usage });
    await postJson(`${ctx.studioUrl}/internal/runs/${ctx.runId}/result`, validate("WorkflowRunResult", result),
      { headers: headers(), timeoutMs: 30000 }).catch((e) => console.error("result post failed:", e.message));
    setTimeout(() => RUNS.delete(ctx.runId), 3600_000);
  })();
  return { ok: true, run_id: ctx.runId };
}

export async function cancelRun(runId) {
  const ctx = RUNS.get(runId);
  if (!ctx) return { ok: false, run_id: runId };
  ctx.cancelled = true;
  for (const s of ctx.sessions) s.cancel().catch(() => {});
  return { ok: true, run_id: runId };
}
