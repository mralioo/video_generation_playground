// keyframe.jsx — Step 2: slot overview + drag/drop image pool + generate panels.
const { useState: useKfState, useMemo: useKfMemo, useEffect: useKfEffect } = React;

const kfApi = () => window.HIJRA_API_BASE || "";

// Build image pool for a plan from real REF_CATEGORIES + filesystem candidates
function buildPool(planId, candidates, allCandidates) {
  const { plan, seq } = findPlan(planId);
  const st = window.HIJRA.STATUS[planId] || {};
  const cat = window.HIJRA.REF_CATEGORIES;

  const catTone = (name) => name.startsWith("costume") ? "char" : name.includes("desert") || name.includes("night") ? "night" : "warm";

  const groups = [];

  // ① Generated keyframe candidates FIRST — most relevant for assignment
  if (candidates && candidates.bg && candidates.bg.length) {
    groups.push({
      key: "bg",
      kind: "cand",
      label: "kf · bg candidates",
      images: candidates.bg.map((p) => ({ id: p, name: p.split("/").pop().replace(/\.[^.]+$/, ""), tone: "warm" })),
    });
  }
  if (candidates && candidates.char && candidates.char.length) {
    groups.push({
      key: "char",
      kind: "cand",
      label: "kf · char candidates",
      images: candidates.char.map((p) => ({ id: p, name: p.split("/").pop().replace(/\.[^.]+$/, ""), tone: "char" })),
    });
  }

  // ② All candidates from OTHER plans (grouped by plan)
  if (allCandidates) {
    for (const [pid, slots] of Object.entries(allCandidates)) {
      if (pid === planId) continue; // current plan already shown above
      for (const [slot, imgs] of Object.entries(slots)) {
        if (!imgs || !imgs.length) continue;
        groups.push({
          key: `allcand:${pid}:${slot}`,
          kind: "allcand",
          label: `${pid} · ${slot}`,
          images: imgs.map((p) => ({ id: p, name: p.split("/").pop().replace(/\.[^.]+$/, ""), tone: slot === "char" ? "char" : "warm" })),
        });
      }
    }
  }

  // ④ Assets with generated images
  const assetList = window.HIJRA.ASSETS || [];
  const assetChars = assetList.filter((a) => a.type === "character" && a.image_path);
  const assetPlaces = assetList.filter((a) => a.type === "place" && a.image_path);
  if (assetChars.length) {
    groups.push({
      key: "assets:char",
      kind: "asset",
      label: "assets · characters",
      images: assetChars.map((a) => ({ id: a.image_path, name: a.name, tone: "char" })),
    });
  }
  if (assetPlaces.length) {
    groups.push({
      key: "assets:place",
      kind: "asset",
      label: "assets · places",
      images: assetPlaces.map((a) => ({ id: a.image_path, name: a.name, tone: "warm" })),
    });
  }

  // ⑤ Saved single keyframes from ALL other plans (BG + CHAR slots)
  const STATUS = window.HIJRA.STATUS || {};
  const SEQS = window.HIJRA.SEQUENCES || [];
  const pastBg = [];
  const pastChar = [];
  for (const s of SEQS) {
    for (const p of s.plans) {
      if (p.id === planId) continue;
      const seqId = p.id.split("P")[0];
      if (STATUS[p.id] && STATUS[p.id].has_keyframe) {
        pastBg.push({ id: `keyframes/${seqId}/${p.id}.png`, name: p.id + (p.scene_ar ? " · " + p.scene_ar : ""), tone: "warm" });
      }
      if (STATUS[p.id] && STATUS[p.id].has_char_keyframe) {
        pastChar.push({ id: `keyframes/${seqId}/${p.id}_char.png`, name: p.id + " char" + (p.scene_ar ? " · " + p.scene_ar : ""), tone: "char" });
      }
    }
  }
  if (pastBg.length) groups.push({ key: "past:bg", kind: "past", label: "past · bg frames", images: pastBg });
  if (pastChar.length) groups.push({ key: "past:char", kind: "past", label: "past · char frames", images: pastChar });

  // ⑥ Ref categories (static refs/ folder)
  for (const c of cat) {
    groups.push({
      key: "ref:" + c.name,
      kind: "ref",
      label: "refs · " + c.name,
      images: c.images.map((n) => ({
        id: `refs/${c.name}/${n}`,
        name: n.replace(/\.[^.]+$/, ""),
        tone: catTone(c.name),
      })),
    });
  }

  return { groups, plan, seq, st };
}

