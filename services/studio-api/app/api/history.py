"""History routes: checkpoints (create / list / preview / restore), event log, final products, jobs."""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..application import history, jobs
from ..domain.digest import project_digest
from ..infrastructure.repositories import NotFound, checkpoints, logs, products, projects
from .deps import load

router = APIRouter(prefix="/api/studio", tags=["history"])


@router.get("/jobs/{job_id}")
async def get_job(job_id: str):
    j = await jobs.get(job_id)
    if not j:
        raise HTTPException(404, "job not found")
    return j


@router.get("/projects/{pid}/jobs")
async def project_jobs(pid: str):
    return await jobs.recent(pid)


# ── checkpoints ──────────────────────────────────────────────────────────────

@router.get("/projects/{pid}/checkpoints")
async def list_checkpoints(pid: str):
    await load(pid)
    return await checkpoints.list(pid)


class NewCheckpoint(BaseModel):
    label: str = "Manual save"


@router.post("/projects/{pid}/checkpoints")
async def create_checkpoint(pid: str, b: NewCheckpoint):
    await load(pid)
    return await history.checkpoint(pid, b.label or "Manual save", kind="manual", step="manual")


@router.get("/projects/{pid}/checkpoints/{cid}")
async def get_checkpoint(pid: str, cid: str):
    try:
        meta, snap = await checkpoints.get(pid, cid)
    except NotFound:
        raise HTTPException(404, "checkpoint not found")
    return {**meta, "digest": project_digest(snap), "project": snap.model_dump()}


@router.post("/projects/{pid}/checkpoints/{cid}/restore")
async def restore_checkpoint(pid: str, cid: str):
    try:
        return (await history.restore(pid, cid)).model_dump()
    except NotFound:
        raise HTTPException(404, "checkpoint not found")


@router.delete("/projects/{pid}/checkpoints/{cid}")
async def delete_checkpoint(pid: str, cid: str):
    await checkpoints.delete(pid, cid)
    return {"ok": True}


# ── logs ─────────────────────────────────────────────────────────────────────

@router.get("/projects/{pid}/logs")
async def project_logs(pid: str, after: int = 0, limit: int = 300, level: str | None = None, source: str | None = None,
                       run_id: str | None = None):
    return await logs.list(pid, run_id=run_id, after=after, limit=min(limit, 1000), level=level, source=source)


# ── products ─────────────────────────────────────────────────────────────────

@router.get("/projects/{pid}/products")
async def list_products(pid: str):
    return await products.list(pid)


class PromoteRender(BaseModel):
    render_id: str
    title: str = ""
    notes: str = ""
    is_final: bool = True


@router.post("/projects/{pid}/products")
async def promote_render(pid: str, b: PromoteRender):
    proj = await load(pid)
    rd = next((r for r in proj.renders if r.id == b.render_id), None)
    if not rd:
        raise HTTPException(404, "render not found")
    cp = rd.checkpoint_id or (await history.checkpoint(pid, "Pinned for product", kind="render", step="product"))["id"]
    pr = await products.create(pid, b.title or f"{proj.name} · {rd.quality}", rd.path, quality=rd.quality,
                               duration=rd.duration, size_bytes=rd.size_bytes, render_id=rd.id, checkpoint_id=cp,
                               notes=b.notes)
    if b.is_final:
        pr = await products.update(pid, pr["id"], is_final=True)
    await logs.add("studio-api", "product.created", pr["title"], project_id=pid, data={"product_id": pr["id"]})
    return pr


class ProductPatch(BaseModel):
    title: str | None = None
    notes: str | None = None
    is_final: bool | None = None


@router.patch("/projects/{pid}/products/{prid}")
async def patch_product(pid: str, prid: str, b: ProductPatch):
    try:
        return await products.update(pid, prid, **b.model_dump())
    except NotFound:
        raise HTTPException(404, "product not found")


@router.delete("/projects/{pid}/products/{prid}")
async def delete_product(pid: str, prid: str):
    await products.delete(pid, prid)
    return {"ok": True}
