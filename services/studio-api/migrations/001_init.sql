-- Montage Studio — studio-api schema (owned by studio-api; other services never touch the DB)

CREATE TABLE IF NOT EXISTS projects (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    doc         JSONB NOT NULL,                 -- studio_core.domain.Project
    version     INTEGER NOT NULL DEFAULT 1,     -- bumped on every write
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Versions you can return to: manual saves, automatic saves before/after AI steps, renders.
CREATE TABLE IF NOT EXISTS checkpoints (
    id          TEXT PRIMARY KEY,
    project_id  TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    label       TEXT NOT NULL,
    kind        TEXT NOT NULL DEFAULT 'manual', -- manual | auto | agent | render | restore
    step        TEXT NOT NULL DEFAULT '',       -- workflow step / feature that produced it
    run_id      TEXT,
    version     INTEGER NOT NULL,               -- projects.version at capture time
    doc         JSONB NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS checkpoints_project ON checkpoints (project_id, created_at DESC);

-- Structured log of everything that happens: jobs, agent steps/tools/critiques, restores, errors.
CREATE TABLE IF NOT EXISTS event_log (
    id          BIGSERIAL PRIMARY KEY,
    project_id  TEXT,
    ts          TIMESTAMPTZ NOT NULL DEFAULT now(),
    level       TEXT NOT NULL DEFAULT 'info',   -- debug | info | warning | error
    source      TEXT NOT NULL,                  -- studio-api | agents | media | voice | generation | motion
    kind        TEXT NOT NULL,                  -- job.started, agent.tool, checkpoint.restored …
    message     TEXT NOT NULL DEFAULT '',
    data        JSONB NOT NULL DEFAULT '{}'::jsonb,
    job_id      TEXT,
    run_id      TEXT
);
CREATE INDEX IF NOT EXISTS event_log_project ON event_log (project_id, id DESC);
CREATE INDEX IF NOT EXISTS event_log_run ON event_log (run_id, id);

CREATE TABLE IF NOT EXISTS jobs (
    id          TEXT PRIMARY KEY,
    project_id  TEXT,
    kind        TEXT NOT NULL,
    label       TEXT NOT NULL DEFAULT '',
    status      TEXT NOT NULL DEFAULT 'running', -- running | done | error | interrupted
    progress    REAL NOT NULL DEFAULT 0,
    message     TEXT NOT NULL DEFAULT '',
    result      JSONB,
    error       TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS jobs_project ON jobs (project_id, created_at DESC);

CREATE TABLE IF NOT EXISTS agent_runs (
    id          TEXT PRIMARY KEY,
    project_id  TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    workflow    TEXT NOT NULL,
    instruction TEXT NOT NULL DEFAULT '',
    options     JSONB NOT NULL DEFAULT '{}'::jsonb,
    status      TEXT NOT NULL DEFAULT 'queued',  -- queued | running | completed | failed | cancelled
    current_step TEXT NOT NULL DEFAULT '',
    result      JSONB,
    error       TEXT,
    checkpoint_id TEXT,                          -- project state before the run
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS agent_runs_project ON agent_runs (project_id, created_at DESC);

-- Final deliverables, each pinned to the exact project version that produced it.
CREATE TABLE IF NOT EXISTS products (
    id            TEXT PRIMARY KEY,
    project_id    TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    title         TEXT NOT NULL,
    path          TEXT NOT NULL,
    quality       TEXT NOT NULL DEFAULT 'final',
    duration      REAL NOT NULL DEFAULT 0,
    size_bytes    BIGINT NOT NULL DEFAULT 0,
    render_id     TEXT,
    checkpoint_id TEXT REFERENCES checkpoints(id) ON DELETE SET NULL,
    notes         TEXT NOT NULL DEFAULT '',
    is_final      BOOLEAN NOT NULL DEFAULT false,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS products_project ON products (project_id, created_at DESC);

CREATE TABLE IF NOT EXISTS app_settings (
    key    TEXT PRIMARY KEY,
    value  JSONB NOT NULL
);

CREATE TABLE IF NOT EXISTS schema_migrations (
    name       TEXT PRIMARY KEY,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
