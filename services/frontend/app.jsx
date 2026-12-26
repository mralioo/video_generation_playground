// app.jsx — root: routing (#/p/<id>/<page>), project state + autosave, undo, jobs, rail.

const PAGES = [
  { key: "home", label: "Home", icon: "home" },
  { key: "story", label: "Story", icon: "book", project: true },
  { key: "bin", label: "Bin", icon: "grid", project: true },
  { key: "create", label: "Create", icon: "sparkles", project: true },
  { key: "lab", label: "Clip Lab", icon: "scissors", project: true },
  { key: "edit", label: "Edit", icon: "film", project: true },
  { key: "crew", label: "Crew", icon: "users", project: true },
  { key: "export", label: "Export", icon: "download", project: true },
  { key: "history", label: "History", icon: "history", project: true },
];

function parseHash() {
  const m = location.hash.match(/^#\/p\/(pj_[a-f0-9]{8})\/?(\w+)?/);
  if (m) return { pid: m[1], page: m[2] || "edit" };
  if (location.hash === "#/keys") return { pid: null, page: "keys" };
  return { pid: null, page: "home" };
}

function Studio({ meta: meta0 }) {
  const toast = useToast();
  const [meta, setMeta] = useState(meta0);
  const [route, setRoute] = useState(parseHash);
  const [params, setParams] = useState(null);
  const [project, setProjectState] = useState(null);
  const [jobsOpen, setJobsOpen] = useState(false);
  const projRef = useRef(null); projRef.current = project;
  const pending = useRef({});
  const timer = useRef(null);
  const hist = useRef({ past: [], future: [] });
  const [, bump] = useState(0);
  const clockRef = useRef(null); if (!clockRef.current) clockRef.current = createClock();

  // ── routing ──
  useEffect(() => { const h = () => setRoute(parseHash()); window.addEventListener("hashchange", h); return () => window.removeEventListener("hashchange", h); }, []);
  const go = useCallback((page, p) => {
    setParams(p || null);
    const pid = projRef.current && projRef.current.id;
    location.hash = page === "home" ? "#/" : page === "keys" ? (pid ? `#/p/${pid}/keys` : "#/keys") : `#/p/${pid}/${page}`;
  }, []);
  const openProject = (pid, page) => { setParams(null); location.hash = `#/p/${pid}/${page || "edit"}`; };

  // ── project load / merge ──
  const merge = useCallback((server) => {
    const keep = pending.current;
    setProjectState((cur) => {
      if (!cur || cur.id !== server.id) return server;
      const out = { ...server };
      Object.keys(keep).forEach((k) => { out[k] = cur[k]; });
      return out;
    });
  }, []);
  useEffect(() => {
    if (!route.pid) { setProjectState(null); return; }
    if (project && project.id === route.pid) return;
    hist.current = { past: [], future: [] }; pending.current = {};
    api(`/projects/${route.pid}`).then(setProjectState).catch((e) => { toast(e.message, "err"); location.hash = "#/"; });
  }, [route.pid]);

  const flush = useCallback(async () => {
    clearTimeout(timer.current);
    const body = pending.current; const pid = projRef.current && projRef.current.id;
    if (!pid || !Object.keys(body).length) return;
    pending.current = {};
    try { merge(await api(`/projects/${pid}`, { method: "PATCH", body })); }
    catch (e) { toast("Save failed: " + e.message, "err"); pending.current = { ...body, ...pending.current }; }
  }, []);
  const patch = useCallback((fields) => {
    projRef.current = { ...projRef.current, ...fields };   // sequential patches in one tick see each other
    setProjectState((cur) => ({ ...cur, ...fields }));
    Object.assign(pending.current, fields);
    clearTimeout(timer.current); timer.current = setTimeout(flush, 600);
  }, []);
  useEffect(() => {
    const h = () => {
      const pid = projRef.current && projRef.current.id; const body = pending.current;
      if (pid && Object.keys(body).length) fetch(`${API_BASE}/api/studio/projects/${pid}`, { method: "PATCH", keepalive: true, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    };
    window.addEventListener("beforeunload", h); return () => window.removeEventListener("beforeunload", h);
  }, []);
  const refresh = useCallback(async () => { const p = projRef.current; if (p) merge(await api(`/projects/${p.id}`)); }, []);

  // ── timeline editing with undo ──
  const editTimeline = useCallback((fn, replace) => {
    const cur = projRef.current; if (!cur) return;
    const draft = clone(cur.timeline);
    const res = fn(draft);
    const next = replace ? res : draft;
    hist.current.past.push(cur.timeline); if (hist.current.past.length > 80) hist.current.past.shift();
    hist.current.future = [];
    patch({ timeline: next }); bump((n) => n + 1);
  }, []);
  const undo = useCallback(() => {
    const h = hist.current; if (!h.past.length) return;
    h.future.push(projRef.current.timeline); patch({ timeline: h.past.pop() }); bump((n) => n + 1);
  }, []);
  const redo = useCallback(() => {
    const h = hist.current; if (!h.future.length) return;
    h.past.push(projRef.current.timeline); patch({ timeline: h.future.pop() }); bump((n) => n + 1);
  }, []);

  // ── jobs ──
  const { jobs, track } = useJobs(project && project.id, (job) => {
    if (job.status === "done") toast(job.label + " — done");
    else toast(job.label + " — " + (job.error || "failed").slice(0, 140), "err");
    if (["image", "video", "voice", "music", "describe", "render", "lab-apply", "lab-regen", "lab-frames", "lab-annotate", "lab-plan", "intake", "motion", "motion-preview"].includes(job.kind)) refresh();
  });
  const run = useCallback(async (promise) => {
    try { await flush(); const job = await promise; track(job); toast(job.label + " started"); return job; }
    catch (e) { toast(e.message, "err"); return null; }
  }, [track]);

  const setProject = merge;
  const replaceProject = useCallback((server) => { clearTimeout(timer.current); pending.current = {}; hist.current = { past: [], future: [] }; setProjectState(server); }, []);
  const startCrew = useCallback(async (workflow, instruction, options) => {
    const pid = projRef.current && projRef.current.id; if (!pid) return null;
    try {
      await flush();
      const r = await api(`/projects/${pid}/agents/runs`, { method: "POST", body: { workflow, instruction: instruction || "", options: options || {} } });
      toast("Crew started — follow it in Crew"); setParams({ run: r.id, workflow }); location.hash = `#/p/${pid}/crew`;
      return r;
    } catch (e) { toast(e.message, "err"); return null; }
  }, []);
  const running = jobs.filter((j) => j.status === "running");

  if (route.pid && !project) return <div style={{ display: "grid", placeItems: "center", height: "100vh" }}><div className="spinner big" /></div>;

  const ctx = project && {
    project, meta, patch, setProject, replaceProject, refresh, editTimeline, undo, redo,
    canUndo: hist.current.past.length > 0, canRedo: hist.current.future.length > 0,
    run, startCrew, flush, jobs, go, toast, clock: clockRef.current, getProject: () => projRef.current,
  };
  const page = route.page;

  return (
    <div className="studio">
      <nav className="rail">
        <div className="rail-logo" title="Montage Studio"><Icon name="film" size={20} /></div>
        {PAGES.map((p) => (
          <div key={p.key} className={"rail-btn " + (page === p.key ? "on " : "") + (p.project && !project ? "disabled" : "")}
            onClick={() => (p.key === "home" ? (location.hash = "#/") : go(p.key))}>
            <Icon name={p.icon} size={18} /><span>{p.label}</span>
          </div>
        ))}
        <div className="rail-sp" />
        <div className={"rail-btn " + (page === "keys" ? "on" : "")} onClick={() => go("keys")}>
          <Icon name="key" size={18} /><span>Keys</span>
        </div>
      </nav>

      <div className="ws">
        <header className="ws-top">
          {project ? (
            <>
              <input className="ws-title" value={project.name} onChange={(e) => patch({ name: e.target.value })} />
              <span className="badge neutral">{project.settings.aspect}</span>
              <span className="lbl">{(PAGES.find((p) => p.key === page) || { label: "Keys & settings" }).label}</span>
            </>
          ) : <b style={{ fontSize: 13.5 }}>Montage Studio</b>}
          <span className="grow" />
          {project && (
            <div style={{ position: "relative" }}>
              <button className="btn sm" onClick={() => setJobsOpen(!jobsOpen)}>
                {running.length ? <div className="spinner" /> : <Icon name="activity" size={13} />}
                {running.length ? `${running.length} running` : "Jobs"}
              </button>
              {jobsOpen && (
                <div className="jobs-pop" onMouseLeave={() => setJobsOpen(false)}>
                  {jobs.length === 0 && <div className="job hint">No jobs in the last hour.</div>}
                  {jobs.map((j) => <div key={j.id} className="job"><JobBar job={j} /></div>)}
                </div>
              )}
            </div>
          )}
          <div className="row" style={{ gap: 4 }} title="API keys">
            {meta.providers.map((p) => <span key={p.id} className="status-dot" title={p.label + (p.configured ? " ✓" : " — not set")}
              style={{ background: p.configured ? "var(--ac-dim)" : "var(--bg-3)", color: p.configured ? "var(--ac)" : "var(--tx-dim)", width: "auto", padding: "0 5px", fontSize: 9.5, fontFamily: "var(--mono)" }}>{p.id.slice(0, 3)}</span>)}
          </div>
        </header>
        <div className="ws-body" style={page === "edit" || page === "lab" ? { overflow: "hidden" } : null}>
          <ErrorBoundary key={page}>
            {page === "home" && <HomePage meta={meta} openProject={openProject} toast={toast} />}
            {page === "keys" && <KeysPage meta={meta} setMeta={setMeta} ctx={ctx} toast={toast} />}
            {ctx && page === "story" && <StoryPage ctx={ctx} />}
            {ctx && page === "bin" && <BinPage ctx={ctx} params={params} />}
            {ctx && page === "create" && <CreatePage ctx={ctx} params={params} />}
            {ctx && page === "lab" && <LabPage ctx={ctx} params={params} />}
            {ctx && page === "edit" && <EditPage ctx={ctx} />}
            {ctx && page === "export" && <ExportPage ctx={ctx} />}
            {ctx && page === "crew" && <CrewPage ctx={ctx} params={params} />}
            {ctx && page === "history" && <HistoryPage ctx={ctx} />}
          </ErrorBoundary>
        </div>
      </div>
    </div>
  );
}

api("/meta")
  .then((meta) => {
    ReactDOM.createRoot(document.getElementById("root")).render(<ToastProvider><Studio meta={meta} /></ToastProvider>);
  })
  .catch((err) => {
    document.getElementById("root").innerHTML =
      `<div style="padding:48px;color:#f87171;font-family:monospace;font-size:13px">
        <b>Cannot reach the Studio API</b><br/><br/>${err.message}<br/><br/>
        <span style="color:#9ca3af">Start the stack: <code>make up</code> (docker compose) → http://localhost:3000<br/>
        or run services locally with <code>make dev</code> and open the studio-api URL.</span></div>`;
  });
