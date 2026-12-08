// story.jsx — project context (linked folder), brief, style kit, script (AI script writer + per-section voice-over).

function ContextTab({ ctx }) {
  const { project, patch, startCrew, toast } = ctx;
  const c = project.context || {};
  const [folders, setFolders] = useState(null);
  const [files, setFiles] = useState(null);
  const [open, setOpen] = useState(null);
  const setC = (k, v) => patch({ context: { ...c, [k]: v } });
  const lines = (arr) => (arr || []).join("\n");
  const unlines = (t) => t.split("\n").map((x) => x.trim()).filter(Boolean);
  useEffect(() => { api("/context").then((r) => setFolders(r.folders)).catch(() => setFolders([])); }, []);
  useEffect(() => {
    if (!folders || !folders.length) return;
    api(`/context/files?folder=${encodeURIComponent(c.folder || "")}`).then(setFiles).catch((e) => { setFiles(null); toast(e.message, "err"); });
  }, [folders, c.folder]);
  const peek = async (f) => {
    if (open && open.path === f.path) return setOpen(null);
    try { setOpen(await api(`/context/file?folder=${encodeURIComponent(c.folder || "")}&path=${encodeURIComponent(f.path)}`)); } catch (e) { toast(e.message, "err"); }
  };
  return (
    <div className="grid2">
      <div className="panel"><div className="panel-hd"><Icon name="folder" size={14} /><span className="t">Linked project folder</span></div>
        <div className="panel-bd stack">
          {folders === null ? <div className="spinner" /> : !folders.length ? (
            <div className="hint">Mount the folder of the project you're making the video about as <code>CONTEXT_DIR</code> (docker: <code>./context</code>, read-only). Its docs, notes and READMEs show up here.</div>
          ) : <>
            <Field label="Folder"><Select value={c.folder || ""} onChange={(v) => setC("folder", v)} options={folders.map((f) => [f, f || "(whole context folder)"])} /></Field>
            <button className="btn primary" onClick={() => startCrew("understand_context", "")}><Icon name="users" size={13} />Understand the project (context analyst)</button>
            <div className="hint">The analyst reads these files, writes the description on the right and fills empty brief fields. Your edits are kept until you run it again.</div>
            {files && <div className="intake-list">
              {files.files.map((f) => (
                <div key={f.path}>
                  <div className="intake-row" onClick={() => peek(f)} style={{ cursor: "pointer" }}>
                    <Icon name="doc" size={13} /><span className="ellip grow">{f.path}</span>
                    <span className="hint">{(f.size / 1024).toFixed(0)} KB</span>
                    {(c.sources || []).includes(f.path) && <span className="badge ok">used</span>}
                  </div>
                  {open && open.path === f.path && <pre className="digest">{(open.text || open.content || "").slice(0, 6000)}</pre>}
                </div>
              ))}
              {files.media.length > 0 && <div className="hint">{files.media.length} media files — copy the ones to use into intake/ so they can be analysed and cut.</div>}
              {files.truncated && <div className="hint">List truncated.</div>}
            </div>}
          </>}
        </div>
      </div>
      <div className="panel"><div className="panel-hd"><Icon name="brain" size={14} /><span className="t">What the project is</span>
        {c.updated_at && <span className="hint" style={{ marginLeft: "auto" }}>updated {c.updated_at.replace("T", " ").slice(0, 16)}</span>}</div>
        <div className="panel-bd stack">
          <Field label="Description"><textarea rows={5} value={c.description || ""} onChange={(e) => setC("description", e.target.value)} placeholder="Run the context analyst, or write it yourself." /></Field>
          <Field label="What's done so far"><textarea rows={4} value={c.done_so_far || ""} onChange={(e) => setC("done_so_far", e.target.value)} /></Field>
          <Field label="Key facts (one per line)"><textarea rows={4} value={lines(c.key_facts)} onChange={(e) => setC("key_facts", unlines(e.target.value))} /></Field>
          <div className="grid2">
            <Field label="Audience"><input type="text" value={c.audience || ""} onChange={(e) => setC("audience", e.target.value)} /></Field>
            <Field label="Tone"><input type="text" value={c.tone || ""} onChange={(e) => setC("tone", e.target.value)} /></Field>
          </div>
          <Field label="Open questions (one per line)"><textarea rows={3} value={lines(c.open_questions)} onChange={(e) => setC("open_questions", unlines(e.target.value))} /></Field>
        </div>
      </div>
    </div>
  );
}

