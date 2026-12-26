// motion service (Motion Graphics bounded context)
//   POST /render   MotionRenderRequest  → MotionRenderResult   HTML animation → mp4 + poster
//   POST /preview  MotionPreviewRequest → MotionPreviewResult  contact sheet of chosen frame times (for critique)
import { join, resolve } from "node:path";
import { postJson, serve, validate } from "@montage/studio-js";
import { closeBrowser, previewSheet, renderVideo } from "./render.mjs";

const DATA = process.env.STUDIO_DATA_DIR ?? resolve(import.meta.dirname, "../../../studio_data");
const PORT = Number(process.env.PORT ?? 8000);
const pdir = (pid) => {
  if (!/^pj_[a-f0-9]{8}$/.test(pid)) throw Object.assign(new Error(`bad project id ${pid}`), { status: 422 });
  return join(DATA, "projects", pid);
};
const safe = (s) => (s || "motion").replace(/[^A-Za-z0-9._-]+/g, "_").slice(0, 60);
let queue = Promise.resolve();          // one render at a time keeps memory predictable
const serial = (fn) => (queue = queue.then(fn, fn));

serve("motion", {
  "POST /render": (body) => serial(async () => {
    const req = validate("MotionRenderRequest", body);
    const stem = `${safe(req.name)}_${Date.now()}`;
    const rel = `assets/motion_${stem}.mp4`, poster = `thumbs/motion_${stem}.jpg`;
    const progress = (p, message) => req.callback_url && req.job_id &&
      postJson(req.callback_url, { job_id: req.job_id, progress: p, message }, {
        timeoutMs: 5000, headers: { "x-internal-token": process.env.INTERNAL_TOKEN ?? "" } }).catch(() => {});
    const { frames, errors } = await renderVideo(req.spec, join(pdir(req.project_id), rel), join(pdir(req.project_id), poster), progress);
    if (errors.length) console.warn("motion page errors:", errors);
    return validate("MotionRenderResult", { path: rel, poster, duration: frames / req.spec.fps, frames });
  }),
  "POST /preview": (body) => serial(async () => {
    const req = validate("MotionPreviewRequest", body);
    const rel = `thumbs/motion_preview_${Date.now()}.jpg`;
    const { errors } = await previewSheet(req.spec, req.times, join(pdir(req.project_id), rel));
    return validate("MotionPreviewResult", { sheet: rel, console_errors: errors });
  }),
}, PORT);

for (const sig of ["SIGINT", "SIGTERM"]) process.on(sig, async () => { await closeBrowser(); process.exit(0); });
