// shell.jsx — sidebar (nav + scene list) and topbar.
const { useState: useStateShell } = React;

const NAV = [
  { key: "manage",   label: "Manage",   icon: "wrench"   },
  { key: "plan",     label: "Plan",     icon: "film"     },
  { key: "assets",   label: "Assets",   icon: "cube"     },
  { key: "timeline", label: "Timeline", icon: "download" },
];

function SceneList({ selectedPlan, onSelect }) {
  const [collapsed, setCollapsed] = useStateShell({});
  const SEQUENCES = window.HIJRA.SEQUENCES;
  const STATUS = window.HIJRA.STATUS;
  return (
    <div className="scene-scroll">
      <div className="scene-scroll-hd">
        <span className="lbl">Sequences</span>
        <span className="lbl tnum">{SEQUENCES.length} · {SEQUENCES.reduce((a, s) => a + s.plans.length, 0)} shots</span>
      </div>
      {SEQUENCES.map((seq) => {
        const open = !collapsed[seq.id];
        return (
          <div className="seq-grp" key={seq.id}>
            <div className="seq-hd" onClick={() => setCollapsed((c) => ({ ...c, [seq.id]: open }))}>
              <Icon name={open ? "chevD" : "chevR"} size={13} style={{ color: "var(--tx-dim)" }} />
              <span className="seq-id">{seq.id}</span>
              <span className="seq-title ellip">{seq.title_ar}</span>
              <span className="seq-count">{seq.plans.length}</span>
            </div>
            {open && seq.plans.map((p) => (
              <div key={p.id} className={"plan-row " + (selectedPlan === p.id ? "on" : "")} onClick={() => onSelect(p.id)}>
                <span className="plan-pid">{p.id.slice(4)}</span>
                <span className="plan-title ellip">{p.scene_ar}</span>
                <StatusIcons st={STATUS[p.id]} />
              </div>
            ))}
          </div>
        );
      })}
    </div>
  );
}

function Sidebar({ page, onPage, selectedPlan, onSelectPlan }) {
  return (
    <aside className="sidebar">
      <div className="brand">
        <div className="brand-mark"><Icon name="film" size={17} /></div>
        <div>
          <div className="brand-name">Hijra</div>
          <div className="brand-sub">VIDEO PIPELINE</div>
        </div>
      </div>
      <nav className="nav">
        {NAV.map((n, i) => (
          <div key={n.key} className={"nav-item " + (page === n.key ? "on" : "")} onClick={() => onPage(n.key)}>
            <Icon name={n.icon} size={16} />
            <span>{n.label}</span>
            <span className="nav-kbd">{i + 1}</span>
          </div>
        ))}
      </nav>
      {(page === "plan" || page === "manage") && <SceneList selectedPlan={selectedPlan} onSelect={onSelectPlan} />}
      {page !== "plan" && page !== "manage" && <div style={{ flex: 1 }} />}
      <div style={{ padding: "10px 14px", borderTop: "1px solid var(--line-soft)", display: "flex", alignItems: "center", gap: 8, fontSize: 11, color: "var(--tx-lo)" }}>
        <span className="status-dot" style={{ background: "var(--ac-dim)", color: "var(--ac)" }}><Icon name="check" size={9} /></span>
        <span className="mono">FAL_KEY · OPENAI_KEY set</span>
      </div>
    </aside>
  );
}

function Topbar({ page, selectedPlan, children }) {
  const { plan, seq } = selectedPlan ? findPlan(selectedPlan) : {};
  const titles = { manage: "Manage", plan: "Plan", assets: "Assets", timeline: "Timeline" };
  return (
    <header className="topbar">
      <div className="crumb">
        <Icon name="folder" size={15} style={{ color: "var(--tx-dim)" }} />
        <span>الهجريَّة · The Hijra</span>
        <span className="sep">/</span>
        {page === "plan" && plan ? (
          <>
            <span>{seq.id} {seq.title_ar}</span>
            <span className="sep">/</span>
            <b>{plan.id.slice(4)} · {plan.scene_ar}</b>
          </>
        ) : <b>{titles[page]}</b>}
      </div>
      <div className="topbar-spacer" />
      {children}
    </header>
  );
}

Object.assign(window, { Sidebar, Topbar, SceneList });
