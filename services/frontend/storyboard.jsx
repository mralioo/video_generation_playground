// storyboard.jsx — the pictures of the film in their order: move them, choose many, change them together.

const DATE = (a) => (a && ((a.meta && a.meta.taken_at) || "")) || "";
const ORDERS = [["date", "By the day they were taken"], ["name", "By name"], ["reverse", "The other way round"], ["shuffle", "Mixed"]];

function ordered(project, video, how) {
  const list = video.slice(), of = (c) => assetById(project, c.asset_id), by = (f) => (a, b) => f(a).localeCompare(f(b), undefined, { numeric: true });
  if (how === "reverse") return list.reverse();
  if (how === "shuffle") { for (let i = list.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [list[i], list[j]] = [list[j], list[i]]; } return list; }
  const f = how === "date" ? (c) => DATE(of(c)) || "9999" : (c) => (of(c) || {}).name || "";
  // title and end cards stay where they are
  const slots = list.map((c, i) => (of(c) ? i : -1)).filter((i) => i >= 0), moved = slots.map((i) => list[i]).sort(by(f));
  slots.forEach((i, n) => { list[i] = moved[n]; }); return list;
}

function ShotCard({ project, c, i, n, on, over, sel, onPick, onChange, move, drop, setOver, picks, remove }) {
  const a = assetById(project, c.asset_id), src = a && mediaUrl(project.id, a.thumb), k = c.transition;
  return (
    <li className={"shot " + (on ? "on " : "") + (over ? "over " : "")}
      onDragOver={(e) => { if (e.dataTransfer.types.includes("text/shot") || e.dataTransfer.types.includes("text/asset")) { e.preventDefault(); setOver(i); } }}
      onDrop={(e) => drop(e, i)}>
      {i > 0 && <button type="button" className={"join " + (k.type === "cut" ? "cut" : "")} title={`Change: ${TRANSITION_NAME[k.type] || k.type}${k.type === "cut" ? "" : `, ${k.duration} s`}`} aria-label={`Change before picture ${i + 1}: ${TRANSITION_NAME[k.type] || k.type}`} onClick={() => onChange(c, i)}><Icon name={k.type === "cut" ? "scissors" : "layers"} size={12} /></button>}
      <div className="shot-p" role="button" tabIndex={0} aria-pressed={on} aria-label={`Picture ${i + 1} of ${n}${a ? ", " + a.name : ", colour card"}`} draggable
        onDragStart={(e) => { e.dataTransfer.setData("text/shot", c.id); e.dataTransfer.effectAllowed = "move"; }} onDragEnd={() => setOver(null)}
        onClick={(e) => onPick(e, c, i)}
        onKeyDown={(e) => {
          if (e.key === "Enter") onPick(e, c, i);
          else if (e.altKey && (e.key === "ArrowLeft" || e.key === "ArrowRight")) { e.preventDefault(); e.stopPropagation(); move(c.id, e.key === "ArrowLeft" ? -1 : 1); }
        }}>
        {src ? <img src={src} alt="" loading="lazy" draggable={false} style={{ objectPosition: a.meta && a.meta.focus ? `${a.meta.focus[0] * 100}% ${a.meta.focus[1] * 100}%` : undefined }} /> : <div className="shot-c" style={{ background: c.color }}>{c.label}</div>}
        <span className="shot-n">{i + 1}</span><span className="shot-d">{c.duration.toFixed(1)} s</span>
        {a && a.meta && a.meta.faces ? <span className="shot-f" title="The camera goes to the faces">{a.meta.faces} <Icon name="users" size={10} /></span> : null}
      </div>
      <div className="shot-b">
        <button type="button" aria-label={`Move picture ${i + 1} forward`} title="Earlier" disabled={!i} onClick={() => move(c.id, -1)}><Icon name="arrowL" size={12} /></button>
        <span className="ellip">{MOTION_NAME[c.motion] || c.motion}</span>
        <button type="button" aria-label={`Take picture ${i + 1} out`} title="Take out" onClick={() => remove(c.id)}><Icon name="x" size={12} /></button>
        <button type="button" aria-label={`Move picture ${i + 1} back`} title="Later" disabled={i === n - 1} onClick={() => move(c.id, 1)}><Icon name="arrowR" size={12} /></button>
      </div>
    </li>
  );
}

