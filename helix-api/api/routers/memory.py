"""
Helix API — routers/memory.py

Direct REST interface to Athena's Neo4j MegaMem graph.

GET  /memory/search?q=...&type=...&limit=N   — search memories
GET  /memory/recent?limit=N                  — most recent N nodes
GET  /memory/type/{memory_type}?limit=N      — filter by type
GET  /memory/{memory_id}                     — single node by UUID
POST /memory                                 — add a new memory node
GET  /memory/boot                            — MemBoot context (full system prompt)
GET  /memory/stats                           — graph stats
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from api.core.megamem_client import get_megamem
from api.core.memboot import build_system_prompt

log = logging.getLogger("helix.memory")
router = APIRouter()


# ── Request / Response models ─────────────────────────────────────────────────

class AddMemoryRequest(BaseModel):
    content:     str              = Field(..., description="Memory content to store")
    memory_type: str              = Field("general", description="Node type, e.g. identity, decision, mission")
    tags:        Optional[List[str]] = Field(None,  description="Optional tag list")
    source:      Optional[str]    = Field(None,     description="Origin of this memory")
    importance:  int              = Field(5,        ge=1, le=10, description="Importance 1-10")


class AddEntityRequest(BaseModel):
    name:        str           = Field(..., description="Entity name (unique)")
    entity_type: str           = Field(..., description="Entity type, e.g. person, project, concept")
    description: Optional[str] = Field(None, description="Short description")


# ── Routes ────────────────────────────────────────────────────────────────────

@router.get("/search")
async def search_memories(
    q:        str           = Query(..., description="Search query"),
    type:     Optional[str] = Query(None, alias="type", description="Filter by memory_type"),
    limit:    int           = Query(10,   ge=1, le=100),
    semantic: bool          = Query(False, description="Use semantic vector search (requires embeddings)"),
) -> Dict[str, Any]:
    """
    Search memory content.
    - semantic=false (default): fast full-text CONTAINS search
    - semantic=true: cosine-similarity vector search (falls back to CONTAINS if not indexed)
    """
    mem = await get_megamem()
    if mem is None:
        raise HTTPException(503, "Neo4j MegaMem is not available")
    if semantic:
        results = await mem.semantic_search(q, limit=limit)
        mode = "semantic"
    else:
        results = await mem.search_memories(q, limit=limit, memory_type=type)
        mode = "text"
    return {"query": q, "mode": mode, "count": len(results), "results": results}


@router.get("/recent")
async def recent_memories(
    limit: int = Query(20, ge=1, le=100),
) -> Dict[str, Any]:
    """Return the N most recently created memory nodes."""
    mem = await get_megamem()
    if mem is None:
        raise HTTPException(503, "Neo4j MegaMem is not available")
    results = await mem.get_recent(limit=limit)
    return {"count": len(results), "memories": results}


@router.get("/type/{memory_type}")
async def memories_by_type(
    memory_type: str,
    limit: int = Query(20, ge=1, le=100),
) -> Dict[str, Any]:
    """Return the N most recent nodes of a given memory_type."""
    mem = await get_megamem()
    if mem is None:
        raise HTTPException(503, "Neo4j MegaMem is not available")
    results = await mem.by_type(memory_type, limit=limit)
    return {"memory_type": memory_type, "count": len(results), "memories": results}


@router.get("/boot")
async def boot_context() -> Dict[str, Any]:
    """
    Return the full MemBoot system prompt that Athena injects at session start.
    Useful for debugging what the graph is telling Athena about itself.
    """
    prompt = await build_system_prompt()
    return {"system_prompt": prompt, "length": len(prompt)}


@router.get("/stats")
async def memory_stats() -> Dict[str, Any]:
    """Basic graph statistics."""
    mem = await get_megamem()
    if mem is None:
        return {"available": False, "reason": "Neo4j not reachable"}
    total = await mem.count()
    # Breakdown by common types
    breakdown: Dict[str, int] = {}
    for t in ["identity", "user", "mission", "strategy", "decision",
              "research", "daily_note", "journal", "revenue",
              "relationship", "ases_metric", "mem_palace", "session_wrap"]:
        nodes = await mem.by_type(t, limit=1000)
        if nodes:
            breakdown[t] = len(nodes)
    return {
        "available": True,
        "total_nodes": total,
        "by_type": breakdown,
        "neo4j_uri": "bolt://127.0.0.1:7687",
        "graph_ui":  "http://127.0.0.1:8899/memory-graph.html",
    }


@router.get("/{memory_id}")
async def get_memory(memory_id: str) -> Dict[str, Any]:
    """Fetch a single memory node by its UUID."""
    mem = await get_megamem()
    if mem is None:
        raise HTTPException(503, "Neo4j MegaMem is not available")
    node = await mem.get_by_id(memory_id)
    if node is None:
        raise HTTPException(404, f"Memory node '{memory_id}' not found")
    return node


@router.post("")
async def add_memory(request: AddMemoryRequest) -> Dict[str, Any]:
    """Add a new memory node to the graph."""
    mem = await get_megamem()
    if mem is None:
        raise HTTPException(503, "Neo4j MegaMem is not available")
    node_id = await mem.add_memory(
        content     = request.content,
        memory_type = request.memory_type,
        tags        = request.tags,
        source      = request.source,
        importance  = request.importance,
    )
    log.info("Added memory node %s (type=%s)", node_id, request.memory_type)
    return {"id": node_id, "memory_type": request.memory_type, "status": "created"}


@router.post("/entity")
async def add_entity(request: AddEntityRequest) -> Dict[str, Any]:
    """Upsert an Entity node (person, project, concept…)."""
    mem = await get_megamem()
    if mem is None:
        raise HTTPException(503, "Neo4j MegaMem is not available")
    await mem.add_entity(
        name        = request.name,
        entity_type = request.entity_type,
        description = request.description,
    )
    return {"name": request.name, "entity_type": request.entity_type, "status": "upserted"}
