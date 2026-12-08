// crew.jsx — multi-agent crew: start workflows, follow the live event feed, critiques, undo a run.

Object.assign(ICONS, {
  users: "M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8z M2 21v-1a6 6 0 0 1 12 0v1 M16 3.1a4 4 0 0 1 0 7.8 M22 21v-1a6 6 0 0 0-4-5.6",
  history: "M3 12a9 9 0 1 0 3-6.7 M3 4v4h4 M12 7v5l3 2",
  stop: "M6 6h12v12H6z",
  flag: "M5 21V4 M5 4h11l-2 4 2 4H5",
});

const ROLE_LABEL = {
  context_analyst: "Context analyst", asset_analyst: "Asset analyst", scriptwriter: "Scriptwriter",
  director: "Director", motion_designer: "Motion designer", critic: "Critic",
};
const RUN_BADGE = { queued: "neutral", running: "run", completed: "ok", failed: "bad", cancelled: "neutral" };
const MOTION_KINDS = ["title_card", "lower_third", "kinetic_text", "stat", "logo_reveal", "end_card", "custom"];

function useRun(rid, onFinish) {
  const [run, setRun] = useState(null);
  const evs = useRef([]);
  const last = useRef(0);
  const [, bump] = useState(0);
  useEffect(() => {
    if (!rid) return;
    evs.current = []; last.current = 0; setRun(null);
    let alive = true, timer = null, wasRunning = false;
    const tick = async () => {
      try {
        const r = await api(`/agents/runs/${rid}?after=${last.current}`);
        if (!alive) return;
        if (r.events.length) { evs.current = evs.current.concat(r.events); last.current = r.events[r.events.length - 1].id; bump((n) => n + 1); }
        setRun(r);
        const active = r.status === "running" || r.status === "queued";
        if (active) wasRunning = true;
        else if (wasRunning) { wasRunning = false; onFinish && onFinish(r); }
        timer = setTimeout(tick, active ? 1500 : 8000);
      } catch (e) { if (alive) timer = setTimeout(tick, 4000); }
    };
    tick();
    return () => { alive = false; clearTimeout(timer); };
  }, [rid]);
  return { run, events: evs.current };
}

function CritiqueCard({ c }) {
  return (
    <div className={"critique " + (c.verdict === "approve" ? "ok" : "")}>
      <div className="row"><b className="score">{c.score}/10</b><span className={"badge " + (c.verdict === "approve" ? "ok" : "warn")}>{c.verdict}</span></div>
      {c.strengths && c.strengths.length > 0 && <div><span className="lbl">strengths</span><ul>{c.strengths.map((x, i) => <li key={i}>{x}</li>)}</ul></div>}
      {c.issues && c.issues.length > 0 && <div><span className="lbl">issues</span><ul>{c.issues.map((x, i) => <li key={i}>{x}</li>)}</ul></div>}
      {c.directions && <div><span className="lbl">directions</span> {c.directions}</div>}
    </div>
  );
}

function EventFeed({ events }) {
  const box = useRef(null);
  const [verbose, setVerbose] = useState(false);
  useEffect(() => { if (box.current) box.current.scrollTop = box.current.scrollHeight; }, [events.length]);
  const shown = events.filter((e) => verbose || (e.level !== "debug" && e.kind !== "agent.tool"));
  return (
    <div className="stack" style={{ gap: 6 }}>
      <label className="row hint"><input type="checkbox" checked={verbose} onChange={(e) => setVerbose(e.target.checked)} />Show tool calls and usage</label>
      <div className="feed" ref={box}>
        {!shown.length && <div className="hint">Waiting for the crew…</div>}
        {shown.map((e) => {
          const kind = e.kind.replace(/^agent\./, "");
          const agent = (e.data && e.data.agent) || "";
          return (
            <div key={e.id} className={"ev ev-" + kind + " lv-" + e.level}>
              <span className="ts mono">{new Date(e.ts).toLocaleTimeString()}</span>
              {agent && <span className="who">{ROLE_LABEL[agent] || agent}</span>}
              <span className="kind">{kind.replace("_", " ")}</span>
              {kind === "critique" ? <CritiqueCard c={e.data} />
                : kind === "message" ? <div className="msg">{e.message}</div>
                : <span className="m">{e.message}</span>}
            </div>
          );
        })}
      </div>
    </div>
  );
}

