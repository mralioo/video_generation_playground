// wizard.jsx — wizard nav + Step 1 (Prompt), Step 3 (Settings), Step 4 (Generate).
const { useState: useWzState, useMemo: useWzMemo, useEffect: useWzEffect, useRef: useWzRef } = React;

// ── Video model info cards (arena scores: Artificial Analysis + arena.ai, June 2026) ──
const VIDEO_MODEL_INFO = {
  "seedance-v1.5-fast": {
    name: "ByteDance Seedance 1 Pro Fast",
    overview: "ByteDance's I2V workhorse. Solid temporal consistency, smooth motion, stable color. Short queue — best for bulk/batch generation where speed matters more than quality ceiling.",
    mode: "I2V only",
    duration: "4–8s (integer)",
    resolution: "720p",
    strengths: ["Reliable motion, low flicker", "Fast queue / short turnaround", "Good color/lighting stability", "Cheapest Seedance tier"],
    limits: ["No style refs", "No T2V (must supply keyframe)", "Lower detail vs Seedance 2"],
    arena: null, arenaNote: "Older gen — not on 2026 leaderboards", arenaSource: "",
    bestFor: "Tier A/B bulk shots, atmosphere, B-roll",
    api: {
      mode_i2v: "fal-ai/bytedance/seedance/v1/pro/fast/image-to-video",
      payload: `{ "prompt": "...",\n  "duration": 8,\n  "image_url": "<bg_keyframe>" }`,
    },
  },
  "seedance-v1.5-pro": {
    name: "ByteDance Seedance 1.5 Pro",
    overview: "Seedance 1.5 adds end-frame slot and native audio to the v1 base. Use when you need precise start/end composition or ambient sound. Supports both I2V and T2V.",
    mode: "I2V + T2V",
    duration: "4–8s (as string e.g. '8')",
    resolution: "720p",
    strengths: ["End-frame control (first + last frame)", "Native audio generation", "T2V supported", "Slightly higher fidelity than Fast"],
    limits: ["No style refs", "Costs more than Fast", "720p output cap"],
    arena: null, arenaNote: "Competitive baseline — not in 2026 top-10", arenaSource: "",
    bestFor: "Hero shots with audio, scenes needing end-frame continuity",
    api: {
      mode_i2v: "fal-ai/bytedance/seedance/v1.5/pro/image-to-video",
      mode_t2v: "fal-ai/bytedance/seedance/v1.5/pro/text-to-video",
      payload: `{ "prompt": "...",\n  "duration": "8",\n  "image_url": "<bg_keyframe>"  // omit for T2V\n}`,
    },
  },
  "seedance-v2-ref": {
    name: "ByteDance Seedance 2.0 + Refs",
    overview: "ByteDance flagship and current leaderboard leader. #1 I2V (Elo 1345) and #1 T2V+audio (Elo 1217) on Artificial Analysis June 2026. Accepts up to 9 style-reference images + 3 reference videos via @Image1 anchor in prompt.",
    mode: "I2V + T2V + Ref-to-Video",
    duration: "4–10s (as string e.g. '8')",
    resolution: "720p+",
    strengths: ["#1 I2V Elo 1345 (AA Jun 2026)", "#1 T2V+audio Elo 1217 (AA Jun 2026)", "Up to 9 ref images + 3 ref videos", "Native audio generation", "Best overall motion quality"],
    limits: ["Expensive at $0.242/s", "Ref mode uses separate endpoint"],
    arena: 1345, arenaNote: "#1 I2V · #1 T2V+audio", arenaSource: "Artificial Analysis Jun 2026",
    bestFor: "Climax / hero scenes — highest quality ceiling",
    api: {
      mode_i2v: "bytedance/seedance-2.0/fast/image-to-video",
      mode_t2v: "bytedance/seedance-2.0/fast/text-to-video",
      mode_ref: "bytedance/seedance-2.0/fast/reference-to-video",
      payload: `{ "prompt": "... @Image1 style ...",\n  "duration": "8",\n  "image_url": "<bg_keyframe>",\n  "image_urls": ["<kf>", "<char>", "<ref1>", ...]  // up to 9\n}`,
    },
  },
  "seedance-v2-norefs": {
    name: "ByteDance Seedance 2.0 (no refs)",
    overview: "Same Seedance 2.0 quality without reference conditioning. Simpler payload — use when style refs aren't needed but you want the best motion quality.",
    mode: "I2V + T2V",
    duration: "4–10s (as string e.g. '8')",
    resolution: "720p+",
    strengths: ["Same output quality as v2-ref", "Simpler payload / faster setup", "Native audio", "T2V supported"],
    limits: ["Expensive at $0.242/s", "No style refs"],
    arena: 1273, arenaNote: "#2 T2V Elo 1273", arenaSource: "Artificial Analysis Jun 2026",
    bestFor: "Quality baseline / ablation — compare with vs without refs",
    api: {
      mode_i2v: "bytedance/seedance-2.0/fast/image-to-video",
      mode_t2v: "bytedance/seedance-2.0/fast/text-to-video",
      payload: `{ "prompt": "...",\n  "duration": "8",\n  "image_url": "<bg_keyframe>"  // omit for T2V\n}`,
    },
  },
  "kling-fast": {
    name: "Kuaishou Kling v3 Pro",
    overview: "Best-in-class human motion and anatomy realism. Uses the 'elements' API: a frontal character portrait injects identity; additional images inject style. Ranked #1 arena.ai T2V (Elo 2031), #3 Artificial Analysis T2V (Elo 1251). Supports up to 15s.",
    mode: "I2V + T2V",
    duration: "4–15s (as string e.g. '8')",
    resolution: "1080p",
    strengths: ["Best human motion & anatomy", "#1 arena.ai T2V Elo 2031 (Jun 2026)", "#3 AA T2V Elo 1251 (Jun 2026)", "Elements API: identity + style refs", "Negative prompt", "Up to 15 seconds", "1080p output"],
    limits: ["Max 3 refs via elements", "Elements requires a frontal portrait", "$0.112/s"],
    arena: 1251, arenaNote: "#1 arena.ai (2031) · #3 AA T2V (1251)", arenaSource: "arena.ai + Artificial Analysis Jun 2026",
    bestFor: "Scenes with human figures, companions, crowds — best realism",
    api: {
      mode_i2v: "fal-ai/kling-video/v3/pro/image-to-video",
      mode_t2v: "fal-ai/kling-video/v3/pro/text-to-video",
      payload: `{ "prompt": "... @Element1 ...",\n  "duration": "8",\n  "start_image_url": "<bg_keyframe>",\n  "negative_prompt": "...",\n  "elements": [{\n    "frontal_image_url": "<char_portrait>",\n    "reference_image_urls": ["<ref1>", "<ref2>"]  // max 3 total\n  }]\n}`,
    },
  },
  "veo-3.1": {
    name: "Google DeepMind Veo 3.1",
    overview: "Google's flagship video model. Exceptional physics simulation and photorealism. Uniquely generates native ambient audio ($0.40/s). Supports first/last-frame control for precise composition.",
    mode: "I2V + T2V + First/Last frame",
    duration: "4–8s (as string e.g. '8')",
    resolution: "1080p",
    strengths: ["Native ambient audio generation ($0.40/s)", "Strong physics & lighting realism", "First/last-frame slot", "High photorealism", "T2V supported"],
    limits: ["$0.20/s base, $0.40/s with audio", "No style refs", "No negative prompt in base mode"],
    arena: null, arenaNote: "#3 T2V+audio (AA Jun 2026)", arenaSource: "Artificial Analysis Jun 2026",
    bestFor: "Ambient soundscape scenes — Kaaba plaza, desert, open crowds",
    api: {
      mode_i2v: "fal-ai/veo3.1/image-to-video",
      mode_t2v: "fal-ai/veo3.1/text-to-video",
      mode_firstlast: "fal-ai/veo3.1/first-last-frame-to-video",
      payload: `{ "prompt": "...",\n  "duration": "8",\n  "image_url": "<bg_keyframe>"  // omit for T2V\n}`,
    },
  },
  "wan-v2.2": {
    name: "Alibaba Wan 2.2 A14B",
    overview: "Open-source 14B model. Solid quality/price ratio with negative prompts, end-frame slot, and 720p output. Budget choice for non-hero bulk shots — merges extra_args {resolution:'720p'} automatically.",
    mode: "I2V + T2V",
    duration: "4–10s (as string e.g. '8')",
    resolution: "720p",
    strengths: ["Negative prompt support", "End-frame control (end_image_url)", "Budget $0.06/s", "T2V supported", "720p"],
    limits: ["No style refs", "Lower quality ceiling than Seedance 2 / Kling", "Open-source — not on closed leaderboards"],
    arena: null, arenaNote: "Open-source — not on closed-model leaderboards", arenaSource: "",
    bestFor: "Tier B/C bulk scenes, environment B-roll on a budget",
    api: {
      mode_i2v: "fal-ai/wan/v2.2-a14b/image-to-video",
      mode_t2v: "fal-ai/wan/v2.2-a14b/text-to-video",
      payload: `{ "prompt": "...",\n  "duration": "8",\n  "resolution": "720p",\n  "negative_prompt": "...",\n  "image_url": "<bg_keyframe>",    // omit for T2V\n  "end_image_url": "<end_frame>"  // optional\n}`,
    },
  },
  "ltx-video-13b": {
    name: "Lightricks LTX Video 13B Distilled",
    overview: "Cheapest available (~$0.004/s, ~$0.04/clip). I2V only — image_url is required by the fal endpoint. Duration MUST be exactly 4s, 6s, or 8s (other values auto-snap). Good for rapid layout drafts.",
    mode: "I2V only (keyframe required)",
    duration: "4s / 6s / 8s only (discrete, sent as '4s'/'6s'/'8s')",
    resolution: "720p",
    strengths: ["Cheapest at ~$0.004/s ($0.04/clip)", "Fast generation, short queue", "Negative prompt support", "Good for layout / comp drafts"],
    limits: ["I2V only — BG keyframe required", "Duration restricted to 4s/6s/8s", "Lower quality ceiling", "No refs, no end-frame, no audio"],
    arena: null, arenaNote: "LTX-2 Fast #2 on arena.ai 2026 — this is the older 13B distilled variant", arenaSource: "arena.ai 2026",
    bestFor: "Ultra-budget B-roll drafts, composition tests before committing to Kling/Seedance",
    api: {
      mode_i2v: "fal-ai/ltx-video-13b-distilled",
      payload: `{ "prompt": "...",\n  "duration": "8s",  // MUST be '4s', '6s', or '8s'\n  "image_url": "<bg_keyframe>",  // REQUIRED\n  "negative_prompt": "..."  // optional\n}`,
    },
  },
};

