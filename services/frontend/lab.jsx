// lab.jsx — Clip Lab: add a video, select a time range, prompt to adjust it,
// cut it into frames, annotate each frame (by hand or with Claude vision), then
// render the edit as a new clip or drop the segments onto the montage timeline.

const ACTIONS = ["keep", "cut", "slow", "speed", "zoom", "title", "replace", "grade"];
const ACTION_COLOR = { keep: "var(--ac)", cut: "var(--danger)", slow: "oklch(0.72 0.13 235)", speed: "oklch(0.80 0.13 85)", zoom: "oklch(0.72 0.14 274)", title: "oklch(0.75 0.14 320)", replace: "oklch(0.75 0.15 40)", grade: "oklch(0.70 0.05 256)" };

function RangeBar({ dur, t, rin, rout, frames, project, onSeek, onRange }) {
  const ref = useRef(null);
  const toT = (x) => { const r = ref.current.getBoundingClientRect(); return Math.max(0, Math.min(dur, ((x - r.left) / r.width) * dur)); };
  const drag = (which) => (e) => {
    e.stopPropagation(); e.preventDefault();
    const move = (ev) => {
      const v = Math.round(toT(ev.clientX) * 100) / 100;
      if (which === "in") onRange(Math.min(v, rout - 0.1), rout); else onRange(rin, Math.max(v, rin + 0.1));
    };
    const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); };
    window.addEventListener("pointermove", move); window.addEventListener("pointerup", up);
  };
  const scrub = (e) => {
    if (e.shiftKey) { // shift-drag: paint a new range
      const a = toT(e.clientX);
      const move = (ev) => { const b = toT(ev.clientX); onRange(Math.min(a, b), Math.max(a, b, Math.min(a, b) + 0.1)); };
      const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); };
      window.addEventListener("pointermove", move); window.addEventListener("pointerup", up); return;
    }
    onSeek(toT(e.clientX));
    const move = (ev) => onSeek(toT(ev.clientX));
    const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); };
    window.addEventListener("pointermove", move); window.addEventListener("pointerup", up);
  };
  const pct = (x) => (dur ? (x / dur) * 100 : 0) + "%";
  return (
    <div className="rangebar" ref={ref} onPointerDown={scrub}>
      <div className="rb-strip">
        {frames.map((f, i) => {
          const next = frames[i + 1] ? frames[i + 1].t : dur;
          return <div key={f.id} className="rb-fr" style={{ left: pct(f.t), width: pct(next - f.t), backgroundImage: `url(${mediaUrl(project.id, f.thumb)})` }}>
            {(f.action || f.note) && <i style={{ background: ACTION_COLOR[f.action] || "var(--tx-hi)" }} />}
          </div>;
        })}
      </div>
      <div className="rb-dim" style={{ left: 0, width: pct(rin) }} />
      <div className="rb-dim" style={{ left: pct(rout), right: 0 }} />
      <div className="rb-sel" style={{ left: pct(rin), width: pct(rout - rin) }} />
      <div className="rb-h" style={{ left: pct(rin) }} onPointerDown={drag("in")} title="In point (I)" />
      <div className="rb-h out" style={{ left: pct(rout) }} onPointerDown={drag("out")} title="Out point (O)" />
      <div className="rb-ph" style={{ left: pct(t) }} />
    </div>
  );
}

