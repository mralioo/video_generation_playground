// Studio tools exposed to the agents (namespace "studio"). Every tool is a thin, validated call to
// studio-api's /internal API. Tool callbacks must return within 70 s (OpenWorker limit), so long work
// (voice-over, final motion render, timeline render) is done by the workflow code instead.
import { createHash } from "node:crypto";
import { ToolImageResult } from "@openworkerai/harness-sdk";
import { getJson, postJson, schema, validate } from "@montage/studio-js";

// session id → { ctx, role }   (filled by the crew before each run)
export const SESSIONS = new Map();

const studio = (ctx, path) => `${ctx.studioUrl}/internal/projects/${ctx.projectId}${path}`;
const headers = () => (process.env.INTERNAL_TOKEN ? { "x-internal-token": process.env.INTERNAL_TOKEN } : {});

// ── JSON Schema helpers: inline $refs from the exported contracts (providers want flat tool schemas) ──
function deref(node, defs, depth = 0) {
  if (Array.isArray(node)) return node.map((n) => deref(n, defs, depth));
  if (!node || typeof node !== "object") return node;
  if (node.$ref) {
    const name = node.$ref.split("/").pop();
    return depth > 12 ? { type: "object" } : deref(defs[name], defs, depth + 1);
  }
  const out = {};
  for (const [k, v] of Object.entries(node)) {
    if (k === "$defs" || k === "$id" || k === "title" || k === "$schema") continue;
    out[k] = deref(v, defs, depth);
  }
  return out;
}
const contract = (name) => { const s = schema(name); return deref(s, s.$defs ?? {}); };
const obj = (properties, required = []) => ({ type: "object", properties, required, additionalProperties: false });

function sessionCtx(context) {
  const s = SESSIONS.get(context.sessionId);
  if (!s) throw new Error("no studio run is bound to this session");
  if (s.ctx.cancelled) throw new Error("run cancelled");
  return s;
}

/**
 * Return an image to the model. OpenAI sessions get it natively. OpenWorker's Anthropic adapter (0.1.0-beta.6)
 * answers HTTP 400 once a session holds a second distinct image or continues a turn after one, so for Claude
 * the image goes to a one-shot vision call in studio-api (same model, the agent's own question) and comes back
 * as text.
 */
async function imageResult(c, data, image, question) {
  if (!image?.base64) return data;
  const mimeType = image.mime === "image/png" ? "image/png" : "image/jpeg";
  const s = SESSIONS.get(c?.sessionId);
  const m = s?.ctx.models?.[s.role];
  if (!s || m?.provider !== "anthropic") return new ToolImageResult(data, { mimeType, base64: image.base64 });
  const r = await postJson(studio(s.ctx, "/look"), { base64: image.base64, mime: mimeType, question, model: m.model },
    { headers: headers(), timeoutMs: 65000 });
  return { ...data, vision: r.text, note: "What the image shows, from a vision pass with your question." };
}

const ask = (a, base) => (a.question ? `${a.question}\n\nAlso: ${base}` : base);
const QUESTION = { type: "string", description: "Optional: what you want to know about the image (it is answered by a vision pass)." };

const LOOK = {
  asset: "Describe this asset for a trailer editor: subject, composition, shot type, mood, lighting, any visible text, quality problems. If it is a contact sheet, describe what happens over time and name the strongest moments by timestamp.",
  motion: "These are frames of an animated motion graphic (timestamps in the corners). Check legibility, layout and safe margins, hierarchy, how the animation progresses between frames, and visual bugs: clipped or overflowing text, blank or identical frames, broken images, wrong colours. List concrete problems.",
};

const motionSpec = (ctx, a) => validate("MotionSpec", {
  kind: a.kind ?? "custom", title: a.title ?? "", html: a.html, duration: a.duration ?? 4,
  width: ctx.canvas.width, height: ctx.canvas.height, fps: ctx.canvas.fps,
});

