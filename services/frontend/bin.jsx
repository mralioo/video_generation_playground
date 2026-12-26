// bin.jsx — asset library: upload (with source + notes), intake folders, browse, analysis, tag.

function useUploader(ctx) {
  const { project, setProject, toast } = ctx;
  // In small parts, so that hundreds of pictures come in and one bad file does not lose the others. Gives back what came in.
  return useCallback(async (fileList, extra, told) => {
    const files = Array.from(fileList || []), had = new Set(ctx.getProject().assets.map((a) => a.id)), bad = [];
    if (!files.length) return [];
    let now = null;
    for (let i = 0; i < files.length; i += 6) {
      const part = files.slice(i, i + 6), form = new FormData();
      part.forEach((f) => form.append("files", f));
      if (extra && extra.origin) form.append("origin", extra.origin);
      if (extra && extra.notes) form.append("notes", extra.notes);
      try { now = await api(`/projects/${project.id}/assets`, { method: "POST", form }); setProject(now); }
      catch (e) { bad.push(...part.map((f) => f.name)); if (bad.length === part.length) toast(e.message, "err"); }
      told && told(Math.min(files.length, i + 6), files.length);
    }
    const fresh = now ? now.assets.filter((a) => !had.has(a.id)) : [];
    if (fresh.length) toast(`${fresh.length} file${fresh.length > 1 ? "s" : ""} added`);
    if (bad.length) toast(`Not added: ${bad.slice(0, 3).join(", ")}${bad.length > 3 ? ` and ${bad.length - 3} more` : ""}`, "err");
    return fresh;
  }, [project.id]);
}

function DropZone({ onFiles, children, compact }) {
  const [over, setOver] = useState(false);
  const input = useRef(null);
  return (
    <div className={"dropzone " + (over ? "over" : "")} style={compact ? { padding: 10 } : null}
      onDragOver={(e) => { if (e.dataTransfer.types.includes("Files")) { e.preventDefault(); setOver(true); } }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => { e.preventDefault(); setOver(false); onFiles(e.dataTransfer.files); }}
      onClick={() => input.current.click()} >
      <input ref={input} type="file" multiple hidden accept="image/*,video/*,audio/*,.txt,.md,.srt,.csv,.json" onChange={(e) => { onFiles(e.target.files); e.target.value = ""; }} />
      {children || <><Icon name="upload" size={18} /><div style={{ marginTop: 6 }}>Drop images, screen recordings, voice, music, scripts — or click</div></>}
    </div>
  );
}

const KIND_FILTERS = [["all", "All"], ["image", "Images"], ["video", "Video"], ["audio", "Audio"], ["text", "Text"]];

function AssetGrid({ project, selected, onSelect, filter, small, draggable = true }) {
  const items = project.assets.filter((a) => filter === "all" || a.kind === filter);
  if (!items.length) return <div className="empty hint">Nothing here yet.</div>;
  return (
    <div className={"bin-grid " + (small ? "sm" : "")}>
      {items.map((a) => (
        <div key={a.id} className={"acard " + (selected === a.id ? "on" : "")} onClick={() => onSelect(a.id)}
          draggable={draggable} onDragStart={(e) => { e.dataTransfer.setData("text/asset", a.id); e.dataTransfer.effectAllowed = "copy"; }}
          title={a.description || a.name}>
          <AssetThumb project={project} asset={a} />
          <span className="kind">{a.kind}</span>
          {a.duration ? <span className="dur">{a.duration.toFixed(1)}s</span> : null}
          {a.source === "generated" && <span className="gen" title="AI generated"><Icon name="sparkles" size={12} /></span>}
          {a.source === "motion" && <span className="gen" title="Motion graphic"><Icon name="type" size={12} /></span>}
          {a.analysis && <span className="analysed" title={"Analysed · quality " + a.analysis.quality + "/5"}>{"★".repeat(Math.max(1, Math.min(5, a.analysis.quality)))}</span>}
          <div className="cap"><span className="ellip grow">{a.name}</span></div>
        </div>
      ))}
    </div>
  );
}

function AssetPreview({ project, asset, big }) {
  const src = mediaUrl(project.id, asset.path);
  if (asset.kind === "image") return <img src={src} style={{ width: "100%", borderRadius: 6, display: "block", maxHeight: big ? 420 : 200, objectFit: "contain", background: "#000" }} />;
  if (asset.kind === "video") return <video src={src} controls style={{ width: "100%", borderRadius: 6, maxHeight: big ? 420 : 200, background: "#000" }} />;
  if (asset.kind === "audio") return (
    <div className="stack" style={{ gap: 6 }}>
      {asset.thumb && <img src={mediaUrl(project.id, asset.thumb)} style={{ width: "100%", height: 60 }} />}
      <audio src={src} controls style={{ width: "100%" }} />
    </div>
  );
  return <div className="code" style={{ maxHeight: 240, overflow: "auto" }}>{asset.text}</div>;
}

