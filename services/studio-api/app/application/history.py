"""History bounded context: checkpoints (versions you can return to), restores, event log helpers."""
from __future__ import annotations

from studio_core.domain import Project

from ..domain.rules import restore_from
from ..infrastructure.repositories import checkpoints, logs, projects


async def checkpoint(pid: str, label: str, kind: str = "manual", step: str = "", run_id: str | None = None) -> dict:
    # automatic saves of an unchanged project (e.g. "after last step" + "after run") collapse into one
    if kind != "manual":
        latest = (await checkpoints.list(pid, limit=1) or [None])[0]
        if latest and latest["version"] == await projects.version(pid) and latest["kind"] == kind \
                and latest.get("run_id") == run_id and run_id:
            return latest
    cp = await checkpoints.create(pid, label, kind, step, run_id)
    await logs.add("studio-api", "checkpoint.created", label, project_id=pid, run_id=run_id,
                   data={"checkpoint_id": cp["id"], "kind": kind, "step": step, "version": cp["version"]})
    return cp


async def restore(pid: str, cid: str) -> Project:
    meta, snap = await checkpoints.get(pid, cid)
    before = await checkpoint(pid, f"Before restoring “{meta['label']}”", kind="restore", step="restore")
    current = await projects.get(pid)
    proj = await projects.replace(restore_from(current, snap))
    await logs.add("studio-api", "checkpoint.restored", f"Restored “{meta['label']}”", project_id=pid,
                   data={"checkpoint_id": cid, "safety_checkpoint": before["id"]})
    return proj
