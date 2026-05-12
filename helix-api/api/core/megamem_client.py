"""
Helix — api/core/megamem_client.py

Async Neo4j client for Athena's MegaMem graph memory.
Mirrors the interface of ${WORKSPACE_ROOT}/neomem-vault/megamem.py
but uses the async neo4j driver so it plays nicely with FastAPI.

Usage
-----
from api.core.megamem_client import get_megamem

mem = await get_megamem()          # cached singleton
await mem.add_memory("content", memory_type="decision", tags=["tag1"])
results = await mem.search_memories("what is the operator's goal")
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import uuid4

log = logging.getLogger("megamem")

# ── Lazy sentence-transformers loader (vector search) ─────────────────────────

_embed_model = None
_embed_lock  = None

async def _get_query_embedding(text: str) -> Optional[List[float]]:
    """
    Return a float list embedding for `text`, or None if unavailable.
    Model is loaded once and cached for the process lifetime.
    Uses asyncio.to_thread so the CPU-bound encode() doesn't block the event loop.
    """
    global _embed_model, _embed_lock
    import asyncio

    if _embed_lock is None:
        _embed_lock = asyncio.Lock()

    async with _embed_lock:
        if _embed_model is None:
            try:
                from sentence_transformers import SentenceTransformer
                _embed_model = await asyncio.to_thread(
                    SentenceTransformer, "all-MiniLM-L6-v2"
                )
                log.info("Semantic search: sentence-transformers model loaded")
            except ImportError:
                log.debug("sentence-transformers not installed -- vector search disabled")
                return None
            except Exception as exc:
                log.warning("Failed to load embedding model: %s", exc)
                return None

    try:
        vec = await asyncio.to_thread(_embed_model.encode, text)
        return vec.tolist()
    except Exception as exc:
        log.warning("Embedding encode failed: %s", exc)
        return None


# ── lazy import so the app doesn't crash if neo4j isn't installed yet ─────────
try:
    from neo4j import AsyncGraphDatabase, AsyncDriver
    _NEO4J_AVAILABLE = True
except ImportError:
    _NEO4J_AVAILABLE = False
    log.warning("neo4j package not installed — MegaMem disabled. Run: pip install neo4j>=5.0")


# ── Singleton driver ──────────────────────────────────────────────────────────

_driver: Optional["AsyncDriver"] = None


async def _get_driver() -> Optional["AsyncDriver"]:
    """Return (and lazily create) the shared async Neo4j driver."""
    global _driver
    if not _NEO4J_AVAILABLE:
        return None
    if _driver is None:
        from api.core.config import get_settings
        cfg = get_settings()
        if not cfg.NEO4J_ENABLED:
            return None
        try:
            _driver = AsyncGraphDatabase.driver(
                cfg.NEO4J_URI,
                auth=(cfg.NEO4J_USER, cfg.NEO4J_PASS),
            )
            # verify connectivity — raises if Neo4j is offline
            await _driver.verify_connectivity()
            log.info("MegaMem: connected to Neo4j at %s", cfg.NEO4J_URI)
        except Exception as exc:
            log.warning("MegaMem: Neo4j not reachable (%s) — running without graph memory", exc)
            _driver = None
    return _driver


async def close_driver() -> None:
    """Call during app shutdown to cleanly close the Neo4j connection."""
    global _driver
    if _driver is not None:
        await _driver.close()
        _driver = None


# ── Main client class ─────────────────────────────────────────────────────────

class MegaMemClient:
    """Async wrapper around Athena's Neo4j graph memory."""

    def __init__(self, driver: "AsyncDriver") -> None:
        self._driver = driver

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _now_iso(self) -> str:
        return datetime.now(timezone.utc).isoformat()

    def _new_id(self) -> str:
        return str(uuid4())

    # ── Write operations ──────────────────────────────────────────────────────

    async def add_memory(
        self,
        content: str,
        memory_type: str = "general",
        tags: Optional[List[str]] = None,
        source: Optional[str] = None,
        importance: int = 5,
    ) -> str:
        """
        Persist a memory node to the graph.

        Returns the new node's id.
        """
        node_id = self._new_id()
        tags_str = json.dumps(tags or [])
        query = """
        CREATE (m:Memory {
            id:          $id,
            content:     $content,
            memory_type: $memory_type,
            tags:        $tags,
            source:      $source,
            importance:  $importance,
            created_at:  $created_at
        })
        RETURN m.id AS id
        """
        async with self._driver.session() as session:
            result = await session.run(
                query,
                id=node_id,
                content=content,
                memory_type=memory_type,
                tags=tags_str,
                source=source or "",
                importance=importance,
                created_at=self._now_iso(),
            )
            record = await result.single()
        log.debug("MegaMem: added memory %s (type=%s)", node_id, memory_type)
        return record["id"] if record else node_id

    async def add_entity(
        self,
        name: str,
        entity_type: str,
        description: Optional[str] = None,
    ) -> None:
        """
        Upsert an Entity node (person, project, concept…).
        MERGE means calling this twice with the same name is safe.
        """
        query = """
        MERGE (e:Entity {name: $name})
        ON CREATE SET e.entity_type = $entity_type,
                      e.description = $description,
                      e.created_at  = $created_at
        ON MATCH  SET e.entity_type = $entity_type,
                      e.description = COALESCE($description, e.description)
        """
        async with self._driver.session() as session:
            await session.run(
                query,
                name=name,
                entity_type=entity_type,
                description=description or "",
                created_at=self._now_iso(),
            )

    async def link_memory_to_entity(
        self,
        memory_id: str,
        entity_name: str,
        relationship: str = "MENTIONS",
    ) -> None:
        """Create a relationship edge between a Memory and an Entity."""
        query = """
        MATCH (m:Memory {id: $memory_id})
        MERGE (e:Entity {name: $entity_name})
        MERGE (m)-[r:MENTIONS {type: $rel}]->(e)
        """
        async with self._driver.session() as session:
            await session.run(
                query,
                memory_id=memory_id,
                entity_name=entity_name,
                rel=relationship,
            )

    # ── Read operations ───────────────────────────────────────────────────────

    async def search_memories(
        self,
        query: str,
        limit: int = 10,
        memory_type: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """
        Simple full-text CONTAINS search across memory content.
        Optionally filter by memory_type.
        """
        if memory_type:
            cypher = """
            MATCH (m:Memory)
            WHERE toLower(m.content) CONTAINS toLower($query)
              AND m.memory_type = $memory_type
            RETURN m
            ORDER BY m.created_at DESC
            LIMIT $limit
            """
            params = {"query": query, "memory_type": memory_type, "limit": limit}
        else:
            cypher = """
            MATCH (m:Memory)
            WHERE toLower(m.content) CONTAINS toLower($query)
            RETURN m
            ORDER BY m.created_at DESC
            LIMIT $limit
            """
            params = {"query": query, "limit": limit}

        async with self._driver.session() as session:
            result = await session.run(cypher, **params)
            records = await result.data()

        return [dict(r["m"]) for r in records]

    async def get_recent(self, limit: int = 20) -> List[Dict[str, Any]]:
        """Return the N most recently created memory nodes."""
        cypher = """
        MATCH (m:Memory)
        RETURN m
        ORDER BY m.created_at DESC
        LIMIT $limit
        """
        async with self._driver.session() as session:
            result = await session.run(cypher, limit=limit)
            records = await result.data()
        return [dict(r["m"]) for r in records]

    async def by_type(
        self,
        memory_type: str,
        limit: int = 20,
    ) -> List[Dict[str, Any]]:
        """Return the N most recent nodes of a given memory_type."""
        cypher = """
        MATCH (m:Memory {memory_type: $memory_type})
        RETURN m
        ORDER BY m.created_at DESC
        LIMIT $limit
        """
        async with self._driver.session() as session:
            result = await session.run(cypher, memory_type=memory_type, limit=limit)
            records = await result.data()
        return [dict(r["m"]) for r in records]

    async def get_by_id(self, memory_id: str) -> Optional[Dict[str, Any]]:
        """Fetch a single memory node by its UUID."""
        cypher = "MATCH (m:Memory {id: $id}) RETURN m"
        async with self._driver.session() as session:
            result = await session.run(cypher, id=memory_id)
            record = await result.single()
        return dict(record["m"]) if record else None

    async def get_entity(self, name: str) -> Optional[Dict[str, Any]]:
        """Fetch an Entity node by name."""
        cypher = "MATCH (e:Entity {name: $name}) RETURN e"
        async with self._driver.session() as session:
            result = await session.run(cypher, name=name)
            record = await result.single()
        return dict(record["e"]) if record else None

    async def count(self) -> int:
        """Return total number of Memory nodes in the graph."""
        cypher = "MATCH (m:Memory) RETURN count(m) AS n"
        async with self._driver.session() as session:
            result = await session.run(cypher)
            record = await result.single()
        return record["n"] if record else 0

    # ── Semantic vector search ────────────────────────────────────────────────────

    async def semantic_search(
        self,
        query: str,
        limit: int = 10,
        memory_type: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """
        Vector cosine-similarity search using the Neo4j vector index `memory_vector`.
        Falls back to CONTAINS text search if the index is unavailable or
        sentence-transformers is not installed.
        """
        embedding = await _get_query_embedding(query)
        if embedding is None:
            # Graceful fallback to text search
            return await self.search_memories(query, limit=limit, memory_type=memory_type)

        try:
            if memory_type:
                cypher = """
                CALL db.index.vector.queryNodes('memory_vector', $k, $embedding)
                YIELD node AS m, score
                WHERE m.memory_type = $memory_type
                RETURN m, score
                ORDER BY score DESC
                LIMIT $limit
                """
                params = {"k": limit * 3, "embedding": embedding,
                          "memory_type": memory_type, "limit": limit}
            else:
                cypher = """
                CALL db.index.vector.queryNodes('memory_vector', $k, $embedding)
                YIELD node AS m, score
                RETURN m, score
                ORDER BY score DESC
                LIMIT $limit
                """
                params = {"k": limit * 3, "embedding": embedding, "limit": limit}

            async with self._driver.session() as session:
                result = await session.run(cypher, **params)
                records = await result.data()

            return [
                {**dict(r["m"]), "similarity_score": r["score"]}
                for r in records
            ]
        except Exception as exc:
            # Vector index not created yet — fall back silently
            logger.debug("Vector search fallback (index not ready): %s", exc)
            return await self.search_memories(query, limit=limit, memory_type=memory_type)


# ── Module-level lazy embedding helper ────────────────────────────────────────────

_embedder = None
_embedder_lock = None


async def _get_query_embedding(text: str) -> Optional[list]:
    """
    Return a sentence-transformers embedding for `text`, or None if unavailable.
    Loads the model once and caches it. Runs in a thread to avoid blocking the loop.
    """
    global _embedder, _embedder_lock
    import asyncio
    if _embedder_lock is None:
        _embedder_lock = asyncio.Lock()

    async with _embedder_lock:
        if _embedder is None:
            try:
                from sentence_transformers import SentenceTransformer
                _embedder = await asyncio.to_thread(
                    SentenceTransformer, "all-MiniLM-L6-v2"
                )
                logger.info("sentence-transformers model loaded (all-MiniLM-L6-v2)")
            except Exception as exc:
                logger.warning("sentence-transformers not available — semantic search disabled: %s", exc)
                return None

    try:
        vec = await asyncio.to_thread(_embedder.encode, text, normalize_embeddings=True)
        return vec.tolist()
    except Exception as exc:
        logger.warning("Embedding generation failed: %s", exc)
        return None


# ── Module-level driver singleton ─────────────────────────────────────────────────

_driver_instance: Optional[Any] = None
_driver_lock = None


async def _get_driver():
    """Lazy singleton async Neo4j driver. Returns None if Neo4j is offline."""
    global _driver_instance, _driver_lock
    import asyncio
    if _driver_lock is None:
        _driver_lock = asyncio.Lock()

    async with _driver_lock:
        if _driver_instance is not None:
            return _driver_instance
        s = get_settings()
        if not s.NEO4J_ENABLED:
            return None
        try:
            from neo4j import AsyncGraphDatabase
            driver = AsyncGraphDatabase.driver(
                s.NEO4J_URI,
                auth=(s.NEO4J_USER, s.NEO4J_PASS),
            )
            await driver.verify_connectivity()
            _driver_instance = driver
            logger.info("Neo4j connected at %s", s.NEO4J_URI)
        except Exception as exc:
            logger.warning("Neo4j not reachable: %s", exc)
            _driver_instance = None
    return _driver_instance


async def close_driver():
    """Close the Neo4j driver on application shutdown."""
    global _driver_instance
    if _driver_instance is not None:
        await _driver_instance.close()
        _driver_instance = None
        logger.info("Neo4j driver closed.")


async def get_megamem() -> Optional[MegaMemClient]:
    """
    Return a MegaMemClient, or None if Neo4j is unavailable.
    Use this everywhere instead of constructing MegaMemClient directly.
    """
    driver = await _get_driver()
    if driver is None:
        return None
    return MegaMemClient(driver)