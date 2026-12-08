// Montage Studio shared kernel for Node services.
//   validate(name, data)   → data (throws ContractError) — schemas from contracts/schema (exported by studio_core)
//   serve(routes, port)    → tiny JSON HTTP server with /health and contract-aware error replies
import { readFileSync, readdirSync, existsSync } from "node:fs";
import { createServer } from "node:http";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import Ajv2020 from "ajv/dist/2020.js";
import addFormats from "ajv-formats";

const here = dirname(fileURLToPath(import.meta.url));
function findSchemas() {
  if (process.env.CONTRACTS_DIR) return process.env.CONTRACTS_DIR;
  for (let d = here; d !== dirname(d); d = dirname(d)) {        // walk up: works from node_modules copies too
    if (existsSync(join(d, "contracts/schema/index.json"))) return join(d, "contracts/schema");
  }
  throw new Error("contracts/schema not found — set CONTRACTS_DIR");
}
const SCHEMA_DIR = findSchemas();

const ajv = new Ajv2020({ allErrors: true, strict: false, useDefaults: true, coerceTypes: false });
addFormats(ajv);
const validators = {};
export const CONTRACTS_VERSION = JSON.parse(readFileSync(join(SCHEMA_DIR, "index.json"), "utf8")).version;
for (const f of readdirSync(SCHEMA_DIR).filter((f) => f.endsWith(".schema.json"))) {
  const schema = JSON.parse(readFileSync(join(SCHEMA_DIR, f), "utf8"));
  validators[f.replace(".schema.json", "")] = ajv.compile(schema);
}

export class ContractError extends Error {
  constructor(name, errors) {
    super(`${name}: ` + errors.slice(0, 8).map((e) => `${e.instancePath || "/"} ${e.message}`).join("; "));
    this.contract = name; this.errors = errors; this.status = 422;
  }
}

export function validate(name, data) {
  const v = validators[name];
  if (!v) throw new Error(`unknown contract ${name}`);
  const copy = structuredClone(data);
  if (!v(copy)) throw new ContractError(name, v.errors);
  return copy;
}

export function schema(name) {
  return validators[name]?.schema;
}

/** routes: { "POST /render": async (body, req) => result, "GET /x": ... }  — supports ":param" segments. */
export function serve(service, routes, port) {
  const table = Object.entries(routes).map(([k, fn]) => {
    const [method, path] = k.split(" ");
    const keys = [];
    const re = new RegExp("^" + path.replace(/:([a-zA-Z_]+)/g, (_, n) => (keys.push(n), "([^/]+)")) + "$");
    return { method, re, keys, fn };
  });
  const server = createServer(async (req, res) => {
    const send = (status, body) => {
      res.writeHead(status, { "content-type": "application/json" });
      res.end(JSON.stringify(body));
    };
    const url = new URL(req.url, "http://x");
    if (req.method === "GET" && url.pathname === "/health") return send(200, { status: "ok", service, contracts: CONTRACTS_VERSION });
    const route = table.find((r) => r.method === req.method && r.re.test(url.pathname));
    if (!route) return send(404, { error: "not found" });
    const m = url.pathname.match(route.re);
    const params = Object.fromEntries(route.keys.map((k, i) => [k, decodeURIComponent(m[i + 1])]));
    let raw = "";
    for await (const chunk of req) raw += chunk;
    try {
      const body = raw ? JSON.parse(raw) : {};
      send(200, await route.fn(body, { params, query: Object.fromEntries(url.searchParams) }));
    } catch (e) {
      if (!(e instanceof ContractError) && !e.status) console.error(e);
      send(e.status ?? 500, { error: e.message ?? String(e), kind: e instanceof ContractError ? "contract" : "worker_error" });
    }
  });
  server.requestTimeout = 0;
  server.listen(port, () => console.log(`${service} listening on :${port} (contracts ${CONTRACTS_VERSION})`));
  return server;
}

export async function postJson(url, body, { timeoutMs = 120000, headers = {} } = {}) {
  const r = await fetch(url, { method: "POST", headers: { "content-type": "application/json", ...headers },
    body: JSON.stringify(body), signal: AbortSignal.timeout(timeoutMs) });
  const text = await r.text();
  let data; try { data = text ? JSON.parse(text) : {}; } catch { data = { error: text }; }
  if (!r.ok) { const e = new Error(data.error ?? data.detail ?? `HTTP ${r.status}`); e.status = r.status; throw e; }
  return data;
}

export async function getJson(url, { timeoutMs = 60000, headers = {} } = {}) {
  const r = await fetch(url, { headers, signal: AbortSignal.timeout(timeoutMs) });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) { const e = new Error(data.error ?? data.detail ?? `HTTP ${r.status}`); e.status = r.status; throw e; }
  return data;
}