function rawToolDefinitions() {
  return {
    get_project_digest: {
      description: "Read the whole project as text: context, brief, style kit, script, every asset (with source, user notes, analysis) and the timeline.",
      inputSchema: obj({}),
      execute: async (_a, c) => { const { ctx } = sessionCtx(c); return (await getJson(studio(ctx, "/digest"), { headers: headers() })).digest; },
    },
    list_assets: {
      description: "List assets (id, kind, name, duration, whether analysed). Optional filter: only_unanalyzed.",
      inputSchema: obj({ only_unanalyzed: { type: "boolean" } }),
      execute: async (a, c) => {
        const { ctx } = sessionCtx(c);
        const p = await getJson(studio(ctx, ""), { headers: headers() });
        return p.assets.filter((x) => !a.only_unanalyzed || !x.analysis).map((x) => ({
          id: x.id, kind: x.kind, name: x.name, duration: x.duration, size: x.width ? `${x.width}x${x.height}` : null,
          source: x.source, origin: x.origin, notes: x.notes, analysed: !!x.analysis, role: x.role }));
      },
    },
    view_asset: {
      description: "Look at an asset. Images return the image; videos return a contact sheet of 9 timestamped frames; text returns its content.",
      inputSchema: obj({ asset_id: { type: "string" }, question: QUESTION }, ["asset_id"]),
      execute: async (a, c) => {
        const { ctx } = sessionCtx(c);
        const v = await getJson(studio(ctx, `/assets/${encodeURIComponent(a.asset_id)}/view`), { headers: headers(), timeoutMs: 65000 });
        const { image, ...rest } = v;
        return imageResult(c, rest, image, ask(a, LOOK.asset));
      },
    },
    list_context_files: {
      description: "List the files in the user's linked project folder (most informative first).",
      inputSchema: obj({}),
      execute: async (_a, c) => { const { ctx } = sessionCtx(c); return getJson(studio(ctx, "/context/files"), { headers: headers() }); },
    },
    read_context_file: {
      description: "Read a text file from the project folder (30k characters per page; use offset for the next page).",
      inputSchema: obj({ path: { type: "string" }, offset: { type: "integer", minimum: 0 } }, ["path"]),
      execute: async (a, c) => {
        const { ctx } = sessionCtx(c);
        const q = new URLSearchParams({ path: a.path, offset: String(a.offset ?? 0) });
        return getJson(studio(ctx, `/context/file?${q}`), { headers: headers() });
      },
    },
    save_project_context: {
      description: "Save what the project is about (ProjectContext) and optionally fill empty brief fields.",
      inputSchema: obj({ context: contract("ProjectContext"), brief: contract("Brief") }, ["context"]),
      execute: async (a, c) => {
        const { ctx } = sessionCtx(c);
        const body = validate("ContextUpdate", a);
        await postJson(studio(ctx, "/context"), body, { headers: headers() });
        ctx.emit("tool", "Saved project context", { tool: "save_project_context" });
        return { ok: true };
      },
    },
    save_asset_analysis: {
      description: "Save the analysis of one asset.",
      inputSchema: obj({ asset_id: { type: "string" }, analysis: contract("AssetAnalysis"), description: { type: "string" },
        role: { type: "string" } }, ["asset_id", "analysis"]),
      execute: async (a, c) => {
        const { ctx, role } = sessionCtx(c);
        const body = validate("AssetAnalysisUpdate", { ...a, analysis: { ...a.analysis, analyzed_by: ctx.modelFor(role) } });
        await postJson(studio(ctx, "/assets/analysis"), body, { headers: headers() });
        ctx.state.analysed.add(a.asset_id);
        return { ok: true };
      },
    },
    save_script: {
      description: "Save the full script (replaces the current one). Keep existing section ids when revising.",
      inputSchema: obj({ script: contract("Script"), style: contract("StyleKit"), note: { type: "string" } }, ["script"]),
      execute: async (a, c) => {
        const { ctx } = sessionCtx(c);
        const body = validate("ScriptUpdate", a);
        const r = await postJson(studio(ctx, "/script"), body, { headers: headers() });
        ctx.state.saved.script = true;
        return r;
      },
    },
    save_timeline: {
      description: "Save the full timeline (replaces the current cut). Returns warnings for anything dropped, and the total duration.",
      inputSchema: obj({ timeline: contract("Timeline"), note: { type: "string" } }, ["timeline"]),
      execute: async (a, c) => {
        const { ctx } = sessionCtx(c);
        const body = validate("TimelineUpdate", a);
        const r = await postJson(studio(ctx, "/timeline"), body, { headers: headers() });
        ctx.state.saved.timeline = true;
        return r;
      },
    },
    preview_motion: {
      description: "Render chosen frames of a motion-graphic HTML document and return them as one contact sheet image (plus page console errors).",
      inputSchema: obj({ html: { type: "string" }, duration: { type: "number" }, kind: { type: "string" },
        title: { type: "string" }, times: { type: "array", items: { type: "number" }, maxItems: 9 }, question: QUESTION }, ["html", "duration"]),
      execute: async (a, c) => {
        const { ctx } = sessionCtx(c);
        const r = await postJson(studio(ctx, "/motion/preview"), { spec: motionSpec(ctx, a), times: a.times ?? [] },
          { headers: headers(), timeoutMs: 65000 });
        return imageResult(c, { console_errors: r.console_errors, canvas: ctx.canvas }, r.image, ask(a, LOOK.motion));
      },
    },
    submit_motion: {
      description: "Submit the final motion graphic (HTML + duration). The studio renders it after review.",
      inputSchema: obj({ html: { type: "string" }, duration: { type: "number" }, kind: { type: "string" },
        title: { type: "string" }, name: { type: "string" } }, ["html", "duration", "title"]),
      execute: async (a, c) => {
        const { ctx } = sessionCtx(c);
        ctx.state.motion = { spec: motionSpec(ctx, a), name: a.name ?? a.title };
        return { ok: true, note: "submitted for review" };
      },
    },
    preview_candidate_motion: {
      description: "Preview the motion graphic currently submitted for review at chosen times (contact sheet image).",
      inputSchema: obj({ times: { type: "array", items: { type: "number" }, maxItems: 9 }, question: QUESTION }),
      execute: async (a, c) => {
        const { ctx } = sessionCtx(c);
        if (!ctx.state.motion) return { error: "no motion graphic has been submitted yet" };
        const r = await postJson(studio(ctx, "/motion/preview"), { spec: ctx.state.motion.spec, times: a.times ?? [] },
          { headers: headers(), timeoutMs: 65000 });
        return imageResult(c, { console_errors: r.console_errors, duration: ctx.state.motion.spec.duration,
          html_chars: ctx.state.motion.spec.html.length }, r.image, ask(a, LOOK.motion));
      },
    },
    submit_critique: {
      description: "Submit your review: score 1-10, verdict approve|revise, strengths, issues, directions.",
      inputSchema: contract("Critique"),
      execute: async (a, c) => {
        const { ctx } = sessionCtx(c);
        ctx.state.critique = validate("Critique", a);
        return { ok: true };
      },
    },
  };
}

