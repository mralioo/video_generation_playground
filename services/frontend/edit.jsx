// edit.jsx — the editing workspace: bin · monitor · inspector/director · timeline.

function DirectorPanel({ ctx, clock }) {
  const { project, meta, run, jobs, patch, editTimeline, go } = ctx;
  const [instr, setInstr] = useState("");
  const [jobId, setJobId] = useState(null);
  const job = jobs.find((j) => j.id === jobId) || jobs.find((j) => j.kind === "director" && j.status === "running");
  const st = project.settings;
  const hasCut = project.timeline.video.length > 0;
  const model = meta.llm_models[st.director_model] || {};

  const ask = async () => {
    const j = await run(api(`/projects/${project.id}/direct`, { method: "POST", body: { instruction: instr } }));
    if (j) setJobId(j.id);
  };
  const apply = () => {
    editTimeline(() => clone(job.result.timeline), true);
    setJobId(null); clock.seek(0);
  };
  const quick = ["Make it punchier — cut to 60 seconds", "Add kinetic titles for every key point", "Slower, more cinematic pacing",
    "Open with a bold hook title", "Use more of the screen recordings", "Add captions for the voice-over"];

  const res = job && job.status === "done" && job.result;
  const counts = res ? ["video", "overlays", "voice", "music"].map((k) => `${res.timeline[k].length} ${k}`).join(" · ") : "";
  const dur = res ? totalDuration({ ...project, timeline: res.timeline }) : 0;

  return (
    <div className="stack" style={{ padding: 12, gap: 10 }}>
      <div className="row"><Icon name="brain" size={16} style={{ color: "var(--ac)" }} /><b>AI Director</b></div>
      <div className="hint">The director sees the brief, script, style kit and previews of every asset, then cuts the whole montage: shots, timing, transitions, motion, titles, voice and music.</div>
      <div className="grid2" style={{ gap: 8 }}>
        <Field label="Model"><Select value={st.director_model} onChange={(v) => patch({ settings: { ...st, director_model: v } })} options={Object.entries(meta.llm_models).map(([k, m]) => [k, k])} /></Field>
        <Field label="Effort"><Select value={st.director_effort} onChange={(v) => patch({ settings: { ...st, director_effort: v } })} options={["low", "medium", "high", "xhigh", "max"]} /></Field>
      </div>
      <KeyWarning meta={meta} provider={model.provider || "anthropic"} onKeys={() => go("keys")} />
      <textarea rows={3} value={instr} onChange={(e) => setInstr(e.target.value)} placeholder={hasCut ? "How should the cut change?" : "Optional notes for the first cut"} />
      {hasCut && <div className="wrap" style={{ gap: 5 }}>{quick.map((q) => <button key={q} className="chip" style={{ cursor: "pointer" }} onClick={() => setInstr(q)}>{q}</button>)}</div>}
      <button className="btn primary full" disabled={(job && job.status === "running") || !project.assets.length} onClick={ask}>
        <Icon name="sparkles" size={14} />{hasCut ? "Revise the cut" : "Cut the montage"}
      </button>
      {!project.assets.length && <div className="hint">Add assets first (Bin / Create).</div>}
      {job && <JobBar job={job} />}
      {res && (
        <div className="stack" style={{ gap: 8 }}>
          <div className="note">{res.timeline.director_summary || "New cut ready."}</div>
          <div className="hint mono">{counts} · {dur.toFixed(1)}s</div>
          {res.warnings && res.warnings.length > 0 && <ul className="hint" style={{ paddingLeft: 16 }}>{res.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul>}
          <div className="row">
            <button className="btn primary sm" onClick={apply}><Icon name="check" size={13} />Apply to timeline</button>
            <button className="btn sm ghost" onClick={() => setJobId("dismissed")}>Discard</button>
          </div>
          <div className="hint">Applying is undoable (Ctrl+Z).</div>
        </div>
      )}
      {project.timeline.director_summary && !res && <div className="note"><b>Current cut:</b> {project.timeline.director_summary}</div>}
    </div>
  );
}

// Click on the picture: that is where the camera looks, and what a crop keeps.
function FocusPicker({ project, asset, clip, onPick }) {
  const f = clip.focus || (asset.meta && asset.meta.focus);
  return (
    <div>
      <div className="focus" onClick={(e) => { const r = e.currentTarget.getBoundingClientRect(); onPick([(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height].map((x) => Math.round(clamp(x, 0, 1) * 1000) / 1000)); }}>
        <img src={mediaUrl(project.id, asset.thumb)} alt="" draggable={false} />{f && <i style={{ left: f[0] * 100 + "%", top: f[1] * 100 + "%" }} />}
      </div>
      <div className="row hint">{clip.focus ? "The camera looks where you clicked." : f ? "The camera looks at the faces. Click to choose another place." : "Click where the camera should look."}<span className="grow" />{clip.focus && <button className="btn xs ghost" onClick={() => onPick(null)}>By itself</button>}</div>
    </div>
  );
}

function ClipInspector({ ctx, sel, setSel, clock }) {
  const { project, meta, editTimeline } = ctx;
  const E = meta.enums;
  if (!sel) return <div className="empty hint">Select a clip on the timeline to edit it.<br /><br /><span className="kbd">Space</span> play · <span className="kbd">Del</span> delete · <span className="kbd">S</span> split · <span className="kbd">Ctrl+Z</span> undo</div>;
  const list = project.timeline[sel.track] || [];
  const c = list.find((x) => x.id === sel.id);
  if (!c) return null;
  const set = (k, v) => editTimeline((t) => { const x = t[sel.track].find((y) => y.id === sel.id); if (x) x[k] = v; });
  const asset = assetById(project, c.asset_id);
  const assetOpts = (kinds) => [[null, "— colour card —"], ...project.assets.filter((a) => kinds.includes(a.kind)).map((a) => [a.id, a.name])];
  const del = () => { editTimeline((t) => { t[sel.track] = t[sel.track].filter((x) => x.id !== sel.id); }); setSel(null); };

  return (
    <div className="stack" style={{ padding: 12, gap: 10 }}>
      <div className="between"><b>{{ video: "Shot", overlays: c.type === "image" ? "Image overlay" : "Title", voice: "Voice clip", music: "Music bed" }[sel.track]}</b>
        <button className="btn sm danger" onClick={del}><Icon name="trash" size={12} /></button></div>
      {c.note && <div className="note">🎬 {c.note}</div>}

      {sel.track === "video" && <>
        <Field label="Source">
          <select value={c.asset_id || ""} onChange={(e) => set("asset_id", e.target.value || null)}>
            {assetOpts(["image", "video"]).map(([v, l]) => <option key={v || "none"} value={v || ""}>{l}</option>)}
          </select>
        </Field>
        {asset && asset.kind === "image" ? <FocusPicker project={project} asset={asset} clip={c} onPick={(f) => set("focus", f)} /> : asset && <img src={mediaUrl(project.id, asset.thumb)} alt="" style={{ width: "100%", borderRadius: 6 }} />}
        {asset && asset.kind === "video" && <button className="btn sm" onClick={() => ctx.go("lab", { asset: asset.id })}><Icon name="scissors" size={12} />Open in Clip Lab (frames, range, AI adjust)</button>}
        {!asset && <Field label="Colour"><input type="color" value={c.color} onChange={(e) => set("color", e.target.value)} /></Field>}
        <div className="grid2" style={{ gap: 8 }}>
          <Field label="Duration (s)"><Num value={c.duration} onChange={(v) => set("duration", Math.max(0.3, v || 1))} /></Field>
          {asset && asset.kind === "video" && <Field label={`Trim in (of ${asset.duration?.toFixed(1)}s)`}><Num value={c.trim_in} onChange={(v) => set("trim_in", Math.max(0, v || 0))} /></Field>}
        </div>
        <div className="grid2" style={{ gap: 8 }}>
          <Field label="Camera"><Select value={c.motion} onChange={(v) => set("motion", v)} options={MOTION_NAMES} /></Field>
          <Field label={`How far ${Math.round((c.motion_amount ?? 1) * 100)} %`}><input type="range" min="0" max="2" step="0.1" value={c.motion_amount ?? 1} onChange={(e) => set("motion_amount", Number(e.target.value))} /></Field>
          <Field label="In the frame"><Select value={c.fit || "fill"} onChange={(v) => set("fit", v)} options={FIT_NAMES} /></Field>
          <Field label="Grade"><Select value={c.grade || ""} onChange={(v) => set("grade", v || null)} options={[["", `project (${project.style.grade})`], ...E.grades]} /></Field>
        </div>
        <div className="grid2" style={{ gap: 8 }}>
          <Field label="Transition in"><Select value={c.transition.type} onChange={(v) => set("transition", { type: v, duration: v === "cut" ? 0 : (c.transition.duration || 0.5) })} options={TRANSITION_GROUPS.flatMap(([, l]) => l)} /></Field>
          {c.transition.type !== "cut" && <Field label="Transition (s)"><Num value={c.transition.duration} onChange={(v) => set("transition", { ...c.transition, duration: Math.max(0.1, v || 0.5) })} /></Field>}
        </div>
        <Field label="Label"><input type="text" value={c.label} onChange={(e) => set("label", e.target.value)} /></Field>
      </>}

      {sel.track === "overlays" && <>
        {c.type === "text"
          ? <Field label="Text"><textarea rows={3} value={c.text} onChange={(e) => set("text", e.target.value)} /></Field>
          : <Field label="Image"><Select value={c.asset_id} onChange={(v) => set("asset_id", v)} options={project.assets.filter((a) => a.kind === "image").map((a) => [a.id, a.name])} /></Field>}
        <div className="grid2" style={{ gap: 8 }}>
          <Field label="Start (s)"><Num value={c.start} onChange={(v) => set("start", Math.max(0, v || 0))} /></Field>
          <Field label="Duration (s)"><Num value={c.duration} onChange={(v) => set("duration", Math.max(0.3, v || 1))} /></Field>
        </div>
        <div className="grid2" style={{ gap: 8 }}>
          {c.type === "text" && <Field label="Style"><Select value={c.style} onChange={(v) => set("style", v)} options={E.overlay_styles} /></Field>}
          <Field label="Position"><Select value={c.position} onChange={(v) => set("position", v)} options={E.overlay_positions} /></Field>
          <Field label="Animation"><Select value={c.animation} onChange={(v) => set("animation", v)} options={E.overlay_animations} /></Field>
          <Field label="Scale"><Num value={c.scale} step={0.1} onChange={(v) => set("scale", v || 1)} /></Field>
        </div>
        {c.type === "text" && <Field label="Colour">
          <div className="row">
            <input type="color" value={c.color || "#ffffff"} onChange={(e) => set("color", e.target.value)} />
            {project.style.palette.map((p) => <span key={p} className="swatch" style={{ background: p, cursor: "pointer" }} onClick={() => set("color", p)} />)}
            <button className="btn sm ghost" onClick={() => set("color", null)}>auto</button>
          </div>
        </Field>}
        <button className="btn sm" onClick={() => set("start", round1(clock.t))}>Move to playhead</button>
      </>}

      {(sel.track === "voice" || sel.track === "music") && <>
        <Field label="Audio"><Select value={c.asset_id} onChange={(v) => set("asset_id", v)} options={project.assets.filter((a) => a.kind === "audio").map((a) => [a.id, a.name])} /></Field>
        {asset && asset.meta && asset.meta.text && <div className="note">“{asset.meta.text}”</div>}
        <div className="grid2" style={{ gap: 8 }}>
          <Field label="Start (s)"><Num value={c.start} onChange={(v) => set("start", Math.max(0, v || 0))} /></Field>
          <Field label="Length (blank = full)"><Num value={c.duration} onChange={(v) => set("duration", v)} /></Field>
          <Field label="Trim in (s)"><Num value={c.trim_in} onChange={(v) => set("trim_in", Math.max(0, v || 0))} /></Field>
          <Field label={`Volume ${Math.round(c.volume * 100)}%`}><input type="range" min={0} max={1.5} step={0.05} value={c.volume} onChange={(e) => set("volume", Number(e.target.value))} /></Field>
          <Field label="Fade in (s)"><Num value={c.fade_in} onChange={(v) => set("fade_in", v || 0)} /></Field>
          <Field label="Fade out (s)"><Num value={c.fade_out} onChange={(v) => set("fade_out", v || 0)} /></Field>
        </div>
        {sel.track === "music" && <label className="row" style={{ fontSize: 12 }}><input type="checkbox" checked={c.duck} onChange={(e) => set("duck", e.target.checked)} />Duck under voice-over</label>}
        <button className="btn sm" onClick={() => set("start", round1(clock.t))}>Move to playhead</button>
      </>}
    </div>
  );
}

function EditPage({ ctx }) {
  const { project, editTimeline, undo, redo, canUndo, canRedo, go } = ctx;
  const clock = ctx.clock;
  const [sel, setSel] = useState(null);
  const [side, setSide] = useState("style"), [view, setView] = useState("look"), [picks, setPicks] = useState(new Set());
  const [board, setBoard] = useState(() => localStorage.getItem("studio:board") !== "timeline");
  const show = (b) => { setBoard(b); localStorage.setItem("studio:board", b ? "board" : "timeline"); };
  const [binFilter, setBinFilter] = useState("all");
  const [binSel, setBinSel] = useState(null);
  const [pps, setPps] = useState(24);
  const upload = useUploader(ctx);

  clock.dur = totalDuration(project);
  useEffect(() => { if (sel && !board) setSide("inspect"); }, [sel && sel.id]);
  useEffect(() => { if (sel && side === "director") setSide("inspect"); }, [sel && sel.id]);

  const fit = () => setPps(Math.max(4, Math.min(240, (window.innerWidth - 140) / Math.max(10, totalDuration(project) + 2))));
  useEffect(() => { fit(); }, [project.id]);

  const addTitle = () => {
    const id = uid("ov");
    editTimeline((t) => t.overlays.push({ id, type: "text", start: round1(clock.t), duration: 3, text: "New title", asset_id: null, style: "title", position: "center", animation: "rise", color: null, scale: 1, note: "" }));
    setSel({ track: "overlays", id });
  };
  const addCard = () => {
    const id = uid("vc");
    editTimeline((t) => t.video.push({ id, asset_id: null, color: project.style.palette[0] || "#0B0F19", duration: 3, trim_in: 0, motion: "none", motion_amount: 1, fit: "fill", focus: null, grade: null, transition: { type: t.video.length ? "fade" : "cut", duration: t.video.length ? 1 : 0 }, label: "Colour card", note: "" }));
    setSel({ track: "video", id });
  };
  const split = () => {
    const st = videoStarts(project.timeline); const t = clock.t;
    const i = project.timeline.video.findIndex((c, k) => t > st[k] + 0.1 && t < st[k] + c.duration - 0.1);
    if (i < 0) return;
    editTimeline((tl) => {
      const c = tl.video[i]; const local = round1(t - st[i]);
      const b = { ...clone(c), id: uid("vc"), duration: round1(c.duration - local), trim_in: round1(c.trim_in + local), transition: { type: "cut", duration: 0 } };
      c.duration = local; tl.video.splice(i + 1, 0, b);
    });
  };
  const delSel = () => {
    const ids = picks.size && board ? picks : sel ? new Set([sel.id]) : null; if (!ids) return;
    const track = sel ? sel.track : "video";
    editTimeline((t) => { const old = clone(t); if (t.video[0]) t.video[0]._first = true; t[track] = t[track].filter((x) => !ids.has(x.id)); mended(t); if (track === "video") wordsFollow(old, t); });
    setSel(null); setPicks(new Set());
  };
  const autoVoice = () => {
    // lay voice-over clips from script sections back-to-back, aligned to section timing
    editTimeline((t) => {
      t.voice = []; let at = 0.5;
      project.script.sections.forEach((s) => {
        const a = assetById(project, s.voice_asset_id);
        if (a) { t.voice.push({ id: uid("au"), asset_id: a.id, start: round1(at), duration: null, trim_in: 0, volume: 1, fade_in: 0, fade_out: 0, duck: true, note: s.title }); at += Math.max(a.duration || 0, 0) + 0.6; }
      });
    });
  };

  // keyboard shortcuts
  useEffect(() => {
    const h = (e) => {
      const tag = e.target.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (e.code === "Space") { e.preventDefault(); clock.toggle(); }
      else if (e.key === "Delete" || e.key === "Backspace") delSel();
      else if (e.key === "s" && !e.ctrlKey && !e.metaKey) split();
      else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") { e.preventDefault(); e.shiftKey ? redo() : undo(); }
      else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") { e.preventDefault(); redo(); }
      else if (e.key === "Home") clock.seek(0);
      else if (e.key === "ArrowLeft") clock.seek(clock.t - (e.shiftKey ? 1 : 1 / project.settings.fps));
      else if (e.key === "ArrowRight") clock.seek(clock.t + (e.shiftKey ? 1 : 1 / project.settings.fps));
    };
    window.addEventListener("keydown", h); return () => window.removeEventListener("keydown", h);
  });
  useEffect(() => () => clock.pause(), []);

  const hasVoices = project.script.sections.some((s) => s.voice_asset_id);

  return (
    <div className="edit">
      <div className="e-bin">
        <div className="panel-hd"><Icon name="grid" size={14} /><span className="t">Bin</span><span className="grow" />
          <button className="btn sm ghost" onClick={() => go("create")} title="Generate"><Icon name="sparkles" size={13} /></button></div>
        <div style={{ padding: 8 }}>
          <select value={binFilter} onChange={(e) => setBinFilter(e.target.value)}>{KIND_FILTERS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
        </div>
        <div className="scroll" style={{ padding: "0 8px 8px" }}>
          <AssetGrid project={project} selected={binSel} onSelect={setBinSel} filter={binFilter} small />
        </div>
        <div style={{ padding: 8, borderTop: "1px solid var(--line-soft)" }}><DropZone onFiles={upload} compact><span className="hint">+ drop / click to import</span></DropZone></div>
      </div>

      <div className="e-mon">
        <Player project={project} clock={clock} />
        <Transport project={project} clock={clock} />
      </div>

      <div className="e-side">
        <div className="tabs">
          <div className={"tab " + (side === "style" ? "on" : "")} onClick={() => setSide("style")}><Icon name="palette" size={13} />Style</div>
          <div className={"tab " + (side === "inspect" ? "on" : "")} onClick={() => setSide("inspect")}><Icon name="settings" size={13} />Shot</div>
          <div className={"tab " + (side === "director" ? "on" : "")} onClick={() => setSide("director")}><Icon name="brain" size={13} />Director</div>
          <div className={"tab " + (side === "asset" ? "on" : "")} onClick={() => setSide("asset")}><Icon name="image" size={13} />Asset</div>
        </div>
        <div className="scroll">
          {side === "style" && <StylePanel ctx={ctx} clock={clock} picks={picks} setPicks={setPicks} view={view} setView={setView} />}
          {side === "inspect" && <ClipInspector ctx={ctx} sel={sel} setSel={setSel} clock={clock} />}
          {side === "director" && <DirectorPanel ctx={ctx} clock={clock} />}
          {side === "asset" && (binSel ? <div style={{ padding: 12 }}><AssetInspector ctx={ctx} assetId={binSel} onClose={() => setBinSel(null)} /></div> : <div className="empty hint">Select an asset in the bin.</div>)}
        </div>
      </div>

      <div className="e-tl">
        <div className="tl-bar">
          <div className="pill-toggle"><button className={board ? "on" : ""} aria-pressed={board} onClick={() => show(true)}>Pictures</button><button className={board ? "" : "on"} aria-pressed={!board} onClick={() => show(false)}>Timeline</button></div>
          <button className="btn sm ghost" disabled={!canUndo} onClick={undo} title="Undo (Ctrl+Z)"><Icon name="undo" size={14} /></button>
          <button className="btn sm ghost" disabled={!canRedo} onClick={redo} title="Redo (Ctrl+Shift+Z)"><Icon name="redo" size={14} /></button>
          <span style={{ width: 1, height: 18, background: "var(--line)" }} />
          <button className="btn sm" onClick={addTitle}><Icon name="type" size={13} />Title</button>
          <button className="btn sm" onClick={addCard}><Icon name="plus" size={13} />Colour card</button>
          <button className="btn sm" onClick={split} title="Split main-track clip at playhead (S)"><Icon name="scissors" size={13} />Split</button>
          {hasVoices && <button className="btn sm" onClick={autoVoice} title="Place script voice-overs back-to-back"><Icon name="mic" size={13} />Lay voice-over</button>}
          <span className="grow" />
          <span className="hint mono">{fmtT(totalDuration(project))} · {project.timeline.video.length} shots</span>
          {!board && <><button className="btn sm ghost" onClick={() => setPps((p) => Math.max(4, p / 1.3))}><Icon name="zoomOut" size={14} /></button>
          <button className="btn sm ghost" onClick={fit}>Fit</button>
          <button className="btn sm ghost" onClick={() => setPps((p) => Math.min(240, p * 1.3))}><Icon name="zoomIn" size={14} /></button></>}
          <button className="btn sm primary" onClick={() => go("export")}><Icon name="download" size={13} />Render</button>
        </div>
        {board ? <Storyboard ctx={ctx} clock={clock} sel={sel} setSel={setSel} picks={picks} setPicks={setPicks} openStyle={(v) => { setSide("style"); if (v) setView(v); }} /> : <Timeline project={project} clock={clock} sel={sel} setSel={setSel} editTimeline={editTimeline} pps={pps} setPps={setPps} />}
      </div>
    </div>
  );
}

Object.assign(window, { EditPage });