function PlanEditor({ ops, setOps, meta, project, sess }) {
  const E = meta.enums;
  const set = (i, k, v) => setOps(ops.map((o, j) => (j === i ? { ...o, [k]: v } : o)));
  const move = (i, d) => { const a = [...ops]; const j = i + d; if (j < 0 || j >= a.length) return; [a[i], a[j]] = [a[j], a[i]]; setOps(a); };
  const srcName = (o) => { const a = assetById(project, o.source_asset_id || sess.asset_id); return a ? a.name : "?"; };
  const outDur = ops.reduce((acc, o) => acc + (o.end - o.start) / (o.speed || 1) + (o.freeze || 0), 0);
  if (!ops.length) return <div className="hint">No segments yet — plan with AI, or add the selected range.</div>;
  return (
    <div className="stack" style={{ gap: 6 }}>
      {ops.map((o, i) => (
        <div key={o.id || i} className="opcard">
          <div className="row" style={{ gap: 6 }}>
            <span className="sec-n" style={{ width: 22, height: 22, fontSize: 10 }}>{i + 1}</span>
            <span className="hint ellip grow" title={srcName(o)}>{o.source_asset_id ? "↳ " + srcName(o) : ""} {o.note}</span>
            <button className="btn sm ghost" onClick={() => move(i, -1)} disabled={!i}>↑</button>
            <button className="btn sm ghost" onClick={() => move(i, 1)} disabled={i === ops.length - 1}>↓</button>
            <button className="btn sm ghost" onClick={() => setOps(ops.filter((_, j) => j !== i))}><Icon name="x" size={12} /></button>
          </div>
          <div className="opgrid">
            <Field label="in"><Num value={o.start} step={0.05} onChange={(v) => set(i, "start", v || 0)} /></Field>
            <Field label="out"><Num value={o.end} step={0.05} onChange={(v) => set(i, "end", v || 0)} /></Field>
            <Field label="speed"><Num value={o.speed} step={0.25} min={0.25} max={4} onChange={(v) => set(i, "speed", v || 1)} /></Field>
            <Field label="freeze"><Num value={o.freeze} step={0.5} onChange={(v) => set(i, "freeze", v || 0)} /></Field>
            <Field label="motion"><Select value={o.motion} onChange={(v) => set(i, "motion", v)} options={E.motions} /></Field>
            <Field label="grade"><Select value={o.grade || ""} onChange={(v) => set(i, "grade", v || null)} options={[["", "—"], ...E.grades]} /></Field>
          </div>
          <div className="row" style={{ gap: 6 }}>
            <input type="text" placeholder="On-screen text (optional)" value={o.text} onChange={(e) => set(i, "text", e.target.value)} />
            {o.text && <Select value={o.text_style} onChange={(v) => set(i, "text_style", v)} options={E.overlay_styles} style={{ width: 110 }} />}
            <label className="row hint" style={{ gap: 3 }}><input type="checkbox" checked={o.reverse} onChange={(e) => set(i, "reverse", e.target.checked)} />rev</label>
            <label className="row hint" style={{ gap: 3 }}><input type="checkbox" checked={o.mute} onChange={(e) => set(i, "mute", e.target.checked)} />mute</label>
          </div>
        </div>
      ))}
      <div className="hint mono">{ops.length} segments → {outDur.toFixed(2)}s output</div>
    </div>
  );
}

