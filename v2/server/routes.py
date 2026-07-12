"""
REST API routes.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from server.manager import manager

router = APIRouter(prefix="/api")


class StartRequest(BaseModel):
    n: int = 1


@router.post("/start")
async def start_agents(req: StartRequest):
    if req.n < 1 or req.n > 20:
        raise HTTPException(status_code=400, detail="n must be 1–20")
    ids = await manager.start(req.n)
    return {"started": ids}


@router.post("/stop")
async def stop_agents():
    await manager.stop_all()
    return {"stopped": True}


@router.get("/agents")
async def list_agents():
    return {"agents": manager.agent_states(), "count": manager.count()}


@router.get("/palace")
async def get_palace(limit: int = 50):
    entries = manager.palace.get_all(limit=min(limit, 200))
    return {"entries": entries}


@router.get("/status")
async def status():
    return {
        "running": manager.is_running(),
        "count": manager.count(),
    }