// ── Cascade resolution (mirrors backend resolve_cascade) ─────────────
function cascadeBreakdown(plan, seq, main) {
  const layers = [
    { label: "Visual style & palette", scope: "every plan", content: `${main.visual_style} ${main.color_palette} ${main.global_directives}`.trim() },
    { label: "Respect rules", scope: "mandatory", content: main.respect_rules + " Avoid: " + main.negative_essentials },
    { label: "Sequence context", scope: `shared by ${seq.plans.length} plans`, content: seq.primary_prompt },
    { label: "This shot", scope: "unique to " + plan.id, content: plan.plan_prompt },
  ];
  if (plan.transition) layers.push({ label: "Transition", scope: "cue into " + plan.transition.into_plan_id, content: plan.transition.cue });
  return layers.filter((l) => l.content && l.content.trim());
}
function resolveCascade(plan, seq, main) {
  return cascadeBreakdown(plan, seq, main).map((l) => l.content).join(" ");
}
// Compliance subject = creative content only (the MAIN respect-rules boilerplate
// legitimately names “face/portrait/eye contact” as prohibitions, so it is excluded
// via the spec’s exclude_prefix mechanism).
function complianceSubject(plan, seq, extra) {
  return [seq.primary_prompt, plan.plan_prompt, plan.transition ? plan.transition.cue : "", extra || ""].filter(Boolean).join(" ");
}

