// api.jsx — backend client, timeline maths, shared hooks + small UI bits.
// NOTE: all scripts share one global scope; ui.jsx already declares useState/useRef/useEffect/useCallback.
const useMemo = React.useMemo;
const useLayoutEffect = React.useLayoutEffect;

Object.assign(ICONS, {
  home: "M3 11l9-8 9 8 M5 10v10h14V10",
  mic: "M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3z M5 11a7 7 0 0 0 14 0 M12 18v3",
  music: "M9 18V5l11-2v13 M9 18a3 3 0 1 1-6 0 3 3 0 0 1 6 0z M20 16a3 3 0 1 1-6 0 3 3 0 0 1 6 0z",
  type: "M4 7V4h16v3 M9 20h6 M12 4v16",
  key: "M15 7a4 4 0 1 1-3.9 4.9L4 19v2h3v-2h2v-2h2l1.1-1.1A4 4 0 0 1 15 7z M16 10h.01",
  pause: "M7 5h3v14H7z M14 5h3v14h-3z",
  skipB: "M19 5L9 12l10 7z M5 5v14",
  skipF: "M5 5l10 7-10 7z M19 5v14",
  brain: "M9 4a3 3 0 0 0-3 3 3 3 0 0 0-2 5 3 3 0 0 0 2 5 3 3 0 0 0 6 1V5a3 3 0 0 0-3-1z M15 4a3 3 0 0 1 3 3 3 3 0 0 1 2 5 3 3 0 0 1-2 5 3 3 0 0 1-6 1",
  book: "M4 4h7a3 3 0 0 1 3 3v13a2 2 0 0 0-2-2H4z M20 4h-4a2 2 0 0 0-2 2",
  grid: "M4 4h7v7H4z M13 4h7v7h-7z M4 13h7v7H4z M13 13h7v7h-7z",
  undo: "M9 14L4 9l5-5 M4 9h11a5 5 0 0 1 0 10h-3",
  redo: "M15 14l5-5-5-5 M20 9H9a5 5 0 0 0 0 10h3",
  zoomIn: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14z M21 21l-5-5 M8 11h6 M11 8v6",
  zoomOut: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14z M21 21l-5-5 M8 11h6",
  palette: "M12 3a9 9 0 1 0 0 18c1 0 1.5-.8 1.5-1.5 0-1-.8-1.3-.8-2.2 0-.9.7-1.3 1.6-1.3H17a4 4 0 0 0 4-4c0-5-4-9-9-9z M7.5 11h.01 M10 7.5h.01 M14 7.5h.01",
  activity: "M3 12h4l3-8 4 16 3-8h4",
});

const API_BASE = window.STUDIO_API_BASE || "";

async function api(path, { method = "GET", body, form } = {}) {
  const opts = { method, headers: {} };
  if (form) opts.body = form;
  else if (body !== undefined) { opts.body = JSON.stringify(body); opts.headers["Content-Type"] = "application/json"; }
  const r = await fetch(API_BASE + "/api/studio" + path, opts);
  if (!r.ok) {
    let msg = r.status + " " + r.statusText;
    try { const j = await r.json(); msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail || j); } catch (e) {}
    throw new Error(msg);
  }
  const ct = r.headers.get("content-type") || "";
  return ct.includes("json") ? r.json() : r.text();
}

const mediaUrl = (pid, rel) => (rel ? `${API_BASE}/static/studio/${pid}/${rel}` : null);
const downloadUrl = (path) => API_BASE + "/api/studio" + path;

// ── timeline maths (mirrors backend/studio/schema.py) ───────────────────────
function videoStarts(tl) {
  const starts = []; let t = 0;
  (tl.video || []).forEach((c, i) => {
    let overlap = 0;
    if (i > 0 && c.transition && c.transition.type !== "cut") {
      overlap = Math.min(c.transition.duration || 0, tl.video[i - 1].duration * 0.5, c.duration * 0.5);
    }
    t = Math.max(0, t - overlap);
    starts.push(t);
    t += c.duration;
  });
  return starts;
}
function audioLen(clip, asset) {
  if (clip.duration) return clip.duration;
  return Math.max(0.1, ((asset && asset.duration) || 3) - (clip.trim_in || 0));
}
function totalDuration(project) {
  const tl = project.timeline; const st = videoStarts(tl);
  let end = tl.video.length ? st[st.length - 1] + tl.video[tl.video.length - 1].duration : 0;
  tl.overlays.forEach((o) => { end = Math.max(end, o.start + o.duration); });
  tl.voice.forEach((v) => { end = Math.max(end, v.start + audioLen(v, assetById(project, v.asset_id))); });
  return end;
}
const assetById = (project, id) => (id ? project.assets.find((a) => a.id === id) : null);
const fmtT = (s) => { s = Math.max(0, s || 0); const m = Math.floor(s / 60); const r = s - m * 60; return `${m}:${r.toFixed(1).padStart(4, "0")}`; };
const fmtTC = (s, fps = 30) => { s = Math.max(0, s || 0); const m = Math.floor(s / 60), sec = Math.floor(s % 60), f = Math.floor((s % 1) * fps); return `${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}:${String(f).padStart(2, "0")}`; };
const uid = (p) => p + "_" + Math.random().toString(16).slice(2, 10);
const clone = (x) => JSON.parse(JSON.stringify(x));

