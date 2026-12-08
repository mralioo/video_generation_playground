// The crew: one OpenWorker harness hosting one agent per role. Each agent is bound to a single task,
// gets only that task's tools, and runs on the model chosen for its role (Claude or OpenAI).
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { Harness } from "@openworkerai/harness-sdk";
import { ROLE_TOOLS, TOOL_NAMESPACE, toolDefinitions } from "./tools.mjs";

const PROMPTS = join(import.meta.dirname, "prompts");
const STATE_DIR = process.env.OPENWORKER_STATE_DIR ?? join(import.meta.dirname, "../.openworker");
export const ROLES = Object.keys(ROLE_TOOLS);

const PROVIDERS = {
  anthropic: { name: "Anthropic", env: "ANTHROPIC_API_KEY", config: { api: "anthropic", thinking: { type: "adaptive" } } },
  openai: { name: "OpenAI", env: "OPENAI_API_KEY", config: { api: "responses", baseUrl: "https://api.openai.com/v1" } },
};
export const providerOf = (model) => (/^(gpt|o\d|chatgpt)/i.test(model) ? "openai" : "anthropic");
export const FALLBACK_MODEL = { anthropic: "claude-opus-5-5", openai: "gpt-4.1" };

export function instructions(role) {
  return readFileSync(join(PROMPTS, "_shared.md"), "utf8") + "\n\n" + readFileSync(join(PROMPTS, `${role}.md`), "utf8");
}

let harness = null;          // { h, keys, agents: Map }
let starting = null;
let active = 0;              // runs currently using the harness

function keyFingerprint(creds) {
  return createHash("sha256").update(JSON.stringify([creds.anthropic ?? "", creds.openai ?? ""])).digest("hex");
}

/** Start (or restart, when keys changed and nobody is using it) the harness with the run's credentials. */
export async function ensureHarness(credentials = {}) {
  const creds = {
    anthropic: credentials.anthropic || process.env.ANTHROPIC_API_KEY || "",
    openai: credentials.openai || process.env.OPENAI_API_KEY || process.env.OPENAI_KEY || "",
  };
  const fp = keyFingerprint(creds);
  if (harness && harness.keys === fp) return harness;
  if (harness && active > 0) return harness;            // keep serving running crews with the old keys
  if (starting) return starting;
  starting = (async () => {
    if (harness) await harness.h.shutdown().catch(() => {});
    // OpenWorker reads provider keys from inherited environment variables at launch
    if (creds.anthropic) process.env.ANTHROPIC_API_KEY = creds.anthropic;
    if (creds.openai) process.env.OPENAI_API_KEY = creds.openai;
    const inherit = Object.entries(PROVIDERS).filter(([id]) => creds[id]).map(([, p]) => p.env);
    const h = await Harness.start({ stateDir: STATE_DIR, sandbox: "off", appId: "montage-studio", inheritEnv: inherit });
    const available = new Set();
    for (const [id, p] of Object.entries(PROVIDERS)) {
      if (!creds[id]) continue;
      await h.setModelProvider({ name: p.name, ...p.config, credentials: { apiKeyEnv: p.env, storage: "memory" } });
      available.add(id);
    }
    await h.registerTools({ namespace: TOOL_NAMESPACE, tools: toolDefinitions() });
    harness = { h, keys: fp, available, agents: new Map() };
    return harness;
  })();
  try { return await starting; } finally { starting = null; }
}

export function acquire() { active++; }
export function release() { active = Math.max(0, active - 1); }

/** Resolve the model for a role, falling back to the other provider when a key is missing. */
export function resolveModel(hs, requested) {
  const want = providerOf(requested);
  if (hs.available.has(want)) return { provider: want, model: requested, fallback: false };
  const other = want === "anthropic" ? "openai" : "anthropic";
  if (hs.available.has(other)) return { provider: other, model: FALLBACK_MODEL[other], fallback: true };
  throw new Error("No LLM key configured: add an Anthropic or OpenAI key on the Keys page");
}

/** Agent definitions are immutable per name, so the name carries a hash of role + model + prompt + tools. */
export function agentFor(hs, role, provider, model) {
  const text = instructions(role);
  const tools = ROLE_TOOLS[role].map((t) => `${TOOL_NAMESPACE}.${t}`);
  const hash = createHash("sha256").update(JSON.stringify([text, tools, model])).digest("hex").slice(0, 10);
  const name = `${role.replace(/_/g, "-")}-${hash}`;
  if (!hs.agents.has(name)) {
    hs.agents.set(name, hs.h.createAgent({
      name, description: `Montage Studio ${role}`, instructions: text, tools,
      defaultModel: { provider: PROVIDERS[provider].name, name: model },
      planning: false, memory: false, scheduling: false,
      approvals: { mode: "never" }, autoSkipQuestions: true, builtinTools: { askUser: false, readHistory: false },
      limits: { maxModelCalls: 60, maxOutputTokens: 120000, maxOutputTokensPerCall: 32000 },
    }));
  }
  return hs.agents.get(name);
}

export async function shutdown() {
  if (harness) await harness.h.shutdown().catch(() => {});
}
