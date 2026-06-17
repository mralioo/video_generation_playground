// pages.jsx — Assets, Export, Manage pages.
const { useState: usePgState, useMemo: usePgMemo, useEffect: usePgEffect } = React;

// ── Per-asset image generation panel ────────────────────────────────
function AssetGeneratePanel({ asset, onImageGenerated }) {
  const toast = useToast();
  const IMG_MODELS = window.HIJRA.IMG_MODELS || {};
  const [model, setModel] = usePgState("nano-banana-pro");
  const [prompt, setPrompt] = usePgState(asset.description || "");
  const [refPath, setRefPath] = usePgState(null);
  const [uploading, setUploading] = usePgState(false);
  const [jobId, setJobId] = usePgState(null);
  const [busy, setBusy] = usePgState(false);

  usePgEffect(() => {
    if (!jobId) return;
    const poll = setInterval(async () => {
      try {
        const j = await fetch("/api/jobs/" + jobId).then((r) => r.json());
        if (j.status === "done") {
          clearInterval(poll);
          setBusy(false);
          setJobId(null);
          onImageGenerated(j.result?.image_path);
          toast("Asset image generated");
        } else if (j.status === "error") {
          clearInterval(poll);
          setBusy(false);
          setJobId(null);
          toast("Generate failed: " + j.error, "err");
        }
      } catch (e) { clearInterval(poll); setBusy(false); }
    }, 3000);
    return () => clearInterval(poll);
  }, [jobId]);

  const uploadRef = async (file) => {
    setUploading(true);
    const fd = new FormData();
    fd.append("file", file);
    try {
      const resp = await fetch("/api/assets/" + asset.id + "/upload-ref", { method: "POST", body: fd });
      if (!resp.ok) throw new Error(await resp.text());
      const data = await resp.json();
      setRefPath(data.path);
      toast("Reference uploaded");
    } catch (e) {
      toast("Upload failed: " + e.message, "err");
    } finally {
      setUploading(false);
    }
  };

  const generate = async () => {
    setBusy(true);
    try {
      const resp = await fetch("/api/assets/" + asset.id + "/generate-image", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ model_key: model, prompt: prompt || null, ref_image_url: refPath }),
      });
      if (!resp.ok) throw new Error(await resp.text());
      const { job_id } = await resp.json();
      setJobId(job_id);
      toast("Generation started...");
    } catch (e) {
      setBusy(false);
      toast("Failed: " + e.message, "err");
    }
  };

  const spec = IMG_MODELS[model] || {};
  return (
    <div style={{ padding: "12px 0 0", display: "grid", gap: 10 }}>
      <div style={{ display: "grid", gridTemplateColumns: "1fr auto", gap: 8, alignItems: "end" }}>
        <div className="field" style={{ margin: 0 }}>
          <span className="lbl">Model</span>
          <select value={model} onChange={(e) => setModel(e.target.value)}>
            {Object.entries(IMG_MODELS).map(([k, m]) => (
              <option key={k} value={k}>{m.label}</option>
            ))}
          </select>
        </div>
        <div className="muted" style={{ fontSize: 10.5, paddingBottom: 4 }}>{usd(spec.cost || 0)}/img</div>
      </div>
      <div className="field" style={{ margin: 0 }}>
        <span className="lbl">Prompt (from description, editable)</span>
        <textarea rows={2} value={prompt} onChange={(e) => setPrompt(e.target.value)} />
      </div>
      <div>
        <div className="lbl" style={{ marginBottom: 6 }}>Reference image (optional — guides style)</div>
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          {refPath && (
            <div className="row" style={{ gap: 5, background: "var(--bg-3)", borderRadius: "var(--r)", padding: "4px 8px" }}>
              <img src={"/static/" + refPath} style={{ width: 32, height: 32, objectFit: "cover", borderRadius: 3 }}
                onError={(e) => { e.target.style.opacity = "0.3"; }} />
              <span className="mono" style={{ fontSize: 10, color: "var(--tx-lo)" }}>{refPath.split("/").pop()}</span>
              <button className="btn ghost sm" style={{ padding: 2 }} onClick={() => setRefPath(null)}><Icon name="x" size={10} /></button>
            </div>
          )}
          <label className={"btn sm " + (uploading ? "ghost" : "")} style={{ cursor: "pointer" }}>
            <Icon name="upload" size={12} />{uploading ? "Uploading..." : "Upload image"}
            <input type="file" accept="image/*" style={{ display: "none" }} disabled={uploading}
              onChange={(e) => e.target.files[0] && uploadRef(e.target.files[0])} />
          </label>
          <select style={{ fontSize: 11, padding: "4px 8px", background: "var(--bg-3)", border: "1px solid var(--line)", borderRadius: "var(--r)", color: "var(--tx-mid)" }}
            value="" onChange={(e) => { if (e.target.value) setRefPath(e.target.value); }}>
            <option value="">Pick from refs/...</option>
            {(window.HIJRA.REF_CATEGORIES || []).map((cat) =>
              cat.images.map((img) => (
                <option key={"refs/" + cat.name + "/" + img} value={"refs/" + cat.name + "/" + img}>
                  {cat.name}/{img}
                </option>
              ))
            )}
          </select>
        </div>
      </div>
      <button className="btn primary sm" disabled={busy} onClick={generate} style={{ justifySelf: "start" }}>
        {busy
          ? <><span className="spinner" />{jobId ? "Generating..." : "Starting..."}</>
          : <><Icon name="sparkles" size={13} />Generate with {spec.label ? spec.label.split("(")[0].trim() : model}</>}
      </button>
    </div>
  );
}

