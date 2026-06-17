// data.jsx — loads all project data from the FastAPI backend.
// Sets window.HIJRA and exposes window.__hijraLoader (Promise).
// Other scripts must wait for this promise before accessing window.HIJRA.

// In Docker: nginx proxies /api/ → backend. In dev: set HIJRA_API_BASE below.
window.HIJRA_API_BASE = window.HIJRA_API_BASE || "";

async function loadHijraData() {
  const base = window.HIJRA_API_BASE;
  const get = (path) => fetch(base + path).then((r) => { if (!r.ok) throw new Error(path + " " + r.status); return r.json(); });

  const [project, models, status, clips, refs, assets] = await Promise.all([
    get("/api/project"),
    get("/api/models"),
    get("/api/status"),
    get("/api/clips"),
    get("/api/refs"),
    get("/api/assets").catch(() => []),
  ]);

  // Reconstruct RegExp objects from string patterns returned by the backend
  const facePatterns = (models.face_patterns || []).map((p) => new RegExp(p, "i"));

  window.HIJRA = {
    MAIN_PROMPT: project.main_prompt,
    CHARACTERS: project.characters || [],
    SEQUENCES: project.sequences || [],
    STATUS: status || {},
    VIDEO_MODELS: models.video_models || {},
    IMG_MODELS: models.img_models || {},
    MOTION_PRESETS: models.motion_presets || [],
    REF_CATEGORIES: refs || [],
    CLIPS: clips || {},
    RESTRICTED_FIGURES: models.restricted_figures || [],
    FACE_PATTERNS: facePatterns,
    ASSETS: assets || [],
  };
}

window.__hijraLoader = loadHijraData();