function Thumb({ img, picked, onPick, onDragStart, onDragEnd, mode, small }) {
  const src = kfApi() + "/static/" + img.id;
  const squareStyle = small ? { width: "100%", aspectRatio: "1 / 1", padding: 0 } : undefined;
  return (
    <div
      className={"thumb " + (picked ? "picked" : "")}
      style={squareStyle}
      draggable={mode !== "carry"}
      onClick={() => mode !== "drag" && onPick(img.id)}
      onDragStart={(e) => { e.dataTransfer.setData("text/plain", img.id); e.dataTransfer.effectAllowed = "copy"; onDragStart && onDragStart(img.id); }}
      onDragEnd={onDragEnd}
      title={img.id}
    >
      <img
        className="thumb-img"
        style={small ? { height: "100%", aspectRatio: "1 / 1", objectFit: "cover" } : undefined}
        src={src}
        alt={img.name}
        onError={(e) => { e.target.style.background = "var(--bg-3)"; e.target.style.opacity = "0.4"; }}
      />
      {picked && <span className="thumb-check"><Icon name="check" size={11} /></span>}
      {!small && <div className="thumb-cap">{img.name}</div>}
    </div>
  );
}

function SlotCard({ tag, slotKey, title, icon, value, tone, carrying, onDropImage, onClear, onPlace, readOnly, prevDisabled, useTransition, onToggleTransition, mode }) {
  const [over, setOver] = useKfState(false);
  const isPrev = slotKey === "prev";
  const imgSrc = value ? kfApi() + "/static/" + value : null;
  return (
    <div className={"slot " + (over ? "drop " : "") + (value ? "filled" : "")}
      onDragOver={(e) => { if (readOnly) return; e.preventDefault(); setOver(true); }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => { if (readOnly) return; e.preventDefault(); setOver(false); const id = e.dataTransfer.getData("text/plain"); if (id) onDropImage(id); }}
    >
      <div className="slot-hd">
        <Icon name={icon} size={15} style={{ color: value ? "var(--ac-hi)" : "var(--tx-mid)" }} />
        <div className="grow">
          <div style={{ fontWeight: 600, fontSize: 12 }}>{title}</div>
          <div className="slot-tag">{tag}</div>
        </div>
        {value && !readOnly && <button className="btn ghost sm" onClick={onClear}><Icon name="x" size={12} />Clear</button>}
      </div>
      <div className="slot-body">
        {value ? (
          <Frame src={imgSrc} style={{ width: "100%", height: "100%" }} tone={tone} label={value.split("/").pop()} />
        ) : isPrev && prevDisabled ? (
          <div className="slot-empty">no preceding shot<br />drag any image to override</div>
        ) : (
          <div className="slot-empty">
            {isPrev ? "auto from prev shot\nor drag to override" : mode === "carry" ? 'click an image, then\n"Place here"' : "drag an image here"}
          </div>
        )}
      </div>
      {!readOnly && carrying && (
        <button className="btn primary sm full" onClick={onPlace}><Icon name="download" size={12} />Place here</button>
      )}
      {isPrev && !prevDisabled && (
        <label className="row" style={{ cursor: "pointer", fontSize: 11.5, color: "var(--tx-mid)" }}>
          <input type="checkbox" checked={useTransition} onChange={(e) => onToggleTransition(e.target.checked)} style={{ width: "auto", accentColor: "var(--ac)" }} />
          Include for transition continuity
        </label>
      )}
    </div>
  );
}

