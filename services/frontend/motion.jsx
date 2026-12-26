// motion.jsx — the camera and the changes between shots, as the renderer makes them
// (mirrors packages/studio_core/studio_core/motion.py and services/media/app/transitions.py).

const CAM = { ZOOM: 0.18, PAN: 0.15, SOFT: 0.22, WHOLE: 0.86 };
const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
const smooth = (f) => { f = clamp(f, 0, 1); return f * f * (3 - 2 * f); };
const flash = (f) => Math.sin(Math.PI * clamp(f, 0, 1));

function camEase(p) {
  p = clamp(p, 0, 1); const s = CAM.SOFT, top = 1 / (1 - s);
  if (p < s) return top * p * p / (2 * s);
  if (p > 1 - s) return 1 - top * (1 - p) ** 2 / (2 * s);
  return top * (p - s / 2);
}
function camView(motion, p, amount = 1, focus = null) {
  const near = !motion || motion === "none" ? 1 : 1 + (motion.startsWith("pan_") ? CAM.PAN : CAM.ZOOM) * clamp(amount, 0, 2);
  if (near <= 1) return [1, 0.5, 0.5];
  const [fx, fy] = focus || [0.5, 0.5], inside = (x, z) => clamp(x, 0.5 / z, 1 - 0.5 / z);
  let e = camEase(p); const room = (1 - 1 / near) / 2, [kind, a, side] = motion.split("_");
  const dir = { left: [-1, 0], right: [1, 0], up: [0, -1], down: [0, 1] }[a];
  if (kind === "pan" || kind === "drift") {
    const z = kind === "pan" ? near : near ** (0.45 + 0.55 * e), half = kind === "pan" ? room : (1 - 1 / z) / 2 * 0.85, go = (2 * e - 1) * half;
    return [z, dir[0] ? 0.5 + dir[0] * go : inside(fx, z), dir[1] ? 0.5 + dir[1] * go : inside(fy, z)];
  }
  if (a === "out") e = 1 - e;
  const z = near ** e, part = (1 - 1 / z) / (1 - 1 / near);
  const ex = side ? 0.5 + (side === "left" ? -0.5 : 0.5) * room : inside(fx, near), ey = side && !focus ? 0.5 : inside(fy, near);
  return [z, 0.5 + (ex - 0.5) * part, 0.5 + (ey - 0.5) * part];
}
const camTransform = ([z, x, y]) => `translate(${(0.5 - x) * z * 100}%, ${(0.5 - y) * z * 100}%) scale(${z})`;

// How a picture stands in the frame: the crop around what matters, or whole on a blurred ground.
function placed(asset, clip, ratio) {
  const w = asset.width || 16, h = asset.height || 9, have = w / h, focus = clip.focus || (asset.meta && asset.meta.focus) || null, [fx, fy] = focus || [0.5, 0.5];
  const whole = clip.fit === "whole" || (clip.fit === "auto" && 1 - Math.min(have, ratio) / Math.max(have, ratio) > 0.34);
  const cw = have > ratio ? h * ratio : w, ch = have > ratio ? h : w / ratio;
  const x = clamp(fx * w - cw / 2, 0, w - cw), y = clamp(fy * h - ch / 2, 0, h - ch);
  const position = `${w > cw ? x / (w - cw) * 100 : 50}% ${h > ch ? y / (h - ch) * 100 : 50}%`;
  if (!whole) return { whole, position, focus: focus && [(fx * w - x) / cw, (fy * h - y) / ch] };
  const k = Math.min(ratio / have, 1) * CAM.WHOLE, pw = have > ratio ? CAM.WHOLE : k, ph = have > ratio ? CAM.WHOLE * ratio / have : CAM.WHOLE;
  return { whole, position, focus: focus && [0.5 + (fx - 0.5) * pw, 0.5 + (fy - 0.5) * ph] };
}