function LabPage({ ctx, params }) {
  const { project, meta, patch, run, jobs, go, toast, editTimeline, setProject } = ctx;
  const videos = project.assets.filter((a) => a.kind === "video");
  const [assetId, setAssetId] = useState((params && params.asset) || (project.lab[0] && project.lab[0].asset_id) || (videos[0] && videos[0].id) || null);
  useEffect(() => { if (params && params.asset) setAssetId(params.asset); }, [params && params.asset]);
  // a freshly added video becomes the working clip
  const wantNew = useRef(false);
  useEffect(() => {
    if (wantNew.current || (!assetById(project, assetId) && videos.length)) { wantNew.current = false; setAssetId(videos[videos.length - 1].id); }
  }, [videos.length]);
  const asset = assetById(project, assetId);
  const sess = project.lab.find((s) => s.asset_id === assetId);
  const uploader = useUploader(ctx);
  const upload = (files) => { wantNew.current = true; return uploader(files); };

  // make sure the selected video has a session
  useEffect(() => {
    if (asset && asset.kind === "video" && !sess) api(`/projects/${project.id}/lab`, { method: "POST", body: { asset_id: asset.id } }).then(setProject).catch((e) => toast(e.message, "err"));
  }, [assetId, !!sess]);

  const vref = useRef(null);
  const [t, setT] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [loop, setLoop] = useState(true);
  const [tab, setTab] = useState("adjust");
  const [prompt, setPrompt] = useState("");
  const [fx, setFx] = useState({ mode: "interval", value: 1, only_range: false });
  const [rg, setRg] = useState({ prompt: "", model: "kling-fast", mode: "from_start", edit_prompt: "", splice: true });
  const [selFrame, setSelFrame] = useState(null);

  const dur = (asset && asset.duration) || 0;
  const rin = sess ? sess.range_in : 0;
  const rout = sess ? (sess.range_out ?? dur) : dur;

  const patchSess = useCallback((fn) => {
    const lab = clone(ctx.getProject().lab);
    const s = lab.find((x) => x.asset_id === assetId); if (!s) return;
    fn(s); patch({ lab });
  }, [assetId]);
  const setRange = (a, b) => patchSess((s) => { s.range_in = Math.round(a * 100) / 100; s.range_out = Math.round(b * 100) / 100; });

  // apply lab job results to local state (so in-flight note edits are never clobbered)
  const applied = useRef({});
  useEffect(() => {
    jobs.forEach((j) => {
      if (j.status !== "done" || !j.result || !j.result.session_id || applied.current[j.id]) return;
      applied.current[j.id] = true;
      if (!sess || j.result.session_id !== sess.id) return;
      if (j.kind === "lab-frames") patchSess((s) => { s.frames = j.result.frames; });
      if (j.kind === "lab-annotate") { const by = Object.fromEntries(j.result.frames.map((x) => [x.frame_id, x])); patchSess((s) => s.frames.forEach((f) => { if (by[f.id]) { f.suggestion = by[f.id].suggestion; f.action = f.action || by[f.id].action; } })); }
      if (j.kind === "lab-plan") patchSess((s) => { s.plan = j.result.plan; s.plan_summary = j.result.summary; });
    });
  }, [jobs]);

  // video sync
  useEffect(() => {
    const v = vref.current; if (!v) return;
    let raf = 0;
    const tick = () => {
      setT(v.currentTime);
      if (!v.paused && v.currentTime >= rout - 0.03 && v.currentTime >= rin) { if (loop) v.currentTime = rin; else v.pause(); }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    const on = () => setPlaying(true), off = () => setPlaying(false);
    v.addEventListener("play", on); v.addEventListener("pause", off);
    return () => { cancelAnimationFrame(raf); v.removeEventListener("play", on); v.removeEventListener("pause", off); };
  }, [assetId, rin, rout, loop]);
  const seek = (x) => { if (vref.current) { vref.current.currentTime = x; setT(x); } };
  const playRange = () => { const v = vref.current; if (!v) return; if (v.currentTime < rin || v.currentTime >= rout - 0.05) v.currentTime = rin; v.paused ? v.play() : v.pause(); };

  useEffect(() => {
    const h = (e) => {
      const tag = e.target.tagName; if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || !sess) return;
      if (e.key === "i") setRange(Math.min(t, rout - 0.1), rout);
      else if (e.key === "o") setRange(rin, Math.max(t, rin + 0.1));
      else if (e.code === "Space") { e.preventDefault(); playRange(); }
      else if (e.key === "ArrowLeft") seek(Math.max(0, t - (e.shiftKey ? 1 : 1 / 30)));
      else if (e.key === "ArrowRight") seek(Math.min(dur, t + (e.shiftKey ? 1 : 1 / 30)));
    };
    window.addEventListener("keydown", h); return () => window.removeEventListener("keydown", h);
  });

  const busy = (kind) => jobs.some((j) => j.kind === kind && j.status === "running");
  const lastJob = (kinds) => jobs.find((j) => kinds.includes(j.kind) && j.result?.session_id === sess?.id || (kinds.includes(j.kind) && j.status === "running"));

  const cutFrames = () => run(api(`/projects/${project.id}/lab/${sess.id}/frames`, { method: "POST", body: fx }));
  const annotate = () => run(api(`/projects/${project.id}/lab/${sess.id}/annotate`, { method: "POST", body: { instruction: prompt } }));
  const planIt = () => run(api(`/projects/${project.id}/lab/${sess.id}/plan`, { method: "POST", body: { instruction: prompt ? `${prompt} (selected range ${rin.toFixed(2)}–${rout.toFixed(2)}s)` : "" } }));
  const render = () => run(api(`/projects/${project.id}/lab/${sess.id}/apply`, { method: "POST", body: { plan: sess.plan } }));
  const regen = () => run(api(`/projects/${project.id}/lab/${sess.id}/regenerate`, { method: "POST", body: { ...rg, start: rin, end: rout } }));
  const still = async (tt) => { try { setProject(await api(`/projects/${project.id}/lab/${sess.id}/frame-to-bin`, { method: "POST", body: { t: tt } })); toast("Still added to bin"); } catch (e) { toast(e.message, "err"); } };

  const addRangeSeg = () => patchSess((s) => { s.plan = [...s.plan, { id: uid("op"), source_asset_id: null, start: rin, end: rout, speed: 1, reverse: false, motion: "none", grade: null, text: "", text_style: "title", text_position: "center", freeze: 0, mute: false, note: "selected range" }]; });
  const cutRange = () => patchSess((s) => {
    const parts = [];
    if (rin > 0.05) parts.push([0, rin]);
    if (dur - rout > 0.05) parts.push([rout, dur]);
    s.plan = parts.map(([a, b]) => ({ id: uid("op"), source_asset_id: null, start: a, end: b, speed: 1, reverse: false, motion: "none", grade: null, text: "", text_style: "title", text_position: "center", freeze: 0, mute: false, note: "keep" }));
  });
  const toTimeline = () => {
    const ops = sess.plan; if (!ops.length) return;
    const lossy = ops.some((o) => o.speed !== 1 || o.reverse || o.freeze > 0);
    editTimeline((tl) => {
      const firstIdx = tl.video.length;
      ops.forEach((o, k) => tl.video.push({ id: uid("vc"), asset_id: o.source_asset_id || sess.asset_id, color: "#0B0F19", duration: Math.round((o.end - o.start) * 100) / 100, trim_in: o.start, motion: o.motion, grade: o.grade, transition: { type: k || firstIdx ? "fade" : "cut", duration: k || firstIdx ? 0.3 : 0 }, label: o.note || asset.name, note: o.note }));
      const st = videoStarts(tl);
      ops.forEach((o, k) => { if (o.text) tl.overlays.push({ id: uid("ov"), type: "text", start: st[firstIdx + k] + 0.2, duration: Math.max(1, o.end - o.start - 0.4), text: o.text, asset_id: null, style: o.text_style, position: o.text_position, animation: "rise", color: null, scale: 1, note: "" }); });
    });
    toast(lossy ? "Segments added — speed/reverse/freeze need “Render clip” to be kept" : "Segments added to the timeline", lossy ? "err" : "ok");
  };
  const resultToTimeline = (a) => editTimeline((tl) => tl.video.push({ id: uid("vc"), asset_id: a.id, color: "#0B0F19", duration: Math.round((a.duration || 4) * 10) / 10, trim_in: 0, motion: "none", grade: null, transition: { type: tl.video.length ? "fade" : "cut", duration: tl.video.length ? 0.4 : 0 }, label: a.name, note: "from Clip Lab" }));

  const vModels = Object.entries(meta.models.video).filter(([, m]) => rg.mode === "bridge" ? (m.endpoint_firstlast || m.supports_end_frame) : true);
  const results = sess ? sess.results.map((id) => assetById(project, id)).filter(Boolean) : [];
  const inRange = (f) => f.t >= rin - 0.01 && f.t <= rout + 0.01;

  return (
    <div className="labw">
      <div className="e-bin">
        <div className="panel-hd"><Icon name="film" size={14} /><span className="t">Videos</span></div>
        <div className="scroll" style={{ padding: 8 }}>
          <div className="bin-grid sm" style={{ gridTemplateColumns: "1fr" }}>
            {videos.map((a) => (
              <div key={a.id} className={"acard " + (a.id === assetId ? "on" : "")} onClick={() => setAssetId(a.id)}>
                <AssetThumb project={project} asset={a} />{a.duration ? <span className="dur">{a.duration.toFixed(1)}s</span> : null}
                {project.lab.some((s) => s.asset_id === a.id && (s.frames.length || s.plan.length)) && <span className="kind">lab</span>}
                <div className="cap"><span className="ellip">{a.name}</span></div>
              </div>
            ))}
          </div>
          {!videos.length && <div className="hint">No videos yet.</div>}
        </div>
        <div style={{ padding: 8, borderTop: "1px solid var(--line-soft)" }}>
          <DropZone onFiles={upload} compact><Icon name="upload" size={14} /><div className="hint">Add video — drop or click</div></DropZone>
        </div>
      </div>

      {!asset || !sess ? (
        <div className="empty" style={{ gridColumn: "2 / -1", alignSelf: "center" }}>
          <Icon name="scissors" size={30} /><div className="sec-title" style={{ marginTop: 10 }}>Clip Lab</div>
          <div className="hint">Add or pick a video: select a time range, prompt changes, cut it into frames and annotate what to do.</div>
        </div>
      ) : (
        <>
          <div className="lab-main">
            <div className="lab-video"><video ref={vref} src={mediaUrl(project.id, asset.path)} preload="auto" onClick={playRange} /></div>
            <div className="transport" style={{ flexWrap: "wrap" }}>
              <button className="btn sm primary" onClick={playRange} style={{ width: 96, justifyContent: "center" }}><Icon name={playing ? "pause" : "play"} size={13} />{playing ? "Pause" : "Play range"}</button>
              <label className="row hint" style={{ gap: 4 }}><input type="checkbox" checked={loop} onChange={(e) => setLoop(e.target.checked)} />loop</label>
              <span className="tc">{fmtTC(t)} <span className="muted">/ {fmtTC(dur)}</span></span>
              <button className="btn sm" onClick={() => setRange(Math.min(t, rout - 0.1), rout)} title="I">Set in</button>
              <button className="btn sm" onClick={() => setRange(rin, Math.max(t, rin + 0.1))} title="O">Set out</button>
              <button className="btn sm ghost" onClick={() => setRange(0, dur)}>All</button>
              <span className="badge ok mono">{rin.toFixed(2)}s → {rout.toFixed(2)}s · {(rout - rin).toFixed(2)}s</span>
              <span className="grow" />
              <button className="btn sm ghost" onClick={() => still(t)} title="Save current frame as an image asset"><Icon name="camera" size={13} />Still</button>
            </div>
            <div style={{ padding: "4px 14px 10px" }}>
              <RangeBar dur={dur} t={t} rin={rin} rout={rout} frames={sess.frames} project={project} onSeek={seek} onRange={setRange} />
              <div className="hint" style={{ marginTop: 4 }}>Drag the handles or shift-drag to select a range · <span className="kbd">I</span> <span className="kbd">O</span> set in/out · <span className="kbd">Space</span> play range · <span className="kbd">←</span><span className="kbd">→</span> frame step</div>
            </div>

            <div className="lab-frames">
              <div className="row" style={{ padding: "8px 14px", borderBottom: "1px solid var(--line-soft)", flexWrap: "wrap" }}>
                <b style={{ fontSize: 12.5 }}>Frames</b><span className="hint">{sess.frames.length}</span>
                <span className="grow" />
                <Select value={fx.mode} onChange={(v) => setFx({ ...fx, mode: v, value: v === "interval" ? 1 : v === "count" ? 12 : 0.3 })} options={[["interval", "every N seconds"], ["count", "N frames"], ["scene", "on scene change"]]} style={{ width: 160 }} />
                <Num value={fx.value} step={fx.mode === "scene" ? 0.05 : fx.mode === "count" ? 1 : 0.25} onChange={(v) => setFx({ ...fx, value: v || 1 })} style={{ width: 70 }} />
                <label className="row hint" style={{ gap: 4 }}><input type="checkbox" checked={fx.only_range} onChange={(e) => setFx({ ...fx, only_range: e.target.checked })} />range only</label>
                <button className="btn sm primary" disabled={busy("lab-frames")} onClick={cutFrames}>{busy("lab-frames") ? <div className="spinner" /> : <Icon name="scissors" size={13} />}Cut into frames</button>
                <button className="btn sm" disabled={!sess.frames.length || busy("lab-annotate")} onClick={annotate} title="Claude looks at every frame and suggests what to do">{busy("lab-annotate") ? <div className="spinner" /> : <Icon name="eye" size={13} />}AI annotate</button>
              </div>
              <div className="scroll" style={{ padding: 12 }}>
                {!sess.frames.length && <div className="empty hint">Cut the video into frames, then write what should happen at each one — or let AI annotate.</div>}
                <div className="frame-grid">
                  {sess.frames.map((f) => (
                    <div key={f.id} className={"fcard " + (selFrame === f.id ? "on " : "") + (inRange(f) ? "" : "out")} onClick={() => { setSelFrame(f.id); seek(f.t); }}>
                      <div className="fimg" style={{ backgroundImage: `url(${mediaUrl(project.id, f.thumb)})` }}>
                        <span className="dur">{f.t.toFixed(2)}s</span>
                        {f.action && <span className="kind" style={{ background: ACTION_COLOR[f.action], color: "#111" }}>{f.action}</span>}
                      </div>
                      <div className="stack" style={{ gap: 5, padding: 6 }} onClick={(e) => e.stopPropagation()}>
                        <div className="wrap" style={{ gap: 3 }}>
                          {ACTIONS.map((a) => <span key={a} className={"achip " + (f.action === a ? "on" : "")} style={f.action === a ? { background: ACTION_COLOR[a], color: "#111" } : null}
                            onClick={() => patchSess((s) => { const x = s.frames.find((y) => y.id === f.id); x.action = x.action === a ? "" : a; })}>{a}</span>)}
                        </div>
                        <textarea rows={2} placeholder="What to do here…" value={f.note} onChange={(e) => { const v = e.target.value; patchSess((s) => { s.frames.find((y) => y.id === f.id).note = v; }); }} />
                        {f.suggestion && (
                          <div className="sugg"><Icon name="sparkles" size={11} /> <span className="grow">{f.suggestion}</span>
                            {f.note !== f.suggestion && <button className="btn sm ghost" style={{ padding: "1px 6px" }} onClick={() => patchSess((s) => { s.frames.find((y) => y.id === f.id).note = f.suggestion; })}>use</button>}
                          </div>
                        )}
                        <div className="row" style={{ gap: 4 }}>
                          <button className="btn sm ghost" style={{ padding: "2px 6px" }} onClick={() => setRange(Math.min(f.t, rout - 0.1), rout)}>in here</button>
                          <button className="btn sm ghost" style={{ padding: "2px 6px" }} onClick={() => setRange(rin, Math.max(f.t, rin + 0.1))}>out here</button>
                          <span className="grow" />
                          <button className="btn sm ghost" style={{ padding: "2px 6px" }} title="Still → bin" onClick={() => still(f.t)}><Icon name="camera" size={11} /></button>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>

          <div className="e-side">
            <div className="tabs">
              <div className={"tab " + (tab === "adjust" ? "on" : "")} onClick={() => setTab("adjust")}><Icon name="wand" size={13} />Adjust</div>
              <div className={"tab " + (tab === "regen" ? "on" : "")} onClick={() => setTab("regen")}><Icon name="sparkles" size={13} />Regenerate</div>
              <div className={"tab " + (tab === "results" ? "on" : "")} onClick={() => setTab("results")}><Icon name="film" size={13} />Results {results.length ? `(${results.length})` : ""}</div>
            </div>
            <div className="scroll">
              {tab === "adjust" && (
                <div className="stack" style={{ padding: 12, gap: 10 }}>
                  <div className="hint">Prompt applies to <b className="mono">{rin.toFixed(2)}–{rout.toFixed(2)}s</b> and combines with your frame notes.</div>
                  <KeyWarning meta={meta} provider={meta.llm_models[project.settings.assistant_model]?.provider || "anthropic"} onKeys={() => go("keys")} />
                  <textarea rows={3} value={prompt} onChange={(e) => setPrompt(e.target.value)} placeholder="e.g. slow this part to half speed and zoom in on the dashboard, add the title “Live in 3 clicks”, cut the loading spinner" />
                  <div className="wrap" style={{ gap: 5 }}>
                    {["Cut dead time and loading screens", "Slow-mo the key moment + freeze 1s", "Speed up the boring part 2×", "Zoom into the UI and add a label", "Tighten to the best 8 seconds"].map((q) => <span key={q} className="chip" style={{ cursor: "pointer" }} onClick={() => setPrompt(q)}>{q}</span>)}
                  </div>
                  <button className="btn primary full" disabled={busy("lab-plan")} onClick={planIt}>{busy("lab-plan") ? <div className="spinner" /> : <Icon name="brain" size={14} />}Plan the edit with AI</button>
                  {(() => { const j = lastJob(["lab-plan", "lab-annotate", "lab-frames"]); return j && j.status !== "done" ? <JobBar job={j} /> : null; })()}
                  <div className="divider" style={{ margin: "4px 0" }} />
                  <div className="between"><b style={{ fontSize: 12.5 }}>Edit plan</b>
                    <div className="row" style={{ gap: 4 }}>
                      <button className="btn sm ghost" onClick={addRangeSeg} title="Append the selected range as a segment">+ range</button>
                      <button className="btn sm ghost" onClick={cutRange} title="Plan = whole clip without the selected range">cut range</button>
                    </div></div>
                  {sess.plan_summary && <div className="note">{sess.plan_summary}</div>}
                  <PlanEditor ops={sess.plan} setOps={(ops) => patchSess((s) => { s.plan = ops; })} meta={meta} project={project} sess={sess} />
                  <div className="row">
                    <button className="btn primary sm" disabled={!sess.plan.length || busy("lab-apply")} onClick={render}><Icon name="film" size={13} />Render clip</button>
                    <button className="btn sm" disabled={!sess.plan.length} onClick={toTimeline}><Icon name="plus" size={13} />Segments → timeline</button>
                  </div>
                  {jobs.filter((j) => j.kind === "lab-apply").slice(0, 1).map((j) => <JobBar key={j.id} job={j} />)}
                </div>
              )}
              {tab === "regen" && (
                <div className="stack" style={{ padding: 12, gap: 10 }}>
                  <div className="hint">Re-shoot <b className="mono">{rin.toFixed(2)}–{rout.toFixed(2)}s</b> with a video model, then splice it back into the clip.</div>
                  <KeyWarning meta={meta} provider="fal" onKeys={() => go("keys")} />
                  <Field label="Mode">
                    <Select value={rg.mode} onChange={(v) => setRg({ ...rg, mode: v, model: v === "bridge" && !(meta.models.video[rg.model] || {}).supports_end_frame ? "veo-3.1" : rg.model })}
                      options={[["from_start", "Animate from the range's first frame"], ["bridge", "Bridge first → last frame of the range"]]} />
                  </Field>
                  <Field label="What should happen"><textarea rows={3} value={rg.prompt} onChange={(e) => setRg({ ...rg, prompt: e.target.value })} placeholder="The camera glides toward the screen as the chart animates upward…" /></Field>
                  <Field label="Edit the start frame first (optional)" hint="Image model restyles the frame before animating — e.g. “make it night with neon signs”.">
                    <input type="text" value={rg.edit_prompt} onChange={(e) => setRg({ ...rg, edit_prompt: e.target.value })} />
                  </Field>
                  <Field label="Video model"><Select value={rg.model} onChange={(v) => setRg({ ...rg, model: v })} options={vModels.map(([k, m]) => [k, m.label])} /></Field>
                  <label className="row hint" style={{ gap: 4 }}><input type="checkbox" checked={rg.splice} onChange={(e) => setRg({ ...rg, splice: e.target.checked })} />Splice result back into the clip (new asset; original untouched)</label>
                  <button className="btn primary full" disabled={!rg.prompt.trim() || rout - rin < 0.5} onClick={regen}><Icon name="sparkles" size={14} />Regenerate range</button>
                  {jobs.filter((j) => j.kind === "lab-regen").slice(0, 2).map((j) => <JobBar key={j.id} job={j} />)}
                </div>
              )}
              {tab === "results" && (
                <div className="stack" style={{ padding: 12, gap: 10 }}>
                  {!results.length && <div className="hint">Rendered edits and regenerated ranges land here and in the bin.</div>}
                  {results.slice().reverse().map((a) => (
                    <div key={a.id} className="panel">
                      <video src={mediaUrl(project.id, a.path)} controls style={{ width: "100%", display: "block", borderRadius: "9px 9px 0 0", background: "#000" }} />
                      <div className="panel-bd stack" style={{ gap: 6, padding: 8 }}>
                        <div className="ellip" style={{ fontSize: 12 }}>{a.name} <span className="hint">{a.duration ? a.duration.toFixed(1) + "s" : ""}</span></div>
                        <div className="row" style={{ gap: 4 }}>
                          <button className="btn sm" onClick={() => { resultToTimeline(a); toast("Added to timeline"); }}><Icon name="plus" size={12} />Timeline</button>
                          <button className="btn sm ghost" onClick={() => setAssetId(a.id)}><Icon name="scissors" size={12} />Open in Lab</button>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </>
      )}
    </div>
  );
}

Object.assign(window, { LabPage });
