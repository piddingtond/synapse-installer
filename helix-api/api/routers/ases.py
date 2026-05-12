"""
Helix API -- api/routers/ases.py

HTTP trigger for the ASES (Autonomous Session Extraction Service).
Lets Athena run ASES on-demand via API without shelling out to a script.

POST /ases/run          -- Run one ASES pass now
GET  /ases/status       -- Last run timestamp + node counts
GET  /ases/metrics      -- Recent ases_metric nodes
"""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from api.core.megamem_client import get_megamem

log = logging.getLogger("helix.ases")
router = APIRouter()

# Simple in-process state (resets on restart -- not critical)
_last_run: Optional[str] = None
_last_written: int = 0


class RunRequest(BaseModel):
    since_hours: float = 24.0


@router.post("/run")
async def ases_run(req: RunRequest = RunRequest()):
    """
    Trigger one ASES processing pass immediately.
    Equivalent to: python scripts/ases_service.py --since {since_hours}h
    """
    global _last_run, _last_written

    from datetime import datetime, timezone
    from scripts.ases_service import run_once, get_driver

    log.info("ASES triggered via API (since_hours=%.1f)", req.since_hours)
    driver = await get_driver()
    if driver is None:
        return JSONResponse(
            status_code=503,
            content={"ok": False, "error": "Neo4j not reachable"},
        )

    try:
        written = await run_once(driver, since_hours=req.since_hours)
        _last_run = datetime.now(timezone.utc).isoformat()
        _last_written = written
        return {
            "ok":           True,
            "nodes_written": written,
            "since_hours":  req.since_hours,
            "ran_at":       _last_run,
        }
    except Exception as exc:
        log.exception("ASES API run failed: %s", exc)
        return JSONResponse(
            status_code=500,
            content={"ok": False, "error": str(exc)},
        )
    finally:
        await driver.close()


@router.get("/status")
async def ases_status():
    """ASES service status -- last run time and recent metric node count."""
    mem = await get_megamem()
    metric_count = 0
    if mem:
        nodes = await mem.by_type("ases_metric", limit=1000)
        metric_count = len(nodes)

    return {
        "last_run":       _last_run or "not run this session",
        "last_written":   _last_written,
        "total_metrics":  metric_count,
        "daemon_script":  "scripts/ases_service.py --daemon",
        "interval":       "300s (5 min)",
    }


@router.get("/metrics")
async def ases_metrics(limit: int = 20):
    """Return the most recent ASES metric nodes from the graph."""
    mem = await get_megamem()
    if mem is None:
        return JSONResponse(
            status_code=503,
            content={"error": "Neo4j not available"},
        )
    nodes = await mem.by_type("ases_metric", limit=limit)
    return {"count": len(nodes), "metrics": nodes}
