// player.jsx — shared playback clock + live composited preview of the timeline
// (the camera as in the render; transitions, grades, titles and ducking come close to it).

function createClock() {
  const c = {
    t: 0, playing: false, dur: 0, subs: new Set(), _raf: 0, _t0: 0, _base: 0,
    emit() { c.subs.forEach((f) => f()); },
    seek(t) { c.t = Math.max(0, Math.min(t, c.dur || t)); c._base = c.t; c._t0 = performance.now(); c.emit(); },
    play() {
      if (c.playing) return;
      if (c.t >= c.dur - 0.05) c.t = 0;
      c.playing = true; c._base = c.t; c._t0 = performance.now();
      const step = () => {
        if (!c.playing) return;
        c.t = c._base + (performance.now() - c._t0) / 1000;
        if (c.t >= c.dur) { c.t = c.dur; c.playing = false; c.emit(); return; }
        c.emit(); c._raf = requestAnimationFrame(step);
      };
      c._raf = requestAnimationFrame(step); c.emit();
    },
    pause() { c.playing = false; cancelAnimationFrame(c._raf); c.emit(); },
    toggle() { c.playing ? c.pause() : c.play(); },
  };
  return c;
}

function useClock(clock) {
  const [, force] = useState(0);
  useEffect(() => { const f = () => force((n) => n + 1); clock.subs.add(f); return () => clock.subs.delete(f); }, [clock]);
  return clock;
}

const OV_SIZE = { title: 0.085, subtitle: 0.045, kicker: 0.032, lower_third: 0.04, caption: 0.038, stat: 0.12, cta: 0.07, quote: 0.05 };
const POS = {
  center: ["center", "center"], top: ["center", "top"], bottom: ["center", "bottom"], upper_third: ["center", "upper"],
  lower_third: ["left", "lower"], top_left: ["left", "top"], top_right: ["right", "top"], bottom_left: ["left", "bottom"], bottom_right: ["right", "bottom"],
};

function posStyle(position, W, H) {
  const m = Math.min(W, H) * 0.06;
  const [hx, vy] = POS[position] || POS.center;
  const st = {}; let tx = "0", ty = "0";
  if (hx === "left") st.left = m; else if (hx === "right") st.right = m; else { st.left = "50%"; tx = "-50%"; }
  if (vy === "top") st.top = m; else if (vy === "bottom") st.bottom = m;
  else { st.top = vy === "upper" ? "28%" : vy === "lower" ? "74%" : "50%"; ty = "-50%"; }
  return [st, tx, ty];
}

function fadeAlpha(t, a, b, anim) {
  if (anim === "none") return 1;
  const f = 0.35;
  if (t < a) return 0; if (t < a + f) return (t - a) / f; if (t < b - f) return 1; if (t < b) return (b - t) / f; return 0;
}

// keeps a <video>/<audio> element in sync with the clock
function useMediaSync(ref, { active, local, playing, volume = 1 }) {
  useEffect(() => {
    const el = ref.current; if (!el) return;
    el.volume = Math.max(0, Math.min(1, volume));
    if (!active) { if (!el.paused) el.pause(); return; }
    const drift = Math.abs(el.currentTime - local);
    if (playing) {
      if (drift > 0.3) el.currentTime = local;
      if (el.paused) el.play().catch(() => {});
    } else {
      if (!el.paused) el.pause();
      if (drift > 0.04) el.currentTime = local;
    }
  });
}

