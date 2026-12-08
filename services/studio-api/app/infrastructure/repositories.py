"""
Repositories — the only code that speaks SQL.

ProjectRepository     Project aggregate (JSONB document, row-locked read-modify-write)
CheckpointRepository  snapshots of the aggregate you can restore
LogRepository         structured event log
JobRepository         background job state (survives restarts; running jobs become 'interrupted')
AgentRunRepository    multi-agent workflow runs
ProductRepository     final deliverables pinned to a checkpoint
SettingsRepository    app settings (API keys)
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Callable

from studio_core.domain import Project, new_id, now_iso

from .db import jsonb, pool


class NotFound(LookupError):
    pass


def _iso(v):
    return v.isoformat(timespec="seconds") if isinstance(v, datetime) else v


def _row(r: dict | None) -> dict | None:
    return {k: _iso(v) for k, v in r.items()} if r else None


# ── projects ─────────────────────────────────────────────────────────────────

class ProjectRepository:
    async def get(self, pid: str) -> Project:
        async with pool().connection() as c:
            r = await (await c.execute("SELECT doc FROM projects WHERE id=%s", (pid,))).fetchone()
        if not r:
            raise NotFound(pid)
        return Project.model_validate(r["doc"])

    async def version(self, pid: str) -> int:
        async with pool().connection() as c:
            r = await (await c.execute("SELECT version FROM projects WHERE id=%s", (pid,))).fetchone()
        if not r:
            raise NotFound(pid)
        return r["version"]

    async def list(self) -> list[dict]:
        async with pool().connection() as c:
            rows = await (await c.execute(
                "SELECT id, name, updated_at, version, "
                "jsonb_array_length(doc->'assets') AS assets, "
                "jsonb_array_length(doc->'timeline'->'video') AS clips, "
                "doc->'settings'->>'aspect' AS aspect FROM projects ORDER BY updated_at DESC")).fetchall()
        return [_row(r) for r in rows]

    async def create(self, proj: Project) -> Project:
        proj.updated_at = now_iso()
        async with pool().connection() as c:
            await c.execute("INSERT INTO projects (id, name, doc) VALUES (%s, %s, %s)",
                            (proj.id, proj.name, jsonb(proj.model_dump(mode="json"))))
        return proj

    async def mutate(self, pid: str, fn: Callable[[Project], object]) -> Project:
        """Serialised read-modify-write: the row lock keeps UI patches, jobs and agents from clobbering each other."""
        async with pool().connection() as c:
            async with c.transaction():
                r = await (await c.execute("SELECT doc FROM projects WHERE id=%s FOR UPDATE", (pid,))).fetchone()
                if not r:
                    raise NotFound(pid)
                proj = Project.model_validate(r["doc"])
                fn(proj)
                proj.updated_at = now_iso()
                await c.execute("UPDATE projects SET doc=%s, name=%s, version=version+1, updated_at=now() WHERE id=%s",
                                (jsonb(proj.model_dump(mode="json")), proj.name, pid))
        return proj

    async def replace(self, proj: Project) -> Project:
        new = proj.model_copy(deep=True)

        def apply(p: Project):
            for f in Project.model_fields:
                if f not in ("id", "created_at"):
                    setattr(p, f, getattr(new, f))
        return await self.mutate(proj.id, apply)

    async def delete(self, pid: str) -> None:
        async with pool().connection() as c:
            await c.execute("DELETE FROM projects WHERE id=%s", (pid,))


# ── checkpoints ──────────────────────────────────────────────────────────────

class CheckpointRepository:
    async def create(self, pid: str, label: str, kind: str = "manual", step: str = "", run_id: str | None = None) -> dict:
        cid = new_id("cp")
        async with pool().connection() as c:
            r = await (await c.execute(
                "INSERT INTO checkpoints (id, project_id, label, kind, step, run_id, version, doc) "
                "SELECT %s, id, %s, %s, %s, %s, version, doc FROM projects WHERE id=%s "
                "RETURNING id, project_id, label, kind, step, run_id, version, created_at",
                (cid, label[:200], kind, step, run_id, pid))).fetchone()
        if not r:
            raise NotFound(pid)
        return _row(r)

    async def list(self, pid: str, limit: int = 200) -> list[dict]:
        async with pool().connection() as c:
            rows = await (await c.execute(
                "SELECT id, project_id, label, kind, step, run_id, version, created_at, "
                "jsonb_array_length(doc->'timeline'->'video') AS clips, "
                "jsonb_array_length(doc->'script'->'sections') AS sections, "
                "jsonb_array_length(doc->'assets') AS assets "
                "FROM checkpoints WHERE project_id=%s ORDER BY created_at DESC, id DESC LIMIT %s",
                (pid, limit))).fetchall()
        return [_row(r) for r in rows]

    async def get(self, pid: str, cid: str) -> tuple[dict, Project]:
        async with pool().connection() as c:
            r = await (await c.execute("SELECT * FROM checkpoints WHERE project_id=%s AND id=%s", (pid, cid))).fetchone()
        if not r:
            raise NotFound(cid)
        doc = r.pop("doc")
        return _row(r), Project.model_validate(doc)

    async def delete(self, pid: str, cid: str) -> None:
        async with pool().connection() as c:
            await c.execute("DELETE FROM checkpoints WHERE project_id=%s AND id=%s", (pid, cid))


# ── logs ─────────────────────────────────────────────────────────────────────

class LogRepository:
    async def add(self, source: str, kind: str, message: str = "", *, project_id: str | None = None,
                  level: str = "info", data: dict | None = None, job_id: str | None = None,
                  run_id: str | None = None) -> None:
        async with pool().connection() as c:
            await c.execute(
                "INSERT INTO event_log (project_id, level, source, kind, message, data, job_id, run_id) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                (project_id, level, source, kind, message[:4000], jsonb(data or {}), job_id, run_id))

    async def list(self, pid: str | None = None, *, run_id: str | None = None, after: int = 0, limit: int = 300,
                   level: str | None = None, source: str | None = None) -> list[dict]:
        q, args = ["id > %s"], [after]
        if pid:
            q.append("project_id = %s"); args.append(pid)
        if run_id:
            q.append("run_id = %s"); args.append(run_id)
        if level:
            q.append("level = %s"); args.append(level)
        if source:
            q.append("source = %s"); args.append(source)
        order = "ASC" if run_id or after else "DESC"
        async with pool().connection() as c:
            rows = await (await c.execute(
                f"SELECT * FROM event_log WHERE {' AND '.join(q)} ORDER BY id {order} LIMIT %s", (*args, limit))).fetchall()
        return [_row(r) for r in rows]


# ── jobs ─────────────────────────────────────────────────────────────────────

class JobRepository:
    async def upsert(self, job: dict) -> None:
        async with pool().connection() as c:
            await c.execute(
                "INSERT INTO jobs (id, project_id, kind, label, status, progress, message, result, error, finished_at) "
                "VALUES (%(id)s, %(project_id)s, %(kind)s, %(label)s, %(status)s, %(progress)s, %(message)s, "
                "%(result)s, %(error)s, CASE WHEN %(status)s = 'running' THEN NULL ELSE now() END) "
                "ON CONFLICT (id) DO UPDATE SET status=EXCLUDED.status, progress=EXCLUDED.progress, "
                "message=EXCLUDED.message, result=EXCLUDED.result, error=EXCLUDED.error, finished_at=EXCLUDED.finished_at",
                {**job, "result": jsonb(job.get("result")) if job.get("result") is not None else None})

    async def get(self, jid: str) -> dict | None:
        async with pool().connection() as c:
            return _row(await (await c.execute("SELECT * FROM jobs WHERE id=%s", (jid,))).fetchone())

    async def recent(self, pid: str, hours: int = 6) -> list[dict]:
        async with pool().connection() as c:
            rows = await (await c.execute(
                "SELECT * FROM jobs WHERE project_id=%s AND created_at > now() - make_interval(hours => %s) "
                "ORDER BY created_at DESC LIMIT 100", (pid, hours))).fetchall()
        return [_row(r) for r in rows]

    async def interrupt_stale(self) -> int:
        async with pool().connection() as c:
            cur = await c.execute("UPDATE jobs SET status='interrupted', error='studio-api restarted', finished_at=now() "
                                  "WHERE status='running'")
            return cur.rowcount


# ── agent runs ───────────────────────────────────────────────────────────────

class AgentRunRepository:
    async def create(self, rid: str, pid: str, workflow: str, instruction: str, options: dict,
                     checkpoint_id: str | None) -> dict:
        async with pool().connection() as c:
            r = await (await c.execute(
                "INSERT INTO agent_runs (id, project_id, workflow, instruction, options, checkpoint_id) "
                "VALUES (%s, %s, %s, %s, %s, %s) RETURNING *",
                (rid, pid, workflow, instruction, jsonb(options), checkpoint_id))).fetchone()
        return _row(r)

    async def update(self, rid: str, **fields) -> None:
        if not fields:
            return
        sets, args = [], []
        for k, v in fields.items():
            sets.append(f"{k} = %s")
            args.append(jsonb(v) if k in ("result", "options") and v is not None else v)
        if fields.get("status") in ("completed", "failed", "cancelled"):
            sets.append("finished_at = now()")
        async with pool().connection() as c:
            await c.execute(f"UPDATE agent_runs SET {', '.join(sets)} WHERE id=%s", (*args, rid))

    async def get(self, rid: str) -> dict:
        async with pool().connection() as c:
            r = await (await c.execute("SELECT * FROM agent_runs WHERE id=%s", (rid,))).fetchone()
        if not r:
            raise NotFound(rid)
        return _row(r)

    async def list(self, pid: str, limit: int = 50) -> list[dict]:
        async with pool().connection() as c:
            rows = await (await c.execute("SELECT * FROM agent_runs WHERE project_id=%s ORDER BY created_at DESC LIMIT %s",
                                          (pid, limit))).fetchall()
        return [_row(r) for r in rows]

    async def interrupt_stale(self) -> None:
        async with pool().connection() as c:
            await c.execute("UPDATE agent_runs SET status='failed', error='studio-api restarted during the run', "
                            "finished_at=now() WHERE status IN ('queued', 'running') AND created_at < now() - interval '6 hours'")


# ── products ─────────────────────────────────────────────────────────────────

class ProductRepository:
    async def create(self, pid: str, title: str, path: str, *, quality: str, duration: float, size_bytes: int,
                     render_id: str | None, checkpoint_id: str | None, is_final: bool = False, notes: str = "") -> dict:
        async with pool().connection() as c:
            r = await (await c.execute(
                "INSERT INTO products (id, project_id, title, path, quality, duration, size_bytes, render_id, "
                "checkpoint_id, is_final, notes) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
                (new_id("pr"), pid, title, path, quality, duration, size_bytes, render_id, checkpoint_id, is_final,
                 notes))).fetchone()
        return _row(r)

    async def list(self, pid: str) -> list[dict]:
        async with pool().connection() as c:
            rows = await (await c.execute("SELECT * FROM products WHERE project_id=%s ORDER BY created_at DESC",
                                          (pid,))).fetchall()
        return [_row(r) for r in rows]

    async def update(self, pid: str, prid: str, **fields) -> dict:
        allowed = {k: v for k, v in fields.items() if k in ("title", "notes", "is_final") and v is not None}
        async with pool().connection() as c:
            if allowed.get("is_final"):
                await c.execute("UPDATE products SET is_final=false WHERE project_id=%s", (pid,))
            if allowed:
                await c.execute(f"UPDATE products SET {', '.join(f'{k}=%s' for k in allowed)} WHERE id=%s AND project_id=%s",
                                (*allowed.values(), prid, pid))
            r = await (await c.execute("SELECT * FROM products WHERE id=%s", (prid,))).fetchone()
        if not r:
            raise NotFound(prid)
        return _row(r)

    async def delete(self, pid: str, prid: str) -> dict | None:
        async with pool().connection() as c:
            r = await (await c.execute("DELETE FROM products WHERE id=%s AND project_id=%s RETURNING *",
                                       (prid, pid))).fetchone()
        return _row(r)


# ── settings (API keys) ──────────────────────────────────────────────────────

class SettingsRepository:
    """Small key/value store. Values are cached in memory so sync code (keys.get_key) can read them."""
    cache: dict[str, object] = {}

    async def load(self) -> None:
        async with pool().connection() as c:
            rows = await (await c.execute("SELECT key, value FROM app_settings")).fetchall()
        SettingsRepository.cache = {r["key"]: r["value"] for r in rows}

    async def set(self, key: str, value) -> None:
        async with pool().connection() as c:
            await c.execute("INSERT INTO app_settings (key, value) VALUES (%s, %s) "
                            "ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value", (key, jsonb(value)))
        SettingsRepository.cache[key] = json.loads(json.dumps(value))


projects = ProjectRepository()
checkpoints = CheckpointRepository()
logs = LogRepository()
jobs = JobRepository()
runs = AgentRunRepository()
products = ProductRepository()
settings = SettingsRepository()