function AssetInspector({ ctx, assetId, onClose }) {
  const { project, setProject, run, toast, go, jobs } = ctx;
  const a = assetById(project, assetId);
  const [local, setLocal] = useState(null);
  useEffect(() => { setLocal(a ? { name: a.name, role: a.role, description: a.description, origin: a.origin || "", notes: a.notes || "" } : null); }, [assetId, a && a.description, a && a.role, a && a.notes, a && a.origin]);
  if (!a || !local) return null;
  const describing = jobs.some((j) => j.kind === "describe" && j.status === "running" && j.label.includes(a.name));

  const save = async (fields) => {
    try { setProject(await api(`/projects/${project.id}/assets/${a.id}`, { method: "PATCH", body: fields })); } catch (e) { toast(e.message, "err"); }
  };
  const del = async () => {
    if (!confirm(`Delete "${a.name}"? It is also removed from the timeline.`)) return;
    setProject(await api(`/projects/${project.id}/assets/${a.id}`, { method: "DELETE" })); onClose && onClose();
  };
  const addToTimeline = () => {
    ctx.editTimeline((tl) => {
      if (a.kind === "image" || a.kind === "video") tl.video.push(newShot(a, tl.video.length));
      else if (a.kind === "audio") (a.role === "music" ? tl.music : tl.voice).push({ id: uid("au"), asset_id: a.id, start: a.role === "music" ? 0 : totalDuration(project), duration: null, trim_in: 0, volume: a.role === "music" ? 0.35 : 1, fade_in: a.role === "music" ? 1 : 0, fade_out: a.role === "music" ? 2 : 0, duck: true, note: "" });
    });
    toast("Added to timeline");
  };

  return (
    <div className="stack" style={{ gap: 10 }}>
      <AssetPreview project={project} asset={a} big />
      <Field label="Name"><input type="text" value={local.name} onChange={(e) => setLocal({ ...local, name: e.target.value })} onBlur={() => local.name !== a.name && save({ name: local.name })} /></Field>
      <Field label="Role" hint="logo · screenshot · ui-demo · b-roll · team · voiceover · music · style-ref…">
        <input type="text" value={local.role} onChange={(e) => setLocal({ ...local, role: e.target.value })} onBlur={() => local.role !== a.role && save({ role: local.role })} />
      </Field>
      <Field label="Source / provenance" hint="URL, archive, photographer, licence — the analyst derives a rights note from it">
        <input type="text" value={local.origin} onChange={(e) => setLocal({ ...local, origin: e.target.value })} onBlur={() => local.origin !== (a.origin || "") && save({ origin: local.origin })} />
      </Field>
      <Field label="Your notes — what it is, how to use it (agents follow these)">
        <textarea rows={3} value={local.notes} onChange={(e) => setLocal({ ...local, notes: e.target.value })} onBlur={() => local.notes !== (a.notes || "") && save({ notes: local.notes })} />
      </Field>
      <Field label="Description — the director reads this">
        <textarea rows={2} value={local.description} onChange={(e) => setLocal({ ...local, description: e.target.value })} onBlur={() => local.description !== a.description && save({ description: local.description })} />
      </Field>
      <AnalysisCard a={a} onRun={() => ctx.startCrew("analyze_assets", "", { asset_ids: [a.id] })} />
      <div className="wrap">
        {a.kind !== "audio" && <button className="btn sm" disabled={describing} onClick={() => run(api(`/projects/${project.id}/assets/${a.id}/describe`, { method: "POST" }))}>
          {describing ? <div className="spinner" /> : <Icon name="eye" size={13} />}Auto-describe</button>}
        {a.kind !== "text" && <button className="btn sm" onClick={addToTimeline}><Icon name="plus" size={13} />Add to timeline</button>}
        {a.kind === "video" && <button className="btn sm" onClick={() => go("lab", { asset: a.id })}><Icon name="scissors" size={13} />Open in Clip Lab</button>}
        {a.kind === "image" && <button className="btn sm" onClick={() => go("create", { tab: "video", image: a.id })}><Icon name="film" size={13} />Animate</button>}
        {a.kind === "image" && <button className="btn sm" onClick={() => go("create", { tab: "image", ref: a.id })}><Icon name="wand" size={13} />Variations</button>}
        {a.source === "motion" && <button className="btn sm" onClick={() => go("create", { tab: "motion", motion: a.id })}><Icon name="type" size={13} />Edit motion HTML</button>}
        <a className="btn sm ghost" href={mediaUrl(project.id, a.path)} download><Icon name="download" size={13} /></a>
        <button className="btn sm danger" onClick={del}><Icon name="trash" size={13} /></button>
      </div>
      <div className="hint mono">
        {a.kind}{a.width ? ` · ${a.width}×${a.height}` : ""}{a.duration ? ` · ${a.duration.toFixed(2)}s` : ""} · {a.source}
        {a.meta && a.meta.model ? ` · ${a.meta.provider}/${a.meta.model}` : ""}{a.meta && a.meta.cost_usd ? ` · $${a.meta.cost_usd}` : ""}
      </div>
      {a.meta && a.meta.prompt && <div className="note">{a.meta.prompt}</div>}
    </div>
  );
}