function VideoLayer({ project, clip, start, clock, style, ratio }) {
  const asset = assetById(project, clip.asset_id);
  const local = clock.t - start;
  const active = local >= 0 && local < clip.duration;
  const ref = useRef(null);
  useMediaSync(ref, { active, local: clip.trim_in + Math.max(0, local), playing: clock.playing, volume: 0 });
  const grade = GRADE_CSS[clip.grade || project.style.grade || "none"] || "";
  const outer = { display: active ? "block" : "none", ...style };
  if (!asset) return <div className="layer" style={{ ...outer, background: clip.color || "#0B0F19" }} />;
  const src = mediaUrl(project.id, asset.path), at = placed(asset, clip, ratio);
  const cam = camTransform(camView(clip.motion, clamp(local / clip.duration, 0, 1), clip.motion_amount ?? 1, asset.kind === "image" ? at.focus : null));
  const own = at.whole ? { objectFit: "contain", inset: "7%", width: "86%", height: "86%" } : { objectPosition: at.position };
  return (
    <div className="layer" style={outer}>
      <div className="cam" style={{ transform: cam, filter: grade || undefined }}>
        {at.whole && <img className="ground" src={mediaUrl(project.id, asset.thumb) || src} alt="" draggable={false} />}
        {asset.kind === "video"
          ? <video ref={ref} src={src} muted playsInline preload="auto" style={own} />
          : <img src={src} alt="" style={own} draggable={false} />}
      </div>
    </div>
  );
}

function AudioLayer({ project, clip, clock, gain }) {
  const asset = assetById(project, clip.asset_id);
  const ref = useRef(null);
  const len = audioLen(clip, asset);
  const local = clock.t - clip.start;
  const active = local >= 0 && local < len;
  let v = clip.volume * gain;
  if (active && clip.fade_in > 0 && local < clip.fade_in) v *= local / clip.fade_in;
  if (active && clip.fade_out > 0 && local > len - clip.fade_out) v *= Math.max(0, (len - local) / clip.fade_out);
  useMediaSync(ref, { active, local: clip.trim_in + Math.max(0, local), playing: clock.playing, volume: v });
  if (!asset) return null;
  return <audio ref={ref} src={mediaUrl(project.id, asset.path)} preload="auto" />;
}

function OverlayView({ project, o, t, W, H }) {
  const a = o.start, b = o.start + o.duration;
  if (t < a || t > b) return null;
  const alpha = fadeAlpha(t, a, b, o.animation);
  const pal = project.style.palette || ["#0B0F19", "#34D399", "#FFFFFF"];
  const position = o.style === "caption" ? "bottom" : o.position;
  const [st, tx, ty] = posStyle(position, W, H);
  const k = Math.min(1, Math.max(0, (t - a) / 0.5));
  let dx = 0, dy = 0, sc = 1;
  if (o.animation === "rise") dy = H * 0.04 * (1 - k);
  if (o.animation === "slide_left") dx = W * 0.06 * (1 - k);
  if (o.animation === "pop") sc = 0.85 + 0.15 * Math.min(1, (t - a) / 0.25);
  const transform = `translate(${tx}, ${ty}) translate(${dx}px, ${dy}px) scale(${sc})`;
  if (o.type === "image") {
    const asset = assetById(project, o.asset_id);
    if (!asset) return null;
    return <img className="ov" src={mediaUrl(project.id, asset.path)} style={{ ...st, width: W * 0.18 * (o.scale || 1), opacity: alpha, transform }} />;
  }
  let text = o.text;
  if (o.animation === "typewriter") text = o.text.slice(0, Math.ceil(o.text.length * Math.min(1, (t - a) / Math.max(0.5, o.duration * 0.5))));
  const boxed = ["lower_third", "caption", "cta"].includes(o.style);
  const color = o.color || (["kicker", "stat"].includes(o.style) ? pal[1] : "#FFFFFF");
  return (
    <div className={"ov " + (boxed ? "box" : "")} style={{
      ...st, opacity: alpha, transform, color, fontSize: H * (OV_SIZE[o.style] || 0.06) * (o.scale || 1),
      fontFamily: `'${project.style.font}', 'IBM Plex Sans', sans-serif`,
      textTransform: o.style === "kicker" ? "uppercase" : "none", letterSpacing: o.style === "kicker" ? "0.08em" : "-0.01em",
      background: boxed ? hexA(pal[0], 0.62) : "transparent", textAlign: (POS[position] || POS.center)[0] === "center" ? "center" : "left",
      fontStyle: o.style === "quote" ? "italic" : "normal",
    }}>{text}</div>
  );
}