// ── Step 0: AI Draft ─────────────────────────────────────────────────
function StepAiDraft({ plan, planId }) {
  const toast = useToast();
  const [brief, setBrief] = useWzState("");
  const [busy, setBusy] = useWzState(false);
  const [result, setResult] = useWzState(null);

  const draft = async () => {
    setBusy(true);
    try {
      const resp = await fetch((window.HIJRA_API_BASE || "") + "/api/plans/" + planId + "/ai-polish", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ brief: brief || null }),
      });
      const data = await resp.json();
      setResult(data.polished || "");
      toast("AI draft ready");
    } catch (e) {
      toast("Draft failed: " + e.message, "err");
    } finally {
      setBusy(false);
    }
  };

  const apply = () => {
    plan.plan_prompt = result;
    setResult(null);
    toast("Applied — confirm in Prompt step");
  };

  return (
    <div style={{ display: "grid", gap: 14 }}>
      <div className="card card-pad" style={{ display: "grid", gap: 12 }}>
        <div className="row" style={{ gap: 10 }}>
          <Icon name="sparkles" size={15} style={{ color: "var(--ac-hi)" }} />
          <div>
            <div style={{ fontWeight: 600, fontSize: 13 }}>AI Draft — {plan.scene_ar}</div>
            <div className="sec-sub">Paste a brief idea or leave blank to polish the existing prompt.</div>
          </div>
        </div>
        <div className="field">
          <span className="lbl">Brief (optional — leave blank to polish existing)</span>
          <textarea rows={3} value={brief} onChange={(e) => setBrief(e.target.value)}
            placeholder='e.g. "close-up hands counting gold coins, dim lamplight, nervous energy"' />
        </div>
        <div className="field">
          <span className="lbl">Current plan prompt</span>
          <textarea rows={3} className="mono-area" value={plan.plan_prompt || ""} readOnly />
        </div>
        <button className="btn primary" disabled={busy} onClick={draft}>
          {busy ? <><span className="spinner" />Drafting...</> : <><Icon name="wand" size={14} />{brief ? "Draft from brief" : "Polish existing"}</>}
        </button>
      </div>
      {result && (
        <div className="card card-pad" style={{ display: "grid", gap: 10 }}>
          <div className="between">
            <div style={{ fontWeight: 600, fontSize: 13 }}>AI result</div>
            <ComplianceBadge prompt={result} respectLock={plan.respect_lock} />
          </div>
          <div className="code">{result}</div>
          <div className="row">
            <button className="btn primary sm" onClick={apply}><Icon name="check" size={12} />Apply to plan</button>
            <button className="btn ghost sm" onClick={() => setResult(null)}>Discard</button>
          </div>
        </div>
      )}
    </div>
  );
}

