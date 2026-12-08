// history.jsx — checkpoints (return to any version / step), event log, final products.

const CP_KIND_ICON = { manual: "flag", auto: "clock", agent: "users", render: "film", restore: "reset" };

function CheckpointsPanel({ ctx }) {
  const { project, toast, replaceProject: setProject } = ctx;
  const [list, setList] = useState(null);
  const [label, setLabel] = useState("");
  const [peek, setPeek] = useState(null);
  const load = useCallback(() => api(`/projects/${project.id}/checkpoints`).then(setList).catch((e) => toast(e.message, "err")), [project.id]);
  useEffect(() => { load(); }, [load, project.updated_at]);

  const save = async () => { await ctx.getProject(); try { await api(`/projects/${project.id}/checkpoints`, { method: "POST", body: { label: label || "Manual save" } }); setLabel(""); load(); toast("Checkpoint saved"); } catch (e) { toast(e.message, "err"); } };
  const preview = async (cp) => { if (peek && peek.id === cp.id) return setPeek(null); try { setPeek(await api(`/projects/${project.id}/checkpoints/${cp.id}`)); } catch (e) { toast(e.message, "err"); } };
  const restore = async (cp) => {
    if (!confirm(`Restore “${cp.label}”?\n\nThe brief, style, script, context and timeline go back to that version. Assets added since are kept, and the current state is saved as a checkpoint first.`)) return;
    try { setProject(await api(`/projects/${project.id}/checkpoints/${cp.id}/restore`, { method: "POST" })); toast("Restored"); load(); setPeek(null); }
    catch (e) { toast(e.message, "err"); }
  };
  const del = async (cp) => { if (!confirm(`Delete checkpoint “${cp.label}”?`)) return; await api(`/projects/${project.id}/checkpoints/${cp.id}`, { method: "DELETE" }); load(); };

  return (
    <div className="panel">
      <div className="panel-hd"><Icon name="history" size={14} /><span className="t">Checkpoints</span><span className="grow" />
        <input type="text" placeholder="Label…" value={label} onChange={(e) => setLabel(e.target.value)} style={{ width: 180 }} onKeyDown={(e) => e.key === "Enter" && save()} />
        <button className="btn sm primary" onClick={save}><Icon name="flag" size={12} />Save checkpoint</button></div>
      <div className="panel-bd" style={{ padding: 0 }}>
        {list === null ? <div style={{ padding: 12 }}><div className="spinner" /></div> : !list.length ? <div className="hint" style={{ padding: 12 }}>No checkpoints yet.</div> : list.map((cp) => (
          <div key={cp.id}>
            <div className={"cp-row " + (peek && peek.id === cp.id ? "on" : "")}>
              <Icon name={CP_KIND_ICON[cp.kind] || "clock"} size={14} />
              <div className="grow" style={{ minWidth: 0 }}>
                <div className="ellip"><b>{cp.label}</b></div>
                <div className="hint">{new Date(cp.created_at).toLocaleString()} · {cp.kind}{cp.step ? " · " + cp.step : ""} · v{cp.version}</div>
              </div>
              <button className="btn xs" onClick={() => preview(cp)}><Icon name="eye" size={12} />Preview</button>
              <button className="btn xs" onClick={() => restore(cp)}><Icon name="reset" size={12} />Restore</button>
              <button className="btn xs ghost" onClick={() => del(cp)}><Icon name="trash" size={12} /></button>
            </div>
            {peek && peek.id === cp.id && <pre className="digest">{peek.digest}</pre>}
          </div>
        ))}
      </div>
    </div>
  );
}