/** Tool errors go back to the model as text (so it can fix its input) and into the run log;
 *  a thrown error would fail the whole harness run with no detail. */
export function toolDefinitions() {
  const defs = rawToolDefinitions();
  for (const [name, d] of Object.entries(defs)) {
    const run = d.execute;
    d.execute = async (args, c) => {
      try {
        return await run(args, c);
      } catch (e) {
        const msg = e?.message ?? String(e);
        const s = SESSIONS.get(c?.sessionId);
        console.error(`tool ${name} failed: ${msg}`);
        s?.ctx.emit("warning", `${s.role} → ${name} failed: ${msg.slice(0, 400)}`, { tool: name }, { agent: s.role });
        if (msg === "run cancelled") throw e;
        return { error: msg.slice(0, 2000), hint: "Fix the input and call the tool again, or continue without it." };
      }
    };
  }
  return defs;
}

/** Tool registrations are immutable in OpenWorker's durable state, so the namespace carries a hash of the
 *  tool names + schemas + descriptions: changing a tool registers a fresh namespace instead of conflicting. */
export const TOOL_NAMESPACE = "studio_" + createHash("sha256")
  .update(JSON.stringify(Object.entries(rawToolDefinitions()).map(([n, d]) => [n, d.description, d.inputSchema])))
  .digest("hex").slice(0, 8);

export const ROLE_TOOLS = {
  context_analyst: ["get_project_digest", "list_context_files", "read_context_file", "save_project_context"],
  asset_analyst: ["list_assets", "view_asset", "save_asset_analysis"],
  scriptwriter: ["get_project_digest", "view_asset", "save_script"],
  director: ["get_project_digest", "list_assets", "view_asset", "save_timeline"],
  motion_designer: ["get_project_digest", "view_asset", "preview_motion", "submit_motion"],
  critic: ["get_project_digest", "view_asset", "preview_candidate_motion", "submit_critique"],
};