// ── from one shot to the next: styles for the old picture, the new one, and a light over both ──
function changeStyles(type, f) {
  if (f >= 1 || type === "cut") return { a: { opacity: 0 }, b: {} };
  if (f <= 0) return { a: {}, b: { opacity: 0 } };
  const s = smooth(f), pc = (x) => `${x * 100}%`, mask = (m) => ({ maskImage: m, WebkitMaskImage: m });
  const edge = (to, soft) => { const at = s * (1 + soft); return mask(`linear-gradient(${to}, #000 ${pc(at - soft)}, transparent ${pc(at)})`); };
  const dirs = { left: [-1, 0], right: [1, 0], up: [0, -1], down: [0, 1] }, m = type.match(/^(push|slide|whip)(left|right|up|down)$/);
  if (m) {
    const [dx, dy] = dirs[m[2]], q = m[1] === "whip" ? smooth(s) : s, back = m[1] === "slide" ? 0.28 : 1;
    const blur = m[1] === "whip" ? { filter: `blur(${flash(f) ** 2 * 7}px)` } : {};
    return { a: { transform: `translate(${pc(dx * q * back)}, ${pc(dy * q * back)})`, ...(m[1] === "slide" ? { filter: `brightness(${1 - 0.45 * q})` } : blur) }, b: { transform: `translate(${pc(dx * (q - 1))}, ${pc(dy * (q - 1))})`, ...blur } };
  }
  switch (type) {
    case "fadeblack": case "fadewhite": return { a: { opacity: s < 0.5 ? 1 : 0 }, b: { opacity: s < 0.5 ? 0 : 1 }, over: { background: type === "fadeblack" ? "#000" : "#fff", opacity: 1 - Math.abs(2 * s - 1) } };
    case "blur": { const blur = `blur(${flash(f) * 12}px)`; return { a: { filter: blur }, b: { filter: blur, opacity: s } }; }
    case "zoomin": return { a: { transform: `scale(${1 + 0.55 * s})` }, b: { transform: `scale(${1.3 - 0.3 * s})`, opacity: smooth((f - 0.2) / 0.6) } };
    case "zoomout": return { a: {}, b: { transform: `scale(${1.35 - 0.35 * s})`, opacity: smooth(f / 0.8) } };
    case "lightleak": return { a: {}, b: { opacity: s }, over: { mixBlendMode: "screen", opacity: flash(f) * 0.85, background: `radial-gradient(ellipse 45% 120% at ${pc(1.6 * f - 0.25)} 50%, rgb(255,150,70), transparent)` } };
    case "wipeleft": return { a: {}, b: edge("to left", 0.06) };
    case "wiperight": return { a: {}, b: edge("to right", 0.06) };
    case "wipeup": return { a: {}, b: edge("to top", 0.06) };
    case "wipedown": return { a: {}, b: edge("to bottom", 0.06) };
    case "smoothleft": return { a: {}, b: edge("to left", 0.5) };
    case "smoothright": return { a: {}, b: edge("to right", 0.5) };
    case "diagonal": return { a: {}, b: edge("to bottom right", 0.35) };
    case "circleopen": { const at = s * 1.12; return { a: {}, b: mask(`radial-gradient(circle farthest-corner, #000 ${pc(at - 0.12)}, transparent ${pc(at)})`) }; }
    case "circleclose": { const at = 1 - s * 1.12; return { a: {}, b: mask(`radial-gradient(circle farthest-corner, transparent ${pc(at)}, #000 ${pc(at + 0.12)})`) }; }
    case "radial": return { a: {}, b: mask(`conic-gradient(#000 ${pc(s * 1.06 - 0.06)}, transparent ${pc(s * 1.06)})`) };
    default: return { a: {}, b: { opacity: s } };   // fade, and those a browser cannot show: dissolve, lightfade, pixelize
  }
}

// ── what they are called ──
const TRANSITION_GROUPS = [
  ["Soft", [["fade", "Fade"], ["dissolve", "Clouds"], ["lightfade", "Light first"], ["blur", "Blur"], ["lightleak", "Light leak"], ["fadeblack", "Through black"], ["fadewhite", "Through white"]]],
  ["Moving", [["zoomin", "Fly through"], ["zoomout", "Settle"], ["pushleft", "Push left"], ["pushright", "Push right"], ["pushup", "Push up"], ["pushdown", "Push down"], ["slideleft", "Slide left"], ["slideright", "Slide right"], ["slideup", "Slide up"], ["slidedown", "Slide down"], ["whipleft", "Whip left"], ["whipright", "Whip right"]]],
  ["Edges", [["smoothleft", "Wide edge left"], ["smoothright", "Wide edge right"], ["diagonal", "Diagonal"], ["wipeleft", "Wipe left"], ["wiperight", "Wipe right"], ["wipeup", "Wipe up"], ["wipedown", "Wipe down"], ["circleopen", "Circle opens"], ["circleclose", "Circle closes"], ["radial", "Clock"], ["pixelize", "Pixels"]]],
  ["None", [["cut", "Hard cut"]]],
];
const MOTION_NAMES = [["none", "Still"], ["zoom_in", "Closer"], ["zoom_out", "Away"], ["zoom_in_left", "Closer, left"], ["zoom_in_right", "Closer, right"], ["zoom_out_left", "Away, from left"], ["zoom_out_right", "Away, from right"],
  ["drift_left", "Glide left"], ["drift_right", "Glide right"], ["drift_up", "Glide up"], ["drift_down", "Glide down"], ["pan_left", "Pan left"], ["pan_right", "Pan right"], ["pan_up", "Pan up"], ["pan_down", "Pan down"]];
