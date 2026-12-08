// agents service (Creative Intelligence bounded context) — OpenWorker harness hosting the crew.
//   POST /runs              WorkflowRunRequest → {ok, run_id}   (runs in the background, reports to studio-api)
//   POST /runs/:id/cancel   → {ok}
//   GET  /runs/:id          live status
//   GET  /agents            roles, their tools and prompts
import { serve } from "@montage/studio-js";
import { ROLES, instructions, shutdown } from "./crew.mjs";
import { ROLE_TOOLS } from "./tools.mjs";
import { RUNS, WORKFLOW_NAMES, cancelRun, startRun } from "./workflows.mjs";

const PORT = Number(process.env.PORT ?? 8000);

serve("agents", {
  "POST /runs": (body) => startRun(body),
  "POST /runs/:id/cancel": (_b, { params }) => cancelRun(params.id),
  "GET /runs/:id": (_b, { params }) => {
    const c = RUNS.get(params.id);
    if (!c) throw Object.assign(new Error("run not found"), { status: 404 });
    return { run_id: c.runId, status: c.status, step: c.step, steps: c.steps, usage: c.usage };
  },
  "GET /agents": () => ({
    workflows: WORKFLOW_NAMES,
    roles: Object.fromEntries(ROLES.map((r) => [r, { tools: ROLE_TOOLS[r], instructions: instructions(r) }])),
  }),
}, PORT);

for (const sig of ["SIGINT", "SIGTERM"]) process.on(sig, async () => { await shutdown(); process.exit(0); });