const ASPECT_RATIO = { "16:9": 16 / 9, "9:16": 9 / 16, "1:1": 1, "4:5": 4 / 5 };

const GRADE_CSS = {
  none: "", warm: "sepia(.18) saturate(1.1)", cool: "hue-rotate(-12deg) saturate(.95) brightness(1.02)",
  mono: "grayscale(1) contrast(1.08)", cinematic: "contrast(1.08) saturate(.9) brightness(.96)",
  vivid: "saturate(1.3) contrast(1.05)", fade: "contrast(.88) brightness(1.03) saturate(.85)", noir: "grayscale(1) contrast(1.35) brightness(.97)",
};

// ── jobs ─────────────────────────────────────────────────────────────────────
// Polls the project's job list while anything is running; calls onFinish(job) once per finished job.
function useJobs(pid, onFinish) {
  const [jobs, setJobs] = useState([]);
  const seen = useRef({});
  const cb = useRef(onFinish); cb.current = onFinish;
  const tick = useCallback(async () => {
    if (!pid) return;
    try {
      const list = await api(`/projects/${pid}/jobs`);
      list.forEach((j) => {
        const prev = seen.current[j.id];
        if (prev === "running" && j.status !== "running") cb.current(j);
        seen.current[j.id] = j.status;
      });
      setJobs(list);
    } catch (e) {}
  }, [pid]);
  useEffect(() => { seen.current = {}; setJobs([]); tick(); }, [pid]);
  const running = jobs.some((j) => j.status === "running");
  useEffect(() => {
    const t = setInterval(tick, running ? 1500 : 6000);
    return () => clearInterval(t);
  }, [tick, running]);
  const track = useCallback((job) => { seen.current[job.id] = "running"; setJobs((js) => [job, ...js.filter((x) => x.id !== job.id)]); }, []);
  return { jobs, track, refresh: tick };
}

// ── small shared components ─────────────────────────────────────────────────
function Field({ label, hint, children, style }) {
  return (
    <label className="field" style={style}>
      {label && <span className="lbl2">{label}</span>}
      {children}
      {hint && <span className="hint">{hint}</span>}
    </label>
  );
}

function Select({ value, onChange, options, style }) {
  // options: array of strings or [value, label]
  return (
    <select value={value ?? ""} onChange={(e) => onChange(e.target.value)} style={style}>
      {options.map((o) => {
        const [v, l] = Array.isArray(o) ? o : [o, o];
        return <option key={v} value={v}>{l}</option>;
      })}
    </select>
  );
}

function Num({ value, onChange, step = 0.1, min = 0, max, style }) {
  return <input type="number" value={value ?? ""} step={step} min={min} max={max} style={style}
    onChange={(e) => onChange(e.target.value === "" ? null : Number(e.target.value))} />;
}

function KeyWarning({ meta, provider, onKeys }) {
  const p = (meta.providers || []).find((x) => x.id === provider);
  if (!p || p.configured) return null;
  return (
    <div className="banner warn" style={{ fontSize: 12 }}>
      <Icon name="key" size={14} /> <span className="grow">{p.label} key not set — needed for this.</span>
      {onKeys && <button className="btn sm" onClick={onKeys}>Add key</button>}
    </div>
  );
}

function AssetThumb({ project, asset, style }) {
  if (!asset) return null;
  if (asset.kind === "text") return <div className="th"><Icon name="doc" size={26} /></div>;
  const src = mediaUrl(project.id, asset.thumb);
  return (
    <div className={"th " + (asset.kind === "audio" ? "audio" : "")} style={style}>
      {src ? <img src={src} alt="" draggable={false} /> : <Icon name={asset.kind === "audio" ? "music" : "image"} size={26} />}
    </div>
  );
}

function JobBar({ job }) {
  if (!job) return null;
  const ind = !job.progress || job.progress <= 0;
  return (
    <div>
      <div className="row" style={{ fontSize: 12 }}>
        {job.status === "running" ? <div className="spinner" /> : <Icon name={job.status === "done" ? "check" : "warn"} size={14}
          style={{ color: job.status === "done" ? "var(--ac)" : "var(--danger)" }} />}
        <span className="grow ellip">{job.label}</span>
        <span className="muted mono" style={{ fontSize: 10.5 }}>{job.status}</span>
      </div>
      {job.message && job.status === "running" && <div className="hint" style={{ marginTop: 4 }}>{job.message}</div>}
      {job.status === "running" && <div className={"bar " + (ind ? "ind" : "")}><i style={{ width: (job.progress * 100) + "%" }} /></div>}
      {job.error && <div style={{ color: "var(--danger)", fontSize: 11.5, marginTop: 4, whiteSpace: "pre-wrap" }}>{job.error}</div>}
    </div>
  );
}

Object.assign(window, {
  api, mediaUrl, downloadUrl, videoStarts, audioLen, totalDuration, assetById, fmtT, fmtTC, uid, clone,
  ASPECT_RATIO, GRADE_CSS, useJobs, Field, Select, Num, KeyWarning, AssetThumb, JobBar, useMemo, useLayoutEffect,
});