function hexA(hex, a) {
  const h = (hex || "#000").replace("#", "");
  const n = h.length === 3 ? h.split("").map((c) => c + c).join("") : h;
  const r = parseInt(n.slice(0, 2), 16), g = parseInt(n.slice(2, 4), 16), b = parseInt(n.slice(4, 6), 16);
  return `rgba(${r},${g},${b},${a})`;
}

function Player({ project, clock }) {
  useClock(clock);
  const box = useRef(null);
  const [size, setSize] = useState({ w: 640, h: 360 });
  const ratio = ASPECT_RATIO[project.settings.aspect] || 16 / 9;
  useLayoutEffect(() => {
    const el = box.current; if (!el) return;
    const ro = new ResizeObserver(() => {
      const r = el.getBoundingClientRect(); const pw = r.width - 28, ph = r.height - 28;
      const w = Math.max(160, Math.min(pw, ph * ratio)); setSize({ w, h: w / ratio });
    });
    ro.observe(el); return () => ro.disconnect();
  }, [ratio]);

  const tl = project.timeline, t = clock.t;
  const starts = useMemo(() => videoStarts(tl), [tl]);
  const voiceActive = tl.voice.some((v) => t >= v.start && t < v.start + audioLen(v, assetById(project, v.asset_id)));
  const W = size.w, H = size.h;

  return (
    <div className="monitor" ref={box}>
      <div className="stage" style={{ width: W, height: H }}>
        {tl.video.map((c, i) => {
          const s = starts[i];
          if (t < s - 1.5 || t > s + c.duration + 0.5) return null; // mount only around the playhead
          const over = (k) => (k > 0 && k < tl.video.length ? Math.max(0, starts[k - 1] + tl.video[k - 1].duration - starts[k]) : 0);
          const mine = over(i), next = over(i + 1);
          let style = {};
          if (mine > 0 && t < s + mine) style = changeStyles(c.transition.type, (t - s) / mine).b;
          else if (next > 0 && t >= starts[i + 1]) style = changeStyles(tl.video[i + 1].transition.type, (t - starts[i + 1]) / next).a;
          return <VideoLayer key={c.id} project={project} clip={c} start={s} clock={clock} style={style} ratio={ratio} />;
        })}
        {tl.video.map((c, i) => {
          const o = i > 0 ? Math.max(0, starts[i - 1] + tl.video[i - 1].duration - starts[i]) : 0, f = (t - starts[i]) / o;
          const st = o > 0 && f > 0 && f < 1 ? changeStyles(c.transition.type, f).over : null;
          return st && <div key={"over" + c.id} className="layer" style={st} />;
        })}
        {tl.overlays.map((o) => <OverlayView key={o.id} project={project} o={o} t={t} W={W} H={H} />)}
        {!tl.video.length && <div className="layer" style={{ display: "grid", placeItems: "center", color: "var(--tx-dim)", fontSize: 12 }}>No pictures yet. Add them below.</div>}
      </div>
      {tl.voice.map((c) => <AudioLayer key={c.id} project={project} clip={c} clock={clock} gain={1} />)}
      {tl.music.map((c) => <AudioLayer key={c.id} project={project} clip={c} clock={clock} gain={voiceActive && c.duck ? 0.3 : 1} />)}
    </div>
  );
}

function Transport({ project, clock }) {
  useClock(clock);
  return (
    <div className="transport">
      <button className="btn sm ghost" onClick={() => clock.seek(0)} title="Start (Home)"><Icon name="skipB" size={14} /></button>
      <button className="btn sm primary" onClick={() => clock.toggle()} title="Play / pause (Space)" style={{ width: 64, justifyContent: "center" }}>
        <Icon name={clock.playing ? "pause" : "play"} size={14} />{clock.playing ? "Pause" : "Play"}
      </button>
      <button className="btn sm ghost" onClick={() => clock.seek(clock.dur)} title="End"><Icon name="skipF" size={14} /></button>
      <span className="tc">{fmtTC(clock.t, project.settings.fps)} <span className="muted">/ {fmtTC(clock.dur, project.settings.fps)}</span></span>
      <span className="grow" />
      <span className="hint">Live preview approximates the final render</span>
    </div>
  );
}

Object.assign(window, { createClock, useClock, Player, Transport, hexA });