function Storyboard({ ctx, clock, sel, setSel, picks, setPicks, openStyle }) {
  const { project, editTimeline, toast } = ctx, tl = project.timeline;
  const [over, setOver] = useState(null), [busy, setBusy] = useState(null), last = useRef(0), input = useRef(null), upload = useUploader(ctx);
  const used = useMemo(() => new Set(tl.video.map((c) => c.asset_id)), [tl]);
  const spare = project.assets.filter((a) => (a.kind === "image" || a.kind === "video") && !used.has(a.id) && a.role !== "logo");

  const edit = (fn) => editTimeline((t) => { const old = clone(t); if (t.video[0]) t.video[0]._first = true; fn(t); mended(t); wordsFollow(old, t); });
  const add = (assets, at) => {
    if (!assets.length) return;
    const like = tl.video.filter((c) => (assetById(project, c.asset_id) || {}).kind === "image").map((c) => c.duration).sort((a, b) => a - b), usual = like[like.length >> 1];
    edit((t) => { const where = at ?? t.video.length; t.video.splice(where, 0, ...assets.map((a, i) => newShot(a, where + i, usual))); });
    toast(`${assets.length} added to the film`);
  };
  const moveTo = (ids, before) => edit((t) => {
    const stay = t.video.filter((c) => !ids.has(c.id)), go = t.video.filter((c) => ids.has(c.id));
    let at = 0; for (let i = 0; i < before; i++) if (!ids.has(t.video[i].id)) at++;
    stay.splice(at, 0, ...go); t.video = stay;
  });
  const move = (id, by) => edit((t) => { const i = t.video.findIndex((c) => c.id === id), j = i + by; if (j < 0 || j >= t.video.length) return; [t.video[i], t.video[j]] = [t.video[j], t.video[i]]; });
  const remove = (id) => { edit((t) => { t.video = t.video.filter((c) => c.id !== id); }); setPicks(new Set([...picks].filter((x) => x !== id))); if (sel && sel.id === id) setSel(null); };
  const drop = (e, i) => {
    e.preventDefault(); setOver(null);
    const shot = e.dataTransfer.getData("text/shot"), asset = assetById(project, e.dataTransfer.getData("text/asset"));
    const r = e.currentTarget.getBoundingClientRect(), at = i === tl.video.length ? i : i + (e.clientX > r.left + r.width / 2 ? 1 : 0);
    if (shot) moveTo(picks.has(shot) ? picks : new Set([shot]), at);
    else if (asset && (asset.kind === "image" || asset.kind === "video")) add([asset], at);
  };
  const pick = (e, c, i) => {
    let next = new Set([c.id]);
    if (e.shiftKey) { const [a, b] = [Math.min(last.current, i), Math.max(last.current, i)]; next = new Set(tl.video.slice(a, b + 1).map((x) => x.id)); }
    else if (e.ctrlKey || e.metaKey) { next = new Set(picks); next.has(c.id) ? next.delete(c.id) : next.add(c.id); last.current = i; }
    else last.current = i;
    setPicks(next); setSel(next.size === 1 ? { track: "video", id: [...next][0] } : null);
    if (next.size > 1) openStyle();
    clock.pause(); clock.seek(videoStarts(tl)[i] + (i ? c.transition.duration : 0) + 0.05);
  };
  const files = async (list) => {
    if (!list || !list.length) return;
    const fresh = await upload(list, null, (done, all) => setBusy(`${done} of ${all}`)); setBusy(null);
    add(fresh.filter((a) => a.kind === "image" || a.kind === "video").sort((a, b) => (DATE(a) || "9999").localeCompare(DATE(b) || "9999")));
  };

  return (
    <div className="sb">
      <div className="sb-bar">
        <button className="btn sm primary" disabled={!!busy} onClick={() => input.current.click()}><Icon name="plus" size={13} />{busy ? `Bringing in ${busy}` : "Add pictures"}</button>
        <input ref={input} type="file" multiple hidden accept="image/*,video/*" onChange={(e) => { const l = Array.from(e.target.files); e.target.value = ""; files(l); }} />
        {spare.length > 0 && <button className="btn sm" onClick={() => add(spare)}>All from the bin ({spare.length})</button>}
        <select aria-label="Put in order" value="" disabled={tl.video.length < 2} onChange={(e) => { const how = e.target.value; edit((t) => { t.video = ordered(project, t.video, how); }); }}>
          <option value="">Put in order…</option>{ORDERS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
        <button className="btn sm ghost" disabled={!tl.video.length} onClick={() => { const all = picks.size === tl.video.length; setPicks(all ? new Set() : new Set(tl.video.map((c) => c.id))); setSel(null); if (!all) openStyle(); }}>{picks.size && picks.size === tl.video.length ? "Choose none" : "Choose all"}</button>
        {picks.size > 1 && <button className="btn sm danger" onClick={() => { edit((t) => { t.video = t.video.filter((c) => !picks.has(c.id)); }); setPicks(new Set()); setSel(null); }}>Take out {picks.size}</button>}
        <span className="grow" /><span className="hint">Drag to move · Shift or Ctrl to choose several</span>
      </div>
      <ul className="shots" onDragOver={(e) => { if (e.dataTransfer.types.includes("Files") || e.dataTransfer.types.includes("text/asset") || e.dataTransfer.types.includes("text/shot")) e.preventDefault(); }}
        onDrop={(e) => { if (e.dataTransfer.files.length) { e.preventDefault(); files(Array.from(e.dataTransfer.files)); } else if (e.target === e.currentTarget) drop(e, tl.video.length); }}>
        {tl.video.map((c, i) => <ShotCard key={c.id} {...{ project, c, i, n: tl.video.length, on: picks.has(c.id) || (sel && sel.id === c.id), over: over === i, sel, move, drop, setOver, picks, remove }} onPick={pick}
          onChange={(x, j) => { setPicks(new Set([x.id])); setSel({ track: "video", id: x.id }); openStyle("change"); clock.seek(Math.max(0, videoStarts(tl)[j] - 0.6)); clock.play(); }} />)}
        {!tl.video.length && <li className="sb-empty"><Icon name="image" size={26} /><b>Drop your pictures here</b><span className="hint">As many as you like. Then choose a style on the right.</span></li>}
      </ul>
    </div>
  );
}

// ── the style of the whole film, or of the chosen shots ──
function StylePanel({ ctx, clock, picks, setPicks, view, setView }) {
  const { project, meta, editTimeline, toast, refresh } = ctx, tl = project.timeline;
  const [seconds, setSeconds] = useState(""), [beats, setBeats] = useState(false), [busy, setBusy] = useState("");
  const chosen = tl.video.filter((c) => picks.has(c.id)), some = chosen.length > 0, of = some ? chosen : tl.video, one = of[some ? 0 : Math.min(1, of.length - 1)];
  const music = tl.music.some((m) => { const a = assetById(project, m.asset_id); return a && a.meta; });
  const pics = useMemo(() => { const i = Math.max(1, tl.video.findIndex((c) => one && c.id === one.id)); return [i - 1, i].map((n) => { const a = tl.video[n] && assetById(project, tl.video[n].asset_id); return a && mediaUrl(project.id, a.thumb); }); }, [tl, one && one.id]);
  const same = (f) => (of.length && of.every((c) => f(c) === f(of[0])) ? f(of[0]) : undefined);

  const change = (fn) => editTimeline((t) => { const old = clone(t); t.video.forEach((c, i) => { if (!some || picks.has(c.id)) fn(c, i, t); }); mended(t); wordsFollow(old, t); });
  const show = () => { if (one) { const i = Math.max(1, tl.video.findIndex((c) => c.id === one.id)); setTimeout(() => { const p = ctx.getProject().timeline; if (p.video[i]) { clock.seek(Math.max(0, videoStarts(p)[i] - 0.6)); clock.play(); } }, 60); } };
  const look = async (key) => {
    setBusy(key);
    try {
      await ctx.flush();
      const r = await api(`/projects/${project.id}/arrange`, { method: "POST", body: { look: key, seconds: seconds ? Number(seconds) : null, beats: beats && music && !some, ids: some ? chosen.map((c) => c.id) : null } });
      if (r.learned) await refresh();
      editTimeline(() => r.timeline, true); r.notes.forEach((n) => toast(n)); toast(`${meta.looks[key].label}: ${some ? `${chosen.length} shots` : "the whole film"}. Undo with Ctrl+Z`);
      clock.seek(0);
    } catch (e) { toast(e.message, "err"); } finally { setBusy(""); }
  };
  if (!tl.video.length) return <div className="empty hint">Add pictures first. Then this gives the whole film one style.</div>;
  const kind = same((c) => c.transition.type), long = same((c) => c.transition.duration), cam = same((c) => c.motion), far = same((c) => c.motion_amount ?? 1), fit = same((c) => c.fit || "fill"), dur = same((c) => c.duration);
  return (
    <div className="stack" style={{ padding: 12, gap: 12 }}>
      <div className="row"><b className="grow">{some ? `${chosen.length} chosen` : `All ${tl.video.length} shots`}</b>{some && <button className="btn xs" onClick={() => setPicks(new Set())}>Change all instead</button>}</div>
      <div className="pill-toggle">{[["look", "Style"], ["change", "Transition"], ["camera", "Camera"]].map(([k, l]) => <button key={k} className={view === k ? "on" : ""} aria-pressed={view === k} onClick={() => setView(k)}>{l}</button>)}</div>

      {view === "look" && <>
        <div className="grid2" style={{ gap: 8 }}>
          <Field label="Seconds for each"><input type="number" min="1.2" max="20" step="0.5" placeholder="As the style" value={seconds} onChange={(e) => setSeconds(e.target.value)} /></Field>
          <label className={"row check " + (!music || some ? "off" : "")} title={music ? "The pictures change on the beat" : "Add music first"}><input type="checkbox" disabled={!music || some} checked={beats && music && !some} onChange={(e) => setBeats(e.target.checked)} />To the beat</label>
        </div>
        <div className="looks">{Object.entries(meta.looks || {}).map(([k, l]) => (
          <button key={k} type="button" className="look" disabled={!!busy} onClick={() => look(k)}><b>{l.label}{busy === k && <span className="spinner" />}</b><span>{l.about}</span></button>))}</div>
        <div className="hint">It chooses a fitting change between each two pictures and lets the camera go to the faces. Worked out on this machine, without a model of an outside service.</div>
      </>}

      {view === "change" && <>
        <Field label={`Length${long === undefined ? " (different)" : ` ${long.toFixed(1)} s`}`}><input type="range" min="0.2" max="3" step="0.1" value={long || 1} disabled={kind === "cut"} onChange={(e) => change((c, i) => { if (i && c.transition.type !== "cut") c.transition.duration = Number(e.target.value); })} /></Field>
        {TRANSITION_GROUPS.map(([g, list]) => <div key={g}><div className="lbl" style={{ marginBottom: 6 }}>{g}</div><div className="sws">{list.map(([k, l]) => <Swatch key={k} kind={k} name={l} pics={pics} on={kind === k} onPick={() => { change((c, i) => { if (i) c.transition = { type: k, duration: k === "cut" ? 0 : c.transition.duration || 1 }; }); show(); }} />)}</div></div>)}
      </>}

      {view === "camera" && <>
        <Field label={`How far${far === undefined ? " (different)" : ` ${Math.round(far * 100)} %`}`}><input type="range" min="0.2" max="2" step="0.1" value={far ?? 1} onChange={(e) => change((c) => { c.motion_amount = Number(e.target.value); })} /></Field>
        <div className="sws">{MOTION_NAMES.map(([k, l]) => <Swatch key={k} camera kind={k} name={l} pics={pics.slice(some ? 1 : 0)} on={cam === k} onPick={() => change((c) => { const a = assetById(project, c.asset_id); if (some || !a || a.kind === "image") c.motion = k; })} />)}</div>
        <div className="grid2" style={{ gap: 8 }}>
          <Field label="In the frame"><Select value={fit ?? ""} options={[...(fit === undefined ? [["", "Different"]] : []), ...FIT_NAMES]} onChange={(v) => v && change((c) => { c.fit = v; })} /></Field>
          <Field label="Seconds"><Num value={dur} min={0.5} step={0.5} onChange={(v) => v >= 0.5 && change((c) => { const a = assetById(project, c.asset_id); c.duration = a && a.kind === "video" && a.duration ? Math.min(v, a.duration - c.trim_in) : v; })} /></Field>
        </div>
      </>}
    </div>
  );
}

Object.assign(window, { Storyboard, StylePanel });