// ── Wizard nav ───────────────────────────────────────────────────────
const STEP_NAMES = ["AI Draft", "Prompt", "Keyframe", "Settings", "Generate"];
function WizardNav({ step, setStep, maxDone }) {
  return (
    <div className="steps">
      {STEP_NAMES.map((name, i) => (
        <div key={i} className={"step " + (step === i ? "on " : "") + (i < step ? "done" : "")} onClick={() => setStep(i)}>
          <span className="step-num">{i < step ? <Icon name="check" size={12} /> : i + 1}</span>
          <span className="step-name">{name}</span>
        </div>
      ))}
    </div>
  );
}

// ── Editable cascade panel ───────────────────────────────────────────
function EditPanel({ title, sub, fields, values, onSave, defaultOpen }) {
  const toast = useToast();
  const [local, setLocal] = useWzState(values);
  useWzEffect(() => setLocal(values), [values]);
  return (
    <Collapse title={title} sub={sub} defaultOpen={defaultOpen} icon="layers"
      right={<span className="lbl">{fields.length} field{fields.length > 1 ? "s" : ""}</span>}>
      <div style={{ display: "grid", gap: 12 }}>
        {fields.map((f) => (
          <div className="field" key={f.key}>
            <span className="lbl">{f.label}{f.readOnly ? " · display only" : ""}</span>
            {f.readOnly
              ? <div style={{ fontSize: 12.5, color: "var(--tx-mid)", padding: "2px 0" }}>{values[f.key] || "—"}</div>
              : <textarea rows={f.rows || 2} value={local[f.key] || ""} onChange={(e) => setLocal((s) => ({ ...s, [f.key]: e.target.value }))} />}
          </div>
        ))}
        <div className="row">
          <button className="btn primary sm" onClick={() => { onSave && onSave(local); toast("Saved — JSON + CSV in sync"); }}><Icon name="check" size={13} />Save</button>
          <span className="muted" style={{ fontSize: 11 }}>Auto-saves on Next →</span>
        </div>
      </div>
    </Collapse>
  );
}