function StoryPage({ ctx }) {
  const { project, meta, patch, run, jobs, go } = ctx;
  const [tab, setTab] = useState(project.context && project.context.description ? "brief" : "context");
  const [instr, setInstr] = useState("");
  const [jobId, setJobId] = useState(null);
  const job = jobs.find((j) => j.id === jobId);
  const b = project.brief, s = project.style, sc = project.script;

  const setB = (k, v) => patch({ brief: { ...b, [k]: v } });
  const setSt = (k, v) => patch({ style: { ...s, [k]: v } });
  const setSc = (next) => patch({ script: next });
  const setSec = (i, k, v) => setSc({ ...sc, sections: sc.sections.map((x, j) => (j === i ? { ...x, [k]: v } : x)) });

  const write = async () => {
    const j = await run(api(`/projects/${project.id}/script`, { method: "POST", body: { instruction: instr } }));
    if (j) setJobId(j.id);
  };
  const applyScript = (withStyle) => {
    const r = job.result;
    const next = { ...r.script, sections: r.script.sections.map((x) => ({ ...x, id: x.id || uid("sec") })) };
    const fields = { script: next };
    if (withStyle && r.style && Object.keys(r.style).length) {
      fields.style = { ...s, ...Object.fromEntries(Object.entries(r.style).filter(([, v]) => v && (!Array.isArray(v) || v.length))) };
    }
    patch(fields); setJobId(null); setTab("script");
  };

  const voice = (sec) => run(api(`/projects/${project.id}/generate/voice`, {
    method: "POST", body: { text: sec.voiceover, section_id: sec.id, direction: `Tone: ${s.mood}. Pace: ${s.pacing}.` },
  }));
  const voiceAll = () => sc.sections.filter((x) => x.voiceover.trim()).forEach(voice);

  const words = sc.sections.reduce((a, x) => a + (x.voiceover.trim() ? x.voiceover.trim().split(/\s+/).length : 0), 0);
  const plannedDur = sc.sections.reduce((a, x) => a + (Number(x.duration) || 0), 0);

  return (
    <div className="pagew stack" style={{ gap: 16 }}>
      <div className="tabs">
        {[["context", "Project context", "folder"], ["brief", "Brief", "doc"], ["style", "Style kit", "palette"], ["script", "Script & voice-over", "mic"]].map(([k, l, ic]) => (
          <div key={k} className={"tab " + (tab === k ? "on" : "")} onClick={() => setTab(k)}><Icon name={ic} size={14} />{l}</div>
        ))}
        <span className="grow" />
      </div>

      {tab === "context" && <ContextTab ctx={ctx} />}

      {tab === "brief" && (
        <div className="grid2">
          <div className="panel"><div className="panel-bd stack">
            <Field label="Template"><Select value={b.template} onChange={(v) => setB("template", v)} options={Object.entries(meta.templates).map(([k, t]) => [k, t.label])} /></Field>
            <Field label="Product / project name"><input type="text" value={b.product} onChange={(e) => setB("product", e.target.value)} placeholder="e.g. Lumen — AI tutor for dyslexic kids" /></Field>
            <Field label="Problem"><textarea rows={3} value={b.problem} onChange={(e) => setB("problem", e.target.value)} /></Field>
            <Field label="Solution"><textarea rows={3} value={b.solution} onChange={(e) => setB("solution", e.target.value)} /></Field>
          </div></div>
          <div className="panel"><div className="panel-bd stack">
            <Field label="Audience"><input type="text" value={b.audience} onChange={(e) => setB("audience", e.target.value)} /></Field>
            <Field label="Key points / proof (features, metrics, tech stack, demo moments)"><textarea rows={4} value={b.key_points} onChange={(e) => setB("key_points", e.target.value)} /></Field>
            <Field label="Call to action"><input type="text" value={b.call_to_action} onChange={(e) => setB("call_to_action", e.target.value)} placeholder="Vote for us · Try it at …" /></Field>
            <div className="grid2">
              <Field label="Target duration (s)"><Num value={b.target_duration} step={5} onChange={(v) => setB("target_duration", v || 60)} /></Field>
            </div>
            <Field label="Extra notes for the writer & director"><textarea rows={2} value={b.extra} onChange={(e) => setB("extra", e.target.value)} /></Field>
          </div></div>
        </div>
      )}

      {tab === "style" && (
        <div className="stack">
          <div className="cards">
            {Object.entries(meta.style_presets).map(([k, p]) => (
              <div key={k} className={"pcard " + (s.preset === k ? "on" : "")} onClick={() => patch({ style: { ...s, preset: k, ...p } })}>
                <div className="between"><b style={{ fontSize: 12.5 }}>{k}</b><div className="swatches">{p.palette.map((c) => <span key={c} className="swatch" style={{ background: c }} />)}</div></div>
                <div className="hint" style={{ marginTop: 6 }}>{p.mood} · {p.pacing}</div>
              </div>
            ))}
          </div>
          <div className="grid2">
            <div className="panel"><div className="panel-bd stack">
              <Field label="Mood"><input type="text" value={s.mood} onChange={(e) => setSt("mood", e.target.value)} /></Field>
              <Field label="Palette (background · accent · text · secondary)">
                <div className="row">
                  {s.palette.map((c, i) => <input key={i} type="color" value={c} onChange={(e) => setSt("palette", s.palette.map((x, j) => (j === i ? e.target.value : x)))} />)}
                  <button className="btn sm ghost" onClick={() => setSt("palette", [...s.palette, "#888888"])}><Icon name="plus" size={12} /></button>
                  {s.palette.length > 2 && <button className="btn sm ghost" onClick={() => setSt("palette", s.palette.slice(0, -1))}><Icon name="x" size={12} /></button>}
                </div>
              </Field>
              <div className="grid2">
                <Field label="Default colour grade"><Select value={s.grade} onChange={(v) => setSt("grade", v)} options={meta.enums.grades} /></Field>
                <Field label="Pacing"><Select value={s.pacing} onChange={(v) => setSt("pacing", v)} options={["slow", "medium", "fast"]} /></Field>
              </div>
            </div></div>
            <div className="panel"><div className="panel-bd stack">
              <Field label="Motion language" hint="How the director should move: camera moves, transitions, title animation."><textarea rows={2} value={s.motion_language} onChange={(e) => setSt("motion_language", e.target.value)} /></Field>
              <Field label="Visual prompt suffix" hint="Appended to every image/video generation so generated assets share a look."><textarea rows={2} value={s.visual_prompt} onChange={(e) => setSt("visual_prompt", e.target.value)} /></Field>
              <Field label="Negative prompt"><input type="text" value={s.negative_prompt} onChange={(e) => setSt("negative_prompt", e.target.value)} /></Field>
              <Field label="Notes"><textarea rows={2} value={s.notes} onChange={(e) => setSt("notes", e.target.value)} placeholder="Brand rules, fonts, do / don't…" /></Field>
            </div></div>
          </div>
        </div>
      )}

      {tab === "script" && (
        <div className="stack">
          <div className="panel">
            <div className="panel-hd"><Icon name="brain" size={15} /><span className="t">AI script writer</span>
              <span className="hint" style={{ marginLeft: "auto" }}>{meta.llm_models[project.settings.assistant_model]?.label || project.settings.assistant_model} · reads brief, style and the asset bin (with vision)</span></div>
            <div className="panel-bd stack">
              <KeyWarning meta={meta} provider={meta.llm_models[project.settings.assistant_model]?.provider || "anthropic"} onKeys={() => go("keys")} />
              <div className="row" style={{ alignItems: "flex-start" }}>
                <textarea rows={2} style={{ flex: 1 }} value={instr} onChange={(e) => setInstr(e.target.value)}
                  placeholder={sc.sections.some((x) => x.voiceover) ? "e.g. tighten to 60s, make the hook a question, add a stat about…" : "Optional direction — or just press Write"} />
                <button className="btn primary" onClick={write} disabled={job && job.status === "running"}><Icon name="sparkles" size={14} />{sc.sections.some((x) => x.voiceover) ? "Rewrite" : "Write script"}</button>
                <button className="btn" onClick={() => ctx.startCrew("write_script", instr)} title="Scriptwriter drafts, critic reviews, writer revises — saved straight into the script, with a checkpoint before"><Icon name="users" size={14} />Write with crew</button>
              </div>
              {job && <JobBar job={job} />}
              {job && job.status === "done" && job.result && (
                <div className="stack" style={{ gap: 8 }}>
                  <div className="note"><b>{job.result.script.title}</b> — {job.result.script.logline}<br />{job.result.script.sections.length} sections · {job.result.script.asset_requests.length} asset requests</div>
                  <div className="row">
                    <button className="btn primary sm" onClick={() => applyScript(true)}><Icon name="check" size={13} />Apply script + style tweaks</button>
                    <button className="btn sm" onClick={() => applyScript(false)}>Apply script only</button>
                    <button className="btn sm ghost" onClick={() => setJobId(null)}>Discard</button>
                  </div>
                </div>
              )}
            </div>
          </div>

          <div className="between">
            <div className="row">
              <input type="text" className="ws-title" style={{ width: 360, fontSize: 15 }} value={sc.title} placeholder="Script title" onChange={(e) => setSc({ ...sc, title: e.target.value })} />
            </div>
            <div className="row">
              <span className="hint">{words} words ≈ {(words / 2.5).toFixed(0)}s spoken · planned {plannedDur.toFixed(0)}s / target {b.target_duration}s</span>
              <button className="btn sm" onClick={voiceAll} disabled={!words}><Icon name="mic" size={13} />Voice all sections</button>
            </div>
          </div>
          <KeyWarning meta={meta} provider={project.settings.voice_provider} onKeys={() => go("keys")} />

          {sc.sections.map((x, i) => {
            const vo = assetById(project, x.voice_asset_id);
            return (
              <div className="sec" key={x.id}>
                <div className="stack" style={{ gap: 6, alignItems: "center" }}>
                  <span className="sec-n">{i + 1}</span>
                  <button className="btn sm ghost" title="Move up" disabled={i === 0} onClick={() => { const a = [...sc.sections]; [a[i - 1], a[i]] = [a[i], a[i - 1]]; setSc({ ...sc, sections: a }); }}><Icon name="chevD" size={12} style={{ transform: "rotate(180deg)" }} /></button>
                  <button className="btn sm ghost" title="Delete" onClick={() => setSc({ ...sc, sections: sc.sections.filter((_, j) => j !== i) })}><Icon name="trash" size={12} /></button>
                </div>
                <div className="stack" style={{ gap: 8 }}>
                  <div className="row">
                    <input type="text" value={x.title} onChange={(e) => setSec(i, "title", e.target.value)} style={{ fontWeight: 600, maxWidth: 260 }} />
                    <span className="lbl2">sec</span><Num value={x.duration} step={0.5} onChange={(v) => setSec(i, "duration", v || 1)} style={{ width: 70 }} />
                    <span className="grow" />
                    {vo && <audio controls src={mediaUrl(project.id, vo.path)} style={{ height: 30 }} />}
                    <button className="btn sm" disabled={!x.voiceover.trim()} onClick={() => voice(x)}><Icon name="mic" size={13} />{vo ? "Re-voice" : "Voice"}</button>
                  </div>
                  <div className="grid2">
                    <Field label="Voice-over"><textarea rows={3} value={x.voiceover} onChange={(e) => setSec(i, "voiceover", e.target.value)} /></Field>
                    <div className="stack" style={{ gap: 8 }}>
                      <Field label="On-screen text"><input type="text" value={x.on_screen_text} onChange={(e) => setSec(i, "on_screen_text", e.target.value)} /></Field>
                      <Field label="Visual"><input type="text" value={x.visual} onChange={(e) => setSec(i, "visual", e.target.value)} /></Field>
                    </div>
                  </div>
                </div>
              </div>
            );
          })}
          <button className="btn" onClick={() => setSc({ ...sc, sections: [...sc.sections, { id: uid("sec"), title: "New section", voiceover: "", on_screen_text: "", visual: "", duration: 6, voice_asset_id: null }] })}>
            <Icon name="plus" size={14} />Add section
          </button>

          {sc.asset_requests && sc.asset_requests.length > 0 && (
            <div className="panel">
              <div className="panel-hd"><Icon name="sparkles" size={15} /><span className="t">Assets the writer asked for</span>
                <button className="btn sm" style={{ marginLeft: "auto" }} onClick={() => go("create", { requests: sc.asset_requests })}>Open in Create</button></div>
              <table className="tbl"><tbody>
                {sc.asset_requests.map((r, i) => (
                  <tr key={i}>
                    <td style={{ width: 70 }}><span className="badge neutral">{r.kind}</span></td>
                    <td>{r.prompt}<div className="hint">{r.purpose}</div></td>
                    <td style={{ width: 120 }}><button className="btn sm" onClick={() => go("create", { request: r })}><Icon name="wand" size={12} />Generate…</button></td>
                  </tr>
                ))}
              </tbody></table>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

Object.assign(window, { StoryPage, ContextTab });
