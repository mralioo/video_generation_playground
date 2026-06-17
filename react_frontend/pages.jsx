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
function ManagePage() {
  const toast = useToast();
  const [SEQUENCES, setSequences] = usePgState(window.HIJRA.SEQUENCES);
  const [brief, setBrief] = usePgState({ idea: "", characters: "", places: "" });
  const [generating, setGenerating] = usePgState(false);
  const [generated, setGenerated] = usePgState(null);
  const [saving, setSaving] = usePgState(false);
  const [archiveConfirm, setArchiveConfirm] = usePgState(false);

  const generateProject = async () => {
    if (!brief.idea.trim()) { toast("Main idea required", "err"); return; }
    setGenerating(true);
    try {
      const resp = await fetch("/api/project/generate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ main_idea: brief.idea, main_characters: brief.characters, main_places: brief.places }),
      });
      if (!resp.ok) throw new Error(await resp.text());
      const data = await resp.json();
      setGenerated(data.sequences || []);
      toast("Generated " + (data.sequences || []).length + " sequences");
    } catch (e) {
      toast("Generation failed: " + e.message, "err");
    } finally {
      setGenerating(false);
    }
  };

  const saveGenerated = async () => {
    setSaving(true);
    try {
      const resp = await fetch("/api/project/save-generated", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ sequences: generated }),
      });
      if (!resp.ok) throw new Error(await resp.text());
      toast("Project saved — reloading...");
      setTimeout(() => window.location.reload(), 1000);
    } catch (e) {
      toast("Save failed: " + e.message, "err");
      setSaving(false);
    }
  };

  const archiveReset = async () => {
    try {
      const resp = await fetch("/api/project/archive-reset", { method: "POST" });
      if (!resp.ok) throw new Error(await resp.text());
      toast("Archived and reset — reloading...");
      setTimeout(() => window.location.reload(), 1000);
    } catch (e) {
      toast("Reset failed: " + e.message, "err");
    }
  };

  return (
    <div className="page" style={{ display: "grid", gap: 18 }}>
      <div><div className="sec-title" style={{ fontSize: 18 }}>Manage</div><div className="sec-sub">Generate project from brief, or edit the existing structure.</div></div>

      {/* Project generation */}
      <div className="card card-pad" style={{ display: "grid", gap: 12 }}>
        <div className="row" style={{ gap: 10 }}>
          <Icon name="sparkles" size={15} style={{ color: "var(--ac-hi)" }} />
          <div>
            <div style={{ fontWeight: 600, fontSize: 13 }}>Generate project from brief</div>
            <div className="sec-sub">Paste your vision — AI creates sequences and plans, then review before saving.</div>
          </div>
        </div>
        <div className="field">
          <span className="lbl">Main idea</span>
          <textarea rows={3} value={brief.idea}
            onChange={(e) => setBrief((s) => ({ ...s, idea: e.target.value }))}
            placeholder="A historical drama about the Hijra migration from Mecca to Medina in 622 CE..." />
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
          <div className="field">
            <span className="lbl">Main characters</span>
            <textarea rows={2} value={brief.characters}
              onChange={(e) => setBrief((s) => ({ ...s, characters: e.target.value }))}
              placeholder="The Prophet (restricted POV only), Abu Bakr, trackers..." />
          </div>
          <div className="field">
            <span className="lbl">Key places</span>
            <textarea rows={2} value={brief.places}
              onChange={(e) => setBrief((s) => ({ ...s, places: e.target.value }))}
              placeholder="Mecca streets, Cave of Thawr, desert road, Medina..." />
          </div>
        </div>
        <button className="btn primary" disabled={generating} onClick={generateProject}>
          {generating
            ? <><span className="spinner" />Generating sequences...</>
            : <><Icon name="sparkles" size={14} />Generate sequences &amp; plans</>}
        </button>
      </div>

      {/* Generated preview + confirm */}
      {generated && (
        <div className="card card-pad" style={{ display: "grid", gap: 14 }}>
          <div className="between">
            <div style={{ fontWeight: 600, fontSize: 14 }}>Review generated project — {generated.length} sequences</div>
            <span className="badge ok"><Icon name="check" size={11} />Ready to save</span>
          </div>
          {generated.map((seq, si) => (
            <div key={si} className="card" style={{ background: "var(--bg-0)" }}>
              <div className="collapse-hd open" style={{ padding: "10px 12px", cursor: "default" }}>
                <span className="seq-id">{seq.id}</span>
                <span style={{ fontWeight: 600 }}>{seq.title_ar}</span>
                <span className="muted" style={{ fontSize: 11, marginLeft: 8 }}>{seq.location}</span>
                <div className="grow" />
                <span className="badge neutral tnum">{(seq.plans || []).length} plans</span>
              </div>
              <div style={{ padding: "0 12px 12px", display: "grid", gap: 6 }}>
                {(seq.plans || []).map((p, pi) => (
                  <div key={pi} style={{ fontSize: 11.5, color: "var(--tx-mid)", padding: "6px 8px", background: "var(--bg-1)", borderRadius: "var(--r)" }}>
                    <span className="mono" style={{ color: "var(--ac-hi)", marginRight: 8 }}>{p.id}</span>
                    <span style={{ fontWeight: 500 }}>{p.scene_ar}</span>
                    <div style={{ color: "var(--tx-lo)", marginTop: 3, fontSize: 11 }}>{p.plan_prompt}</div>
                  </div>
                ))}
              </div>
            </div>
          ))}
          <div className="row">
            <button className="btn primary" disabled={saving} onClick={saveGenerated}>
              {saving ? <><span className="spinner" />Saving...</> : <><Icon name="check" size={14} />Confirm &amp; save as project</>}
            </button>
            <button className="btn ghost" onClick={() => setGenerated(null)}>Discard</button>
          </div>
        </div>
      )}

      <Collapse title="MAIN prompt" icon="layers" defaultOpen sub="Global directives applied to every plan">
        <div style={{ display: "grid", gap: 12 }}>
          {Object.entries(window.HIJRA.MAIN_PROMPT).map(([k, v]) => (
            <div className="field" key={k}><span className="lbl">{k.replace(/_/g, " ")}</span><textarea rows={2} defaultValue={v} /></div>
          ))}
          <div className="row"><button className="btn primary sm" onClick={() => toast("MAIN prompt saved")}><Icon name="check" size={13} />Save MAIN</button></div>
        </div>
      </Collapse>

      {SEQUENCES.length === 0 && (
        <div className="card card-pad" style={{ textAlign: "center", color: "var(--tx-lo)", fontSize: 13 }}>
          No sequences yet. Use "Generate project from brief" above.
        </div>
      )}

      {SEQUENCES.map((seq) => (
        <Collapse key={seq.id} title={`${seq.id} · ${seq.title_ar}`} icon="folder" sub={`${seq.plans.length} plans · ${seq.location}`}
          right={<button className="btn ghost sm" onClick={(e) => { e.stopPropagation(); toast("Delete sequence?", "err"); }}><Icon name="trash" size={12} /></button>}>
          <div style={{ display: "grid", gap: 12 }}>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
              <div className="field"><span className="lbl">Title</span><input type="text" defaultValue={seq.title_ar} /></div>
              <div className="field"><span className="lbl">Location</span><input type="text" defaultValue={seq.location} /></div>
            </div>
            <div className="field"><span className="lbl">Primary prompt</span><textarea rows={2} defaultValue={seq.primary_prompt} /></div>
            <div className="card" style={{ overflow: "hidden", background: "var(--bg-0)" }}>
              <table className="tbl">
                <thead><tr><th>Plan</th><th>Scene</th><th>Tier</th><th>Pri</th><th>Dur</th><th>Model</th><th>Lock</th><th></th></tr></thead>
                <tbody>{seq.plans.map((p, i) => (
                  <tr key={p.id}>
                    <td className="mono" style={{ color: "var(--ac-hi)" }}>{p.id.slice(4)}</td>
                    <td className="ellip" style={{ maxWidth: 200 }}>{p.scene_ar}</td>
                    <td><span className={"badge tier-" + p.tier}>{p.tier}</span></td>
                    <td className="muted">{p.priority}</td>
                    <td className="mono tnum">{p.duration}s</td>
                    <td className="muted ellip" style={{ maxWidth: 110 }}>{(window.HIJRA.VIDEO_MODELS[p.model] || {}).label || p.model}</td>
                    <td>{p.respect_lock ? <Icon name="lock" size={13} style={{ color: "var(--st-lock)" }} /> : <span className="muted">—</span>}</td>
                    <td><div className="row" style={{ gap: 2 }}>
                      <button className="btn ghost sm" style={{ padding: 4 }} disabled={i === 0} onClick={() => toast("Moved up")}><Icon name="arrowL" size={12} style={{ transform: "rotate(90deg)" }} /></button>
                      <button className="btn ghost sm" style={{ padding: 4 }} disabled={i === seq.plans.length - 1} onClick={() => toast("Moved down")}><Icon name="arrowL" size={12} style={{ transform: "rotate(-90deg)" }} /></button>
                      <button className="btn ghost sm" style={{ padding: 4 }} onClick={() => toast("Delete plan?", "err")}><Icon name="trash" size={12} /></button>
                    </div></td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
            <div className="row">
              <button className="btn sm" onClick={() => toast("Add plan form")}><Icon name="plus" size={13} />Add new plan</button>
              <button className="btn primary sm" onClick={() => toast("Sequence saved")}><Icon name="check" size={13} />Save sequence</button>
            </div>
          </div>
        </Collapse>
      ))}

      <Collapse title="Add new sequence" icon="plus">
        <div style={{ display: "grid", gap: 12 }}>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
            <div className="field"><span className="lbl">Title</span><input type="text" placeholder="Sequence title" /></div>
            <div className="field"><span className="lbl">Location</span><input type="text" placeholder="location asset id" /></div>
          </div>
          <div className="field"><span className="lbl">Primary prompt</span><textarea rows={2} placeholder="Shared scene-setting..." /></div>
          <div className="row"><button className="btn primary sm" onClick={() => toast("Sequence created")}><Icon name="plus" size={13} />Create sequence</button></div>
        </div>
      </Collapse>

      <Collapse title="Danger zone" icon="warn">
        <div className="banner warn" style={{ marginBottom: 12 }}>
          <Icon name="warn" size={15} />
          Archiving resets all sequences. Current project is backed up to <span className="mono">hijra_project.legacy.json</span>.
        </div>
        <label className="row" style={{ cursor: "pointer", marginBottom: 10 }}>
          <input type="checkbox" checked={archiveConfirm} onChange={(e) => setArchiveConfirm(e.target.checked)} style={{ width: "auto", accentColor: "var(--ac)" }} />
          I understand this clears all sequences from the project.
        </label>
        <button className="btn danger sm" disabled={!archiveConfirm} onClick={archiveReset}>
          <Icon name="trash" size={13} />Archive &amp; reset
        </button>
      </Collapse>
    </div>
  );
}

Object.assign(window, { AssetsPage, ExportPage, ManagePage });