function RunDetail({ ctx, rid, onDone }) {
  const { project, run: runJob, toast, refresh } = ctx;
  const { run, events } = useRun(rid, (r) => { refresh(); onDone && onDone(); toast(`Crew: ${r.status}${r.error ? " — " + r.error.slice(0, 120) : ""}`, r.status === "completed" ? "ok" : "err"); });
  if (!run) return <div className="panel"><div className="panel-bd"><div className="spinner" /></div></div>;
  const active = run.status === "running" || run.status === "queued";
  const cancel = () => api(`/agents/runs/${rid}/cancel`, { method: "POST" }).then(() => toast("Cancelling…")).catch((e) => toast(e.message, "err"));
  const undoRun = async () => {
    if (!run.checkpoint_id) return;
    if (!confirm("Restore the project to how it was before this run? A safety checkpoint of the current state is saved first.")) return;
    try { ctx.replaceProject(await api(`/projects/${project.id}/checkpoints/${run.checkpoint_id}/restore`, { method: "POST" })); toast("Restored to before the run"); }
    catch (e) { toast(e.message, "err"); }
  };
  const res = run.result;
  return (
    <div className="panel">
      <div className="panel-hd">
        <Icon name="users" size={14} /><span className="t">{(ctx.meta.workflows && ctx.meta.workflows[run.workflow] || {}).label || run.workflow}</span>
        <span className={"badge " + (RUN_BADGE[run.status] || "neutral")}>{run.status}{run.current_step ? " · " + run.current_step : ""}</span>
        {active && <div className="spinner" />}
        <span className="grow" />
        {active && <button className="btn sm" onClick={cancel}><Icon name="stop" size={12} />Cancel</button>}
        {!active && run.checkpoint_id && <button className="btn sm" onClick={undoRun} title="Restore the checkpoint taken before this run"><Icon name="undo" size={12} />Undo run</button>}
      </div>
      <div className="panel-bd stack">
        {run.instruction && <div className="note">“{run.instruction}”</div>}
        {run.error && <div className="note err">{run.error}</div>}
        {res && res.steps && res.steps.length > 0 && (
          <table className="tbl"><tbody>
            {res.steps.map((s, i) => (
              <tr key={i}>
                <td style={{ width: 150 }}><b>{s.step}</b><div className="hint">{ROLE_LABEL[s.agent] || s.agent}</div></td>
                <td style={{ width: 90 }}><span className={"badge " + (s.status === "completed" ? "ok" : s.status === "failed" ? "bad" : "neutral")}>{s.status}</span></td>
                <td style={{ width: 110 }} className="hint">{s.rounds} round{s.rounds > 1 ? "s" : ""}{s.score ? ` · ${s.score}/10` : ""}</td>
                <td>{s.summary}</td>
              </tr>
            ))}
          </tbody></table>
        )}
        {res && res.usage && Object.keys(res.usage).length > 0 && (
          <div className="hint mono">{res.usage.model_calls || 0} model calls · {(res.usage.input_tokens || 0).toLocaleString()} in ({(res.usage.cached_input_tokens || 0).toLocaleString()} cached) · {(res.usage.output_tokens || 0).toLocaleString()} out</div>
        )}
        <EventFeed events={events} />
      </div>
    </div>
  );
}

function MotionItems({ items, setItems }) {
  const set = (i, k, v) => setItems(items.map((x, j) => (j === i ? { ...x, [k]: v } : x)));
  return (
    <div className="stack" style={{ gap: 6 }}>
      {items.map((m, i) => (
        <div key={i} className="row" style={{ alignItems: "flex-start" }}>
          <Select style={{ width: 140, flex: "none" }} value={m.kind} onChange={(v) => set(i, "kind", v)} options={MOTION_KINDS} />
          <input type="text" style={{ flex: 1 }} value={m.brief} placeholder="What it says / does…" onChange={(e) => set(i, "brief", e.target.value)} />
          <Num value={m.duration} step={0.5} onChange={(v) => set(i, "duration", v || 4)} style={{ width: 64 }} />
          <label className="row hint" title="Add to timeline"><input type="checkbox" checked={m.add_to_timeline} onChange={(e) => set(i, "add_to_timeline", e.target.checked)} />tl</label>
          <button className="btn sm ghost" onClick={() => setItems(items.filter((_, j) => j !== i))}><Icon name="x" size={12} /></button>
        </div>
      ))}
      <button className="btn sm" onClick={() => setItems([...items, { kind: "title_card", brief: "", duration: 4, add_to_timeline: true }])}><Icon name="plus" size={12} />Add graphic</button>
      {!items.length && <div className="hint">Empty → the designer makes a title card and an end card from the brief.</div>}
    </div>
  );
}

