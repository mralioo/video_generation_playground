// results.jsx — Step 4 (Review & Generate) + Results section (clips list).
const { useState: useRsState, useEffect: useRsEffect, useRef: useRsRef, useMemo: useRsMemo } = React;

// ── Step 4: Review & Generate ────────────────────────────────────────
function modeFor(spec, kf) {
  if (spec.ref_style && (kf.char || (kf.useTransition))) return "ref";
  if (kf.bg) return "i2v";
  return "t2v";
}

function StepGenerate({ planId, plan, seq, main, kf, settings, onGenerated }) {
  const toast = useToast();
  const VIDEO_MODELS = window.HIJRA.VIDEO_MODELS;
  const spec = VIDEO_MODELS[settings.model];
  const PRESETS = window.HIJRA.MOTION_PRESETS;
  const base = resolveCascade(plan, seq, main);
  const motion = PRESETS[settings.motion];
  const idx = seq.plans.findIndex((p) => p.id === planId);
  const prevPlan = idx > 0 ? seq.plans[idx - 1] : null;
  const usePrev = kf.useTransition && (prevPlan || kf.prevOverride);

  // build @Element annotations
  const ann = [];
  let slot = 1;
  if (kf.char) ann.push(`@Element${slot++} is the character portrait — match this character's appearance and clothing exactly`);
  if (usePrev) ann.push(`@Element${slot++} is the final frame of the preceding shot — ensure seamless visual continuity from it`);
  const finalPrompt = base + (motion && motion.text ? ` Camera: ${motion.text}.` : "") + (ann.length ? ". " + ann.join(". ") + "." : "");
  const mode = modeFor(spec, kf);
  const cost = spec.cost_per_sec * settings.duration;
  const subject = complianceSubject(plan, seq, motion && motion.text ? motion.text : "");
  const compliance = checkCompliance(subject, plan.respect_lock);
  const needsKf = !!spec.requires_keyframe;
  const blocked = (plan.respect_lock && !kf.bg) || (needsKf && !kf.bg) || !compliance.ok;

  const [job, setJob] = useRsState(null); // {status, elapsed}
  const timer = useRsRef(null);
  useRsEffect(() => () => clearInterval(timer.current), []);

  const apiBody = mode === "ref" && spec.ref_style === "elements"
    ? { prompt: finalPrompt, duration: String(settings.duration), start_image_url: "<bg_kf_url>", elements: [{ reference_image_urls: [kf.char ? "<char_kf_portrait>" : null, usePrev ? "<transition_kf_prev_plan>" : null].filter(Boolean) }], generate_audio: false }
    : mode === "ref"
    ? { prompt: finalPrompt, image_urls: ["<bg_kf_url>", kf.char ? "<char_kf_portrait>" : null, usePrev ? "<transition_kf_prev>" : null].filter(Boolean) }
    : mode === "i2v" ? { prompt: finalPrompt, image_url: "<bg_kf_url>", duration: String(settings.duration) }
    : { prompt: finalPrompt, duration: String(settings.duration) };

  const run = async () => {
    setJob({ status: "running", elapsed: 0 });
    let e = 0;
    timer.current = setInterval(() => { e += 1; setJob((j) => ({ ...j, elapsed: e })); }, 1000);

    const apiBase = window.HIJRA_API_BASE || "";
    try {
      const resp = await fetch(apiBase + "/api/generate/video", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          plan_id: planId,
          prompt: finalPrompt,
          model_key: settings.model,
          duration: settings.duration,
          bg_kf_path: kf.bg || null,
          char_kf_path: kf.char || null,
          use_transition: !!usePrev,
          transition_kf_path: usePrev ? (kf.prevOverride || `keyframes/${seq.id}/${prevPlan.id}.png`) : null,
          negative_prompt: plan.negative_prompt || spec.default_negative_prompt || "",
          extra_ref_paths: settings.refs || [],
        }),
      });
      if (!resp.ok) throw new Error("HTTP " + resp.status);
      const { job_id } = await resp.json();

      const poll = setInterval(async () => {
        try {
          const job = await fetch(apiBase + "/api/jobs/" + job_id).then((r) => r.json());
          if (job.status === "done") {
            clearInterval(poll);
            clearInterval(timer.current);
            setJob({ status: "done", elapsed: e });
            const rec = { ...job.result, approved: false, notes: job.result.notes || "" };
            onGenerated(rec);
            toast(`✓ Done — ${rec.elapsed_s}s — ${usd(cost)} → ${rec.filename}`);
            setTimeout(() => setJob(null), 1500);
          } else if (job.status === "error") {
            clearInterval(poll);
            clearInterval(timer.current);
            setJob(null);
            toast(`✗ Generation failed: ${job.error}`, "err");
          }
        } catch (_) { /* keep polling */ }
      }, 4000);
    } catch (err) {
      clearInterval(timer.current);
      setJob(null);
      toast(`✗ Error: ${err.message}`, "err");
    }
  };

  const Metric = ({ v, l, ac }) => <div className="metric"><div className={"metric-v tnum " + (ac ? "ac" : "")}>{v}</div><div className="metric-l">{l}</div></div>;
  const apiBase = window.HIJRA_API_BASE || "";
  const slotView = (label, tag, val, tone, disabledNote) => (
    <div className="slot" style={{ gap: 8 }}>
      <div className="slot-hd"><div className="grow"><div style={{ fontWeight: 600, fontSize: 12 }}>{label}</div><div className="slot-tag">{tag}</div></div></div>
      <div className="slot-body">{val ? <Frame src={apiBase + "/static/" + val} style={{ width: "100%", height: "100%" }} tone={tone} label={val.split("/").pop()} /> : <div className="slot-empty">{disabledNote}</div>}</div>
    </div>
  );

  return (
    <div style={{ display: "grid", gap: 16 }}>
      <div className="metrics" style={{ gridTemplateColumns: "repeat(3,1fr)" }}>
        <Metric v={spec.label} l="model" />
        <Metric v={settings.duration + "s"} l="duration" />
        <Metric v={usd(cost)} l="est. cost" ac />
      </div>

      <div className="banner info">
        <Icon name="cube" size={15} style={{ color: "var(--ac-hi)" }} />
        <span>
          Will call <b className="mono" style={{ color: "var(--tx-hi)" }}>{mode}</b>
          {" · "}BG {kf.bg ? "✓" : <span style={{ color: "var(--danger, #f87171)" }}>{needsKf ? "✗ required" : "—"}</span>}
          {spec.ref_style === "elements" && <>{" · "}char @Elem1 {kf.char ? "✓" : "—"} · transition @Elem2 {usePrev ? "✓" : "—"}</>}
          {spec.supports_refs && <>{" · "}refs {(settings.refs || []).length}/{spec.max_refs || 0}</>}
        </span>
      </div>

      <div className="slots-grid">
        {slotView("BG / Place", "start_image_url", kf.bg, "warm", "none — text-to-video mode")}
        {slotView("Character", "@Element1", kf.char, "char", "none")}
        {slotView("Prev frame", "@Element2", usePrev ? (kf.prevOverride || `keyframes/${seq.id}/${prevPlan.id}.png`) : null, "night", "transition disabled")}
      </div>

      {spec.supports_refs && (settings.refs || []).length > 0 && (
        <div className="card card-pad" style={{ display: "grid", gap: 8 }}>
          <div className="lbl">Reference images ({settings.refs.length} / {spec.max_refs})</div>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            {settings.refs.map((imgId) => (
              <div key={imgId} style={{ width: 64, height: 64, borderRadius: "var(--r)", overflow: "hidden", border: "1px solid var(--line-soft)", flexShrink: 0 }}>
                <img src={apiBase + "/static/" + imgId} alt="" style={{ width: "100%", height: "100%", objectFit: "cover" }} onError={(e) => { e.target.style.opacity = "0.3"; }} />
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="field">
        <div className="between"><span className="lbl">Final prompt (with @Element annotations)</span><ComplianceBadge prompt={subject} respectLock={plan.respect_lock} showDetail /></div>
        <textarea readOnly rows={4} className="mono-area" value={finalPrompt} />
      </div>

      <Collapse title="API request preview" icon="send" sub={spec.endpoint_i2v}>
        <div className="code">{JSON.stringify(apiBody, null, 2)}</div>
      </Collapse>

      {plan.respect_lock && !kf.bg && <div className="banner warn"><Icon name="warn" size={15} />Respect-locked shots require a BG keyframe. Go to step 2 (Keyframe) and assign a BG image.</div>}
      {needsKf && !kf.bg && <div className="banner warn"><Icon name="warn" size={15} /><b>{spec.label}</b> is I2V only — requires a BG keyframe. Go to step 2 (Keyframe), generate candidates, and assign one to the BG slot.</div>}

      <button className="btn primary big full" disabled={blocked} onClick={run}>
        <Icon name="play" size={16} />Generate video — {usd(cost)}
      </button>

      {job && (
        <div className="scrim">
          <div className="modal" style={{ padding: 26, textAlign: "center" }}>
            {job.status === "running" ? (
              <>
                <div className="spinner big" style={{ margin: "0 auto 16px" }} />
                <div style={{ fontWeight: 600, fontSize: 15 }}>Rendering on fal.ai…</div>
                <div className="muted" style={{ fontSize: 12, margin: "4px 0 16px" }}>{spec.label} · {mode} · typically 1–5 min</div>
                <div className="mono tnum" style={{ fontSize: 13, color: "var(--ac-hi)" }}>elapsed {job.elapsed}s</div>
                <div style={{ marginTop: 18 }}><button className="btn ghost sm" onClick={() => { clearInterval(timer.current); setJob(null); }}>Cancel</button></div>
              </>
            ) : (
              <>
                <div className="status-dot" style={{ width: 44, height: 44, margin: "0 auto 14px", background: "var(--ac-dim)", color: "var(--ac)", borderRadius: 12 }}><Icon name="check" size={26} /></div>
                <div style={{ fontWeight: 600, fontSize: 15 }}>Generation complete</div>
                <div className="muted" style={{ fontSize: 12, marginTop: 4 }}>Saved to raw_clips/ · auto-exported</div>
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

// ── Results section ──────────────────────────────────────────────────
function VideoStub({ approved, label, filename }) {
  const [playing, setPlaying] = useRsState(false);
  const apiBase = window.HIJRA_API_BASE || "";
  const src = filename ? `${apiBase}/static/raw_clips/${filename}` : null;
  if (src && playing) {
    return (
      <div style={{ borderRadius: "var(--r)", overflow: "hidden", border: "1px solid var(--line)" }}>
        <video src={src} controls autoPlay style={{ width: "100%", display: "block", maxHeight: 400 }} onEnded={() => setPlaying(false)} />
      </div>
    );
  }
  return (
    <div style={{ position: "relative", borderRadius: "var(--r)", overflow: "hidden", border: "1px solid var(--line)" }}>
      <Frame className="" style={{ aspectRatio: "21/9", width: "100%" }} tone={approved ? "warm" : "night"} label={label} />
      <button onClick={() => setPlaying(true)} style={{ position: "absolute", inset: 0, display: "grid", placeItems: "center", background: "oklch(0.1 0 0 / 0.25)", border: "none", cursor: "pointer" }}>
        <span className="status-dot" style={{ width: 48, height: 48, borderRadius: "50%", background: "oklch(0.16 0 0 / 0.7)", color: "var(--tx-hi)", backdropFilter: "blur(4px)" }}>
          <Icon name="play" size={20} />
        </span>
      </button>
      <div style={{ position: "absolute", bottom: 8, left: 8 }}><span className="chip mono" style={{ fontSize: 10 }}>{src ? "click to play" : "no file"}</span></div>
    </div>
  );
}

function ClipCard({ clip, onApprove, isApprovedOne }) {
  const toast = useToast();
  const [open, setOpen] = useRsState(false);
  const VIDEO_MODELS = window.HIJRA.VIDEO_MODELS;
  return (
    <div className="card" style={{ overflow: "hidden", borderColor: clip.approved ? "var(--ac-line)" : "var(--line-soft)" }}>
      <div className="collapse-hd" onClick={() => setOpen(!open)} style={{ padding: "11px 14px" }}>
        <Icon name="chevR" size={14} className="chev" style={{ transform: open ? "rotate(90deg)" : "" }} />
        <span className="status-dot" style={{ background: clip.mode === "ref" ? "oklch(0.76 0.15 158 / 0.16)" : "var(--bg-3)", color: clip.mode === "ref" ? "var(--ac)" : "var(--tx-mid)" }}><Icon name="film" size={11} /></span>
        <div className="grow" style={{ minWidth: 0 }}>
          <div className="mono ellip" style={{ fontSize: 11.5, color: "var(--tx-hi)" }}>{clip.filename}</div>
          <div className="row" style={{ gap: 8, fontSize: 10.5, color: "var(--tx-lo)", marginTop: 2 }}>
            <span>{clip.model_label}</span><span>·</span><span className="badge neutral" style={{ padding: "0 6px", fontSize: 9.5 }}>{clip.mode}</span><span>·</span><span className="tnum">{clip.duration_s}s</span><span>·</span><span className="tnum">{usd(clip.cost_usd)}</span><span>·</span><span>{clip.generated_at}</span>
          </div>
        </div>
        {clip.approved && <span className="badge ok"><Icon name="check" size={11} />approved</span>}
      </div>
      {open && (
        <div style={{ padding: "0 14px 14px", borderTop: "1px solid var(--line-soft)", display: "grid", gap: 12, paddingTop: 12 }}>
          <VideoStub approved={clip.approved} label={clip.filename} filename={clip.filename} />
          <div style={{ display: "grid", gridTemplateColumns: "repeat(4,1fr)", gap: 8 }}>
            {[["model", clip.model_label], ["mode", clip.mode], ["duration", clip.duration_s + "s"], ["cost", usd(clip.cost_usd)], ["generated", clip.generated_at], ["elapsed", clip.elapsed_s + "s"], ["bg kf", clip.bg_kf_path ? "✓" : "—"], ["char kf", clip.char_kf_path ? "✓" : "—"]].map(([k, v]) => (
              <div key={k} style={{ background: "var(--bg-0)", borderRadius: "var(--r)", padding: "7px 9px" }}>
                <div className="lbl" style={{ fontSize: 9 }}>{k}</div><div className="mono ellip" style={{ fontSize: 11, color: "var(--tx-mid)" }}>{v}</div>
              </div>
            ))}
          </div>
          <Collapse title="Prompt used" dense><div className="code">{clip.prompt}</div></Collapse>
          <Collapse title="API request sent" icon="send" dense><div className="code">{JSON.stringify({ endpoint: clip.endpoint, prompt: clip.prompt.slice(0, 80) + "…", duration: String(clip.duration_s), start_image_url: clip.bg_kf_path ? "fal.cdn/…" : undefined }, null, 2)}</div></Collapse>
          <div className="field"><span className="lbl">Notes</span><input type="text" defaultValue={clip.notes} placeholder="add a note…"
            onBlur={(e) => {
              const apiBase = window.HIJRA_API_BASE || "";
              fetch(`${apiBase}/api/clips/${clip.scene_id}/${clip.filename}/notes`, {
                method: "PATCH", headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ notes: e.target.value }),
              }).then(() => toast("Note saved")).catch(() => toast("Failed to save note", "err"));
            }} /></div>
          <div className="row">
            {!clip.approved && <button className="btn primary sm" onClick={() => {
              const apiBase = window.HIJRA_API_BASE || "";
              fetch(`${apiBase}/api/clips/${clip.scene_id}/${clip.filename}/approve`, { method: "POST" })
                .then(() => { onApprove(clip); toast("✓ Approved → approved/" + clip.scene_id + ".mp4"); })
                .catch(() => toast("Approve failed", "err"));
            }}><Icon name="check" size={13} />Approve this clip</button>}
            <a className="btn sm" href={(window.HIJRA_API_BASE || "") + "/static/raw_clips/" + clip.filename} download={clip.filename}>
              <Icon name="download" size={13} />Download
            </a>
          </div>
        </div>
      )}
    </div>
  );
}

function Results({ planId, clips, onApprove }) {
  const approved = clips.find((c) => c.approved);
  const list = clips.slice().reverse();
  return (
    <div style={{ display: "grid", gap: 14 }}>
      <div className="between">
        <div className="sec-title">Results</div>
        <span className="chip"><Icon name="film" size={12} />{clips.length} generation{clips.length !== 1 ? "s" : ""}</span>
      </div>
      {approved && (
        <div className="card" style={{ overflow: "hidden", border: "1px solid var(--ac-line)" }}>
          <div className="row" style={{ gap: 8, padding: "10px 14px", background: "var(--ac-dim)" }}>
            <Icon name="check" size={15} style={{ color: "var(--ac-hi)" }} /><b style={{ color: "var(--ac-hi)", fontSize: 12.5 }}>Approved clip</b>
            <span className="mono" style={{ marginLeft: "auto", fontSize: 10.5, color: "var(--tx-lo)" }}>approved/{seqIdOf(planId)}/{planId}.mp4</span>
          </div>
          <div style={{ padding: 14 }}><VideoStub approved label={approved.filename} filename={approved.filename} /></div>
        </div>
      )}
      {clips.length === 0 ? (
        <div className="card card-pad muted" style={{ textAlign: "center", fontSize: 12.5 }}>No generations yet for this shot. Complete the wizard and hit Generate.</div>
      ) : (
        <div style={{ display: "grid", gap: 8 }}>
          {list.map((c, i) => <ClipCard key={c.filename + i} clip={c} onApprove={onApprove} />)}
        </div>
      )}
    </div>
  );
}

Object.assign(window, { StepGenerate, Results, ClipCard });