function GeneratePanel({ title, slot, plan, defaultModel, planId, onCandidatesReady }) {
  const toast = useToast();
  const IMG_MODELS = window.HIJRA.IMG_MODELS;
  const firstModel = Object.keys(IMG_MODELS)[0];
  const [model, setModel] = useKfState(defaultModel || firstModel);
  const [n, setN] = useKfState(3);
  const [busy, setBusy] = useKfState(false);
  const [jobId, setJobId] = useKfState(null);
  const spec = IMG_MODELS[model] || Object.values(IMG_MODELS)[0] || {};

  const basePrompt = plan.plan_prompt || "";
  const autoPrompt = slot === "bg"
    ? (basePrompt.split(/[.!?]/)[0] || basePrompt).trim() + ". Empty scene, no people. Cinematic wide establishing shot. Dramatic natural lighting, photorealistic environment, sharp focus, no motion blur."
    : basePrompt.trim() + " Close-up cinematic portrait. Character shown from behind or as silhouette per respect rules. Dramatic lighting, photorealistic still frame.";
  const [editedPrompt, setEditedPrompt] = useKfState(null);
  const slotPrompt = editedPrompt !== null ? editedPrompt : autoPrompt;

  useKfEffect(() => {
    if (!jobId) return;
    const poll = setInterval(async () => {
      try {
        const job = await fetch(kfApi() + "/api/jobs/" + jobId).then((r) => r.json());
        if (job.status === "done") {
          clearInterval(poll);
          setBusy(false);
          setJobId(null);
          toast(`✓ Generated ${n} ${slot.toUpperCase()} candidate${n > 1 ? "s" : ""} — ${usd(n * (spec.cost || 0))}`);
          onCandidatesReady && onCandidatesReady();
        } else if (job.status === "error") {
          clearInterval(poll);
          setBusy(false);
          setJobId(null);
          toast(`✗ Generation failed: ${job.error}`, "err");
        }
      } catch (e) { clearInterval(poll); setBusy(false); }
    }, 3000);
    return () => clearInterval(poll);
  }, [jobId]);

  const generate = async () => {
    setBusy(true);
    try {
      const resp = await fetch(kfApi() + "/api/generate/keyframe", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ plan_id: planId, slot, prompt: slotPrompt, model_key: model, n }),
      });
      const { job_id } = await resp.json();
      setJobId(job_id);
    } catch (e) {
      setBusy(false);
      toast("✗ " + e.message, "err");
    }
  };

  if (!spec || !spec.label) return <div className="muted" style={{ padding: 12 }}>Image models not loaded.</div>;
  return (
    <Collapse title={title} icon="image" sub={`${spec.label} · ${usd(spec.cost || 0)}/img`} dense defaultOpen
      right={<span className="badge neutral tnum">est {usd(n * (spec.cost || 0))}</span>}>
      <div style={{ display: "grid", gap: 12 }}>
        <div className="row" style={{ gap: 12 }}>
          <div className="field grow">
            <span className="lbl">Image model</span>
            <select value={model} onChange={(e) => setModel(e.target.value)}>
              {Object.entries(IMG_MODELS).map(([k, m]) => <option key={k} value={k}>{m.label} — {usd(m.cost || 0)}</option>)}
            </select>
          </div>
          <div className="field" style={{ width: 92 }}>
            <span className="lbl">Candidates</span>
            <input type="number" min={1} max={4} value={n} onChange={(e) => setN(Math.max(1, Math.min(4, +e.target.value || 1)))} className="tnum" />
          </div>
        </div>
        <div className="field">
          <div className="between" style={{ marginBottom: 4 }}>
            <span className="lbl">Prompt (from plan — editable)</span>
            {editedPrompt !== null && (
              <button className="btn ghost sm" style={{ fontSize: 10, padding: "2px 6px" }} onClick={() => setEditedPrompt(null)}>Reset to auto</button>
            )}
          </div>
          <textarea rows={3} value={slotPrompt} onChange={(e) => setEditedPrompt(e.target.value)} />
        </div>
        <button className="btn primary" disabled={busy} onClick={generate}>
          {busy ? <><span className="spinner" />Generating…</> : <><Icon name="sparkles" size={14} />Generate {n} {slot} candidate{n > 1 ? "s" : ""}</>}
        </button>
      </div>
    </Collapse>
  );
}