function AnalysisCard({ a, onRun }) {
  const an = a.analysis;
  if (a.kind === "text") return null;
  return (
    <div className="analysis">
      <div className="row"><Icon name="brain" size={13} /><b>Analysis</b><span className="grow" />
        {an && <span className="badge neutral">quality {an.quality}/5</span>}
        <button className="btn xs" onClick={onRun}><Icon name="users" size={12} />{an ? "Re-analyse" : "Analyse with crew"}</button></div>
      {!an ? <div className="hint">Not analysed yet. The asset analyst looks at the media and combines it with your source and notes.</div> : (
        <div className="stack" style={{ gap: 4 }}>
          <div>{an.summary}</div>
          <div className="hint">{[an.shot_type, an.mood].filter(Boolean).join(" · ")}</div>
          {an.usable_ranges && an.usable_ranges.length > 0 && <div><span className="lbl">usable</span> {an.usable_ranges.map((r, i) => <span key={i} className="badge neutral" title={r.why}>{r.start.toFixed(1)}–{r.end.toFixed(1)}s</span>)}</div>}
          {an.suggested_uses && an.suggested_uses.length > 0 && <div><span className="lbl">uses</span> {an.suggested_uses.join(" · ")}</div>}
          {an.issues && an.issues.length > 0 && <div style={{ color: "var(--warn)" }}><span className="lbl">issues</span> {an.issues.join(" · ")}</div>}
          {an.rights_note && <div><span className="lbl">rights</span> {an.rights_note}</div>}
          {an.tags && an.tags.length > 0 && <div className="wrap">{an.tags.map((t) => <span key={t} className="chip-tag">{t}</span>)}</div>}
          <div className="hint mono">{an.analyzed_by} · {an.analyzed_at}</div>
        </div>
      )}
    </div>
  );
}

function IntakePanel({ ctx }) {
  const { project, run, toast } = ctx;
  const [folders, setFolders] = useState(null);
  const [folder, setFolder] = useState(null);
  const [scan, setScan] = useState(null);
  const [picked, setPicked] = useState({});
  const [analyze, setAnalyze] = useState(true);
  useEffect(() => { api("/intake").then((r) => { setFolders(r.folders); if (r.folders.length) setFolder(r.folders[r.folders.length > 1 ? 1 : 0].folder); }).catch(() => setFolders([])); }, []);
  useEffect(() => {
    if (folder === null) return;
    api(`/intake/scan?folder=${encodeURIComponent(folder)}`).then((r) => { setScan(r); setPicked(Object.fromEntries(r.items.map((i) => [i.file, true]))); }).catch((e) => toast(e.message, "err"));
  }, [folder]);
  const imported = new Set(project.assets.filter((a) => a.source === "intake").map((a) => a.meta && a.meta.intake_file));
  if (folders === null) return null;
  return (
    <div className="panel">
      <div className="panel-hd"><Icon name="folder" size={14} /><span className="t">Intake: source material folder</span></div>
      <div className="panel-bd stack">
        {!folders.length ? <div className="hint">Copy images and clips into <code>intake/&lt;batch&gt;/</code> (with an optional <code>manifest.csv</code> of file, title, source, notes, or <code>photo.jpg.md</code> sidecar notes). They show up here.</div> : <>
          <Select value={folder || ""} onChange={setFolder} options={folders.map((f) => [f.folder, (f.folder || "(intake root)") + ` · ${f.files} files`])} />
          {scan && <>
            {scan.batch_notes && <div className="note">{scan.batch_notes}</div>}
            <div className="intake-list">
              {scan.items.map((i) => {
                const done = imported.has(`${folder}/${i.file}`);
                return (
                  <label key={i.file} className={"intake-row " + (done ? "done" : "")}>
                    <input type="checkbox" disabled={done} checked={!done && !!picked[i.file]} onChange={(e) => setPicked({ ...picked, [i.file]: e.target.checked })} />
                    <div className="grow" style={{ minWidth: 0 }}>
                      <div className="ellip"><b>{i.title || i.file}</b> <span className="hint">{i.kind} · {(i.size / 1e6).toFixed(1)} MB{done ? " · imported" : ""}</span></div>
                      {i.source && <div className="hint ellip">source: {i.source}</div>}
                      {i.notes && <div className="hint ellip" title={i.notes}>notes: {i.notes}</div>}
                    </div>
                  </label>
                );
              })}
            </div>
            <label className="row hint"><input type="checkbox" checked={analyze} onChange={(e) => setAnalyze(e.target.checked)} />Analyse with the crew after import</label>
            <button className="btn primary" disabled={!scan.items.some((i) => picked[i.file] && !imported.has(`${folder}/${i.file}`))}
              onClick={() => run(api(`/projects/${project.id}/intake/import`, { method: "POST", body: { folder, analyze, files: scan.items.filter((i) => picked[i.file]).map((i) => i.file) } }))}>
              <Icon name="upload" size={13} />Import selected</button>
          </>}
        </>}
      </div>
    </div>
  );
}

