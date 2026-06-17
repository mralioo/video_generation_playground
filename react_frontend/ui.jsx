// ui.jsx — shared primitives. Exports to window.
const { useState, useRef, useEffect, useCallback } = React;

// ── Icon set (clean stroke icons) ────────────────────────────────────
const ICONS = {
  film: "M3 3h18v18H3z M7 3v18 M17 3v18 M3 8h4 M3 12h4 M3 16h4 M17 8h4 M17 12h4 M17 16h4",
  sparkles: "M12 3l1.6 4.4L18 9l-4.4 1.6L12 15l-1.6-4.4L6 9l4.4-1.6z M18 14l.8 2.2L21 17l-2.2.8L18 20l-.8-2.2L15 17l2.2-.8z",
  download: "M12 3v12 M7 11l5 5 5-5 M5 21h14",
  wrench: "M14.5 5.5a3.5 3.5 0 0 0-4.6 4.4L4 16l4 4 6.1-6.1a3.5 3.5 0 0 0 4.4-4.6l-2.3 2.3-2.1-.4-.4-2.1z",
  check: "M4 12l5 5L20 6",
  clock: "M12 7v5l3 2 M12 21a9 9 0 1 1 0-18 9 9 0 0 1 0 18z",
  image: "M3 4h18v16H3z M3 15l5-5 4 4 3-3 6 6 M8.5 9a1.5 1.5 0 1 1 0-3 1.5 1.5 0 0 1 0 3z",
  camera: "M3 7h4l2-2h6l2 2h4v13H3z M12 17a4 4 0 1 0 0-8 4 4 0 0 0 0 8z",
  lock: "M6 10V8a6 6 0 0 1 12 0v2 M5 10h14v11H5z M12 15v3",
  plus: "M12 5v14 M5 12h14",
  trash: "M4 7h16 M9 7V4h6v3 M6 7l1 14h10l1-14",
  chevR: "M9 6l6 6-6 6",
  chevD: "M6 9l6 6 6-6",
  arrowL: "M19 12H5 M11 6l-6 6 6 6",
  arrowR: "M5 12h14 M13 6l6 6-6 6",
  x: "M6 6l12 12 M18 6L6 18",
  layers: "M12 3l9 5-9 5-9-5z M3 13l9 5 9-5",
  play: "M7 5l11 7-11 7z",
  grip: "M9 6h.01 M15 6h.01 M9 12h.01 M15 12h.01 M9 18h.01 M15 18h.01",
  upload: "M12 17V5 M7 9l5-5 5 5 M5 21h14",
  wand: "M15 4V2 M15 10V8 M11 6H9 M21 6h-2 M19 12l-7 7-9 9 M17 4l2 2",
  eye: "M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z",
  cube: "M12 2l9 5v10l-9 5-9-5V7z M3 7l9 5 9-5 M12 12v10",
  doc: "M6 3h8l4 4v14H6z M14 3v4h4 M9 13h6 M9 17h6",
  folder: "M3 6h6l2 2h10v12H3z",
  reset: "M3 12a9 9 0 1 0 3-6.7 M3 4v4h4",
  copy: "M9 9h11v11H9z M5 15H4V4h11v1",
  settings: "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z M19 12a7 7 0 0 0-.1-1.2l2-1.6-2-3.4-2.4 1a7 7 0 0 0-2-1.2l-.4-2.6H9.9l-.4 2.6a7 7 0 0 0-2 1.2l-2.4-1-2 3.4 2 1.6A7 7 0 0 0 5 12a7 7 0 0 0 .1 1.2l-2 1.6 2 3.4 2.4-1a7 7 0 0 0 2 1.2l.4 2.6h4.2l.4-2.6a7 7 0 0 0 2-1.2l2.4 1 2-3.4-2-1.6A7 7 0 0 0 19 12z",
  send: "M22 2L11 13 M22 2l-7 20-4-9-9-4z",
  warn: "M12 3l10 18H2z M12 9v5 M12 17h.01",
  link: "M10 14a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-1.5 1.5 M14 10a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l1.5-1.5",
  list: "M8 6h13 M8 12h13 M8 18h13 M3 6h.01 M3 12h.01 M3 18h.01",
  scissors: "M6 6a3 3 0 1 0 0 6 3 3 0 0 0 0-6z M6 18a3 3 0 1 0 0-6 3 3 0 0 0 0 6z M20 4L8.5 15.5 M14.5 14.5L20 20",
};
function Icon({ name, size = 16, style, className }) {
  const d = ICONS[name];
  return (
    <svg className={"ico " + (className || "")} width={size} height={size} viewBox="0 0 24 24"
      fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" style={style}>
      {d.split(" M").map((seg, i) => <path key={i} d={(i ? "M" : "") + seg} />)}
    </svg>
  );
}

