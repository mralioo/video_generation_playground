// create.jsx — generators: image · video · voice · music · motion graphics (fal.ai, OpenAI, Gradium, ElevenLabs, HTML→MP4).

function CreatePage({ ctx, params }) {
  const { project, meta, run, jobs, go } = ctx;
  const p0 = params || {};
  const req = p0.request;
  const [tab, setTab] = useState(p0.tab || (req ? (req.kind === "music" ? "music" : req.kind === "video" ? "video" : "image") : "image"));
  const M = meta.models;

  const [img, setImg] = useState({ prompt: req && req.kind === "image" ? req.prompt : "", model: "nano-banana-2", count: 2, ref_asset_id: p0.ref || "", apply_style: true, role: "" });
  const [vid, setVid] = useState({ prompt: req && req.kind === "video" ? req.prompt : "", model: "kling-fast", duration: Math.round((req && req.duration) || 5), image_asset_id: p0.image || "", apply_style: true });
  const [vo, setVo] = useState({ text: "", direction: "" });
  const [mu, setMu] = useState({ prompt: req && req.kind === "music" ? req.prompt : `${project.style.mood} instrumental background music for a ${project.brief.template.replace("-", " ")} video, builds gently, no vocals`, model: "elevenlabs-music", seconds: Math.round(project.brief.target_duration || 60) });

  useEffect(() => { if (p0.tab) setTab(p0.tab); if (p0.image) setVid((v) => ({ ...v, image_asset_id: p0.image })); if (p0.ref) setImg((v) => ({ ...v, ref_asset_id: p0.ref })); }, [p0.tab, p0.image, p0.ref]);

  const images = project.assets.filter((a) => a.kind === "image");
  const cur = (k) => jobs.filter((j) => j.kind === k).slice(0, 4);
  const imgSpec = M.image[img.model] || {}, vidSpec = M.video[vid.model] || {};
  const providerOf = (spec) => spec.provider || "fal";

  const requests = (p0.requests || []);

  const Recent = ({ kind }) => {
    const list = project.assets.filter((a) => a.source === "generated" && a.kind === kind && (kind !== "audio" || true)).slice(-12).reverse();
    return list.length ? (
      <div className="stack" style={{ gap: 8 }}>
        <span className="lbl">Recent generations</span>
        <div className="bin-grid">
          {list.map((a) => (
            <div key={a.id} className="acard" onClick={() => go("bin", { select: a.id })} title={a.description} draggable
              onDragStart={(e) => e.dataTransfer.setData("text/asset", a.id)}>
              <AssetThumb project={project} asset={a} /><span className="kind">{a.kind}</span>
              {a.duration ? <span className="dur">{a.duration.toFixed(1)}s</span> : null}
              <div className="cap"><span className="ellip">{a.name}</span></div>
            </div>
          ))}
        </div>
      </div>
    ) : null;
  };

  return (
    <div className="pagew stack" style={{ gap: 16 }}>
      <div className="tabs">
        {[["image", "Image", "image"], ["video", "Video", "film"], ["voice", "Voice", "mic"], ["music", "Music", "music"], ["motion", "Motion graphics", "type"]].map(([k, l, ic]) => (
          <div key={k} className={"tab " + (tab === k ? "on" : "")} onClick={() => setTab(k)}><Icon name={ic} size={14} />{l}</div>
        ))}
      </div>

      {requests.length > 0 && (
        <div className="panel"><div className="panel-hd"><Icon name="list" size={14} /><span className="t">Requested by the script writer</span></div>
          <div className="panel-bd wrap">
            {requests.map((r, i) => (
              <button key={i} className="btn sm" title={r.prompt} onClick={() => {
                if (r.kind === "image") { setTab("image"); setImg((v) => ({ ...v, prompt: r.prompt })); }
                else if (r.kind === "video") { setTab("video"); setVid((v) => ({ ...v, prompt: r.prompt, duration: Math.round(r.duration || 5) })); }
                else if (r.kind === "music") { setTab("music"); setMu((v) => ({ ...v, prompt: r.prompt })); }
              }}><span className="badge neutral">{r.kind}</span><span className="ellip" style={{ maxWidth: 260 }}>{r.purpose || r.prompt}</span></button>
            ))}
          </div></div>
      )}

      {tab === "image" && (
        <div className="grid2" style={{ gridTemplateColumns: "1fr 1fr" }}>
          <div className="panel"><div className="panel-bd stack">
            <KeyWarning meta={meta} provider={providerOf(imgSpec)} onKeys={() => go("keys")} />
            <Field label="Prompt"><textarea rows={5} value={img.prompt} onChange={(e) => setImg({ ...img, prompt: e.target.value })} placeholder="A hero shot of … (style suffix is appended automatically)" /></Field>
            <div className="grid2">
              <Field label="Model" hint={imgSpec.note}><Select value={img.model} onChange={(v) => setImg({ ...img, model: v })} options={Object.entries(M.image).map(([k, m]) => [k, m.label])} /></Field>
              <Field label="Variations"><Select value={String(img.count)} onChange={(v) => setImg({ ...img, count: Number(v) })} options={["1", "2", "3", "4"]} /></Field>
            </div>
            {imgSpec.supports_ref_image && (
              <Field label="Reference image (optional)" hint="Edit / restyle an existing image, e.g. turn a screenshot into a hero visual.">
                <Select value={img.ref_asset_id} onChange={(v) => setImg({ ...img, ref_asset_id: v })} options={[["", "None"], ...images.map((a) => [a.id, a.name])]} />
              </Field>
            )}
            <label className="row" style={{ fontSize: 12 }}><input type="checkbox" checked={img.apply_style} onChange={(e) => setImg({ ...img, apply_style: e.target.checked })} />Apply style kit suffix <span className="hint ellip">“{project.style.visual_prompt}”</span></label>
            <div className="row">
              <button className="btn primary" disabled={!img.prompt.trim()} onClick={() => run(api(`/projects/${project.id}/generate/image`, { method: "POST", body: { ...img, ref_asset_id: img.ref_asset_id || null } }))}>
                <Icon name="sparkles" size={14} />Generate</button>
              <span className="hint">≈ ${((imgSpec.cost || 0) * img.count).toFixed(2)} · {project.settings.aspect}</span>
            </div>
            {cur("image").map((j) => <JobBar key={j.id} job={j} />)}
          </div></div>
          <Recent kind="image" />
        </div>
      )}

      {tab === "video" && (
        <div className="grid2">
          <div className="panel"><div className="panel-bd stack">
            <KeyWarning meta={meta} provider="fal" onKeys={() => go("keys")} />
            <Field label="Start frame" hint="Image-to-video keeps your product / UI consistent. Leave empty for text-to-video.">
              <Select value={vid.image_asset_id} onChange={(v) => setVid({ ...vid, image_asset_id: v })} options={[["", "None (text-to-video)"], ...images.map((a) => [a.id, a.name])]} />
            </Field>
            {vid.image_asset_id && assetById(project, vid.image_asset_id) && <img src={mediaUrl(project.id, assetById(project, vid.image_asset_id).thumb)} style={{ width: 200, borderRadius: 6 }} />}
            <Field label="Motion prompt"><textarea rows={4} value={vid.prompt} onChange={(e) => setVid({ ...vid, prompt: e.target.value })} placeholder="Slow dolly-in on the laptop as the dashboard lights up…" /></Field>
            <div className="grid2">
              <Field label="Model" hint={vidSpec.note}><Select value={vid.model} onChange={(v) => setVid({ ...vid, model: v })} options={Object.entries(M.video).map(([k, m]) => [k, m.label])} /></Field>
              <Field label={`Duration (max ${vidSpec.max_duration || 10}s)`}><Num value={vid.duration} step={1} min={2} max={vidSpec.max_duration || 10} onChange={(v) => setVid({ ...vid, duration: v || 5 })} /></Field>
            </div>
            <label className="row" style={{ fontSize: 12 }}><input type="checkbox" checked={vid.apply_style} onChange={(e) => setVid({ ...vid, apply_style: e.target.checked })} />Apply style kit suffix</label>
            <div className="row">
              <button className="btn primary" disabled={!vid.prompt.trim() || (vidSpec.requires_keyframe && !vid.image_asset_id)}
                onClick={() => run(api(`/projects/${project.id}/generate/video`, { method: "POST", body: { ...vid, image_asset_id: vid.image_asset_id || null } }))}>
                <Icon name="film" size={14} />Generate clip</button>
              <span className="hint">≈ ${((vidSpec.cost_per_sec || 0) * vid.duration).toFixed(2)} · 1–4 min</span>
            </div>
            {cur("video").map((j) => <JobBar key={j.id} job={j} />)}
          </div></div>
          <Recent kind="video" />
        </div>
      )}

      {tab === "voice" && (
        <div className="grid2">
          <div className="panel"><div className="panel-bd stack">
            <KeyWarning meta={meta} provider={project.settings.voice_provider} onKeys={() => go("keys")} />
            <div className="hint">Provider: <b>{M.voice[project.settings.voice_provider]?.label}</b> · voice: {project.settings.voice_id || "default"} — change in Keys → Project settings. For per-section narration use Story → Script.</div>
            <Field label="Text"><textarea rows={6} value={vo.text} onChange={(e) => setVo({ ...vo, text: e.target.value })} /></Field>
            {project.settings.voice_provider === "openai" && <Field label="Delivery direction"><input type="text" value={vo.direction} onChange={(e) => setVo({ ...vo, direction: e.target.value })} placeholder="Upbeat, confident keynote presenter" /></Field>}
            <button className="btn primary" disabled={!vo.text.trim()} onClick={() => run(api(`/projects/${project.id}/generate/voice`, { method: "POST", body: vo }))}><Icon name="mic" size={14} />Generate voice</button>
            {cur("voice").map((j) => <JobBar key={j.id} job={j} />)}
          </div></div>
          <Recent kind="audio" />
        </div>
      )}

      {tab === "motion" && <MotionTab ctx={ctx} source={p0.motion} />}

      {tab === "music" && (
        <div className="grid2">
          <div className="panel"><div className="panel-bd stack">
            <KeyWarning meta={meta} provider={(M.music[mu.model] || {}).provider} onKeys={() => go("keys")} />
            <Field label="Music prompt"><textarea rows={4} value={mu.prompt} onChange={(e) => setMu({ ...mu, prompt: e.target.value })} /></Field>
            <div className="grid2">
              <Field label="Model"><Select value={mu.model} onChange={(v) => setMu({ ...mu, model: v })} options={Object.entries(M.music).map(([k, m]) => [k, m.label])} /></Field>
              <Field label="Length (s)" hint={mu.model === "fal-stable-audio" ? "Stable Audio caps at 47s" : null}><Num value={mu.seconds} step={5} min={5} max={180} onChange={(v) => setMu({ ...mu, seconds: v || 30 })} /></Field>
            </div>
            <button className="btn primary" disabled={!mu.prompt.trim()} onClick={() => run(api(`/projects/${project.id}/generate/music`, { method: "POST", body: mu }))}><Icon name="music" size={14} />Compose</button>
            {cur("music").map((j) => <JobBar key={j.id} job={j} />)}
          </div></div>
          <Recent kind="audio" />
        </div>
      )}
    </div>
  );
}