const FIT_NAMES = [["auto", "By itself"], ["fill", "Fill the frame"], ["whole", "Show it whole"]];
const TRANSITION_NAME = Object.fromEntries(TRANSITION_GROUPS.flatMap(([, l]) => l));
const MOTION_NAME = Object.fromEntries(MOTION_NAMES);

// ── a small moving picture of a transition or a camera; it only runs under the mouse ──
function Swatch({ kind, camera, name, on, onPick, pics }) {
  const [t, setT] = useState(0), [run, setRun] = useState(false);
  useEffect(() => {
    if (!run) { setT(0); return; }
    let id, t0 = performance.now();
    const step = (now) => { setT(((now - t0) / (camera ? 2600 : 1500)) % 1); id = requestAnimationFrame(step); };
    id = requestAnimationFrame(step); return () => cancelAnimationFrame(id);
  }, [run]);
  const f = camera ? 0 : run ? clamp((t - 0.15) / 0.6, 0, 1) : 0.45, st = camera ? null : kind === "cut" ? changeStyles("cut", f < 0.5 ? 0 : 1) : changeStyles(kind, f);
  const ground = (n) => (pics && pics[n] ? { backgroundImage: `url("${pics[n]}")` } : { background: n ? "linear-gradient(135deg, oklch(.75 .12 60), oklch(.55 .14 20))" : "linear-gradient(135deg, oklch(.6 .1 235), oklch(.4 .1 270))" });
  return (
    <button type="button" className={"sw " + (on ? "on" : "")} aria-pressed={!!on} title={name} onClick={onPick}
      onMouseEnter={() => setRun(true)} onMouseLeave={() => setRun(false)} onFocus={() => setRun(true)} onBlur={() => setRun(false)}>
      <span className="sw-v">
        {camera ? <i style={{ ...ground(0), transform: camTransform(camView(kind, run ? t : 0.5, 1.6)) }} /> : <><i style={{ ...ground(0), ...st.a }} /><i style={{ ...ground(1), ...st.b }} />{st.over && <i style={st.over} />}</>}
      </span>
      <span className="sw-n">{name}</span>
    </button>
  );
}

// ── the shots of a film ──
function newShot(asset, n, like) {
  const still = asset.kind === "image", moves = asset.meta && asset.meta.faces ? ["zoom_in", "zoom_out"] : ["zoom_in", "drift_right", "zoom_out", "drift_left"];
  return { id: uid("vc"), asset_id: asset.id, color: "#0B0F19", duration: still ? (like || 4) : round1(Math.min(asset.duration || 5, 8)), trim_in: 0, motion: still ? moves[n % moves.length] : "none", motion_amount: 0.8, fit: "auto", focus: null,
    grade: null, transition: { type: n ? "fade" : "cut", duration: n ? 1 : 0 }, label: "", note: "" };
}
// Words stay with the shot they were written for, wherever it goes (mirrors domain/arrange.py follow).
function wordsFollow(old, next) {
  const was = videoStarts(old), at = videoStarts(next), now = {}; next.video.forEach((c, i) => { now[c.id] = [at[i], c.duration]; });
  next.overlays = next.overlays.filter((o) => {
    let n = -1; was.forEach((s, i) => { if (s <= o.start + 0.01) n = i; });
    const c = old.video[n]; if (!c || o.start > was[n] + c.duration + 0.01) return true;
    if (!now[c.id]) return o.style !== "caption";       // the words below a picture go with it
    const [start, long] = now[c.id], into = Math.min(o.start - was[n], long * 0.4), whole = o.duration >= (c.duration - (o.start - was[n])) * 0.6 && o.duration <= c.duration + 0.01;
    if (whole && long !== c.duration) o.duration = Math.max(0.8, long - into - 0.6);
    o.start = start + into; return true;
  });
}
// The first shot has nothing to come from, and one that was first gets a fade.
function mended(tl) {
  tl.video.forEach((c, i) => {
    if (!i) c.transition = { type: "cut", duration: 0 };
    else if (c._first) c.transition = { type: "fade", duration: 1 };
    delete c._first;
  });
  return tl;
}

Object.assign(window, { clamp, smooth, camView, camTransform, placed, changeStyles, TRANSITION_GROUPS, TRANSITION_NAME, MOTION_NAMES, MOTION_NAME, FIT_NAMES, Swatch, newShot, wordsFollow, mended });
