// Deterministic HTML → video. Every animation on the page is paused and seeked to each frame time
// (document.getAnimations() covers CSS animations, CSS transitions and the Web Animations API);
// pages with canvas / JS-driven motion can define window.__seek(t) and it is called too.
import { spawn } from "node:child_process";
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname } from "node:path";
import { chromium } from "playwright";

let browserPromise;
function browser() {
  browserPromise ??= chromium.launch({
    executablePath: process.env.CHROMIUM_PATH || undefined,
    args: ["--disable-gpu", "--font-render-hinting=none", "--disable-lcd-text", "--force-color-profile=srgb"],
  });
  return browserPromise;
}

const FREEZE = `
  (() => {
    const pauseAll = () => document.getAnimations().forEach((a) => a.pause());
    window.__studioSeek = async (t) => {
      if (typeof window.__seek === "function") await window.__seek(t);
      for (const a of document.getAnimations()) { a.pause(); a.currentTime = t * 1000; }
      document.querySelectorAll("video").forEach((v) => { try { v.pause(); v.currentTime = t; } catch {} });
    };
    pauseAll();
    new MutationObserver(pauseAll).observe(document.documentElement, { subtree: true, childList: true, attributes: true });
  })();`;

async function openPage(spec) {
  const b = await browser();
  const page = await b.newPage({ viewport: { width: spec.width, height: spec.height }, deviceScaleFactor: 1 });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e.message ?? e).slice(0, 300)));
  page.on("console", (m) => m.type() === "error" && errors.push(m.text().slice(0, 300)));
  await page.setContent(spec.html, { waitUntil: "load", timeout: 45000 });
  await page.evaluate(async () => { try { await document.fonts.ready; } catch {} });
  await page.addStyleTag({ content: "html,body{margin:0;overflow:hidden} *{caret-color:transparent!important}" });
  await page.evaluate(FREEZE);
  return { page, errors };
}

async function frameAt(page, t, type = "jpeg") {
  await page.evaluate((tt) => window.__studioSeek(tt), t);
  return page.screenshot({ type, quality: type === "jpeg" ? 92 : undefined, animations: "allow", caret: "initial" });
}

export async function renderVideo(spec, outPath, posterPath, onProgress = () => {}) {
  mkdirSync(dirname(outPath), { recursive: true });
  const { page, errors } = await openPage(spec);
  const frames = Math.max(1, Math.round(spec.duration * spec.fps));
  const ff = spawn("ffmpeg", ["-y", "-v", "error", "-f", "image2pipe", "-framerate", String(spec.fps), "-c:v", "mjpeg",
    "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p", "-r", String(spec.fps),
    "-movflags", "+faststart", outPath], { stdio: ["pipe", "ignore", "pipe"] });
  let ffErr = "";
  ff.stderr.on("data", (d) => (ffErr += d));
  const done = new Promise((res, rej) => ff.on("close", (code) => (code === 0 ? res() : rej(new Error(`ffmpeg: ${ffErr.slice(-800)}`)))));
  try {
    for (let i = 0; i < frames; i++) {
      const buf = await frameAt(page, i / spec.fps);
      if (!ff.stdin.write(buf)) await new Promise((r) => ff.stdin.once("drain", r));
      if (i % 10 === 0) onProgress(i / frames, `frame ${i + 1}/${frames}`);
    }
    ff.stdin.end();
    await done;
    mkdirSync(dirname(posterPath), { recursive: true });
    writeFileSync(posterPath, await frameAt(page, Math.min(spec.duration * 0.6, spec.duration - 1 / spec.fps)));
  } finally {
    await page.close();
  }
  return { frames, errors };
}

export async function previewSheet(spec, times, outPath) {
  const { page, errors } = await openPage(spec);
  const shots = [];
  try {
    for (const t of times) shots.push({ t, b64: (await frameAt(page, t)).toString("base64") });
  } finally {
    await page.close();
  }
  // compose the contact sheet in the browser itself
  const cols = shots.length <= 4 ? 2 : 3;
  const w = 640, h = Math.round((640 * spec.height) / spec.width);
  const b = await browser();
  const sheet = await b.newPage({ viewport: { width: cols * w, height: Math.ceil(shots.length / cols) * h } });
  await sheet.setContent(`<body style="margin:0;background:#000;display:grid;grid-template-columns:repeat(${cols},${w}px)">${shots
    .map((s) => `<div style="position:relative;width:${w}px;height:${h}px"><img src="data:image/jpeg;base64,${s.b64}" style="width:100%;height:100%;object-fit:contain"/><span style="position:absolute;left:6px;top:6px;background:#000c;color:#fff;font:14px monospace;padding:2px 6px">t=${s.t.toFixed(2)}s</span></div>`)
    .join("")}</body>`, { waitUntil: "load" });
  mkdirSync(dirname(outPath), { recursive: true });
  writeFileSync(outPath, await sheet.screenshot({ type: "jpeg", quality: 85 }));
  await sheet.close();
  return { errors };
}

export async function closeBrowser() {
  if (browserPromise) await (await browserPromise).close();
}
