// home.jsx — project library + new-project wizard.

function HomePage({ meta, openProject, toast }) {
  const [list, setList] = useState(null);
  const [name, setName] = useState("");
  const [template, setTemplate] = useState("trailer");
  const [aspect, setAspect] = useState("16:9");
  const [busy, setBusy] = useState(false);

  const load = () => api("/projects").then(setList).catch((e) => toast(e.message, "err"));
  useEffect(() => { load(); }, []);

  const create = async () => {
    setBusy(true);
    try {
      const p = await api("/projects", { method: "POST", body: { name: name || meta.templates[template].label + " video", template, aspect } });
      openProject(p.id, "story");
    } catch (e) { toast(e.message, "err"); }
    setBusy(false);
  };
  const remove = async (p, e) => {
    e.stopPropagation();
    if (!confirm(`Delete "${p.name}" and all its media? This cannot be undone.`)) return;
    await api(`/projects/${p.id}`, { method: "DELETE" }); load();
  };
  const dup = async (p, e) => { e.stopPropagation(); await api(`/projects/${p.id}/duplicate`, { method: "POST" }); load(); };

  const missing = (meta.providers || []).filter((p) => !p.configured);

  return (
    <div className="pagew stack" style={{ gap: 22 }}>
      <div>
        <div style={{ fontSize: 22, fontWeight: 700, letterSpacing: "-0.02em" }}>Montage Studio</div>
        <div className="sec-sub" style={{ marginTop: 4, maxWidth: 720 }}>
          Bring images, screen recordings, voice, a script and a style — generate what's missing with image, video, voice and music models —
          and let a frontier model (Claude Fable) cut the montage. Fine-tune on the timeline, then render with ffmpeg.
        </div>
      </div>

      {missing.length > 0 && (
        <div className="banner info">
          <Icon name="key" size={15} />
          <span className="grow">Not configured yet: {missing.map((m) => m.label).join(", ")}. Add keys in <b>Keys</b> (rail, bottom left).</span>
        </div>
      )}

      <div className="panel">
        <div className="panel-hd"><Icon name="plus" size={15} /><span className="t">New project</span></div>
        <div className="panel-bd stack">
          <div className="cards">
            {Object.entries(meta.templates).map(([k, t]) => {
              const st = meta.style_presets[t.style] || {};
              return (
                <div key={k} className={"pcard " + (template === k ? "on" : "")} onClick={() => setTemplate(k)}>
                  <div className="between"><b style={{ fontSize: 13 }}>{t.label}</b><span className="badge neutral">{t.target_duration}s</span></div>
                  <div className="hint" style={{ margin: "6px 0 10px", minHeight: 30 }}>{t.desc}</div>
                  <div className="between">
                    <div className="swatches">{(st.palette || []).map((c) => <span key={c} className="swatch" style={{ background: c }} />)}</div>
                    <span className="mono" style={{ fontSize: 10, color: "var(--tx-dim)" }}>{t.style}</span>
                  </div>
                </div>
              );
            })}
          </div>
          <div className="row" style={{ alignItems: "flex-end" }}>
            <Field label="Project name" style={{ flex: 1 }}>
              <input type="text" value={name} placeholder={meta.templates[template].label + " video"} onChange={(e) => setName(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && create()} />
            </Field>
            <Field label="Canvas">
              <div className="pill-toggle">
                {meta.enums.aspects.map((a) => <button key={a} className={aspect === a ? "on" : ""} onClick={() => setAspect(a)}>{a}</button>)}
              </div>
            </Field>
            <button className="btn primary big" disabled={busy} onClick={create}><Icon name="sparkles" size={15} />Create</button>
          </div>
        </div>
      </div>

      <div>
        <div className="between" style={{ marginBottom: 10 }}>
          <div className="sec-title">Projects</div>
          <span className="lbl">{list ? list.length : "…"}</span>
        </div>
        {list && list.length === 0 && <div className="empty panel">No projects yet — pick a template above.</div>}
        <div className="cards">
          {(list || []).map((p) => (
            <div key={p.id} className="pcard" onClick={() => openProject(p.id, "edit")}>
              <div className="between"><b className="ellip" style={{ fontSize: 13 }}>{p.name}</b><span className="badge neutral">{p.aspect}</span></div>
              <div className="hint" style={{ margin: "6px 0 10px" }}>{p.assets} assets · {p.clips} clips · {(p.updated_at || "").replace("T", " ")}</div>
              <div className="row">
                <button className="btn sm" onClick={(e) => { e.stopPropagation(); openProject(p.id, "story"); }}>Story</button>
                <button className="btn sm" onClick={(e) => { e.stopPropagation(); openProject(p.id, "edit"); }}>Edit</button>
                <span className="grow" />
                <button className="btn sm ghost" title="Duplicate" onClick={(e) => dup(p, e)}><Icon name="copy" size={13} /></button>
                <button className="btn sm ghost" title="Delete" onClick={(e) => remove(p, e)}><Icon name="trash" size={13} /></button>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

// ── API keys + project settings ─────────────────────────────────────────────
function KeysPage({ meta, setMeta, ctx, toast }) {
  const [vals, setVals] = useState({});
  const [voices, setVoices] = useState([]);
  const project = ctx && ctx.project;

  const save = async (id, clear) => {
    try {
      const providers = await api("/keys", { method: "POST", body: { provider: id, key: clear ? null : vals[id] } });
      setMeta({ ...meta, providers }); setVals({ ...vals, [id]: "" });
      toast(clear ? "Key removed" : "Key saved");
    } catch (e) { toast(e.message, "err"); }
  };
  useEffect(() => {
    if (!project) return;
    api(`/voices/${project.settings.voice_provider}`).then(setVoices).catch(() => setVoices([]));
  }, [project && project.settings.voice_provider]);

  const st = project && project.settings;
  const setS = (k, v) => ctx.patch({ settings: { ...st, [k]: v } });
  const llmOpts = Object.entries(meta.llm_models).map(([k, m]) => [k, m.label]);

  return (
    <div className="pagew stack" style={{ gap: 18 }}>
      <div className="panel">
        <div className="panel-hd"><Icon name="key" size={15} /><span className="t">API keys</span>
          <span className="hint" style={{ marginLeft: "auto" }}>Stored server-side in studio_data/keys.json (git-ignored). Environment variables are used as fallback.</span></div>
        <table className="tbl">
          <tbody>
            {meta.providers.map((p) => (
              <tr key={p.id}>
                <td style={{ width: 200 }}>
                  <div style={{ fontWeight: 600, color: "var(--tx-hi)" }}>{p.label}</div>
                  <a href={p.url} target="_blank" rel="noreferrer" style={{ fontSize: 11 }}>get a key ↗</a>
                </td>
                <td className="hint" style={{ width: 280 }}>{p.used_for}<div className="mono" style={{ marginTop: 2 }}>{p.env.join(" / ")}</div></td>
                <td style={{ width: 150 }}>
                  {p.configured
                    ? <span className="badge ok"><Icon name="check" size={11} />{p.source} {p.hint}</span>
                    : <span className="badge warn">not set</span>}
                </td>
                <td>
                  <div className="row">
                    <input type="password" placeholder="paste key…" value={vals[p.id] || ""} onChange={(e) => setVals({ ...vals, [p.id]: e.target.value })} />
                    <button className="btn sm primary" disabled={!vals[p.id]} onClick={() => save(p.id)}>Save</button>
                    {p.source === "studio" && <button className="btn sm ghost" onClick={() => save(p.id, true)}>Clear</button>}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {st && (
        <div className="panel">
          <div className="panel-hd"><Icon name="settings" size={15} /><span className="t">Project settings · {project.name}</span></div>
          <div className="panel-bd grid3">
            <Field label="Canvas"><Select value={st.aspect} onChange={(v) => setS("aspect", v)} options={meta.enums.aspects} /></Field>
            <Field label="Frame rate"><Select value={String(st.fps)} onChange={(v) => setS("fps", Number(v))} options={["24", "25", "30", "60"]} /></Field>
            <Field label="Voice provider">
              <Select value={st.voice_provider} onChange={(v) => ctx.patch({ settings: { ...st, voice_provider: v, voice_id: "" } })}
                options={Object.entries(meta.models.voice).map(([k, v]) => [k, v.label])} />
            </Field>
            <Field label="Voice" hint={voices.length ? null : "Default voice (add the provider key to list voices)"}>
              <Select value={st.voice_id} onChange={(v) => setS("voice_id", v)}
                options={[["", "Default"], ...voices.map((v) => [v.id, v.name + (v.language ? " · " + v.language : "") + (v.description ? " — " + v.description.slice(0, 50) : "")])]} />
            </Field>
            <Field label="Voice speed" hint={st.voice_provider === "gradium" ? "Gradium padding bonus: −4 slower … +4 faster" : "OpenAI / ElevenLabs: 0 = normal"}>
              <Num value={st.voice_speed} step={0.5} onChange={(v) => setS("voice_speed", v || 0)} />
            </Field>
            <Field label="Director model (montage)" hint="Fable 5.2 is the most capable; it can take a few minutes per cut.">
              <Select value={st.director_model} onChange={(v) => setS("director_model", v)} options={llmOpts} />
            </Field>
            <Field label="Director effort"><Select value={st.director_effort} onChange={(v) => setS("director_effort", v)} options={["low", "medium", "high", "xhigh", "max"]} /></Field>
            <Field label="Assistant model (script, descriptions, analysts, motion)"><Select value={st.assistant_model} onChange={(v) => setS("assistant_model", v)} options={llmOpts} /></Field>
            <Field label="Critic model (crew reviewer)" hint="Use a different model from the maker for a more independent review."><Select value={st.critic_model} onChange={(v) => setS("critic_model", v)} options={llmOpts} /></Field>
            <Field label="Critic rounds (max)"><Num value={st.critic_rounds} step={1} onChange={(v) => setS("critic_rounds", Math.max(0, Math.min(5, v || 0)))} /></Field>
            <Field label="Critic approves at score ≥"><Num value={st.critic_threshold} step={1} onChange={(v) => setS("critic_threshold", Math.max(1, Math.min(10, v || 8)))} /></Field>
          </div>
        </div>
      )}
    </div>
  );
}

Object.assign(window, { HomePage, KeysPage });