function BinPage({ ctx, params }) {
  const { project, setProject, toast } = ctx;
  const [filter, setFilter] = useState("all");
  const [sel, setSel] = useState((params && params.select) || null);
  useEffect(() => { if (params && params.select) setSel(params.select); }, [params && params.select]);
  const [note, setNote] = useState({ name: "", text: "" });
  const [meta, setMeta] = useState({ origin: "", notes: "" });
  const upload0 = useUploader(ctx);
  const upload = (files) => upload0(files, meta);

  const addText = async () => {
    try {
      setProject(await api(`/projects/${project.id}/assets/text`, { method: "POST", body: { name: note.name || "Notes", text: note.text } }));
      setNote({ name: "", text: "" }); toast("Text asset added");
    } catch (e) { toast(e.message, "err"); }
  };
  const counts = Object.fromEntries(KIND_FILTERS.map(([k]) => [k, k === "all" ? project.assets.length : project.assets.filter((a) => a.kind === k).length]));

  return (
    <div className="pagew" style={{ display: "grid", gridTemplateColumns: "1fr 340px", gap: 16, maxWidth: 1400 }}>
      <div className="stack">
        <div className="upload-meta">
          <input type="text" placeholder="Source for the next upload (URL, archive, credit, licence)…" value={meta.origin} onChange={(e) => setMeta({ ...meta, origin: e.target.value })} />
          <input type="text" placeholder="Notes for the next upload (what it is, how to use it)…" value={meta.notes} onChange={(e) => setMeta({ ...meta, notes: e.target.value })} />
        </div>
        <DropZone onFiles={upload} />
        <div className="row">
          <div className="pill-toggle">
            {KIND_FILTERS.map(([k, l]) => <button key={k} className={filter === k ? "on" : ""} onClick={() => setFilter(k)}>{l} <span className="muted">{counts[k]}</span></button>)}
          </div>
          <span className="grow" />
          <span className="hint">Tip: drag cards onto the Edit timeline · describe assets so the director knows what they show</span>
        </div>
        <AssetGrid project={project} selected={sel} onSelect={setSel} filter={filter} />
      </div>
      <div className="stack">
        {sel && assetById(project, sel)
          ? <div className="panel"><div className="panel-bd"><AssetInspector ctx={ctx} assetId={sel} onClose={() => setSel(null)} /></div></div>
          : <><IntakePanel ctx={ctx} />
            <div className="panel"><div className="panel-hd"><Icon name="doc" size={14} /><span className="t">Paste text (notes, README, pitch deck text)</span></div>
              <div className="panel-bd stack">
                <input type="text" placeholder="Name" value={note.name} onChange={(e) => setNote({ ...note, name: e.target.value })} />
                <textarea rows={8} placeholder="Anything the writer and director should know…" value={note.text} onChange={(e) => setNote({ ...note, text: e.target.value })} />
                <button className="btn" disabled={!note.text.trim()} onClick={addText}><Icon name="plus" size={13} />Add text asset</button>
              </div></div></>}
      </div>
    </div>
  );
}

Object.assign(window, { BinPage, AnalysisCard, IntakePanel, AssetGrid, AssetInspector, AssetPreview, DropZone, useUploader, KIND_FILTERS });
