// export.jsx — render with ffmpeg, download MP4 / SRT / project JSON.

function ExportPage({ ctx }) {
  const { project, run, jobs, setProject, toast, go } = ctx;
  const renderJobs = jobs.filter((j) => j.kind === "render").slice(0, 3);
  const busy = renderJobs.some((j) => j.status === "running");
  const dur = totalDuration(project);
  const [w, h] = { "16:9": [1920, 1080], "9:16": [1080, 1920], "1:1": [1080, 1080], "4:5": [1080, 1350] }[project.settings.aspect] || [1920, 1080];

  const start = (quality) => run(api(`/projects/${project.id}/render`, { method: "POST", body: { quality } }));
  const promote = async (r) => {
    try { await api(`/projects/${project.id}/products`, { method: "POST", body: { render_id: r.id } }); toast("Added to final products"); setPv((n) => n + 1); }
    catch (e) { toast(e.message, "err"); }
  };
  const [pv, setPv] = useState(0);
  const del = async (r) => { setProject(await api(`/projects/${project.id}/renders/${r.id}`, { method: "DELETE" })); toast("Render deleted"); };

  const checks = [
    [project.timeline.video.length > 0, `${project.timeline.video.length} shots on the main track`],
    [project.timeline.voice.length > 0, `${project.timeline.voice.length} voice-over clips`],
    [project.timeline.music.length > 0, `${project.timeline.music.length} music beds`],
    [project.timeline.overlays.length > 0, `${project.timeline.overlays.length} titles / overlays`],
    [Math.abs(dur - project.brief.target_duration) < project.brief.target_duration * 0.2, `${dur.toFixed(1)}s (target ${project.brief.target_duration}s)`],
  ];

  return (
    <div className="pagew stack" style={{ gap: 16 }}>
      <div className="grid2">
        <div className="panel">
          <div className="panel-hd"><Icon name="film" size={15} /><span className="t">Render</span></div>
          <div className="panel-bd stack">
            <div className="row">
              <button className="btn" disabled={busy || !project.timeline.video.length} onClick={() => start("draft")}><Icon name="play" size={13} />Draft · {w / 2}×{h / 2}</button>
              <button className="btn primary" disabled={busy || !project.timeline.video.length} onClick={() => start("final")}><Icon name="download" size={13} />Final · {w}×{h}</button>
            </div>
            <div className="hint">H.264 / AAC · {project.settings.fps} fps · ffmpeg in the media service. Draft renders are ~4× faster.</div>
            {renderJobs.map((j) => <JobBar key={j.id} job={j} />)}
          </div>
        </div>
        <div className="panel">
          <div className="panel-hd"><Icon name="check" size={15} /><span className="t">Pre-flight</span></div>
          <div className="panel-bd stack" style={{ gap: 6 }}>
            {checks.map(([ok, l], i) => (
              <div key={i} className="row" style={{ fontSize: 12 }}><Icon name={ok ? "check" : "warn"} size={13} style={{ color: ok ? "var(--ac)" : "var(--warn)" }} />{l}</div>
            ))}
            <div className="row" style={{ marginTop: 8 }}>
              <a className="btn sm" href={downloadUrl(`/projects/${project.id}/captions.srt`)}><Icon name="doc" size={13} />Captions .srt</a>
              <a className="btn sm" href={downloadUrl(`/projects/${project.id}/export.json`)}><Icon name="download" size={13} />Project .json</a>
              <button className="btn sm ghost" onClick={() => go("edit")}>Back to edit</button>
            </div>
          </div>
        </div>
      </div>

      <ProductsPanel key={pv} ctx={ctx} />

      <div className="sec-title">Renders</div>
      {project.renders.length === 0 && <div className="empty panel">No renders yet.</div>}
      <div className="grid2">
        {project.renders.map((r) => (
          <div key={r.id} className="panel">
            <video src={mediaUrl(project.id, r.path)} controls style={{ width: "100%", display: "block", background: "#000", borderRadius: "9px 9px 0 0" }} />
            <div className="panel-bd row">
              <span className={"badge " + (r.quality === "final" ? "ok" : "neutral")}>{r.quality}</span>
              <span className="hint mono">{r.duration.toFixed(1)}s · {(r.size_bytes / 1e6).toFixed(1)} MB · {r.created_at.replace("T", " ")}</span>
              <span className="grow" />
              <button className="btn sm" onClick={() => promote(r)} title="Pin as a final product (keeps the checkpoint that produced it)"><Icon name="flag" size={13} />Promote</button>
              <a className="btn sm" href={mediaUrl(project.id, r.path)} download><Icon name="download" size={13} />MP4</a>
              <button className="btn sm ghost" onClick={() => del(r)}><Icon name="trash" size={13} /></button>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

Object.assign(window, { ExportPage });