// ── Status icons for plans ───────────────────────────────────────────
function StatusIcons({ st, size = 14 }) {
  if (!st) return null;
  const items = [];
  if (st.has_approved) items.push(["approved", "check", "var(--st-approved)", "Approved clip"]);
  if (st.has_raw_clips && !st.has_approved) items.push(["clip", "film", "var(--st-clip)", "Raw clip rendered"]);
  if (st.has_keyframe) items.push(["kf", "image", "var(--st-keyframe)", "Keyframe selected"]);
  if (st.has_candidates && !st.has_keyframe) items.push(["cand", "camera", "var(--st-cand)", "Candidates generated"]);
  if (st.respect_lock) items.push(["lock", "lock", "var(--st-lock)", "Respect-locked"]);
  return (
    <span className="st-icons">
      {items.map(([k, ic, col, title]) => (
        <span key={k} className="status-dot" title={title} style={{ background: `color-mix(in oklch, ${col} 18%, transparent)`, color: col }}>
          <Icon name={ic} size={size === 14 ? 10 : size} />
        </span>
      ))}
    </span>
  );
}

// ── Frame — real image if src provided, striped placeholder otherwise ─
function Frame({ label, tone, style, className, src }) {
  if (src) {
    return (
      <img
        className={"frame-img " + (className || "")}
        src={src}
        alt={label || ""}
        style={style}
        onError={(e) => { e.target.style.display = "none"; }}
      />
    );
  }
  return (
    <div className={"frame-ph " + (tone ? "tone-" + tone : "") + " " + (className || "")} style={style}>
      <span className="ph-lbl">{label}</span>
    </div>
  );
}

// ── Collapse ─────────────────────────────────────────────────────────
function Collapse({ title, sub, right, defaultOpen = false, children, icon, dense }) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className="card" style={{ overflow: "hidden" }}>
      <div className={"collapse-hd " + (open ? "open" : "")} onClick={() => setOpen(!open)} style={dense ? { padding: "9px 12px" } : null}>
        <Icon name="chevR" size={14} className="chev" />
        {icon && <Icon name={icon} size={15} style={{ color: "var(--tx-mid)" }} />}
        <div className="grow">
          <div style={{ fontWeight: 600, fontSize: 13 }}>{title}</div>
          {sub && <div style={{ fontSize: 11, color: "var(--tx-lo)" }}>{sub}</div>}
        </div>
        {right}
      </div>
      {open && <div style={{ padding: dense ? "0 12px 12px" : "0 14px 14px", borderTop: "1px solid var(--line-soft)" }}>
        <div style={{ paddingTop: 12 }}>{children}</div>
      </div>}
    </div>
  );
}