// ════════════ ASSETS ════════════
function AssetsPage() {
  const toast = useToast();
  const [assets, setAssets] = usePgState(window.HIJRA.ASSETS || []);
  const [form, setForm] = usePgState({ name: "", name_ar: "", description: "", type: "character", tags: "" });
  const [busy, setBusy] = usePgState(false);
  const [tab, setTab] = usePgState("list");

  const create = async () => {
    if (!form.name.trim() || !form.description.trim()) {
      toast("Name and description required", "err");
      return;
    }
    setBusy(true);
    try {
      const resp = await fetch("/api/assets", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: form.name.trim(),
          name_ar: form.name_ar.trim(),
          description: form.description.trim(),
          type: form.type,
          tags: form.tags.split(",").map((t) => t.trim()).filter(Boolean),
        }),
      });
      if (!resp.ok) throw new Error(await resp.text());
      const asset = await resp.json();
      const next = [...assets, asset];
      setAssets(next);
      window.HIJRA.ASSETS = next;
      setForm({ name: "", name_ar: "", description: "", type: "character", tags: "" });
      setTab("list");
      toast("Asset created: " + asset.name);
    } catch (e) {
      toast("Create failed: " + e.message, "err");
    } finally {
      setBusy(false);
    }
  };

  const remove = async (id) => {
    try {
      await fetch("/api/assets/" + id, { method: "DELETE" });
      const next = assets.filter((a) => a.id !== id);
      setAssets(next);
      window.HIJRA.ASSETS = next;
      toast("Asset removed");
    } catch (e) {
      toast("Delete failed: " + e.message, "err");
    }
  };

  const [genOpen, setGenOpen] = usePgState(null); // asset id with open generate panel
  const updateAssetImage = (assetId, imagePath) => {
    const next = assets.map((a) => a.id === assetId ? { ...a, image_path: imagePath } : a);
    setAssets(next);
    window.HIJRA.ASSETS = next;
  };

  const chars = assets.filter((a) => a.type === "character");
  const places = assets.filter((a) => a.type === "place");

  return (
    <div className="page" style={{ display: "grid", gap: 18 }}>
      <div className="between">
        <div>
          <div className="sec-title" style={{ fontSize: 18 }}>Assets</div>
          <div className="sec-sub">Characters and places — {chars.length} characters, {places.length} places. Saved to assets.json.</div>
        </div>
        <button className={"btn " + (tab === "create" ? "primary" : "")}
          onClick={() => setTab(tab === "create" ? "list" : "create")}>
          <Icon name={tab === "create" ? "x" : "plus"} size={13} />
          {tab === "create" ? "Cancel" : "New asset"}
        </button>
      </div>

      {tab === "create" && (
        <div className="card card-pad" style={{ display: "grid", gap: 12 }}>
          <div style={{ fontWeight: 600, fontSize: 14 }}>New asset</div>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
            <div className="field">
              <span className="lbl">Name (English)</span>
              <input type="text" value={form.name}
                onChange={(e) => setForm((s) => ({ ...s, name: e.target.value }))}
                placeholder="The Companion" />
            </div>
            <div className="field">
              <span className="lbl">Name (Arabic)</span>
              <input type="text" value={form.name_ar}
                onChange={(e) => setForm((s) => ({ ...s, name_ar: e.target.value }))}
                placeholder="الصاحب" />
            </div>
          </div>
          <div className="field">
            <span className="lbl">Description — used in AI image generation prompts</span>
            <textarea rows={3} value={form.description}
              onChange={(e) => setForm((s) => ({ ...s, description: e.target.value }))}
              placeholder="Middle-aged man, 7th-century robes, seen from behind or as silhouette, dignified posture, desert light..." />
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
            <div className="field">
              <span className="lbl">Type</span>
              <select value={form.type} onChange={(e) => setForm((s) => ({ ...s, type: e.target.value }))}>
                <option value="character">Character</option>
                <option value="place">Place</option>
              </select>
            </div>
            <div className="field">
              <span className="lbl">Tags (comma-separated)</span>
              <input type="text" value={form.tags}
                onChange={(e) => setForm((s) => ({ ...s, tags: e.target.value }))}
                placeholder="restricted, main, recurring" />
            </div>
          </div>
          <button className="btn primary" disabled={busy} onClick={create}>
            {busy ? <><span className="spinner" />Saving...</> : <><Icon name="check" size={14} />Create asset</>}
          </button>
        </div>
      )}

      {["character", "place"].map((type) => {
        const group = assets.filter((a) => a.type === type);
        return (
          <Collapse key={type} title={type === "character" ? "Characters" : "Places"}
            icon={type === "character" ? "camera" : "folder"}
            sub={group.length + " " + type + (group.length !== 1 ? "s" : "")}
            defaultOpen>
            {group.length === 0 ? (
              <div className="muted" style={{ fontSize: 12, padding: "8px 0" }}>
                No {type}s yet. Create one above.
              </div>
            ) : (
              <div style={{ display: "grid", gap: 8 }}>
                {group.map((a) => (
                  <div key={a.id} className="card" style={{ overflow: "hidden" }}>
                    <div className="collapse-hd open" style={{ padding: "10px 12px", cursor: "default" }}>
                      {a.image_path
                        ? <img src={"/static/" + a.image_path} style={{ width: 44, height: 44, objectFit: "cover", borderRadius: 5, flexShrink: 0 }}
                            onError={(e) => { e.target.style.display = "none"; }} />
                        : <div style={{ width: 44, height: 44, background: "var(--bg-3)", borderRadius: 5, flexShrink: 0, display: "grid", placeItems: "center" }}>
                            <Icon name={type === "character" ? "camera" : "folder"} size={16} style={{ color: "var(--tx-dim)" }} />
                          </div>
                      }
                      <div className="grow">
                        <div style={{ fontWeight: 600, fontSize: 13 }}>{a.name}</div>
                        <div className="row" style={{ gap: 4, marginTop: 2 }}>
                          {a.name_ar && <span className="muted" style={{ fontSize: 11 }}>{a.name_ar}</span>}
                          {(a.tags || []).map((t) => (
                            <span key={t} className="badge neutral" style={{ fontSize: 10 }}>{t}</span>
                          ))}
                        </div>
                        <div className="muted ellip" style={{ fontSize: 11, marginTop: 3, maxWidth: 400 }}>{a.description}</div>
                      </div>
                      <div className="row" style={{ gap: 4 }}>
                        <button className="btn sm ghost"
                          onClick={() => setGenOpen(genOpen === a.id ? null : a.id)}>
                          <Icon name="sparkles" size={12} />{genOpen === a.id ? "Close" : "Generate image"}
                        </button>
                        <button className="btn ghost sm" style={{ padding: 4 }} onClick={() => remove(a.id)}>
                          <Icon name="trash" size={12} />
                        </button>
                      </div>
                    </div>
                    {genOpen === a.id && (
                      <div style={{ padding: "0 14px 14px", borderTop: "1px solid var(--line-soft)" }}>
                        <AssetGeneratePanel asset={a} onImageGenerated={(path) => { updateAssetImage(a.id, path); setGenOpen(null); }} />
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </Collapse>
        );
      })}
    </div>
  );
}

// ════════════ EXPORT ════════════
function ExportPage() {
  const toast = useToast();
  const [fps, setFps] = usePgState(25);
  const [res, setRes] = usePgState("1920\xd71080");
  const approvedClips = usePgMemo(() => {
    const out = [];
    Object.entries(window.HIJRA.CLIPS).forEach(([pid, arr]) => arr.filter((c) => c.approved).forEach((c) => out.push(c)));
    return out;
  }, []);
  const totalDur = approvedClips.reduce((a, c) => a + c.duration_s, 0);
  const totalCost = approvedClips.reduce((a, c) => a + c.cost_usd, 0);
  const seqReady = new Set(approvedClips.map((c) => seqIdOf(c.scene_id))).size;

  return (
    <div className="page" style={{ display: "grid", gap: 18 }}>
      <div><div className="sec-title" style={{ fontSize: 18 }}>Export</div><div className="sec-sub">Assemble approved clips for DaVinci Resolve.</div></div>
      <div className="metrics" style={{ gridTemplateColumns: "repeat(3,1fr)" }}>
        <div className="metric"><div className="metric-v ac tnum">{approvedClips.length}</div><div className="metric-l">approved clips</div></div>
        <div className="metric"><div className="metric-v tnum">{totalDur}s</div><div className="metric-l">total duration · {Math.floor(totalDur / 60)}m {totalDur % 60}s</div></div>
        <div className="metric"><div className="metric-v tnum">{usd(totalCost)}</div><div className="metric-l">total cost</div></div>
      </div>

      <div className="card" style={{ overflow: "hidden" }}>
        <table className="tbl">
          <thead><tr><th>Scene</th><th>Title</th><th>Duration</th><th>Model</th><th>Cost</th><th>Notes</th></tr></thead>
          <tbody>{approvedClips.map((c) => (
            <tr key={c.scene_id}><td className="mono" style={{ color: "var(--ac-hi)" }}>{c.scene_id}</td><td>{c.scene_ar}</td><td className="mono tnum">{c.duration_s}s</td><td>{c.model_label}</td><td className="mono tnum">{usd(c.cost_usd)}</td><td className="muted ellip" style={{ maxWidth: 220 }}>{c.notes}</td></tr>
          ))}</tbody>
        </table>
      </div>

      <div className="card card-pad" style={{ display: "grid", gap: 14 }}>
        <div className="row" style={{ gap: 16 }}>
          <div className="field" style={{ width: 130 }}><span className="lbl">FPS</span><select value={fps} onChange={(e) => setFps(+e.target.value)}><option>25</option><option>24</option><option>30</option></select></div>
          <div className="field" style={{ width: 180 }}><span className="lbl">Resolution</span><select value={res} onChange={(e) => setRes(e.target.value)}><option>1280\xd7720</option><option>1920\xd71080</option></select></div>
        </div>
        <div className="wrap">
          <button className="btn" onClick={() => toast("Exported hijra.edl")}><Icon name="doc" size={14} />Export EDL</button>
          <button className="btn" onClick={() => toast("Exported hijra.fcpxml")}><Icon name="film" size={14} />Export FCPXML</button>
          <button className="btn" onClick={() => toast("Exported manifest.json")}><Icon name="list" size={14} />Export manifest JSON</button>
        </div>
        <div className="divider" />
        <div className="between">
          <div><div style={{ fontWeight: 600, fontSize: 12.5 }}>Export by sequence</div><div className="sec-sub">{seqReady} of {window.HIJRA.SEQUENCES.length} sequences have approved clips ready.</div></div>
          <button className="btn primary sm" onClick={() => toast(`Exported ${seqReady} sequence folders`)}><Icon name="folder" size={13} />Export grouped by sequence</button>
        </div>
      </div>

      <Collapse title="DaVinci Resolve import" icon="film">
        <ol style={{ margin: 0, paddingLeft: 18, fontSize: 12.5, color: "var(--tx-mid)", display: "grid", gap: 6 }}>
          <li>In Resolve, open the <b>Media</b> page and import <span className="mono">exports/resolve/</span>.</li>
          <li>File &rarr; Import &rarr; Timeline &rarr; Pre-conform, select the exported <span className="mono">.edl</span> or <span className="mono">.fcpxml</span>.</li>
          <li>Point relink to <span className="mono">exports/sequences/&lt;seq_id&gt;/</span> when prompted for media.</li>
          <li>Verify FPS matches the project ({fps}fps) before conforming.</li>
        </ol>
      </Collapse>
    </div>
  );
}

// ════════════ MANAGE ════════════
function ManagePage({ onSelectPlan }) {
  const toast = useToast();
  const apiBase = window.HIJRA_API_BASE || "";
  const [SEQUENCES, setSequences] = usePgState(window.HIJRA.SEQUENCES);

  // ── Shared AI context ──
  const assetChars = (window.HIJRA.ASSETS || []).filter((a) => a.type === "character").map((a) => a.name).join(", ");
  const assetPlaces = (window.HIJRA.ASSETS || []).filter((a) => a.type === "place").map((a) => a.name).join(", ");
  const [characters, setCharacters] = usePgState(assetChars || "Prophet Muhammad ﷺ (POV only), Abu Bakr, Ali, Bilal");
  const [places, setPlaces] = usePgState(assetPlaces || "Mecca, Cave of Thawr, desert road to Medina");
  const [webSearch, setWebSearch] = usePgState(false);

  // ── Generate one sequence ──
  const [seqBeat, setSeqBeat] = usePgState("");
  const [seqBusy, setSeqBusy] = usePgState(false);
  const [seqResult, setSeqResult] = usePgState(null);
  const [seqSaving, setSeqSaving] = usePgState(false);

  const generateSeq = async () => {
    if (!seqBeat.trim()) { toast("Describe the scene beat", "err"); return; }
    setSeqBusy(true);
    try {
      const resp = await fetch(apiBase + "/api/draft/sequence", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ beat_text: seqBeat, use_web_search: webSearch, characters, places }),
      });
      if (!resp.ok) throw new Error(await resp.text());
      const data = await resp.json();
      if (data.error) throw new Error(data.error);
      setSeqResult(data);
    } catch (e) { toast("Draft failed: " + e.message, "err"); }
    finally { setSeqBusy(false); }
  };

  const saveSeq = async () => {
    setSeqSaving(true);
    try {
      const resp = await fetch(apiBase + "/api/project/save-generated", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ sequences: [seqResult] }),
      });
      if (!resp.ok) throw new Error(await resp.text());
      const data = await resp.json();
      toast(`Sequence added (total ${data.total}) — reloading…`);
      setTimeout(() => window.location.reload(), 1000);
    } catch (e) { toast("Save failed: " + e.message, "err"); setSeqSaving(false); }
  };

  // ── Generate full project ──
  const [projIdea, setProjIdea] = usePgState("");
  const [projBusy, setProjBusy] = usePgState(false);
  const [projResult, setProjResult] = usePgState(null);
  const [projSaving, setProjSaving] = usePgState(false);

  const generateProject = async () => {
    if (!projIdea.trim()) { toast("Main idea required", "err"); return; }
    setProjBusy(true);
    try {
      const resp = await fetch(apiBase + "/api/project/generate", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ main_idea: projIdea, main_characters: characters, main_places: places, use_web_search: webSearch }),
      });
      if (!resp.ok) throw new Error(await resp.text());
      const data = await resp.json();
      setProjResult(data.sequences || []);
    } catch (e) { toast("Failed: " + e.message, "err"); }
    finally { setProjBusy(false); }
  };

  const saveProject = async () => {
    setProjSaving(true);
    try {
      const resp = await fetch(apiBase + "/api/project/save-generated", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ sequences: projResult }),
      });
      if (!resp.ok) throw new Error(await resp.text());
      toast("Sequences appended — reloading…");
      setTimeout(() => window.location.reload(), 1000);
    } catch (e) { toast("Save failed: " + e.message, "err"); setProjSaving(false); }
  };

  // ── AI Polish (plan picker) ──
  const [polishSeqId, setPolishSeqId] = usePgState("");
  const [polishPlanId, setPolishPlanId] = usePgState("");
  const [polishBrief, setPolishBrief] = usePgState("");
  const [polishBusy, setPolishBusy] = usePgState(false);
  const [polishResult, setPolishResult] = usePgState(null);
  const polishSeq = SEQUENCES.find((s) => s.id === polishSeqId);
  const polishPlan = (polishSeq?.plans || []).find((p) => p.id === polishPlanId);

  const runPolish = async () => {
    if (!polishPlanId) { toast("Select a plan first", "err"); return; }
    setPolishBusy(true);
    try {
      const resp = await fetch(apiBase + "/api/plans/" + polishPlanId + "/ai-polish", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ brief: polishBrief || null, use_web_search: webSearch, characters, places }),
      });
      const data = await resp.json();
      setPolishResult(data.polished || "");
    } catch (e) { toast("Polish failed: " + e.message, "err"); }
    finally { setPolishBusy(false); }
  };

  const applyPolish = async () => {
    await fetch(apiBase + "/api/plans/" + polishPlanId, {
      method: "PATCH", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ plan_prompt: polishResult }),
    });
    // patch local data
    if (polishPlan) polishPlan.plan_prompt = polishResult;
    toast("Applied to plan — open it in Plan tab to continue");
    setPolishResult(null); setPolishBrief("");
  };

  // ── Real CRUD helpers ──
  const deleteSeq = async (seqId) => {
    if (!confirm(`Delete sequence ${seqId} and all its plans? This cannot be undone.`)) return;
    const resp = await fetch(apiBase + "/api/sequences/" + seqId, { method: "DELETE" });
    if (resp.ok) { setSequences((s) => s.filter((x) => x.id !== seqId)); toast("Sequence deleted"); }
    else toast("Delete failed", "err");
  };

  const deletePlan = async (planId, seqId) => {
    if (!confirm(`Delete plan ${planId}?`)) return;
    const resp = await fetch(apiBase + "/api/plans/" + planId, { method: "DELETE" });
    if (resp.ok) {
      setSequences((s) => s.map((seq) => seq.id === seqId ? { ...seq, plans: seq.plans.filter((p) => p.id !== planId) } : seq));
      toast("Plan deleted");
    } else toast("Delete failed", "err");
  };

  const saveSeqMeta = async (seq, localState) => {
    const resp = await fetch(apiBase + "/api/sequences/" + seq.id, {
      method: "PATCH", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(localState),
    });
    if (resp.ok) toast("Saved"); else toast("Save failed", "err");
  };

  const movePlan = async (seq, planId, dir) => {
    const idx = seq.plans.findIndex((p) => p.id === planId);
    if ((dir === -1 && idx === 0) || (dir === 1 && idx === seq.plans.length - 1)) return;
    const newOrder = seq.plans.map((p) => p.id);
    [newOrder[idx], newOrder[idx + dir]] = [newOrder[idx + dir], newOrder[idx]];
    const resp = await fetch(apiBase + "/api/sequences/" + seq.id + "/plans/reorder", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ order: newOrder }),
    });
    if (resp.ok) {
      setSequences((s) => s.map((x) => {
        if (x.id !== seq.id) return x;
        const reordered = [...x.plans];
        [reordered[idx], reordered[idx + dir]] = [reordered[idx + dir], reordered[idx]];
        return { ...x, plans: reordered };
      }));
    } else toast("Reorder failed", "err");
  };

  const moveSeq = async (seqId, dir) => {
    const idx = SEQUENCES.findIndex((s) => s.id === seqId);
    if ((dir === -1 && idx === 0) || (dir === 1 && idx === SEQUENCES.length - 1)) return;
    const newOrder = SEQUENCES.map((s) => s.id);
    [newOrder[idx], newOrder[idx + dir]] = [newOrder[idx + dir], newOrder[idx]];
    const resp = await fetch(apiBase + "/api/sequences/reorder", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ order: newOrder }),
    });
    if (resp.ok) {
      setSequences((s) => {
        const reordered = [...s];
        [reordered[idx], reordered[idx + dir]] = [reordered[idx + dir], reordered[idx]];
        return reordered;
      });
    } else toast("Reorder failed", "err");
  };

  // ── Archive ──
  const [archiveConfirm, setArchiveConfirm] = usePgState(false);
  const archiveReset = async () => {
    const resp = await fetch(apiBase + "/api/project/archive-reset", { method: "POST" });
    if (resp.ok) { toast("Archived — reloading…"); setTimeout(() => window.location.reload(), 1000); }
    else toast("Failed", "err");
  };

  const WebBtn = () => (
    <button className={"btn sm " + (webSearch ? "primary" : "ghost")} onClick={() => setWebSearch((v) => !v)} title="gpt-4o web search for historical context">
      <Icon name="link" size={13} />{webSearch ? "Web ON" : "Web search"}
    </button>
  );

  return (
    <div className="page" style={{ display: "grid", gap: 18 }}>
      <div>
        <div className="sec-title" style={{ fontSize: 18 }}>Manage</div>
        <div className="sec-sub">Plan sequences with AI, edit structure, then open a plan in the Plan tab to produce it.</div>
      </div>

      {/* ── AI context ── */}
      <div className="card card-pad" style={{ display: "grid", gap: 10 }}>
        <div className="between">
          <div className="row" style={{ gap: 8 }}>
            <Icon name="layers" size={14} style={{ color: "var(--ac-hi)" }} />
            <span style={{ fontWeight: 600, fontSize: 13 }}>AI context</span>
            <span className="sec-sub">— used by Generate &amp; Polish below</span>
          </div>
          <WebBtn />
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
          <div className="field" style={{ margin: 0 }}>
            <span className="lbl">Characters</span>
            <textarea rows={2} value={characters} onChange={(e) => setCharacters(e.target.value)}
              placeholder="Prophet ﷺ (POV only), Abu Bakr, Ali, Bilal, trackers..." />
          </div>
          <div className="field" style={{ margin: 0 }}>
            <span className="lbl">Key places</span>
            <textarea rows={2} value={places} onChange={(e) => setPlaces(e.target.value)}
              placeholder="Kaaba, Cave of Thawr, desert road, Quba mosque..." />
          </div>
        </div>
        {webSearch && <div className="banner info" style={{ fontSize: 11 }}><Icon name="link" size={13} style={{ color: "var(--ac-hi)" }} /><span>Web search ON — AI looks up historical facts before generating. <b>gpt-4o</b>, ~15–20s.</span></div>}
      </div>

      {/* ── Generate one sequence ── */}
      <div className="card card-pad" style={{ display: "grid", gap: 12 }}>
        <div className="row" style={{ gap: 8 }}>
          <Icon name="film" size={15} style={{ color: "var(--ac-hi)" }} />
          <div className="grow">
            <div style={{ fontWeight: 600, fontSize: 13 }}>Generate new sequence</div>
            <div className="sec-sub">Describe a scene beat → AI writes plans → review → add to sidebar.</div>
          </div>
        </div>
        <div className="field">
          <span className="lbl">Scene beat</span>
          <textarea rows={3} value={seqBeat} onChange={(e) => setSeqBeat(e.target.value)}
            placeholder='e.g. "Prophet ﷺ and Abu Bakr shelter in Cave of Thawr for 3 nights — silence, miraculous spider web, trackers passing outside"' />
        </div>
        <button className="btn primary" disabled={seqBusy} onClick={generateSeq}>
          {seqBusy ? <><span className="spinner" />{webSearch ? "Searching + drafting…" : "Drafting…"}</> : <><Icon name="film" size={14} />Draft sequence{webSearch ? " + web" : ""}</>}
        </button>
        {seqResult && !seqResult.error && (
          <div style={{ display: "grid", gap: 8, borderTop: "1px solid var(--line-soft)", paddingTop: 10 }}>
            <div className="between">
              <div>
                <div className="row" style={{ gap: 6 }}><span className="seq-id">{seqResult.id}</span><span style={{ fontWeight: 600 }}>{seqResult.title_ar}</span></div>
                <div className="sec-sub">{seqResult.location} · {(seqResult.plans || []).length} plans</div>
              </div>
              <span className="badge good"><Icon name="check" size={11} />Ready</span>
            </div>
            {(seqResult.plans || []).map((p, pi) => (
              <div key={pi} style={{ fontSize: 11, padding: "5px 8px", background: "var(--bg-0)", borderRadius: "var(--r)" }}>
                <span className="mono" style={{ color: "var(--ac-hi)", marginRight: 6 }}>{p.id}</span>
                <span className={"badge tier-" + (p.tier || "A")} style={{ marginRight: 6 }}>Tier {p.tier}</span>
                <span style={{ fontWeight: 500 }}>{p.scene_ar}</span>
                <div style={{ color: "var(--tx-lo)", marginTop: 2, fontSize: 10.5 }}>{p.plan_prompt}</div>
              </div>
            ))}
            <div className="row">
              <button className="btn primary sm" disabled={seqSaving} onClick={saveSeq}>
                {seqSaving ? <><span className="spinner" />Adding…</> : <><Icon name="check" size={13} />Add to project</>}
              </button>
              <button className="btn ghost sm" onClick={() => { setSeqResult(null); setSeqBeat(""); }}>Discard</button>
            </div>
          </div>
        )}
      </div>

      {/* ── AI Polish (plan picker) ── */}
      <Collapse title="AI Polish — refine a plan prompt" icon="wand" sub="Pick sequence → plan → describe changes → apply">
        <div style={{ display: "grid", gap: 12 }}>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
            <div className="field">
              <span className="lbl">Sequence</span>
              <select value={polishSeqId} onChange={(e) => { setPolishSeqId(e.target.value); setPolishPlanId(""); }}>
                <option value="">— pick sequence —</option>
                {SEQUENCES.map((s) => <option key={s.id} value={s.id}>{s.id} · {s.title_ar}</option>)}
              </select>
            </div>
            <div className="field">
              <span className="lbl">Plan</span>
              <select value={polishPlanId} onChange={(e) => setPolishPlanId(e.target.value)} disabled={!polishSeq}>
                <option value="">— pick plan —</option>
                {(polishSeq?.plans || []).map((p) => <option key={p.id} value={p.id}>{p.id.slice(4)} · {p.scene_ar}</option>)}
              </select>
            </div>
          </div>
          {polishPlan && (
            <div className="field">
              <span className="lbl">Current prompt</span>
              <div className="code" style={{ fontSize: 11.5, padding: "6px 8px" }}>{polishPlan.plan_prompt || "(empty)"}</div>
            </div>
          )}
          <div className="field">
            <span className="lbl">Brief (optional — leave blank to polish existing)</span>
            <textarea rows={2} value={polishBrief} onChange={(e) => setPolishBrief(e.target.value)} disabled={!polishPlan}
              placeholder='e.g. "add more tension, emphasize the darkness and quiet"' />
          </div>
          <button className="btn primary" disabled={polishBusy || !polishPlan} onClick={runPolish}>
            {polishBusy ? <><span className="spinner" />{webSearch ? "Searching + polishing…" : "Polishing…"}</> : <><Icon name="wand" size={14} />Polish prompt{webSearch ? " + web" : ""}</>}
          </button>
          {polishResult && (
            <div style={{ display: "grid", gap: 8 }}>
              <div className="between">
                <span className="lbl">AI result</span>
                <ComplianceBadge prompt={polishResult} respectLock={polishPlan?.respect_lock} />
              </div>
              <div className="code">{polishResult}</div>
              <div className="row">
                <button className="btn primary sm" onClick={applyPolish}><Icon name="check" size={12} />Apply to plan</button>
                {polishPlan && <button className="btn ghost sm" onClick={() => { if (onSelectPlan) onSelectPlan(polishPlan.id); }}>Open in Plan tab</button>}
                <button className="btn ghost sm" onClick={() => setPolishResult(null)}>Discard</button>
              </div>
            </div>
          )}
        </div>
      </Collapse>

      {/* ── Generate full project ── */}
      <Collapse title="Generate full project from brief" icon="sparkles" sub="Bulk — AI creates multiple sequences + plans, appended to project">
        <div style={{ display: "grid", gap: 12 }}>
          <div className="banner info" style={{ fontSize: 11 }}>
            <Icon name="layers" size={13} style={{ color: "var(--ac-hi)" }} />
            <span>Uses characters &amp; places above. {webSearch ? <b>Web ON.</b> : "Enable web search for historical accuracy."} New sequences appended — existing preserved.</span>
          </div>
          <div className="field">
            <span className="lbl">Main idea / story treatment</span>
            <textarea rows={4} value={projIdea} onChange={(e) => setProjIdea(e.target.value)}
              placeholder="A 30-minute historical documentary about the Hijra migration in 622 CE, from the Kaaba at night through the desert to Medina..." />
          </div>
          <button className="btn primary" disabled={projBusy} onClick={generateProject}>
            {projBusy ? <><span className="spinner" />{webSearch ? "Searching + generating…" : "Generating…"}</> : <><Icon name="sparkles" size={14} />Generate sequences{webSearch ? " + web" : ""}</>}
          </button>
          {projResult && (
            <div style={{ display: "grid", gap: 8 }}>
              <div className="between"><span style={{ fontWeight: 600 }}>{projResult.length} sequences generated</span><span className="badge good"><Icon name="check" size={11} />Ready</span></div>
              {projResult.map((s, i) => (
                <div key={i} style={{ padding: "6px 10px", background: "var(--bg-0)", borderRadius: "var(--r)", fontSize: 11.5 }}>
                  <span className="seq-id">{s.id}</span><span style={{ fontWeight: 600, marginLeft: 6 }}>{s.title_ar}</span>
                  <span className="muted" style={{ marginLeft: 8 }}>{s.location} · {(s.plans || []).length} plans</span>
                </div>
              ))}
              <div className="row">
                <button className="btn primary sm" disabled={projSaving} onClick={saveProject}>
                  {projSaving ? <><span className="spinner" />Saving…</> : <><Icon name="check" size={13} />Append to project</>}
                </button>
                <button className="btn ghost sm" onClick={() => setProjResult(null)}>Discard</button>
              </div>
            </div>
          )}
        </div>
      </Collapse>

      {/* ── Divider ── */}
      <div className="divider" />
      <div>
        <div className="sec-title" style={{ fontSize: 15 }}>Project structure</div>
        <div className="sec-sub">Edit sequences and plans. Drag handles + rename inline. Delete is permanent.</div>
      </div>

      {/* ── MAIN prompt ── */}
      <Collapse title="MAIN prompt" icon="layers" sub="Global directives applied to every plan">
        <div style={{ display: "grid", gap: 12 }}>
          {Object.entries(window.HIJRA.MAIN_PROMPT).map(([k, v]) => (
            <div className="field" key={k}><span className="lbl">{k.replace(/_/g, " ")}</span><textarea rows={2} defaultValue={v} id={"main_" + k} /></div>
          ))}
          <div className="row">
            <button className="btn primary sm" onClick={async () => {
              const body = {};
              Object.keys(window.HIJRA.MAIN_PROMPT).forEach((k) => { const el = document.getElementById("main_" + k); if (el) body[k] = el.value; });
              const r = await fetch(apiBase + "/api/project/main", { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
              toast(r.ok ? "MAIN prompt saved" : "Save failed", r.ok ? "ok" : "err");
            }}><Icon name="check" size={13} />Save MAIN</button>
          </div>
        </div>
      </Collapse>

      {/* ── Sequence list ── */}
      {SEQUENCES.length === 0 && (
        <div className="card card-pad" style={{ textAlign: "center", color: "var(--tx-lo)", fontSize: 13 }}>
          No sequences yet. Use "Generate new sequence" above.
        </div>
      )}

      {SEQUENCES.map((seq, si) => (
        <SeqEditor key={seq.id} seq={seq} si={si} total={SEQUENCES.length}
          onDelete={() => deleteSeq(seq.id)}
          onDeletePlan={(pid) => deletePlan(pid, seq.id)}
          onMovePlan={(pid, dir) => movePlan(seq, pid, dir)}
          onMoveSeq={(dir) => moveSeq(seq.id, dir)}
          onSave={(local) => saveSeqMeta(seq, local)}
          onOpenPlan={onSelectPlan}
        />
      ))}

      {/* ── Danger zone ── */}
      <Collapse title="Danger zone" icon="warn">
        <div className="banner warn" style={{ marginBottom: 12 }}><Icon name="warn" size={15} />Archiving clears all sequences. Backup saved to <span className="mono">hijra_project.legacy.json</span>.</div>
        <label className="row" style={{ cursor: "pointer", marginBottom: 10 }}>
          <input type="checkbox" checked={archiveConfirm} onChange={(e) => setArchiveConfirm(e.target.checked)} style={{ width: "auto", accentColor: "var(--ac)" }} />
          I understand this cannot be undone.
        </label>
        <button className="btn danger sm" disabled={!archiveConfirm} onClick={archiveReset}><Icon name="trash" size={13} />Archive &amp; reset</button>
      </Collapse>
    </div>
  );
}

function SeqEditor({ seq, si, total, onDelete, onDeletePlan, onMovePlan, onMoveSeq, onSave, onOpenPlan }) {
  const [local, setLocal] = usePgState({ title_ar: seq.title_ar, location: seq.location, primary_prompt: seq.primary_prompt });
  return (
    <Collapse title={`${seq.id} · ${seq.title_ar}`} icon="folder" sub={`${seq.plans.length} plans · ${seq.location}`}
      right={
        <div className="row" style={{ gap: 2 }}>
          <button className="btn ghost sm" style={{ padding: 4 }} title="Move left" disabled={si === 0} onClick={(e) => { e.stopPropagation(); onMoveSeq(-1); }}><Icon name="arrowL" size={12} /></button>
          <button className="btn ghost sm" style={{ padding: 4 }} title="Move right" disabled={si === total - 1} onClick={(e) => { e.stopPropagation(); onMoveSeq(1); }}><Icon name="arrowL" size={12} style={{ transform: "scaleX(-1)" }} /></button>
          <button className="btn ghost sm" style={{ padding: 4, color: "var(--st-err)" }} title="Delete sequence" onClick={(e) => { e.stopPropagation(); onDelete(); }}><Icon name="trash" size={12} /></button>
        </div>
      }>
      <div style={{ display: "grid", gap: 12 }}>
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
          <div className="field"><span className="lbl">Title</span><input type="text" value={local.title_ar} onChange={(e) => setLocal((s) => ({ ...s, title_ar: e.target.value }))} /></div>
          <div className="field"><span className="lbl">Location</span><input type="text" value={local.location} onChange={(e) => setLocal((s) => ({ ...s, location: e.target.value }))} /></div>
        </div>
        <div className="field"><span className="lbl">Primary prompt</span><textarea rows={2} value={local.primary_prompt || ""} onChange={(e) => setLocal((s) => ({ ...s, primary_prompt: e.target.value }))} /></div>
        <div className="card" style={{ overflow: "hidden", background: "var(--bg-0)" }}>
          <table className="tbl">
            <thead><tr><th>Plan</th><th>Scene</th><th>Tier</th><th>Dur</th><th>Model</th><th>Lock</th><th></th></tr></thead>
            <tbody>{seq.plans.map((p, i) => (
              <tr key={p.id}>
                <td className="mono" style={{ color: "var(--ac-hi)", cursor: "pointer" }} onClick={() => onOpenPlan && onOpenPlan(p.id)}>{p.id.slice(4)}</td>
                <td className="ellip" style={{ maxWidth: 180 }}>{p.scene_ar}</td>
                <td><span className={"badge tier-" + p.tier}>{p.tier}</span></td>
                <td className="mono tnum">{p.duration}s</td>
                <td className="muted ellip" style={{ maxWidth: 90 }}>{(window.HIJRA.VIDEO_MODELS[p.model] || {}).label || p.model}</td>
                <td>{p.respect_lock ? <Icon name="lock" size={12} style={{ color: "var(--st-lock)" }} /> : <span className="muted">—</span>}</td>
                <td>
                  <div className="row" style={{ gap: 2 }}>
                    <button className="btn ghost sm" style={{ padding: 3 }} disabled={i === 0} onClick={() => onMovePlan(p.id, -1)} title="Move up"><Icon name="arrowL" size={11} style={{ transform: "rotate(90deg)" }} /></button>
                    <button className="btn ghost sm" style={{ padding: 3 }} disabled={i === seq.plans.length - 1} onClick={() => onMovePlan(p.id, 1)} title="Move down"><Icon name="arrowL" size={11} style={{ transform: "rotate(-90deg)" }} /></button>
                    <button className="btn ghost sm" style={{ padding: 3, color: "var(--st-err)" }} onClick={() => onDeletePlan(p.id)} title="Delete plan"><Icon name="trash" size={11} /></button>
                    <button className="btn ghost sm" style={{ padding: 3 }} onClick={() => onOpenPlan && onOpenPlan(p.id)} title="Open in Plan tab"><Icon name="arrowR" size={11} /></button>
                  </div>
                </td>
              </tr>
            ))}</tbody>
          </table>
        </div>
        <div className="row">
          <button className="btn primary sm" onClick={() => onSave(local)}><Icon name="check" size={13} />Save sequence</button>
        </div>
      </div>
    </Collapse>
  );
}

// ════════════ TIMELINE ════════════
function TimelinePage({ onSelectPlan }) {
  const toast = useToast();
  const apiBase = window.HIJRA_API_BASE || "";
  const [SEQUENCES, setSequences] = usePgState(window.HIJRA.SEQUENCES);
  const STATUS = window.HIJRA.STATUS;
  const [fps, setFps] = usePgState(25);
  const approvedClips = usePgMemo(() => {
    const out = [];
    Object.entries(window.HIJRA.CLIPS || {}).forEach(([pid, arr]) => arr.filter((c) => c.approved).forEach((c) => out.push({ ...c, pid })));
    return out;
  }, []);

  const totalDur = SEQUENCES.reduce((a, s) => a + s.plans.reduce((b, p) => b + p.duration, 0), 0);
  const totalPlans = SEQUENCES.reduce((a, s) => a + s.plans.length, 0);
  const approved = approvedClips.length;

  const moveSeq = async (seqId, dir) => {
    const idx = SEQUENCES.findIndex((s) => s.id === seqId);
    if ((dir === -1 && idx === 0) || (dir === 1 && idx === SEQUENCES.length - 1)) return;
    const newOrder = SEQUENCES.map((s) => s.id);
    [newOrder[idx], newOrder[idx + dir]] = [newOrder[idx + dir], newOrder[idx]];
    const resp = await fetch(apiBase + "/api/sequences/reorder", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ order: newOrder }),
    });
    if (resp.ok) {
      setSequences((s) => { const r = [...s]; [r[idx], r[idx + dir]] = [r[idx + dir], r[idx]]; return r; });
    } else toast("Reorder failed", "err");
  };

  const download = (url, filename) => {
    const a = document.createElement("a");
    a.href = (apiBase || "") + url;
    a.download = filename;
    a.click();
  };

  return (
    <div className="page" style={{ display: "grid", gap: 18 }}>
      <div>
        <div className="sec-title" style={{ fontSize: 18 }}>Timeline &amp; Export</div>
        <div className="sec-sub">Visual overview of all sequences and plans. Reorder, then export for DaVinci Resolve.</div>
      </div>

      {/* stats */}
      <div className="metrics" style={{ gridTemplateColumns: "repeat(4,1fr)" }}>
        <div className="metric"><div className="metric-v ac tnum">{SEQUENCES.length}</div><div className="metric-l">sequences</div></div>
        <div className="metric"><div className="metric-v tnum">{totalPlans}</div><div className="metric-l">total plans</div></div>
        <div className="metric"><div className="metric-v tnum">{totalDur}s · {Math.floor(totalDur/60)}m {totalDur%60}s</div><div className="metric-l">planned duration</div></div>
        <div className="metric"><div className="metric-v tnum">{approved}/{totalPlans}</div><div className="metric-l">approved clips</div></div>
      </div>

      {/* export buttons */}
      <div className="card card-pad" style={{ display: "grid", gap: 12 }}>
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <div className="field" style={{ width: 100, margin: 0 }}>
            <span className="lbl">FPS</span>
            <select value={fps} onChange={(e) => setFps(+e.target.value)}><option>25</option><option>24</option><option>30</option></select>
          </div>
          <div className="grow" />
          <button className="btn" onClick={() => download(`/api/export/edl?fps=${fps}`, "hijra_project.edl")}>
            <Icon name="doc" size={14} />Export EDL
          </button>
          <button className="btn" onClick={() => download(`/api/export/fcpxml?fps=${fps}`, "hijra_project.fcpxml")}>
            <Icon name="film" size={14} />Export FCPXML
          </button>
          <button className="btn" onClick={() => download("/api/export/manifest", "hijra_manifest.json")}>
            <Icon name="list" size={14} />Export manifest JSON
          </button>
        </div>
        <Collapse title="DaVinci Resolve import" icon="film">
          <ol style={{ margin: 0, paddingLeft: 18, fontSize: 12, color: "var(--tx-mid)", display: "grid", gap: 5 }}>
            <li>Export EDL or FCPXML above.</li>
            <li>In Resolve → <b>File → Import → Timeline</b> → select the <span className="mono">.edl</span> or <span className="mono">.fcpxml</span>.</li>
            <li>When prompted for media, point to <span className="mono">approved/</span> or <span className="mono">raw_clips/</span>.</li>
            <li>Verify FPS matches ({fps}fps) before conforming.</li>
          </ol>
        </Collapse>
      </div>

      {/* timeline swimlane */}
      <div style={{ overflowX: "auto", paddingBottom: 8 }}>
        <div style={{ display: "flex", gap: 10, minWidth: "max-content", alignItems: "flex-start" }}>
          {SEQUENCES.map((seq, si) => {
            const seqDur = seq.plans.reduce((a, p) => a + p.duration, 0);
            const seqApproved = seq.plans.filter((p) => STATUS[p.id]?.has_approved).length;
            return (
              <div key={seq.id} style={{
                width: 220, flexShrink: 0,
                border: "1px solid var(--line-soft)", borderRadius: "var(--r)",
                background: "var(--bg-1)", overflow: "hidden",
              }}>
                {/* sequence header */}
                <div style={{ padding: "8px 10px", background: "var(--bg-2)", borderBottom: "1px solid var(--line-soft)" }}>
                  <div className="between" style={{ marginBottom: 4 }}>
                    <span className="seq-id" style={{ fontSize: 11 }}>{seq.id}</span>
                    <div className="row" style={{ gap: 2 }}>
                      <button className="btn ghost sm" style={{ padding: 3 }} disabled={si === 0} onClick={() => moveSeq(seq.id, -1)} title="Move left"><Icon name="arrowL" size={11} /></button>
                      <button className="btn ghost sm" style={{ padding: 3 }} disabled={si === SEQUENCES.length - 1} onClick={() => moveSeq(seq.id, 1)} title="Move right"><Icon name="arrowL" size={11} style={{ transform: "scaleX(-1)" }} /></button>
                    </div>
                  </div>
                  <div style={{ fontWeight: 600, fontSize: 12, lineHeight: 1.3, marginBottom: 2 }}>{seq.title_ar}</div>
                  <div className="muted" style={{ fontSize: 10.5 }}>{seq.location}</div>
                  <div className="row" style={{ marginTop: 4, gap: 4 }}>
                    <span className="badge neutral tnum" style={{ fontSize: 10 }}>{seqDur}s</span>
                    <span className="badge neutral tnum" style={{ fontSize: 10 }}>{seqApproved}/{seq.plans.length} ✓</span>
                  </div>
                </div>
                {/* plans */}
                <div style={{ display: "grid", gap: 1, padding: 1 }}>
                  {seq.plans.map((p) => {
                    const st = STATUS[p.id] || {};
                    const statusColor = st.has_approved ? "var(--ac)" : st.has_raw_clips ? "#fbbf24" : "var(--tx-lo)";
                    return (
                      <div key={p.id} onClick={() => onSelectPlan && onSelectPlan(p.id)}
                        style={{
                          padding: "6px 8px", background: "var(--bg-0)", cursor: "pointer",
                          borderRadius: 4, transition: "background 0.1s",
                          borderLeft: `3px solid ${statusColor}`,
                        }}
                        onMouseEnter={(e) => e.currentTarget.style.background = "var(--bg-1)"}
                        onMouseLeave={(e) => e.currentTarget.style.background = "var(--bg-0)"}>
                        <div className="between">
                          <span className="mono" style={{ fontSize: 10, color: "var(--ac-hi)" }}>{p.id.slice(4)}</span>
                          <div className="row" style={{ gap: 3 }}>
                            <span className={"badge tier-" + p.tier} style={{ fontSize: 9, padding: "1px 4px" }}>{p.tier}</span>
                            <span className="mono tnum" style={{ fontSize: 10, color: "var(--tx-lo)" }}>{p.duration}s</span>
                          </div>
                        </div>
                        <div style={{ fontSize: 11, marginTop: 2, lineHeight: 1.3 }}>{p.scene_ar}</div>
                        {p.respect_lock && <div style={{ marginTop: 2 }}><Icon name="lock" size={10} style={{ color: "var(--st-lock)" }} /></div>}
                      </div>
                    );
                  })}
                </div>
              </div>
            );
          })}
          {SEQUENCES.length === 0 && (
            <div style={{ padding: 40, color: "var(--tx-lo)", fontSize: 13 }}>No sequences — go to Manage to generate some.</div>
          )}
        </div>
      </div>

      {/* legend */}
      <div className="row" style={{ gap: 12, fontSize: 11, color: "var(--tx-lo)" }}>
        <span style={{ borderLeft: "3px solid var(--ac)", paddingLeft: 6 }}>Approved clip</span>
        <span style={{ borderLeft: "3px solid #fbbf24", paddingLeft: 6 }}>Raw clip (not approved)</span>
        <span style={{ borderLeft: "3px solid var(--tx-lo)", paddingLeft: 6 }}>Not generated</span>
        <span style={{ marginLeft: "auto" }}>Click any plan to open in Plan tab →</span>
      </div>
    </div>
  );
}

Object.assign(window, { AssetsPage, ExportPage, ManagePage, TimelinePage });