function CrewPage({ ctx, params }) {
  const { project, meta, toast, go } = ctx;
  const flows = meta.workflows || {};
  const st = project.settings;
  const [wf, setWf] = useState((params && params.workflow) || "full_pipeline");
  const [instr, setInstr] = useState("");
  const [rounds, setRounds] = useState(st.critic_rounds || 2);
  const [threshold, setThreshold] = useState(st.critic_threshold || 8);
  const [models, setModels] = useState({});
  const [motion, setMotion] = useState([]);
  const [voice, setVoice] = useState(true);
  const [render, setRender] = useState(true);
  const [runs, setRuns] = useState([]);
  const [sel, setSel] = useState(params && params.run || null);
  const loadRuns = useCallback(() => api(`/projects/${project.id}/agents/runs`).then(setRuns).catch(() => {}), [project.id]);
  useEffect(() => { loadRuns(); }, [loadRuns]);

  const flow = flows[wf] || { agents: [] };
  const roleDefault = { context_analyst: st.assistant_model, asset_analyst: st.assistant_model, scriptwriter: st.assistant_model, motion_designer: st.assistant_model, director: st.director_model, critic: st.critic_model };
  const modelOpts = Object.entries(meta.llm_models).map(([k, m]) => [k, m.label + (meta.providers.find((p) => p.id === m.provider && p.configured) ? "" : " (no key)")]);
  const noBrain = !meta.providers.some((p) => (p.id === "anthropic" || p.id === "openai") && p.configured);

  const start = async () => {
    try {
      const body = { workflow: wf, instruction: instr, options: { rounds, threshold, models, motion, voice, render } };
      const r = await api(`/projects/${project.id}/agents/runs`, { method: "POST", body });
      toast(`${flow.label} started`); setSel(r.id); loadRuns();
    } catch (e) { toast(e.message, "err"); }
  };

  return (
    <div className="pagew stack" style={{ gap: 16 }}>
      {noBrain && <div className="note err"><Icon name="warn" size={13} /> The crew needs an Anthropic or OpenAI key. <a onClick={() => go("keys")}>Add keys</a></div>}
      <div className="cards">
        {Object.entries(flows).map(([k, f]) => (
          <div key={k} className={"pcard " + (wf === k ? "on" : "")} onClick={() => setWf(k)}>
            <b style={{ fontSize: 12.5 }}>{f.label}</b>
            <div className="hint" style={{ marginTop: 4 }}>{f.desc}</div>
            <div className="wrap" style={{ marginTop: 6 }}>{f.agents.map((a) => <span key={a} className="chip-tag">{ROLE_LABEL[a] || a}</span>)}</div>
          </div>
        ))}
      </div>

      <div className="grid2">
        <div className="panel"><div className="panel-hd"><Icon name="send" size={14} /><span className="t">Brief the crew: {flow.label}</span></div>
          <div className="panel-bd stack">
            <Field label="Instruction (optional)">
              <textarea rows={3} value={instr} onChange={(e) => setInstr(e.target.value)} placeholder="e.g. 45-second trailer, open on the strongest archive shot, end on the launch date…" />
            </Field>
            {flow.agents.includes("critic") && (
              <div className="grid2">
                <Field label="Max critic rounds"><Num value={rounds} step={1} onChange={(v) => setRounds(Math.max(0, Math.min(5, v || 0)))} /></Field>
                <Field label="Approve at score ≥"><Num value={threshold} step={1} onChange={(v) => setThreshold(Math.max(1, Math.min(10, v || 8)))} /></Field>
              </div>
            )}
            {(wf === "motion_graphics" || wf === "full_pipeline") && <Field label="Motion graphics"><MotionItems items={motion} setItems={setMotion} /></Field>}
            {wf === "full_pipeline" && (
              <div className="row">
                <label className="row hint"><input type="checkbox" checked={voice} onChange={(e) => setVoice(e.target.checked)} />Generate voice-over ({st.voice_provider})</label>
                <label className="row hint"><input type="checkbox" checked={render} onChange={(e) => setRender(e.target.checked)} />Draft render at the end</label>
              </div>
            )}
            <button className="btn primary" onClick={start} disabled={noBrain}><Icon name="play" size={13} />Run {flow.label}</button>
            <div className="hint">A checkpoint is saved before and after every run, so you can return to any step from History.</div>
          </div>
        </div>
        <div className="panel"><div className="panel-hd"><Icon name="brain" size={14} /><span className="t">Models per agent</span></div>
          <div className="panel-bd stack">
            {flow.agents.map((role) => (
              <Field key={role} label={ROLE_LABEL[role] || role}>
                <Select value={models[role] || roleDefault[role]} onChange={(v) => setModels({ ...models, [role]: v })} options={modelOpts} />
              </Field>
            ))}
            <div className="hint">Defaults come from Keys &amp; settings. A model without a key falls back to the other provider.</div>
          </div>
        </div>
      </div>

      <div className="crew-runs">
        <div className="panel"><div className="panel-hd"><Icon name="list" size={14} /><span className="t">Runs</span><span className="grow" /><button className="btn xs ghost" onClick={loadRuns}><Icon name="reset" size={12} /></button></div>
          <div className="panel-bd" style={{ padding: 0 }}>
            {!runs.length && <div className="hint" style={{ padding: 12 }}>No runs yet.</div>}
            {runs.map((r) => (
              <div key={r.id} className={"run-row " + (sel === r.id ? "on" : "")} onClick={() => setSel(r.id)}>
                <div className="between"><b>{(flows[r.workflow] || {}).label || r.workflow}</b><span className={"badge " + (RUN_BADGE[r.status] || "neutral")}>{r.status}</span></div>
                <div className="hint ellip">{new Date(r.created_at).toLocaleString()}{r.instruction ? " · " + r.instruction : ""}</div>
              </div>
            ))}
          </div>
        </div>
        {sel ? <RunDetail key={sel} ctx={ctx} rid={sel} onDone={loadRuns} /> : <div className="panel"><div className="panel-bd hint">Pick a run, or start one above.</div></div>}
      </div>
    </div>
  );
}

Object.assign(window, { CrewPage, CritiqueCard, EventFeed, ROLE_LABEL });
