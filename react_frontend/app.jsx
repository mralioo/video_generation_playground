// app.jsx — root: routing, per-plan state, wizard + results, tweaks.
const { useState: useAppState, useEffect: useAppEffect, useMemo: useAppMemo } = React;

const TWEAK_DEFAULTS = /*EDITMODE-BEGIN*/{
  "kfMode": "both",
  "accent": "#34d399",
  "density": "dense"
}/*EDITMODE-END*/;

const ACCENTS = {
  "#34d399": { ac: "oklch(0.74 0.15 158)", hi: "oklch(0.82 0.15 158)", on: "oklch(0.18 0.02 158)", h: 158 },
  "#fbbf24": { ac: "oklch(0.80 0.13 85)",  hi: "oklch(0.87 0.13 85)",  on: "oklch(0.20 0.03 85)",  h: 85 },
  "#818cf8": { ac: "oklch(0.72 0.14 274)", hi: "oklch(0.80 0.14 274)", on: "oklch(0.18 0.03 274)", h: 274 },
  "#22d3ee": { ac: "oklch(0.78 0.12 210)", hi: "oklch(0.85 0.12 210)", on: "oklch(0.18 0.03 210)", h: 210 },
};

// default per-plan keyframe state derived from status
function initKf(planId) {
  const { seq } = findPlan(planId);
  const st = window.HIJRA.STATUS[planId] || {};
  return {
    bg: seq && st.has_keyframe ? `keyframes/${seq.id}/${planId}.png` : null,
    char: seq && st.has_keyframe && st.respect_lock ? `keyframes/${seq.id}/${planId}_char.png` : null,
    useTransition: false, prevOverride: null, preselected: [], picked: null, dragging: null,
  };
}

function PlanPage({ planId, setPlanId }) {
  const main = window.HIJRA.MAIN_PROMPT;
  const { plan, seq } = findPlan(planId);
  const t = window.__tweaks || {};
  const kfMode = t.kfMode || "both";

  const LS = "hijra:" + planId;
  const [step, setStep] = useAppState(0);
  const [kf, setKf] = useAppState(() => initKf(planId));
  const [settings, setSettings] = useAppState(() => ({ model: plan.model, duration: plan.duration, motion: 1, refs: [] }));
  const [clips, setClips] = useAppState(() => (window.HIJRA.CLIPS[planId] || []).slice());

  // reset state on plan change; restore step + persisted slots from localStorage / API
  useAppEffect(() => {
    setKf(initKf(planId));
    setSettings({ model: plan.model, duration: plan.duration, motion: 1, refs: [] });
    setClips((window.HIJRA.CLIPS[planId] || []).slice());
    try { const s = JSON.parse(localStorage.getItem("hijra:" + planId) || "{}"); setStep(s.step || 0); } catch (e) { setStep(0); }
    // Load persisted slots so kf.bg/char survive plan-switches without going through step 2
    const apiBase = window.HIJRA_API_BASE || "";
    fetch(apiBase + "/api/plans/" + planId + "/slots")
      .then((r) => r.ok ? r.json() : null)
      .then((slots) => {
        if (slots && (slots.bg || slots.char || slots.prevOverride)) {
          setKf((prev) => ({
            ...prev,
            bg: slots.bg || prev.bg,
            char: slots.char || prev.char,
            useTransition: slots.useTransition ?? prev.useTransition,
            prevOverride: slots.prevOverride || prev.prevOverride,
          }));
        }
      })
      .catch(() => {});
  }, [planId]);
  useAppEffect(() => { try { localStorage.setItem(LS, JSON.stringify({ step })); } catch (e) {} }, [step]);
  // sync preselected refs → settings when entering step 2 (Settings), only if model supports refs
  useAppEffect(() => {
    if (step === 2 && kf.preselected && kf.preselected.length > 0) {
      const specNow = (window.HIJRA.VIDEO_MODELS || {})[settings.model] || {};
      if ((specNow.max_refs || 0) > 0) {
        setSettings((s) => ({ ...s, refs: [...kf.preselected] }));
      }
    }
  }, [step, planId]);

  const approve = (clip) => setClips((cs) => cs.map((c) => ({ ...c, approved: c.filename === clip.filename })));
  const onGenerated = (rec) => { window.HIJRA.CLIPS[planId] = [...(window.HIJRA.CLIPS[planId] || []), rec]; setClips((cs) => [...cs, rec]); };

  return (
    <div className="page" style={{ display: "grid", gap: 18 }}>
      <WizardNav step={step} setStep={setStep} />
      <div>
        {step === 0 && <StepPrompt plan={plan} seq={seq} main={main} />}
        {step === 1 && <ErrorBoundary><StepKeyframe planId={planId} kf={kf} setKf={setKf} mode={kfMode} /></ErrorBoundary>}
        {step === 2 && <StepSettings plan={plan} seq={seq} main={main} settings={settings} setSettings={setSettings} planId={planId} kf={kf} setKf={setKf} />}
        {step === 3 && <StepGenerate planId={planId} plan={plan} seq={seq} main={main} kf={kf} settings={settings} onGenerated={onGenerated} />}
      </div>
      <div className="between" style={{ borderTop: "1px solid var(--line-soft)", paddingTop: 14 }}>
        <button className="btn" disabled={step === 0} onClick={() => setStep(step - 1)}><Icon name="arrowL" size={14} />Back</button>
        <span className="lbl">Step {step + 1} of 4</span>
        {step < 3
          ? <button className="btn primary" onClick={() => setStep(step + 1)}>Next<Icon name="arrowR" size={14} /></button>
          : <span style={{ width: 80 }} />}
      </div>
      <div className="divider" />
      <Results planId={planId} clips={clips} onApprove={approve} />
    </div>
  );
}