// ── Compliance check (deterministic, mirrors backend) ────────────────
function checkCompliance(prompt, respectLock) {
  const violations = [];
  const text = prompt || "";
  if (respectLock) {
    window.HIJRA.FACE_PATTERNS.forEach((re) => {
      const m = text.match(re);
      if (m) violations.push(`Face/identity term in locked shot: “${m[0]}”`);
    });
  }
  const QUAL = /(from behind|shadow|silhouette|hands?|clothing|robe|cloak|POV|point.of.view|unseen|never (visible|shown)|out of frame|off-frame|implied|back (of|to))/i;
  window.HIJRA.RESTRICTED_FIGURES.forEach((fig) => {
    const idx = text.toLowerCase().indexOf(fig.toLowerCase());
    if (idx >= 0) {
      const win = text.slice(Math.max(0, idx - 60), idx + fig.length + 60);
      if (!QUAL.test(win)) violations.push(`“${fig}” mentioned without a symbolic qualifier nearby`);
    }
  });
  return { ok: violations.length === 0, violations };
}

function ComplianceBadge({ prompt, respectLock, showDetail }) {
  const res = checkCompliance(prompt, respectLock);
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
      <span className={"badge " + (res.ok ? "ok" : "bad")}>
        <Icon name={res.ok ? "check" : "warn"} size={11} />
        {res.ok ? "Compliance OK" : `${res.violations.length} violation${res.violations.length > 1 ? "s" : ""}`}
      </span>
      {showDetail && !res.ok && (
        <ul style={{ margin: 0, paddingLeft: 16, fontSize: 11, color: "var(--danger)" }}>
          {res.violations.map((v, i) => <li key={i}>{v}</li>)}
        </ul>
      )}
    </div>
  );
}

// ── Toast system ─────────────────────────────────────────────────────
const ToastCtx = React.createContext(() => {});
function ToastProvider({ children }) {
  const [toasts, setToasts] = useState([]);
  const push = useCallback((msg, kind = "ok") => {
    const id = Math.random().toString(36).slice(2);
    setToasts((t) => [...t, { id, msg, kind }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 3400);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toast-wrap">
        {toasts.map((t) => (
          <div key={t.id} className={"toast " + t.kind}>
            <Icon name={t.kind === "ok" ? "check" : "warn"} size={15} style={{ color: t.kind === "ok" ? "var(--ac)" : "var(--danger)" }} />
            <span>{t.msg}</span>
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}
const useToast = () => React.useContext(ToastCtx);

// ── helpers ──────────────────────────────────────────────────────────
const usd = (n) => "$" + Number(n).toFixed(3);
const seqIdOf = (planId) => planId.split("P")[0];
function findPlan(planId) {
  for (const s of window.HIJRA.SEQUENCES) {
    const p = s.plans.find((pl) => pl.id === planId);
    if (p) return { plan: p, seq: s };
  }
  return { plan: null, seq: null };
}

class ErrorBoundary extends React.Component {
  constructor(props) { super(props); this.state = { err: null }; }
  static getDerivedStateFromError(e) { return { err: e }; }
  componentDidCatch(e, info) { console.error("[ErrorBoundary]", e, info); }
  render() {
    if (this.state.err) {
      const { err } = this.state;
      return (
        <div style={{ padding: 24, color: "var(--danger)", background: "var(--bg-0)", borderRadius: "var(--r)", border: "1px solid color-mix(in oklch, var(--danger) 35%, transparent)", fontFamily: "monospace", fontSize: 12 }}>
          <div style={{ fontWeight: 700, marginBottom: 8 }}>Render error — {err.message}</div>
          <div style={{ opacity: 0.65, whiteSpace: "pre-wrap", maxHeight: 200, overflow: "auto" }}>{err.stack && err.stack.slice(0, 600)}</div>
          <button style={{ marginTop: 12, fontSize: 12 }} onClick={() => this.setState({ err: null })}>Retry</button>
        </div>
      );
    }
    return this.props.children;
  }
}

Object.assign(window, {
  Icon, StatusIcons, Frame, Collapse, ComplianceBadge, checkCompliance,
  ToastProvider, useToast, usd, seqIdOf, findPlan, ErrorBoundary,
});
