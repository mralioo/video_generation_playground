// timeline.jsx — multi-track timeline: magnetic main track, titles, voice, music.
// Drag clips to move / reorder, drag the right edge to trim, drop assets from the bin.

const ROW_H = 46;
const TRACKS = [
  { key: "video", label: "Main", tag: "V1", cls: "v" },
  { key: "overlays", label: "Titles", tag: "T1", cls: "t" },
  { key: "voice", label: "Voice", tag: "A1", cls: "vo" },
  { key: "music", label: "Music", tag: "A2", cls: "mu" },
];

function Playhead({ clock, pps }) {
  useClock(clock);
  return <div className="playhead" style={{ left: clock.t * pps }} />;
}

function Timeline({ project, clock, sel, setSel, editTimeline, pps, setPps }) {
  const tl = project.timeline;
  const starts = useMemo(() => videoStarts(tl), [tl]);
  const total = Math.max(totalDuration(project), 10);
  const width = (total + 20) * pps;
  const scroller = useRef(null);
  const [drag, setDrag] = useState(null); // {track, id, mode, dx}
  const [overRow, setOverRow] = useState(null);

  const xToT = (clientX) => {
    const r = scroller.current.getBoundingClientRect();
    return Math.max(0, (clientX - r.left + scroller.current.scrollLeft) / pps);
  };

  // ── pointer drag (move / resize) ──
  const startDrag = (e, track, clip, mode) => {
    e.stopPropagation(); e.preventDefault();
    setSel({ track, id: clip.id });
    const x0 = e.clientX;
    let dx = 0;
    const move = (ev) => { dx = (ev.clientX - x0) / pps; setDrag({ track, id: clip.id, mode, dx }); };
    const up = () => {
      window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up);
      setDrag(null);
      if (Math.abs(dx) < 0.02) return;
      editTimeline((t) => {
        const list = t[track]; const i = list.findIndex((c) => c.id === clip.id); if (i < 0) return;
        const c = list[i];
        if (mode === "resize") {
          if (track === "video" || track === "overlays") c.duration = Math.max(0.3, round1(c.duration + dx));
          else {
            const asset = assetById(project, c.asset_id);
            c.duration = Math.max(0.3, round1(audioLen(c, asset) + dx));
          }
          if (track === "video") {
            const a = assetById(project, c.asset_id);
            if (a && a.kind === "video" && a.duration) c.duration = Math.min(c.duration, Math.max(0.3, round1(a.duration - c.trim_in)));
          }
        } else if (track === "video") {
          const st = videoStarts(t);
          const mid = st[i] + dx + c.duration / 2;
          list.splice(i, 1);
          const st2 = videoStarts(t);
          let j = st2.findIndex((s, k) => mid < s + list[k].duration / 2);
          if (j < 0) j = list.length;
          list.splice(j, 0, c);
        } else {
          c.start = Math.max(0, round1(c.start + dx));
        }
      });
    };
    window.addEventListener("pointermove", move); window.addEventListener("pointerup", up);
  };

  // ── drop from bin ──
  const onDrop = (e, track) => {
    e.preventDefault(); setOverRow(null);
    const aid = e.dataTransfer.getData("text/asset");
    const a = assetById(project, aid); if (!a) return;
    const at = round1(xToT(e.clientX));
    editTimeline((t) => {
      if (track === "video" && (a.kind === "image" || a.kind === "video")) {
        const st = videoStarts(t);
        let j = st.findIndex((s, k) => at < s + t.video[k].duration / 2); if (j < 0) j = t.video.length;
        t.video.splice(j, 0, { id: uid("vc"), asset_id: a.id, color: "#0B0F19", duration: a.kind === "video" ? round1(Math.min(a.duration || 5, 8)) : 4, trim_in: 0, motion: a.kind === "image" ? "zoom_in" : "none", grade: null, transition: { type: j ? "fade" : "cut", duration: j ? 0.5 : 0 }, label: a.name, note: "" });
      } else if (track === "overlays" && a.kind === "image") {
        t.overlays.push({ id: uid("ov"), type: "image", start: at, duration: 4, text: "", asset_id: a.id, style: "title", position: "top_right", animation: "fade", color: null, scale: 1, note: "" });
      } else if ((track === "voice" || track === "music") && a.kind === "audio") {
        const music = track === "music";
        t[track].push({ id: uid("au"), asset_id: a.id, start: music ? at : at, duration: null, trim_in: 0, volume: music ? 0.35 : 1, fade_in: music ? 1 : 0, fade_out: music ? 2 : 0, duck: true, note: "" });
      } else if (track === "overlays" && a.kind === "text") {
        t.overlays.push({ id: uid("ov"), type: "text", start: at, duration: 4, text: (a.text || a.name).slice(0, 120), asset_id: null, style: "subtitle", position: "center", animation: "rise", color: null, scale: 1, note: "" });
      }
    });
  };

  const clipBox = (track, c, i) => {
    let left, w;
    if (track === "video") { left = starts[i]; w = c.duration; }
    else if (track === "overlays") { left = c.start; w = c.duration; }
    else { left = c.start; w = audioLen(c, assetById(project, c.asset_id)); }
    if (drag && drag.id === c.id) {
      if (drag.mode === "resize") w = Math.max(0.3, w + drag.dx);
      else left = Math.max(0, left + drag.dx);
    }
    return [left * pps, Math.max(4, w * pps)];
  };

  // stack overlapping clips of free tracks into lanes so nothing hides behind anything else
  const lanes = useMemo(() => {
    const out = {};
    ["overlays", "voice", "music"].forEach((k) => {
      const ends = []; const map = {};
      [...tl[k]].sort((a, b) => a.start - b.start).forEach((c) => {
        const end = c.start + (k === "overlays" ? c.duration : audioLen(c, assetById(project, c.asset_id)));
        let lane = ends.findIndex((e) => e <= c.start + 0.01);
        if (lane < 0) { lane = ends.length; ends.push(end); } else ends[lane] = end;
        map[c.id] = lane;
      });
      out[k] = { map, n: Math.max(1, ends.length) };
    });
    out.video = { map: {}, n: 1 };
    return out;
  }, [tl, project.assets]);
  const LANE_H = 30;
  const rowH = (k) => (lanes[k].n > 1 ? lanes[k].n * LANE_H + 8 : ROW_H);

  const tickStep = pps > 80 ? 1 : pps > 30 ? 2 : pps > 12 ? 5 : 10;
  const ticks = []; for (let s = 0; s <= total + 20; s += tickStep) ticks.push(s);

  const seekFromRuler = (e) => {
    clock.seek(xToT(e.clientX));
    const move = (ev) => clock.seek(xToT(ev.clientX));
    const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); };
    window.addEventListener("pointermove", move); window.addEventListener("pointerup", up);
  };

  return (
    <div className="tl-wrap" style={{ "--row-h": ROW_H + "px" }}>
      <div className="tl-heads">
        {TRACKS.map((tr) => (
          <div key={tr.key} className="tl-head" style={{ height: rowH(tr.key) }}><b>{tr.tag}</b>{tr.label}<span className="grow" /><span className="muted mono" style={{ fontSize: 9.5 }}>{tl[tr.key].length}</span></div>
        ))}
      </div>
      <div className="tl-scroll" ref={scroller} onWheel={(e) => { if (e.ctrlKey || e.metaKey) { e.preventDefault(); setPps((p) => Math.max(4, Math.min(240, p * (e.deltaY < 0 ? 1.15 : 0.87)))); } }}>
        <div style={{ width, position: "relative", minHeight: "100%" }} onPointerDown={(e) => { if (e.target === e.currentTarget) setSel(null); }}>
          <div className="tl-ruler" onPointerDown={seekFromRuler}>
            {ticks.map((s) => <div key={s} className="tl-tick" style={{ left: s * pps }}>{fmtT(s).replace(/\.0$/, "")}</div>)}
          </div>
          {TRACKS.map((tr) => (
            <div key={tr.key} className={"tl-row " + (overRow === tr.key ? "over" : "")} style={{ height: rowH(tr.key) }}
              onDragOver={(e) => { if (e.dataTransfer.types.includes("text/asset")) { e.preventDefault(); setOverRow(tr.key); } }}
              onDragLeave={() => setOverRow(null)} onDrop={(e) => onDrop(e, tr.key)}
              onPointerDown={(e) => { if (e.target === e.currentTarget) { setSel(null); clock.seek(xToT(e.clientX)); } }}>
              {tl[tr.key].map((c, i) => {
                const [left, w] = clipBox(tr.key, c, i);
                const asset = assetById(project, c.asset_id);
                const on = sel && sel.id === c.id;
                const thumb = asset && asset.thumb ? mediaUrl(project.id, asset.thumb) : null;
                const xf = tr.key === "video" && i > 0 && c.transition.type !== "cut" ? Math.max(0, starts[i - 1] + tl.video[i - 1].duration - starts[i]) : 0;
                const ln = lanes[tr.key].n > 1 ? { top: 4 + lanes[tr.key].map[c.id] * LANE_H, height: LANE_H - 4, bottom: "auto" } : null;
                return (
                  <div key={c.id} className={`clip ${tr.cls} ${on ? "on" : ""}`} style={{ left, width: w, background: tr.key === "video" && !asset ? c.color : undefined, ...ln }}
                    onPointerDown={(e) => startDrag(e, tr.key, c, "move")} title={c.note || c.label || c.text || (asset && asset.name) || ""}>
                    {thumb && tr.key === "video" && <div className="bgimg" style={{ backgroundImage: `url(${thumb})` }} />}
                    {thumb && (tr.key === "voice" || tr.key === "music") && <div className="wave" style={{ backgroundImage: `url(${thumb})` }} />}
                    {xf > 0 && <div className="xf" style={{ width: xf * pps }} />}
                    <span className="nm">
                      {tr.key === "overlays" ? (c.type === "image" ? "🖼 " + (asset ? asset.name : "image") : c.text) : (c.label || (asset ? asset.name : "colour"))}
                    </span>
                    <div className="rz" onPointerDown={(e) => startDrag(e, tr.key, c, "resize")} />
                  </div>
                );
              })}
            </div>
          ))}
          <Playhead clock={clock} pps={pps} />
        </div>
      </div>
    </div>
  );
}

const round1 = (x) => Math.round(x * 10) / 10;

Object.assign(window, { Timeline, TRACKS, round1 });