function EmptyPlan() {
  return (
    <div className="page" style={{ display: "grid", placeItems: "center", minHeight: "60vh" }}>
      <div style={{ textAlign: "center", maxWidth: 360 }}>
        <div className="brand-mark" style={{ width: 52, height: 52, margin: "0 auto 16px", borderRadius: 13 }}><Icon name="film" size={28} /></div>
        <div className="sec-title" style={{ fontSize: 17 }}>Select a shot to begin</div>
        <div className="sec-sub" style={{ marginTop: 6 }}>Pick a plan from the sequence list on the left to open the 4-step generation wizard.</div>
      </div>
    </div>
  );
}

function App() {
  const [t, setTweak] = useTweaks(TWEAK_DEFAULTS);
  window.__tweaks = t;
  const [page, setPage] = useAppState("manage");
  const [planId, setPlanId] = useAppState(() => {
    const seqs = window.HIJRA.SEQUENCES;
    return seqs[0]?.plans[0]?.id || null;
  });

  // apply tweaks → CSS vars
  useAppEffect(() => {
    const a = ACCENTS[t.accent] || ACCENTS["#34d399"];
    const r = document.documentElement.style;
    r.setProperty("--ac", a.ac); r.setProperty("--ac-hi", a.hi); r.setProperty("--on-ac", a.on);
    r.setProperty("--ac-dim", `oklch(${a.ac.match(/[\d.]+/g).slice(0,3).join(" ")} / 0.16)`);
    r.setProperty("--ac-line", `oklch(${a.ac.match(/[\d.]+/g).slice(0,3).join(" ")} / 0.45)`);
    document.body.style.fontSize = t.density === "comfy" ? "13.5px" : t.density === "compact" ? "12px" : "13px";
  }, [t.accent, t.density]);

  // keyboard nav 1-4
  useAppEffect(() => {
    const h = (e) => {
      if (e.target.tagName === "INPUT" || e.target.tagName === "TEXTAREA" || e.target.tagName === "SELECT") return;
      const map = { "1": "manage", "2": "plan", "3": "assets", "4": "timeline" };
      if (map[e.key]) setPage(map[e.key]);
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, []);

  return (
    <div className={"shell " + (page !== "plan" ? "no-scenes" : "")}>
      <Sidebar page={page} onPage={setPage} selectedPlan={planId} onSelectPlan={(p) => { setPlanId(p); setPage("plan"); }} />
      <div className="main">
        <Topbar page={page} selectedPlan={page === "plan" ? planId : null}>
          {page === "plan" && planId && (() => { const { plan } = findPlan(planId); return (
            <div className="row" style={{ gap: 8 }}>
              <span className={"badge tier-" + plan.tier}>Tier {plan.tier}</span>
              <span className="badge neutral">{plan.priority}</span>
              {plan.respect_lock && <span className="badge lock"><Icon name="lock" size={11} />locked</span>}
            </div>
          ); })()}
        </Topbar>
        <div className="content">
          {page === "manage" && <ManagePage onSelectPlan={(p) => { setPlanId(p); setPage("plan"); }} />}
          {page === "plan" && (planId ? <PlanPage planId={planId} setPlanId={setPlanId} /> : <EmptyPlan />)}
          {page === "assets" && <AssetsPage />}
          {page === "timeline" && <TimelinePage onSelectPlan={(p) => { setPlanId(p); setPage("plan"); }} />}
        </div>
      </div>

      <TweaksPanel>
        <TweakSection label="Keyframe interaction" />
        <TweakRadio label="Pick & place mode" value={t.kfMode}
          options={["drag", "carry", "both"]}
          onChange={(v) => setTweak("kfMode", v)} />
        <div style={{ fontSize: 10.5, color: "var(--tx-lo)", padding: "0 2px 4px", lineHeight: 1.4 }}>
          {t.kfMode === "drag" ? "Drag images straight onto a slot." : t.kfMode === "carry" ? "Click to carry, then “Place here”." : "Both: drag, or click-to-carry."}
        </div>
        <TweakSection label="Appearance" />
        <TweakColor label="Accent" value={t.accent}
          options={["#34d399", "#fbbf24", "#818cf8", "#22d3ee"]}
          onChange={(v) => setTweak("accent", v)} />
        <TweakRadio label="Density" value={t.density}
          options={["compact", "dense", "comfy"]}
          onChange={(v) => setTweak("density", v)} />
      </TweaksPanel>
    </div>
  );
}

window.__hijraLoader
  .then(() => {
    ReactDOM.createRoot(document.getElementById("root")).render(
      <ToastProvider><App /></ToastProvider>
    );
  })
  .catch((err) => {
    document.getElementById("root").innerHTML =
      `<div style="padding:48px;color:#f87171;font-family:monospace;font-size:13px">
        <b>Failed to connect to backend</b><br/><br/>
        ${err.message}<br/><br/>
        <span style="color:#6b7280">Make sure the FastAPI server is running on port 8000.<br/>
        Dev: <code>uvicorn backend.server:app --reload</code><br/>
        Docker: <code>docker compose up</code></span>
      </div>`;
  });