const MOTION_STARTER = `<!DOCTYPE html>
<html><head><style>
  html,body{margin:0;width:100%;height:100%;background:#0b0b10;overflow:hidden;font-family:Inter,Helvetica,Arial,sans-serif}
  .wrap{position:absolute;inset:0;display:grid;place-items:center}
  h1{color:#f5f2ea;font-size:9vw;letter-spacing:.02em;margin:0;opacity:0;animation:rise 1.2s cubic-bezier(.2,.7,.2,1) .3s forwards}
  .bar{position:absolute;left:50%;top:62%;height:.5vw;width:0;background:#e0a84a;transform:translateX(-50%);animation:grow 1s ease-out 1s forwards}
  @keyframes rise{from{opacity:0;transform:translateY(4vw)}to{opacity:1;transform:none}}
  @keyframes grow{to{width:30vw}}
</style></head><body><div class="wrap"><h1>YOUR TITLE</h1></div><div class="bar"></div></body></html>`;

function MotionTab({ ctx, source }) {
  const { project, run, jobs, startCrew, toast } = ctx;
  const [brief, setBrief] = useState({ kind: "title_card", brief: "", duration: 4, add_to_timeline: true });
  const [spec, setSpec] = useState({ kind: "custom", title: "", html: MOTION_STARTER, duration: 4 });
  const [name, setName] = useState("");
  const [addTl, setAddTl] = useState(true);
  const [pv, setPv] = useState(null);
  const [busy, setBusy] = useState(false);
  const motions = project.assets.filter((a) => a.source === "motion");
  useEffect(() => {
    if (!source) return;
    api(`/projects/${project.id}/assets/${source}/motion`).then((m) => { setSpec({ kind: m.kind, title: m.title, html: m.html, duration: m.duration }); setName((assetById(project, source) || {}).name || ""); }).catch((e) => toast(e.message, "err"));
  }, [source]);
  const preview = async () => {
    setBusy(true);
    try { setPv(await api(`/projects/${project.id}/motion/preview`, { method: "POST", body: { spec } })); }
    catch (e) { toast(e.message, "err"); } finally { setBusy(false); }
  };
  const load = async (a) => { const m = await api(`/projects/${project.id}/assets/${a.id}/motion`); setSpec({ kind: m.kind, title: m.title, html: m.html, duration: m.duration }); setName(a.name); setPv(null); };
  return (
    <div className="stack" style={{ gap: 16 }}>
      <div className="panel"><div className="panel-hd"><Icon name="users" size={14} /><span className="t">Ask the motion designer (agent + critic)</span></div>
        <div className="panel-bd row" style={{ alignItems: "flex-start" }}>
          <Select style={{ width: 150, flex: "none" }} value={brief.kind} onChange={(v) => setBrief({ ...brief, kind: v })} options={["title_card", "lower_third", "kinetic_text", "stat", "logo_reveal", "end_card", "map", "custom"]} />
          <input type="text" style={{ flex: 1 }} value={brief.brief} onChange={(e) => setBrief({ ...brief, brief: e.target.value })} placeholder="e.g. Title card: 'HIDDEN ROUTES' with a slow gold line drawing across the screen" />
          <Num value={brief.duration} step={0.5} onChange={(v) => setBrief({ ...brief, duration: v || 4 })} style={{ width: 64 }} />
          <button className="btn primary" disabled={!brief.brief.trim()} onClick={() => startCrew("motion_graphics", "", { motion: [brief] })}><Icon name="sparkles" size={13} />Design it</button>
        </div>
      </div>
      <div className="grid2">
        <div className="panel"><div className="panel-hd"><Icon name="type" size={14} /><span className="t">HTML motion graphic</span>
          <span className="hint" style={{ marginLeft: 8 }}>CSS animations / WAAPI, or window.__seek(t). Use asset:&lt;id&gt; for bin media.</span></div>
          <div className="panel-bd stack">
            <div className="grid3">
              <Field label="Name"><input type="text" value={name} onChange={(e) => setName(e.target.value)} placeholder="title_card" /></Field>
              <Field label="Kind"><Select value={spec.kind} onChange={(v) => setSpec({ ...spec, kind: v })} options={["title_card", "lower_third", "kinetic_text", "stat", "logo_reveal", "end_card", "transition", "map", "custom"]} /></Field>
              <Field label="Duration (s)"><Num value={spec.duration} step={0.5} onChange={(v) => setSpec({ ...spec, duration: v || 4 })} /></Field>
            </div>
            <textarea className="mono code" rows={18} value={spec.html} onChange={(e) => setSpec({ ...spec, html: e.target.value })} spellCheck={false} />
            <div className="row">
              <button className="btn" onClick={preview} disabled={busy}>{busy ? <div className="spinner" /> : <Icon name="eye" size={13} />}Preview frames</button>
              <label className="row hint"><input type="checkbox" checked={addTl} onChange={(e) => setAddTl(e.target.checked)} />Add to timeline</label>
              <button className="btn primary" onClick={() => run(api(`/projects/${project.id}/motion`, { method: "POST", body: { spec, name, add_to_timeline: addTl } }))}><Icon name="film" size={13} />Render to clip</button>
            </div>
            {jobs.filter((j) => j.kind === "motion").slice(0, 3).map((j) => <JobBar key={j.id} job={j} />)}
          </div>
        </div>
        <div className="stack">
          {pv && <div className="panel"><div className="panel-hd"><Icon name="eye" size={14} /><span className="t">Preview</span></div>
            <div className="panel-bd stack">
              <img src={mediaUrl(project.id, pv.sheet) + "?t=" + Date.now()} style={{ width: "100%", borderRadius: 6 }} />
              {pv.console_errors.length > 0 && <div className="note err mono">{pv.console_errors.join("\n")}</div>}
            </div></div>}
          {motions.length > 0 && <div className="panel"><div className="panel-hd"><Icon name="list" size={14} /><span className="t">Motion graphics in the bin</span></div>
            <div className="panel-bd bin-grid">
              {motions.slice().reverse().map((a) => (
                <div key={a.id} className="acard" title="Load its HTML into the editor" onClick={() => load(a)} draggable onDragStart={(e) => e.dataTransfer.setData("text/asset", a.id)}>
                  <AssetThumb project={project} asset={a} /><span className="kind">motion</span>
                  {a.duration ? <span className="dur">{a.duration.toFixed(1)}s</span> : null}
                  <div className="cap"><span className="ellip">{a.name}</span></div>
                </div>
              ))}
            </div></div>}
        </div>
      </div>
    </div>
  );
}

Object.assign(window, { CreatePage, MotionTab });