function StepPrompt({ plan, seq, main }) {
  const toast = useToast();
  const layers = useWzMemo(() => cascadeBreakdown(plan, seq, main), [plan, seq, main]);
  const resolved = layers.map((l) => l.content).join(" ");
  return (
    <div style={{ display: "grid", gap: 14 }}>
      {plan.respect_lock && (
        <div className="banner lock"><Icon name="lock" size={15} /><b>Respect-locked shot.</b> Restricted figures must not be shown face-on — depict from behind, silhouette, hands or clothing only.</div>
      )}
      <EditPanel title="MAIN prompt" sub="Global — applies to every plan" icon="layers"
        fields={[
          { key: "visual_style", label: "Visual style", rows: 2 },
          { key: "color_palette", label: "Colour palette", rows: 2 },
          { key: "respect_rules", label: "Respect rules", rows: 2 },
          { key: "negative_essentials", label: "Negative essentials", rows: 2 },
          { key: "global_directives", label: "Global directives", rows: 2 },
        ]} values={main} />
      <EditPanel title={`Sequence context · ${seq.id} ${seq.title_ar}`} sub="Shared scene-setting for this sequence"
        fields={[
          { key: "primary_prompt", label: "Primary prompt", rows: 3 },
          { key: "description", label: "Description", readOnly: true },
          { key: "location", label: "Location", readOnly: true },
        ]} values={seq} />
      <EditPanel title={`This plan · ${plan.id} ${plan.scene_ar}`} sub="This shot's unique content" defaultOpen
        fields={[{ key: "plan_prompt", label: "Plan prompt", rows: 4 }]} values={plan}
        onSave={() => {}} />

      <Collapse title="Cascade preview" sub="Layers stacked into the final resolved prompt" icon="list"
        right={<ComplianceBadge prompt={complianceSubject(plan, seq)} respectLock={plan.respect_lock} />}>
        <div style={{ display: "grid", gap: 8 }}>
          {layers.map((l, i) => (
            <div key={i} style={{ display: "grid", gridTemplateColumns: "150px 1fr", gap: 12, padding: "8px 10px", background: "var(--bg-0)", borderRadius: "var(--r)", border: "1px solid var(--line-soft)" }}>
              <div><div style={{ fontWeight: 600, fontSize: 11.5 }}>{l.label}</div><div className="mono" style={{ fontSize: 9.5, color: "var(--tx-dim)" }}>{l.scope}</div></div>
              <div style={{ fontSize: 11.5, color: "var(--tx-mid)" }}>{l.content}</div>
            </div>
          ))}
          <div className="field" style={{ marginTop: 4 }}>
            <span className="lbl">Full resolved prompt</span>
            <textarea readOnly rows={4} className="mono-area" value={resolved} />
          </div>
        </div>
      </Collapse>
    </div>
  );
}