function LogsPanel({ ctx }) {
  const { project } = ctx;
  const [rows, setRows] = useState([]);
  const [level, setLevel] = useState("");
  const [source, setSource] = useState("");
  const [q, setQ] = useState("");
  const load = useCallback(() => {
    const qs = new URLSearchParams({ limit: "500" }); if (level) qs.set("level", level); if (source) qs.set("source", source);
    api(`/projects/${project.id}/logs?${qs}`).then(setRows).catch(() => {});
  }, [project.id, level, source]);
  useEffect(() => { load(); const t = setInterval(load, 5000); return () => clearInterval(t); }, [load]);
  const shown = rows.filter((r) => !q || (r.message + " " + r.kind).toLowerCase().includes(q.toLowerCase()));
  return (
    <div className="panel">
      <div className="panel-hd"><Icon name="list" size={14} /><span className="t">Event log</span><span className="grow" />
        <input type="text" placeholder="Filter…" value={q} onChange={(e) => setQ(e.target.value)} style={{ width: 140 }} />
        <Select value={level} onChange={setLevel} options={[["", "all levels"], "debug", "info", "warning", "error"]} />
        <Select value={source} onChange={setSource} options={[["", "all sources"], "studio-api", "agents", "media", "generation", "voice", "motion"]} />
      </div>
      <div className="panel-bd logbox">
        {!shown.length && <div className="hint">Nothing logged yet.</div>}
        {shown.map((r) => (
          <div key={r.id} className={"log lv-" + r.level} title={JSON.stringify(r.data, null, 1)}>
            <span className="ts mono">{new Date(r.ts).toLocaleTimeString()}</span>
            <span className="src">{r.source}</span>
            <span className="kind mono">{r.kind}</span>
            <span className="m">{r.message}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

function ProductsPanel({ ctx, compact }) {
  const { project, toast, replaceProject: setProject } = ctx;
  const [list, setList] = useState([]);
  const load = useCallback(() => api(`/projects/${project.id}/products`).then(setList).catch(() => {}), [project.id]);
  useEffect(() => { load(); }, [load, project.renders.length]);
  const upd = async (pr, body) => { try { await api(`/projects/${project.id}/products/${pr.id}`, { method: "PATCH", body }); load(); } catch (e) { toast(e.message, "err"); } };
  const del = async (pr) => { if (!confirm(`Remove “${pr.title}” from final products? (The render file stays.)`)) return; await api(`/projects/${project.id}/products/${pr.id}`, { method: "DELETE" }); load(); };
  const restore = async (pr) => {
    if (!pr.checkpoint_id || !confirm(`Bring the project back to the exact state that produced “${pr.title}”? The current state is saved first.`)) return;
    try { setProject(await api(`/projects/${project.id}/checkpoints/${pr.checkpoint_id}/restore`, { method: "POST" })); toast("Restored"); } catch (e) { toast(e.message, "err"); }
  };
  return (
    <div className="panel">
      <div className="panel-hd"><Icon name="flag" size={14} /><span className="t">Final products</span><span className="hint" style={{ marginLeft: 8 }}>each one pinned to the checkpoint that made it</span></div>
      <div className="panel-bd stack">
        {!list.length && <div className="hint">No products yet. A final-quality render becomes one automatically, or promote any render from Export.</div>}
        {list.map((pr) => (
          <div key={pr.id} className={"product " + (pr.is_final ? "final" : "")}>
            {!compact && <video src={mediaUrl(project.id, pr.path)} controls preload="metadata" />}
            <div className="stack grow" style={{ gap: 4, minWidth: 0 }}>
              <div className="row">
                <input type="text" defaultValue={pr.title} onBlur={(e) => e.target.value !== pr.title && upd(pr, { title: e.target.value })} style={{ fontWeight: 600, flex: 1 }} />
                {pr.is_final && <span className="badge ok">FINAL</span>}
              </div>
              <div className="hint">{new Date(pr.created_at).toLocaleString()} · {pr.quality} · {pr.duration.toFixed(1)}s · {(pr.size_bytes / 1e6).toFixed(1)} MB</div>
              <textarea rows={1} placeholder="Notes…" defaultValue={pr.notes} onBlur={(e) => e.target.value !== pr.notes && upd(pr, { notes: e.target.value })} />
              <div className="row">
                <button className="btn xs" onClick={() => upd(pr, { is_final: !pr.is_final })}><Icon name="flag" size={12} />{pr.is_final ? "Unmark final" : "Mark final"}</button>
                <a className="btn xs" href={mediaUrl(project.id, pr.path)} download><Icon name="download" size={12} />Download</a>
                {pr.checkpoint_id && <button className="btn xs" onClick={() => restore(pr)}><Icon name="reset" size={12} />Restore its version</button>}
                <span className="grow" />
                <button className="btn xs ghost" onClick={() => del(pr)}><Icon name="trash" size={12} /></button>
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function HistoryPage({ ctx }) {
  const [tab, setTab] = useState("checkpoints");
  return (
    <div className="pagew stack" style={{ gap: 16 }}>
      <div className="tabs">
        {[["checkpoints", "Checkpoints", "history"], ["products", "Final products", "flag"], ["logs", "Event log", "list"]].map(([k, l, ic]) => (
          <div key={k} className={"tab " + (tab === k ? "on" : "")} onClick={() => setTab(k)}><Icon name={ic} size={14} />{l}</div>
        ))}
      </div>
      {tab === "checkpoints" && <CheckpointsPanel ctx={ctx} />}
      {tab === "products" && <ProductsPanel ctx={ctx} />}
      {tab === "logs" && <LogsPanel ctx={ctx} />}
    </div>
  );
}

Object.assign(window, { HistoryPage, ProductsPanel, CheckpointsPanel, LogsPanel });