function StepKeyframe({ planId, kf, setKf, mode }) {
  const toast = useToast();
  const [candidates, setCandidates] = useKfState(null);
  const [allCandidates, setAllCandidates] = useKfState(null);
  const [openGroup, setOpenGroup] = useKfState(null);
  const [statusTick, setStatusTick] = useKfState(0);

  // Load saved slot state + fetch candidates from backend
  useKfEffect(() => {
    fetch(kfApi() + "/api/plans/" + planId + "/slots")
      .then((r) => r.json())
      .then((slots) => {
        setKf((s) => ({
          ...s,
          bg: slots.bg || s.bg,
          char: slots.char || s.char,
          useTransition: slots.useTransition ?? s.useTransition,
          prevOverride: slots.prevOverride || null,
        }));
      })
      .catch(() => {});

    const refreshStatus = () =>
      fetch(kfApi() + "/api/status")
        .then((r) => r.json())
        .then((s) => { window.HIJRA.STATUS = s; setStatusTick((t) => t + 1); })
        .catch(() => {});

    const refreshAllCandidates = () =>
      fetch(kfApi() + "/api/keyframes/all-candidates")
        .then((r) => r.json())
        .then(setAllCandidates)
        .catch(() => {});

    refreshAllCandidates();

    const loadCands = (autoOpen) =>
      fetch(kfApi() + "/api/plans/" + planId + "/candidates")
        .then((r) => r.json())
        .then((cands) => {
          setCandidates(cands);
          refreshStatus();
          refreshAllCandidates();
          if (autoOpen) {
            setOpenGroup(autoOpen);
          } else if (cands && (cands.bg || []).length > 0) {
            setOpenGroup("bg");
          } else if (cands && (cands.char || []).length > 0) {
            setOpenGroup("char");
          }
        })
        .catch(() => {});

    loadCands(null);
  }, [planId]);

  // Persist slot changes to backend
  const persistSlots = (bg, char, useTransition, prevOverride) => {
    fetch(kfApi() + "/api/plans/" + planId + "/slots", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ bg, char, useTransition, prevOverride: prevOverride ?? null }),
    }).catch(() => {});
  };

  const { groups, plan, seq, st } = useKfMemo(
    () => buildPool(planId, candidates, allCandidates),
    [planId, candidates, allCandidates, statusTick]
  );
  const carrying = kf.picked;

  const pick = (id) => setKf((s) => ({ ...s, picked: s.picked === id ? null : id }));

  const bumpStatus = () =>
    fetch(kfApi() + "/api/status").then((r) => r.json()).then((s) => { window.HIJRA.STATUS = s; setStatusTick((t) => t + 1); }).catch(() => {});

  const assignBg = (id) => {
    setKf((s) => { persistSlots(id, s.char, s.useTransition, s.prevOverride); return { ...s, bg: id, picked: null }; });
    bumpStatus();
    toast("Assigned BG keyframe → start_image_url");
  };
  const assignChar = (id) => {
    setKf((s) => { persistSlots(s.bg, id, s.useTransition, s.prevOverride); return { ...s, char: id, picked: null }; });
    bumpStatus();
    toast("Assigned CHAR keyframe → @Element1");
  };
  const assignPrev = (id) => {
    setKf((s) => { persistSlots(s.bg, s.char, s.useTransition, id); return { ...s, prevOverride: id, useTransition: true, picked: null }; });
    toast("Assigned custom prev-frame override → @Element2");
  };

  const idx = seq ? seq.plans.findIndex((p) => p.id === planId) : -1;
  const prevPlan = idx > 0 ? seq.plans[idx - 1] : null;
  const prevKf = prevPlan ? `keyframes/${seq.id}/${prevPlan.id}.png` : null;

  if (!plan || !seq) return <div className="muted" style={{ padding: 24 }}>Plan not found: {planId}</div>;

  return (
    <div style={{ display: "grid", gap: 16 }}>
      {carrying && (
        <div className="carry">
          <img className="carry-thumb" src={kfApi() + "/static/" + carrying} alt=""
            onError={(e) => { e.target.style.opacity = "0.3"; }} />
          <div className="grow">
            <div style={{ fontWeight: 600, fontSize: 12 }}>Carrying image</div>
            <div className="mono" style={{ fontSize: 10.5, color: "var(--tx-lo)" }}>{carrying}</div>
          </div>
          <span className="muted" style={{ fontSize: 11 }}>Click a slot's "Place here"</span>
          <button className="btn ghost sm" onClick={() => setKf((s) => ({ ...s, picked: null }))}><Icon name="x" size={12} />Cancel</button>
        </div>
      )}

      <div className="slots-grid">
        <SlotCard tag="start_image_url" slotKey="bg" title="BG / Place" icon="image" tone="warm" mode={mode}
          value={kf.bg} carrying={carrying} onDropImage={assignBg} onPlace={() => assignBg(carrying)} onClear={() => { setKf((s) => { persistSlots(null, s.char, s.useTransition, s.prevOverride); return { ...s, bg: null }; }); }} />
        <SlotCard tag="@Element1" slotKey="char" title="Character & Act" icon="camera" tone="char" mode={mode}
          value={kf.char} carrying={carrying} onDropImage={assignChar} onPlace={() => assignChar(carrying)} onClear={() => { setKf((s) => { persistSlots(s.bg, null, s.useTransition, s.prevOverride); return { ...s, char: null }; }); }} />
        <SlotCard tag="@Element2" slotKey="prev" title="Prev-plan frame" icon="arrowL" tone="night" mode={mode}
          value={kf.prevOverride || (kf.useTransition && prevKf ? prevKf : null)}
          carrying={carrying}
          onDropImage={assignPrev}
          onPlace={() => assignPrev(carrying)}
          onClear={() => { setKf((s) => { persistSlots(s.bg, s.char, s.useTransition, null); return { ...s, prevOverride: null }; }); }}
          prevDisabled={!prevPlan && !kf.prevOverride} useTransition={kf.useTransition}
          onToggleTransition={(v) => { setKf((s) => { persistSlots(s.bg, s.char, v, s.prevOverride); return { ...s, useTransition: v }; }); }} />
      </div>

      {/* Pre-selection tray */}
      {(() => {
        const presel = kf.preselected || [];
        const MAX_PRESEL = 5;
        const togglePresel = (id) => setKf((s) => {
          const cur = s.preselected || [];
          const next = cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id].slice(0, MAX_PRESEL);
          return { ...s, preselected: next };
        });
        return (
          <div className="card card-pad" style={{ display: "grid", gap: 10 }}>
            <div className="between">
              <div>
                <div className="sec-title" style={{ fontSize: 13 }}>Reference pre-selection</div>
                <div className="sec-sub">Click <b>+R</b> on any image below to add here · passes to Settings step as refs</div>
              </div>
              <span className={"badge tnum " + (presel.length >= MAX_PRESEL ? "bad" : presel.length > 0 ? "good" : "neutral")}>
                {presel.length} / {MAX_PRESEL}
              </span>
            </div>

            {presel.length === 0 ? (
              <div className="muted" style={{ fontSize: 12 }}>No images pre-selected. Open a folder below and click <b>+R</b> on images.</div>
            ) : (
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                {presel.map((id) => (
                  <div key={id} style={{ position: "relative", flexShrink: 0 }}>
                    <div style={{ width: 64, height: 64, borderRadius: "var(--r)", overflow: "hidden", border: "2px solid var(--ac)", boxShadow: "0 0 0 1px var(--ac-line)" }}>
                      <img src={kfApi() + "/static/" + id} alt="" style={{ width: "100%", height: "100%", objectFit: "cover" }}
                        onError={(e) => { e.target.style.opacity = "0.3"; }} />
                    </div>
                    <button onClick={() => togglePresel(id)}
                      style={{ position: "absolute", top: -5, right: -5, width: 16, height: 16, borderRadius: "50%", background: "var(--red, #f87171)", border: "none", cursor: "pointer", fontSize: 10, lineHeight: 1, color: "#fff", display: "flex", alignItems: "center", justifyContent: "center", padding: 0 }}>×</button>
                  </div>
                ))}
                {presel.length > 0 && (
                  <button className="btn ghost sm" style={{ alignSelf: "center", fontSize: 11 }}
                    onClick={() => setKf((s) => ({ ...s, preselected: [] }))}>Clear all</button>
                )}
              </div>
            )}
          </div>
        );
      })()}

      <div className="card card-pad">
        <div className="between" style={{ marginBottom: 10 }}>
          <div>
            <div className="sec-title" style={{ fontSize: 13 }}>Image pool</div>
            <div className="sec-sub">{mode === "carry" ? "Click folder → pick image → Place here." : mode === "drag" ? "Click folder → drag image onto a slot." : "Click folder → drag or carry. Click +R to add to refs pre-selection."}</div>
          </div>
          <span className="chip"><Icon name="grip" size={12} />{groups.reduce((a, g) => a + g.images.length, 0)}</span>
        </div>

        {/* Folder tabs */}
        <div className="row" style={{ flexWrap: "wrap", gap: 5, marginBottom: openGroup ? 10 : 0 }}>
          {groups.map((g) => (
            <button key={g.key}
              className={"btn sm " + (openGroup === g.key ? "primary" : g.kind === "cand" ? "secondary" : "ghost")}
              style={{ fontSize: 11, ...(g.kind === "cand" && openGroup !== g.key ? { borderColor: "var(--ac-line)", color: "var(--ac-hi)" } : {}) }}
              onClick={() => setOpenGroup(openGroup === g.key ? null : g.key)}>
              <Icon name={g.kind === "cand" ? "sparkles" : g.kind === "allcand" ? "camera" : g.kind === "asset" ? "cube" : g.kind === "past" ? "film" : "folder"} size={11} />
              {g.label.replace(/^refs · |^kf · |^assets · /, "")}
              <span style={{ marginLeft: 4, opacity: 0.6, fontSize: 10 }}>{g.images.length}</span>
            </button>
          ))}
          {groups.length === 0 && <div className="muted" style={{ fontSize: 12 }}>No images. Check refs/ directory.</div>}
        </div>

        {/* Thumbnail grid for open folder */}
        {openGroup && (() => {
          const g = groups.find((x) => x.key === openGroup);
          if (!g) return null;
          const presel = kf.preselected || [];
          const MAX_PRESEL = 5;
          const togglePresel = (id) => setKf((s) => {
            const cur = s.preselected || [];
            const next = cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id].slice(0, MAX_PRESEL);
            return { ...s, preselected: next };
          });
          return (
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(64px, 1fr))", gap: 4 }}>
              {g.images.map((img) => {
                const isPresel = presel.includes(img.id);
                const preselFull = !isPresel && presel.length >= MAX_PRESEL;
                return (
                  <div key={img.id} style={{ display: "grid", gap: 2 }}>
                    <Thumb img={img} mode={mode} small picked={kf.picked === img.id}
                      onPick={pick}
                      onDragStart={(id) => setKf((s) => ({ ...s, dragging: id }))}
                      onDragEnd={() => setKf((s) => ({ ...s, dragging: null }))} />
                    <button
                      className={"btn sm " + (isPresel ? "primary" : "ghost")}
                      style={{ fontSize: 9, padding: "1px 0", opacity: preselFull ? 0.4 : 1, cursor: preselFull ? "not-allowed" : "pointer" }}
                      disabled={preselFull}
                      onClick={(e) => { e.stopPropagation(); togglePresel(img.id); }}
                      title={isPresel ? "Remove from ref pre-selection" : preselFull ? "Max 5 reached" : "Add to ref pre-selection"}>
                      {isPresel ? "✓ R" : "+ R"}
                    </button>
                  </div>
                );
              })}
            </div>
          );
        })()}
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
        <GeneratePanel title="Generate BACKGROUND / PLACE" slot="bg" plan={plan} planId={planId}
          defaultModel={Object.keys(window.HIJRA.IMG_MODELS)[0]}
          onCandidatesReady={() => {
            fetch(kfApi() + "/api/plans/" + planId + "/candidates").then((r) => r.json()).then((c) => { setCandidates(c); setOpenGroup("bg"); }).catch(() => {});
            fetch(kfApi() + "/api/keyframes/all-candidates").then((r) => r.json()).then(setAllCandidates).catch(() => {});
          }} />
        <GeneratePanel title="Generate CHARACTER & ACT" slot="char" plan={plan} planId={planId}
          defaultModel={Object.keys(window.HIJRA.IMG_MODELS)[0]}
          onCandidatesReady={() => {
            fetch(kfApi() + "/api/plans/" + planId + "/candidates").then((r) => r.json()).then((c) => { setCandidates(c); setOpenGroup("char"); }).catch(() => {});
            fetch(kfApi() + "/api/keyframes/all-candidates").then((r) => r.json()).then(setAllCandidates).catch(() => {});
          }} />
      </div>
    </div>
  );
}

Object.assign(window, { StepKeyframe, buildPool, SlotCard });