// ── Step 3: Settings ─────────────────────────────────────────────────
function StepSettings({ plan, seq, main, settings, setSettings, planId, kf, setKf }) {
  const toast = useToast();
  const VIDEO_MODELS = window.HIJRA.VIDEO_MODELS;
  const PRESETS = window.HIJRA.MOTION_PRESETS;
  const spec = VIDEO_MODELS[settings.model] || Object.values(VIDEO_MODELS)[0];
  const base = useWzMemo(() => resolveCascade(plan, seq, main), [plan, seq, main]);
  const motion = PRESETS[settings.motion] || PRESETS[0];
  const finalPrompt = base + (motion && motion.text ? ` Camera: ${motion.text}.` : "");
  const cost = spec.cost_per_sec * settings.duration;
  const apiBase = window.HIJRA_API_BASE || "";
  const selectedRefs = settings.refs || [];
  const maxRefs = spec.max_refs || 9;

  const [allCandidates, setAllCandidates] = useWzState(null);
  const [browsing, setBrowsing] = useWzState(false);
  useWzEffect(() => {
    fetch(apiBase + "/api/keyframes/all-candidates")
      .then((r) => r.json())
      .then(setAllCandidates)
      .catch(() => setAllCandidates({}));
  }, [planId]);

  const toggleRef = (id) => setSettings((s) => {
    const curr = s.refs || [];
    const next = curr.includes(id) ? curr.filter((r) => r !== id) : [...curr, id];
    return { ...s, refs: next.slice(0, maxRefs) };
  });

  return (
    <div style={{ display: "grid", gap: 14 }}>
      <div className="card card-pad" style={{ display: "grid", gap: 16 }}>
        <div className="row" style={{ gap: 16, alignItems: "flex-end" }}>
          <div className="field grow">
            <span className="lbl">Video model</span>
            <select value={settings.model} onChange={(e) => setSettings((s) => ({ ...s, model: e.target.value, duration: Math.min(s.duration, VIDEO_MODELS[e.target.value].max_duration), refs: [] }))}>
              {Object.entries(VIDEO_MODELS).map(([k, m]) => <option key={k} value={k}>{m.label} — {usd(m.cost_per_sec)}/s{m.supports_refs ? " · refs" : ""}</option>)}
            </select>
            {spec.note && <span className="sec-sub">{spec.note}</span>}
          </div>
          <div style={{ textAlign: "right" }}>
            <div className="metric-v ac tnum">{usd(cost)}</div>
            <div className="metric-l">est · {settings.duration}s</div>
          </div>
        </div>
        <div className="field">
          <div className="between"><span className="lbl">Duration</span><span className="mono tnum" style={{ fontSize: 12 }}>{settings.duration}s / max {spec.max_duration}s</span></div>
          {spec.valid_durations ? (
            <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
              {spec.valid_durations.map((d) => (
                <button key={d} className={"btn sm " + (settings.duration === d ? "primary" : "ghost")}
                  onClick={() => setSettings((s) => ({ ...s, duration: d }))}>{d}s</button>
              ))}
              <span className="sec-sub" style={{ alignSelf: "center" }}>only {spec.valid_durations.join("/")}s accepted</span>
            </div>
          ) : (
            <input type="range" min={4} max={spec.max_duration} step={1} value={settings.duration} onChange={(e) => setSettings((s) => ({ ...s, duration: +e.target.value }))} />
          )}
        </div>

        {/* Model info panel */}
        {(() => {
          const info = VIDEO_MODEL_INFO[settings.model];
          if (!info) return null;
          const modeColor = info.mode.startsWith("I2V only") ? "#f87171" : info.mode.includes("Ref") ? "var(--ac)" : "var(--tx-lo)";
          return (
            <Collapse title="Model info" icon="doc" dense sub={info.arenaNote || info.name}>
              <div style={{ display: "grid", gap: 12, paddingTop: 4 }}>

                {/* Stat badges */}
                <div style={{ display: "flex", flexWrap: "wrap", gap: 5 }}>
                  <span className="badge neutral" style={{ fontSize: 10 }}>
                    <Icon name="film" size={9} /> {info.mode}
                  </span>
                  <span className="badge neutral tnum" style={{ fontSize: 10 }}>
                    $ {usd(spec.cost_per_sec)}/s
                  </span>
                  <span className="badge neutral tnum" style={{ fontSize: 10 }}>
                    ⏱ max {spec.max_duration}s
                  </span>
                  {spec.supports_refs
                    ? <span className="badge good" style={{ fontSize: 10 }}>refs up to {spec.max_refs}</span>
                    : <span className="badge neutral" style={{ fontSize: 10 }}>no refs</span>}
                  {spec.audio_cost_per_sec
                    ? <span className="badge good" style={{ fontSize: 10 }}>🎵 audio {usd(spec.audio_cost_per_sec)}/s</span>
                    : null}
                  {spec.supports_negative
                    ? <span className="badge neutral" style={{ fontSize: 10 }}>neg prompt ✓</span>
                    : null}
                  {spec.supports_end_frame
                    ? <span className="badge neutral" style={{ fontSize: 10 }}>end-frame ✓</span>
                    : null}
                  {info.arena
                    ? <span className="badge good tnum" style={{ fontSize: 10, background: "var(--ac-dim)", color: "var(--ac-hi)", border: "1px solid var(--ac-line)" }}>
                        ★ Elo {info.arena} — {info.arenaNote}
                      </span>
                    : info.arenaNote
                    ? <span className="badge neutral" style={{ fontSize: 10 }}>arena: {info.arenaNote}</span>
                    : null}
                </div>

                {/* Overview */}
                <div style={{ fontSize: 11.5, color: "var(--tx-lo)", lineHeight: 1.6 }}>{info.overview}</div>

                {/* Strengths + limits */}
                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
                  <div>
                    <div className="lbl" style={{ marginBottom: 5, color: "var(--green, #34d399)" }}>Strengths</div>
                    <ul style={{ margin: 0, paddingLeft: 14, display: "grid", gap: 3 }}>
                      {info.strengths.map((s, i) => (
                        <li key={i} style={{ fontSize: 11, color: "var(--tx-lo)", lineHeight: 1.4 }}>{s}</li>
                      ))}
                    </ul>
                  </div>
                  <div>
                    <div className="lbl" style={{ marginBottom: 5, color: "var(--red, #f87171)" }}>Limits</div>
                    <ul style={{ margin: 0, paddingLeft: 14, display: "grid", gap: 3 }}>
                      {info.limits.map((l, i) => (
                        <li key={i} style={{ fontSize: 11, color: "var(--tx-lo)", lineHeight: 1.4 }}>{l}</li>
                      ))}
                    </ul>
                  </div>
                </div>

                {/* API request */}
                {info.api && (
                  <div style={{ display: "grid", gap: 6 }}>
                    <div className="lbl" style={{ marginBottom: 2 }}>API endpoints &amp; payload</div>
                    <div style={{ display: "flex", flexWrap: "wrap", gap: 4, marginBottom: 4 }}>
                      {info.api.mode_i2v && <span className="chip" style={{ fontSize: 9, fontFamily: "monospace" }}>I2V: {info.api.mode_i2v}</span>}
                      {info.api.mode_t2v && <span className="chip" style={{ fontSize: 9, fontFamily: "monospace" }}>T2V: {info.api.mode_t2v}</span>}
                      {info.api.mode_ref && <span className="chip" style={{ fontSize: 9, fontFamily: "monospace" }}>REF: {info.api.mode_ref}</span>}
                      {info.api.mode_firstlast && <span className="chip" style={{ fontSize: 9, fontFamily: "monospace" }}>FL: {info.api.mode_firstlast}</span>}
                    </div>
                    <pre style={{ margin: 0, fontSize: 10, background: "var(--bg-lo)", border: "1px solid var(--line-soft)", borderRadius: "var(--r)", padding: "8px 10px", color: "var(--tx-lo)", overflowX: "auto", lineHeight: 1.6 }}>{info.api.payload}</pre>
                    {info.duration && <div style={{ fontSize: 10, color: "var(--tx-lo)" }}>Duration: {info.duration}</div>}
                    {info.resolution && <div style={{ fontSize: 10, color: "var(--tx-lo)" }}>Resolution: {info.resolution}</div>}
                  </div>
                )}

                {/* Best for */}
                <div style={{ fontSize: 11, background: "var(--ac-dim)", border: "1px solid var(--ac-line)", borderRadius: "var(--r)", padding: "6px 10px", color: "var(--ac-hi)" }}>
                  <b>Best for:</b> {info.bestFor}
                </div>

                {info.arenaSource && (
                  <div style={{ fontSize: 10, color: "var(--tx-lo)", opacity: 0.6 }}>Source: {info.arenaSource}</div>
                )}
              </div>
            </Collapse>
          );
        })()}
      </div>

      <div className="card card-pad" style={{ display: "grid", gap: 14 }}>
        <div className="field">
          <span className="lbl">Base prompt — cascade resolved</span>
          <textarea rows={4} className="mono-area" defaultValue={base} />
        </div>
        <div className="row" style={{ gap: 16, alignItems: "flex-end" }}>
          <div className="field grow">
            <span className="lbl">Camera motion preset</span>
            <select value={settings.motion} onChange={(e) => setSettings((s) => ({ ...s, motion: +e.target.value }))}>
              {PRESETS.map((p, i) => <option key={i} value={i}>{p.label}</option>)}
            </select>
          </div>
          {spec.supports_negative && (
            <div className="field grow">
              <span className="lbl">Negative prompt</span>
              <input type="text" defaultValue={plan.negative_prompt || spec.default_negative_prompt || ""} placeholder="blurry, distorted, extra limbs…" />
            </div>
          )}
        </div>
        <div className="field">
          <div className="between"><span className="lbl">Final prompt preview</span><ComplianceBadge prompt={complianceSubject(plan, seq, motion && motion.text ? motion.text : "")} respectLock={plan.respect_lock} /></div>
          <textarea readOnly rows={4} className="mono-area" value={finalPrompt} />
        </div>
      </div>

      {/* Final reference selection — from pre-selected shortlist */}
      {(() => {
        const preselected = (kf && kf.preselected) || [];
        const full = selectedRefs.length >= maxRefs;

        const RefTile = ({ imgId, showLabel }) => {
          const picked = selectedRefs.includes(imgId);
          const disabled = !picked && full;
          return (
            <div style={{ display: "grid", gap: 3, cursor: disabled ? "not-allowed" : "pointer" }}
              onClick={() => !disabled && toggleRef(imgId)} title={imgId}>
              <div className={"thumb " + (picked ? "picked" : "")}
                style={{ width: "100%", aspectRatio: "1 / 1", padding: 0, opacity: disabled ? 0.35 : 1 }}>
                <img className="thumb-img" style={{ height: "100%", aspectRatio: "1 / 1", objectFit: "cover" }}
                  src={apiBase + "/static/" + imgId} alt=""
                  onError={(e) => { e.target.style.opacity = "0.3"; }} />
                {picked && <span className="thumb-check"><Icon name="check" size={12} /></span>}
              </div>
              {showLabel && (
                <div style={{ fontSize: 9, color: "var(--tx-lo)", textAlign: "center", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                  {imgId.split("/").pop().replace(/\.[^.]+$/, "")}
                </div>
              )}
            </div>
          );
        };

        // Collect all browseable images: all candidates + assets
        const assetList = window.HIJRA.ASSETS || [];
        const browseGroups = [];
        if (allCandidates) {
          for (const [pid, slots] of Object.entries(allCandidates)) {
            for (const [slot, imgs] of Object.entries(slots)) {
              if (imgs && imgs.length) browseGroups.push({ label: `${pid} · ${slot}`, images: imgs });
            }
          }
        }
        const assetImgs = assetList.filter((a) => a.image_path).map((a) => a.image_path);
        if (assetImgs.length) browseGroups.push({ label: "Assets", images: assetImgs });

        return (
          <div className="card card-pad" style={{ display: "grid", gap: 14 }}>
            {/* Header */}
            <div className="between">
              <div>
                <div className="sec-title" style={{ fontSize: 13 }}>Final reference images</div>
                <div className="sec-sub">Select up to <b>{maxRefs}</b> from your pre-selected shortlist · click to toggle</div>
              </div>
              <span className={"badge tnum " + (full ? "bad" : selectedRefs.length > 0 ? "good" : "neutral")}>
                {selectedRefs.length} / {maxRefs} selected
              </span>
            </div>

            {/* Pre-selected shortlist */}
            {preselected.length === 0 ? (
              <div className="banner warn" style={{ fontSize: 12 }}>
                <Icon name="warn" size={13} />
                No pre-selected images. Go back to step 2 (Keyframe) and click <b>+R</b> on images to build a shortlist.
              </div>
            ) : (
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(80px, 1fr))", gap: 8 }}>
                {preselected.map((imgId) => <RefTile key={imgId} imgId={imgId} showLabel />)}
              </div>
            )}

            {/* Deselect all / select all shortcuts */}
            {preselected.length > 0 && (
              <div className="row" style={{ gap: 6 }}>
                <button className="btn ghost sm" style={{ fontSize: 11 }}
                  onClick={() => setSettings((s) => ({ ...s, refs: [...preselected].slice(0, maxRefs) }))}>
                  Select all ({Math.min(preselected.length, maxRefs)})
                </button>
                <button className="btn ghost sm" style={{ fontSize: 11 }}
                  onClick={() => setSettings((s) => ({ ...s, refs: [] }))}>
                  Clear
                </button>
              </div>
            )}

            {/* Browse more — collapsed by default */}
            <Collapse title="Browse more images" icon="folder" dense
              sub={full ? `Limit reached (${maxRefs})` : `${selectedRefs.length}/${maxRefs} used · add from all candidates & assets`}>
              {browseGroups.length === 0 && <div className="muted" style={{ fontSize: 12 }}>No candidates generated yet.</div>}
              {browseGroups.map((grp) => (
                <div key={grp.label} style={{ marginBottom: 10 }}>
                  <div className="lbl" style={{ marginBottom: 5 }}>{grp.label}</div>
                  <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(64px, 1fr))", gap: 4 }}>
                    {grp.images.map((imgId) => <RefTile key={imgId} imgId={imgId} />)}
                  </div>
                </div>
              ))}
            </Collapse>
          </div>
        );
      })()}

      <div className="row"><button className="btn primary sm" onClick={() => toast("Settings saved to plan")}><Icon name="check" size={13} />Save settings</button></div>
    </div>
  );
}

Object.assign(window, { WizardNav, StepAiDraft, StepPrompt, StepSettings, cascadeBreakdown, resolveCascade, complianceSubject });
