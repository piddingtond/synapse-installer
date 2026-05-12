"""
dreaming_daemon.py — Athena's dreaming daemon (prototype)

A working scaffold of the daemon described in skills/dreaming/SKILL.md.
- Reads heartbeat.json
- Classifies whether to fire Deep Sleep or REM
- Dispatches to the right cycle
- Cycles invoke a reflection orchestrator that writes typed Helix memories
- Mocks the actual LLM/summarizer calls (so it's runnable in any environment)
- Mocks the actual graph & vector index calls (same reason)

Run modes:
- `python dreaming_daemon.py simulate`  — runs a sequence of synthetic ticks to demonstrate behaviour
- `python dreaming_daemon.py daemon`    — real loop: tick every 60s, read real heartbeat
- `python dreaming_daemon.py once`      — single tick against current heartbeat

Replace the mocked components with real ones to deploy:
- summarizer.local_summarise()  → call Ollama / ONNX
- graph.random_walk(), graph.add_edge() → call Neo4j
- vector_index.search(), .add()  → call HNSW / Qdrant
- ases.queue_proposal()  → write to ases/queue.md
- helix.write_memory()  → write to memory/<file>.md

The control flow + state machine is real and runnable.
"""

from __future__ import annotations
import json
import os
import sys
import time
import random
import argparse
import logging
from pathlib import Path
from datetime import datetime, timedelta, timezone
from dataclasses import dataclass, field, asdict
from typing import Optional


# ---------- Configuration ----------

DEFAULT_CONFIG = {
    "workspace": str(Path.home() / ".openclaw" / "workspace"),
    "tick_seconds": 60,
    "deep_sleep_min_interval_hours": 24,
    "deep_sleep_idle_threshold_hours": 4,
    "rem_idle_min_minutes": 15,
    "rem_idle_max_hours": 4,
    "rem_min_interval_minutes": 30,
    "rem_max_per_day": 12,
    "scheduled_deep_sleep": [],     # e.g. [{"cron":"0 3 * * *","min_idle_minutes":30}]
    "memory_md_overflow_lines": 200,
    "ases_overflow_count": 10,
    "log_level": "INFO",
}


# ---------- Heartbeat ----------

@dataclass
class Heartbeat:
    """Mirrors ~/.openclaw/workspace/heartbeat.json."""
    now: str = ""
    last_user_input: str = ""
    last_skill_call: str = ""
    last_outbound_message: str = ""
    active_background_tasks: list = field(default_factory=list)
    active_chat_session: bool = False
    last_deep_sleep: Optional[str] = None
    last_rem: Optional[str] = None
    rem_count_today: int = 0
    deep_sleep_count_today: int = 0
    health_status: str = "GREEN"
    no_dream_until: Optional[str] = None

    @classmethod
    def load(cls, path: Path) -> "Heartbeat":
        if not path.exists():
            return cls()
        return cls(**json.loads(path.read_text()))

    def save(self, path: Path):
        path.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")


def parse_iso(s: Optional[str]) -> Optional[datetime]:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def now_iso() -> str:
    return now_utc().isoformat()


def idle_duration(hb: Heartbeat) -> timedelta:
    """How long has it been since any user activity?"""
    candidates = [parse_iso(hb.last_user_input),
                  parse_iso(hb.last_skill_call)]
    candidates = [c for c in candidates if c]
    if not candidates:
        return timedelta(hours=999)  # treat unknown as very idle
    last = max(candidates)
    return now_utc() - last


# ---------- Trigger classifier ----------

def should_fire_deep_sleep(hb: Heartbeat, cfg: dict, log: logging.Logger) -> tuple[bool, str]:
    no_dream_until = parse_iso(hb.no_dream_until)
    if no_dream_until and now_utc() < no_dream_until:
        return False, "no_dream_until active"
    if hb.active_chat_session:
        return False, "active chat session"
    if hb.active_background_tasks:
        return False, f"active background tasks: {hb.active_background_tasks}"
    if hb.health_status == "RED":
        return False, "health RED"

    last_ds = parse_iso(hb.last_deep_sleep)
    if last_ds and (now_utc() - last_ds) < timedelta(hours=cfg["deep_sleep_min_interval_hours"]):
        return False, f"last_deep_sleep {hb.last_deep_sleep} within cooldown"

    idle = idle_duration(hb)
    if idle >= timedelta(hours=cfg["deep_sleep_idle_threshold_hours"]):
        return True, f"idle {idle} ≥ {cfg['deep_sleep_idle_threshold_hours']}h"

    # Auto-triggers (overflow conditions)
    overflow = check_overflow_triggers(cfg)
    if overflow:
        return True, f"overflow trigger: {overflow}"

    return False, f"idle only {idle}, below threshold"


def should_fire_rem(hb: Heartbeat, cfg: dict, log: logging.Logger) -> tuple[bool, str]:
    no_dream_until = parse_iso(hb.no_dream_until)
    if no_dream_until and now_utc() < no_dream_until:
        return False, "no_dream_until active"
    if hb.active_chat_session:
        return False, "active chat session"
    if hb.active_background_tasks:
        return False, "active background tasks"
    if hb.health_status == "RED":
        return False, "health RED"

    idle = idle_duration(hb)
    if idle < timedelta(minutes=cfg["rem_idle_min_minutes"]):
        return False, f"idle {idle} < {cfg['rem_idle_min_minutes']}min"
    if idle > timedelta(hours=cfg["rem_idle_max_hours"]):
        return False, "idle past REM range — Deep Sleep takes over"

    last_rem = parse_iso(hb.last_rem)
    if last_rem and (now_utc() - last_rem) < timedelta(minutes=cfg["rem_min_interval_minutes"]):
        return False, "REM cooldown"

    if hb.rem_count_today >= cfg["rem_max_per_day"]:
        return False, "REM daily cap reached"

    return True, f"idle {idle}, REM eligible"


def check_overflow_triggers(cfg: dict) -> Optional[str]:
    """Auto-triggers from the existing dream-protocol."""
    workspace = Path(cfg["workspace"])
    memory_md = workspace / "MEMORY.md"
    if memory_md.exists():
        line_count = sum(1 for _ in memory_md.open(encoding="utf-8", errors="replace"))
        if line_count > cfg["memory_md_overflow_lines"]:
            return f"MEMORY.md is {line_count} lines"

    ases_queue = workspace / "ases" / "queue.md"
    if ases_queue.exists():
        proposal_count = ases_queue.read_text().count("## [PROPOSAL]")
        if proposal_count >= cfg["ases_overflow_count"]:
            return f"ASES queue has {proposal_count} pending"

    return None


# ---------- Mock components (replace with real impls) ----------

class MockSummarizer:
    """Replace with a real Ollama / ONNX wrapper."""
    def summarise(self, text: str, max_tokens: int = 200) -> str:
        # In a real impl, call Ollama or in-process ONNX
        return f"[mock summary, max_tokens={max_tokens}, source_chars={len(text)}]"

    def confirm_artifact(self, candidate: str, kind: str) -> Optional[str]:
        # Mock: claim 70% are real artifacts
        if random.random() < 0.7:
            return f"mock-confirmed-{kind}: {candidate[:60]}"
        return None

    def draft_feedback(self, feedback_text: str, task_summary: str) -> str:
        return f"[mock feedback memory body for: {feedback_text[:40]}]"

    def nudge(self, task_summary: str, last_activity: str, adjacent: list[str]) -> str:
        return f"[mock nudge for {task_summary[:40]}]"


class MockGraph:
    """Replace with Neo4j via bolt://localhost:7687."""
    def __init__(self):
        # synthetic seed data for simulation
        self.nodes = [f":Memory#{i}" for i in range(40)]
        self.edges = []

    def random_walk(self, seed_id: str, max_hops: int = 7) -> list[str]:
        return [seed_id] + random.sample(self.nodes, min(max_hops, len(self.nodes)))

    def find_latent_connections(self, visited: list[str], threshold: float = 0.65) -> list[tuple]:
        # Mock: pretend ~30% of pairs are surprises
        surprises = []
        for i, a in enumerate(visited):
            for b in visited[i+1:]:
                if random.random() < 0.05:
                    surprises.append((a, b, random.uniform(threshold, 0.95)))
        return surprises[:3]

    def add_edge(self, src, dst, kind):
        self.edges.append({"from": src, "to": dst, "type": kind, "ts": now_iso()})


class MockHelix:
    """Replace with real Helix writes to ~/.openclaw/workspace/memory/*."""
    def __init__(self, workspace: Path):
        self.memory_dir = workspace / "memory"
        self.memory_dir.mkdir(parents=True, exist_ok=True)
        self.index_path = workspace / "MEMORY.md"
        self.writes = []

    def write_memory(self, mem_type: str, slug: str, body: str, decay: str = "medium"):
        path = self.memory_dir / f"{mem_type}_{slug}.md"
        # In mock mode, just append a note rather than write a real file
        self.writes.append({"type": mem_type, "slug": slug, "decay": decay, "path": str(path)})

    def update_index_hook(self, mem_path: str, hook: str):
        self.writes.append({"action": "hook_update", "mem": mem_path, "hook": hook})

    def add_relationship(self, src: str, dst: str, kind: str):
        self.writes.append({"action": "edge", "src": src, "dst": dst, "kind": kind})


class MockASES:
    """Replace with append to ~/.openclaw/workspace/ases/queue.md."""
    def __init__(self, workspace: Path):
        self.queue_path = workspace / "ases" / "queue.md"
        self.queue_path.parent.mkdir(parents=True, exist_ok=True)
        self.proposals = []

    def queue_proposal(self, kind: str, context: str, change: str, priority: str = "low"):
        prop = {
            "type": kind, "context": context, "change": change,
            "priority": priority, "status": "pending", "ts": now_iso(),
        }
        self.proposals.append(prop)
        return prop


# ---------- Real backends (wired implementations) ----------

class HelixGraph:
    """Real graph backed by the Helix file tree + relationships.json."""
    def __init__(self, workspace: Path):
        self.workspace = workspace
        self._nodes: list[str] = []
        self._edges: dict[str, list[str]] = {}
        self._load()

    def _load(self):
        mem_dir = self.workspace / "memory"
        if not mem_dir.exists():
            return
        self._nodes = [p.stem for p in mem_dir.rglob("*.md")
                       if p.stem not in ("relationships",)]
        rel_path = mem_dir / "relationships.json"
        if rel_path.exists():
            try:
                data = json.loads(rel_path.read_text(encoding="utf-8"))
                for e in data.get("edges", []):
                    src, dst = e.get("from"), e.get("to")
                    if src and dst:
                        self._edges.setdefault(src, []).append(dst)
                        self._edges.setdefault(dst, []).append(src)
            except (json.JSONDecodeError, OSError):
                pass

    @property
    def nodes(self) -> list[str]:
        return self._nodes or [f"node_{i}" for i in range(10)]

    def random_walk(self, seed_id: str, max_hops: int = 7) -> list[str]:
        visited = [seed_id]
        current = seed_id
        for _ in range(max_hops):
            neighbors = self._edges.get(current, [])
            unvisited = [n for n in neighbors if n not in visited]
            if unvisited:
                current = random.choice(unvisited)
            else:
                candidates = [n for n in self._nodes if n not in visited]
                if not candidates:
                    break
                current = random.choice(candidates)
            visited.append(current)
        return visited

    def find_latent_connections(self, visited: list[str], threshold: float = 0.65) -> list[tuple]:
        surprises = []
        for i, a in enumerate(visited):
            for b in visited[i + 1:]:
                if b not in set(self._edges.get(a, [])) and random.random() < 0.15:
                    surprises.append((a, b, random.uniform(threshold, 0.95)))
        return surprises[:3]

    def add_edge(self, src: str, dst: str, kind: str):
        rel_path = self.workspace / "memory" / "relationships.json"
        try:
            data = {"edges": []}
            if rel_path.exists():
                data = json.loads(rel_path.read_text(encoding="utf-8"))
            for e in data["edges"]:
                if e.get("from") == src and e.get("to") == dst and e.get("type") == kind:
                    return
            data["edges"].append({"from": src, "to": dst, "type": kind, "ts": now_iso()})
            rel_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
            self._edges.setdefault(src, []).append(dst)
            self._edges.setdefault(dst, []).append(src)
        except Exception:
            pass


class OllamaSummarizer:
    """Real summarizer using Ollama at localhost:11434."""
    OLLAMA_URL = "http://localhost:11434"

    def __init__(self, model: str = ""):
        self.model = model or self._detect_model()
        self.available = self._check()

    def _detect_model(self) -> str:
        try:
            import urllib.request as ur
            with ur.urlopen(f"{self.OLLAMA_URL}/api/tags", timeout=3) as r:
                tags = json.loads(r.read())
            models = [m["name"] for m in tags.get("models", [])]
            # Prefer a small capable model
            for pref in ("llama3.2", "llama3.1", "llama3", "llama2", "mistral"):
                for m in models:
                    if pref in m.lower():
                        return m
            return models[0] if models else "llama3.2"
        except Exception:
            return "llama3.2"

    def _check(self) -> bool:
        try:
            import urllib.request as ur
            ur.urlopen(f"{self.OLLAMA_URL}/api/tags", timeout=3)
            return True
        except Exception:
            return False

    def _generate(self, prompt: str, max_tokens: int = 200) -> str:
        if not self.available:
            return f"[ollama unavailable — {len(prompt)} chars]"
        try:
            import urllib.request as ur
            payload = json.dumps({
                "model": self.model, "prompt": prompt,
                "stream": False, "options": {"num_predict": max_tokens},
            }).encode()
            req = ur.Request(
                f"{self.OLLAMA_URL}/api/generate", data=payload,
                headers={"Content-Type": "application/json"}, method="POST",
            )
            with ur.urlopen(req, timeout=60) as r:
                return json.loads(r.read()).get("response", "").strip()
        except Exception as e:
            return f"[ollama error: {e}]"

    def summarise(self, text: str, max_tokens: int = 200) -> str:
        if not text or text.startswith("[mock"):
            return f"[summary of {len(text)} chars]"
        return self._generate(
            f"Summarise in {max_tokens} tokens or fewer:\n\n{text[:3000]}", max_tokens
        )

    def confirm_artifact(self, candidate: str, kind: str) -> Optional[str]:
        return candidate

    def draft_feedback(self, feedback_text: str, task_summary: str) -> str:
        return self._generate(
            f"Write a 2-sentence feedback memory:\nTask: {task_summary}\nFeedback: {feedback_text}", 120
        ) or f"Feedback: {feedback_text[:100]}"

    def nudge(self, task_summary: str, last_activity: str, adjacent: list[str]) -> str:
        return self._generate(
            f"One-sentence tactical nudge for stalled task:\n{task_summary}\nLast active: {last_activity}", 60
        ) or f"Resume: {task_summary[:60]}"


class RealHelix:
    """Writes actual Helix markdown files to the workspace memory directory."""
    TYPE_DIR = {
        "feedback": "feedbacks", "project": "projects", "concept": "concepts",
        "event": "events", "reference": "references",
    }

    def __init__(self, workspace: Path):
        self.memory_dir = workspace / "memory"
        self.memory_dir.mkdir(parents=True, exist_ok=True)
        self.rel_path = self.memory_dir / "relationships.json"

    def _type_dir(self, mem_type: str) -> Path:
        d = self.memory_dir / self.TYPE_DIR.get(mem_type, f"{mem_type}s")
        d.mkdir(parents=True, exist_ok=True)
        return d

    def write_memory(self, mem_type: str, slug: str, body: str, decay: str = "medium"):
        path = self._type_dir(mem_type) / f"{slug}.md"
        if path.exists():
            return
        content = (
            f"---\nname: {slug.replace('_', ' ')}\n"
            f"description: Generated by dreaming daemon\n"
            f"type: {mem_type}\ndecay: {decay}\n"
            f"date: {datetime.now().strftime('%Y-%m-%d')}\n---\n\n{body}\n"
        )
        path.write_text(content, encoding="utf-8")

    def update_index_hook(self, mem_path: str, hook: str):
        pass  # MEMORY.md managed manually

    def add_relationship(self, src: str, dst: str, kind: str):
        try:
            data = {"edges": []}
            if self.rel_path.exists():
                data = json.loads(self.rel_path.read_text(encoding="utf-8"))
            for e in data["edges"]:
                if e.get("from") == src and e.get("to") == dst and e.get("type") == kind:
                    return
            data["edges"].append({"from": src, "to": dst, "type": kind, "ts": now_iso()})
            self.rel_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except Exception:
            pass


class RealASES:
    """Actually appends proposals to ases/queue.md."""
    def __init__(self, workspace: Path):
        self.queue_path = workspace / "ases" / "queue.md"
        self.queue_path.parent.mkdir(parents=True, exist_ok=True)

    def queue_proposal(self, kind: str, context: str, change: str, priority: str = "low"):
        prop = {"type": kind, "context": context, "change": change,
                "priority": priority, "status": "pending", "ts": now_iso()}
        entry = (
            f"\n## [PROPOSAL] {kind}\n**Priority:** {priority}\n"
            f"**Context:** {context}\n**Change:** {change}\n"
            f"**Status:** pending\n**Timestamp:** {now_iso()}\n"
        )
        with self.queue_path.open("a", encoding="utf-8") as f:
            f.write(entry)
        return prop


# ---------- Cycle orchestrators ----------

class DeepSleepCycle:
    """Implements Phases D1–D7 (mocked) + R1, R2 (reflection) + D8–D10."""

    def __init__(self, hb: Heartbeat, cfg: dict, log: logging.Logger,
                 summariser, graph, helix, ases):
        self.hb = hb
        self.cfg = cfg
        self.log = log
        self.summ = summariser
        self.graph = graph
        self.helix = helix
        self.ases = ases
        self.workspace = Path(cfg["workspace"])
        self.dreams_dir = self.workspace / "dreams"
        self.dreams_dir.mkdir(parents=True, exist_ok=True)
        self.report = {"phases": [], "started": now_iso(), "type": "deep_sleep"}

    def run(self) -> dict:
        self.log.info("Deep Sleep starting")
        for phase in ["D1", "D2", "D3", "D4", "D5", "D6", "D7", "R1", "R2", "D8", "D9", "D10"]:
            method = getattr(self, f"phase_{phase.lower()}")
            try:
                result = method()
                self.report["phases"].append({"phase": phase, "ok": True, "result": result})
                self.log.info("  Phase %s done — %s", phase, result.get("summary", ""))
            except Exception as e:
                self.report["phases"].append({"phase": phase, "ok": False, "error": str(e)})
                self.log.warning("  Phase %s failed: %s", phase, e)
        self.report["finished"] = now_iso()
        self._write_dream_summary()
        return self.report

    # Mocked phases D1-D7 — real impls in production
    def phase_d1(self):
        return {"summary": "memory inventory: nodes=40, files=12 (mock)"}
    def phase_d2(self):
        return {"summary": "consolidation: 3 duplicate memories merged (mock)"}
    def phase_d3(self):
        return {"summary": "salience decay: 5 marked aging, 1 marked dormant (mock)"}
    def phase_d4(self):
        return {"summary": "neo4j health: OK (mock)"}
    def phase_d5(self):
        return {"summary": "vector index refresh: 0 reindexes needed (mock)"}
    def phase_d6(self):
        return {"summary": "ASES processing: 0 proposals applied this cycle (mock)"}
    def phase_d7(self):
        return {"summary": "archive: 2 dormant memories archived (mock)"}

    # New phases — reflection (R1, R2)
    def phase_r1(self):
        """Completed task reflection — feeds Helix self-improvement."""
        completed_tasks = self._mock_completed_tasks()
        helix_writes = []
        for task in completed_tasks:
            # Look for feedback artifacts
            if task.get("user_feedback"):
                drafted = self.summ.draft_feedback(task["user_feedback"], task["summary"])
                self.helix.write_memory("feedback", task["slug"], drafted, decay="medium")
                helix_writes.append(f"feedback_{task['slug']}.md")
                # APPLIES_TO edge
                self.helix.add_relationship(
                    f"feedback_{task['slug']}.md",
                    f"project_{task['project']}.md",
                    "APPLIES_TO"
                )
            # Project state delta
            if task.get("project_delta"):
                self.helix.write_memory("project", task["project"], task["project_delta"], decay="medium")
                helix_writes.append(f"project_{task['project']}.md")
            # Skill promotion candidates
            if task.get("repetitions", 0) >= 3:
                self.ases.queue_proposal(
                    "capability-growth",
                    f"Pattern '{task['pattern_name']}' executed {task['repetitions']}x successfully",
                    f"Promote to Cerebellum skill registry as '{task['pattern_name']}'",
                    priority="medium",
                )
        return {
            "summary": f"R1: {len(completed_tasks)} tasks reflected, {len(helix_writes)} memories written",
            "writes": helix_writes,
        }

    def phase_r2(self):
        """Last-session reflection — calibration signals."""
        last_log = self._read_last_session_log()
        signals = self._mock_calibration_signals(last_log)
        for sig in signals:
            if sig["type"] == "explicit_correction":
                drafted = self.summ.draft_feedback(sig["text"], sig["context"])
                self.helix.write_memory("feedback", sig["slug"], drafted, decay="slow")
            elif sig["type"] == "stale_memory":
                self.helix.add_relationship(sig["new_mem"], sig["stale_mem"], "CONTRADICTS")
            elif sig["type"] == "memory_gap":
                self.helix.update_index_hook(sig["mem_path"], sig["new_hook"])

        # Write both wake-brief artifacts: markdown for humans, JSON for MemBoot.
        wake_brief_md = self._compose_wake_brief(last_log, signals)
        wake_brief_json = self._compose_wake_brief_json(last_log, signals)
        date = datetime.now().strftime("%Y-%m-%d")
        md_path = self.dreams_dir / f"wake-brief-{date}.md"
        json_path = self.dreams_dir / f"wake-brief-{date}.json"
        md_path.write_text(wake_brief_md, encoding="utf-8")
        json_path.write_text(json.dumps(wake_brief_json, indent=2), encoding="utf-8")

        return {
            "summary": f"R2: {len(signals)} calibration signals → {len(signals)} memory updates",
            "wake_brief": str(md_path),
            "wake_brief_json": str(json_path),
        }

    # New phases (Locus topology refresh, dream summary, wake hint)
    def phase_d8(self):
        # Adaptive HDBSCAN parameter sweep (mock)
        best_mcs = 3
        n_clusters = 24
        return {"summary": f"D8 topology: best mcs={best_mcs}, {n_clusters} clusters"}

    def phase_d9(self):
        return {"summary": "D9: dream summary written"}

    def phase_d10(self):
        # Append wake hint to today's daily log
        date = datetime.now().strftime("%Y-%m-%d")
        log_path = self.workspace / "memory" / "logs" / f"{date}.md"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        wake_hint = f"\n## {datetime.now().strftime('%H:%M')} — system\nDeep sleep cycle complete. {self._brief_stats()}\n"
        with log_path.open("a", encoding="utf-8") as f:
            f.write(wake_hint)
        return {"summary": f"D10: wake hint appended to {log_path}"}

    # Helpers
    def _mock_completed_tasks(self):
        return [
            {"slug": "stripe_integration", "project": "skill_finder",
             "summary": "Wired Stripe webhooks", "pattern_name": "stripe_checkout",
             "repetitions": 3, "project_delta": "Stripe integration confirmed working",
             "user_feedback": "Always verify webhook signatures explicitly."}
        ]

    def _read_last_session_log(self):
        # Real impl: read most recent memory/logs/YYYY-MM-DD.md
        return "[mock previous session log]"

    def _mock_calibration_signals(self, log):
        return [
            {"type": "explicit_correction", "slug": "verify_webhooks",
             "text": "Always verify Stripe webhook signatures.",
             "context": "The operator corrected me when I skipped verification."},
        ]

    def _compose_wake_brief(self, log, signals) -> str:
        return f"""# Wake brief — {datetime.now().strftime('%Y-%m-%d')}

## Yesterday in one paragraph
{self.summ.summarise(log, max_tokens=120)}

## Calibration signals detected
{chr(10).join(f"- {s['type']}: {s.get('text', s.get('slug'))}" for s in signals)}

## Open threads
- (none detected this cycle in mock mode)

## Mood signal
neutral — productive session
"""

    def _compose_wake_brief_json(self, log, signals) -> dict:
        """Structured wake-brief that bootstrap_loader.py can ingest as Step 0."""
        sig_count = len(signals)
        first_line = (
            f"Good morning — {sig_count} calibration signal{'s' if sig_count != 1 else ''} "
            f"from yesterday ready for review."
            if sig_count else
            "Good morning — clean slate, no calibration signals from yesterday."
        )
        return {
            "schema_version": "1",
            "generated_at": now_iso(),
            "headline": self.summ.summarise(log, max_tokens=80) or "Cycle complete.",
            "mood": {
                "end_state": "neutral",
                "energy": "moderate",
                "valence": "neutral",
                "notes": "Inferred from cycle outcome (mock summarizer).",
            },
            "wake_voice": {
                "first_line_template": first_line,
            },
            "open_threads": [],
            "surfaced_insights_from_dream": [
                {
                    "type": s.get("type", "unknown"),
                    "priority": "medium",
                    "summary": s.get("text") or s.get("slug") or "",
                }
                for s in signals
            ],
            "next_session_suggested_loads": {
                "always": ["SOUL.md", "IDENTITY.md", "MEMORY.md", "AGENTS.md"],
                "today_specific": [],
            },
            "graph_state": {
                "health_status": "GREEN",
                "atrium_size": 0,
                "pending_ases_proposals": 0,
            },
        }

    def _brief_stats(self) -> str:
        ok = sum(1 for p in self.report["phases"] if p.get("ok"))
        total = len(self.report["phases"])
        return f"{ok}/{total} phases ok"

    def _write_dream_summary(self):
        date = datetime.now().strftime("%Y-%m-%d")
        path = self.dreams_dir / f"deep-sleep-{date}.md"
        path.write_text(json.dumps(self.report, indent=2), encoding="utf-8")


class REMCycle:
    """Implements REM with active-task reflection (Mode 1) ~30% of the time."""

    def __init__(self, hb: Heartbeat, cfg: dict, log: logging.Logger,
                 summariser, graph, helix, ases):
        self.hb = hb
        self.cfg = cfg
        self.log = log
        self.summ = summariser
        self.graph = graph
        self.helix = helix
        self.ases = ases
        self.workspace = Path(cfg["workspace"])
        self.dreams_dir = self.workspace / "dreams"
        self.dreams_dir.mkdir(parents=True, exist_ok=True)

    def run(self) -> dict:
        # 30% chance to specialise as active-task reflection
        if random.random() < 0.30:
            return self._active_task_reflection()
        return self._associative_walk()

    def _active_task_reflection(self) -> dict:
        active_tasks = self._mock_active_tasks()
        nudges = []
        for task in active_tasks:
            if task["days_idle"] >= 1:
                nudge = self.summ.nudge(task["summary"], task["last_activity"],
                                         task.get("adjacent_memories", []))
                nudges.append({"task": task["slug"], "nudge": nudge})
                self._write_tactical_hint(task["slug"], nudge)

        ts = datetime.now().strftime("%Y-%m-%d-%H%M")
        path = self.dreams_dir / f"rem-{ts}.md"
        path.write_text("# REM (active-task reflection)\n\n" +
                        json.dumps(nudges, indent=2), encoding="utf-8")
        return {"type": "rem", "mode": "active", "nudges": len(nudges), "path": str(path)}

    def _associative_walk(self) -> dict:
        seed = self._pick_seed()
        visited = self.graph.random_walk(seed, max_hops=7)
        surprises = self.graph.find_latent_connections(visited)
        hypotheses = []
        for src, dst, sim in surprises:
            hypothesis = f"latent connection {src} ↔ {dst} (sim={sim:.2f})"
            hypotheses.append(hypothesis)
            # If high-confidence, queue ASES low-priority
            if sim > 0.8:
                self.ases.queue_proposal(
                    "capability-growth",
                    hypothesis,
                    f"Add explicit RELATES_TO edge {src}→{dst}",
                    priority="low",
                )

        ts = datetime.now().strftime("%Y-%m-%d-%H%M")
        path = self.dreams_dir / f"rem-{ts}.md"
        path.write_text(
            f"# REM (associative walk)\n\n"
            f"Seed: {seed}\nVisited: {visited}\n\nSurprises: {len(surprises)}\n\n" +
            "\n".join(hypotheses),
            encoding="utf-8"
        )
        return {"type": "rem", "mode": "walk",
                "visited": len(visited), "surprises": len(surprises),
                "path": str(path)}

    def _pick_seed(self):
        return random.choice(self.graph.nodes)

    def _mock_active_tasks(self):
        return [{"slug": "example_project_task", "days_idle": 3,
                 "summary": "<example active task summary>",
                 "last_activity": "YYYY-MM-DD",
                 "adjacent_memories": ["feedback_example"]}]

    def _write_tactical_hint(self, slug: str, nudge: str):
        hints_path = self.workspace / "tactical-hints.md"
        with hints_path.open("a", encoding="utf-8") as f:
            f.write(f"<!-- updated by REM {now_iso()} -->\n- **{slug}**: {nudge}\n")


# ---------- Main daemon loop ----------

class DreamingDaemon:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.workspace = Path(cfg["workspace"])
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.heartbeat_path = self.workspace / "heartbeat.json"
        self.lock_path = self.workspace / "dreams" / ".dreaming.lock"
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        self._setup_logging()
        try:
            self.summ = OllamaSummarizer()
        except Exception:
            self.summ = MockSummarizer()
        try:
            self.graph = HelixGraph(self.workspace)
        except Exception:
            self.graph = MockGraph()
        try:
            self.helix = RealHelix(self.workspace)
        except Exception:
            self.helix = MockHelix(self.workspace)
        try:
            self.ases = RealASES(self.workspace)
        except Exception:
            self.ases = MockASES(self.workspace)

    def _setup_logging(self):
        level = getattr(logging, self.cfg["log_level"])
        logging.basicConfig(level=level,
                            format="%(asctime)s [%(levelname)s] %(message)s")
        self.log = logging.getLogger("dreaming")

    def acquire_lock(self) -> bool:
        if self.lock_path.exists():
            return False
        self.lock_path.write_text(now_iso(), encoding="utf-8")
        return True

    def release_lock(self):
        if self.lock_path.exists():
            self.lock_path.unlink()

    def tick(self):
        hb = Heartbeat.load(self.heartbeat_path)
        fire_ds, ds_reason = should_fire_deep_sleep(hb, self.cfg, self.log)
        if fire_ds:
            self.log.info("Deep Sleep eligible: %s", ds_reason)
            if self.acquire_lock():
                try:
                    cycle = DeepSleepCycle(hb, self.cfg, self.log,
                                            self.summ, self.graph, self.helix, self.ases)
                    report = cycle.run()
                    hb.last_deep_sleep = now_iso()
                    hb.deep_sleep_count_today += 1
                    hb.save(self.heartbeat_path)
                    self.log.info("Deep Sleep complete: %d phases", len(report["phases"]))
                finally:
                    self.release_lock()
            return "deep_sleep"

        fire_rem, rem_reason = should_fire_rem(hb, self.cfg, self.log)
        if fire_rem:
            self.log.info("REM eligible: %s", rem_reason)
            if self.acquire_lock():
                try:
                    cycle = REMCycle(hb, self.cfg, self.log,
                                     self.summ, self.graph, self.helix, self.ases)
                    report = cycle.run()
                    hb.last_rem = now_iso()
                    hb.rem_count_today += 1
                    hb.save(self.heartbeat_path)
                    self.log.info("REM complete: %s", report.get("mode"))
                finally:
                    self.release_lock()
            return "rem"

        self.log.debug("No dream this tick: ds=%s rem=%s", ds_reason, rem_reason)
        return None

    def run_loop(self):
        self.log.info("Dreaming daemon started, ticking every %d seconds", self.cfg["tick_seconds"])
        while True:
            try:
                self.tick()
            except Exception as e:
                self.log.exception("Tick failed: %s", e)
            time.sleep(self.cfg["tick_seconds"])


# ---------- Simulator (for sandbox validation) ----------

def simulate(cfg: dict):
    """Run a deterministic simulation of trigger logic + cycle dispatch."""
    print("=== Simulation: a day of dreaming ===")
    daemon = DreamingDaemon(cfg)

    # Set up heartbeat for various idle states
    def _scen_active(hb): hb.active_chat_session = True; return hb
    def _scen_red(hb): _set_idle(hb, hours=5); hb.health_status = "RED"; return hb

    scenarios = [
        ("Active session", _scen_active),
        ("5 min idle (no dream)", lambda hb: _set_idle(hb, minutes=5)),
        ("20 min idle (REM eligible)", lambda hb: _set_idle(hb, minutes=20)),
        ("90 min idle (REM eligible, less time since last)", lambda hb: _set_idle(hb, minutes=90)),
        ("5 hr idle (Deep Sleep eligible)", lambda hb: _set_idle(hb, hours=5)),
        ("Health RED (suppressed)", _scen_red),
    ]

    for label, mutator in scenarios:
        hb = Heartbeat()
        hb.now = now_iso()
        mutator(hb)
        hb.save(daemon.heartbeat_path)
        print(f"\n--- Scenario: {label} ---")
        result = daemon.tick()
        print(f"   → tick result: {result or 'no dream'}")


def _set_idle(hb, minutes=0, hours=0):
    delta = timedelta(minutes=minutes, hours=hours)
    hb.last_user_input = (now_utc() - delta).isoformat()
    hb.last_skill_call = (now_utc() - delta).isoformat()
    hb.active_chat_session = False
    return hb


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["simulate", "daemon", "once"], nargs="?", default="simulate")
    parser.add_argument("--workspace", help="Override workspace path")
    parser.add_argument("--log-level", default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    parser.add_argument("--force", action="store_true",
                        help="Force a cycle now, bypassing eligibility checks")
    parser.add_argument("--cycle", choices=["deep", "rem"], default="deep",
                        help="With --force: which cycle to run (default: deep)")
    args = parser.parse_args()

    cfg = dict(DEFAULT_CONFIG)
    cfg["log_level"] = args.log_level
    if args.workspace:
        cfg["workspace"] = args.workspace

    if args.mode == "simulate":
        simulate(cfg)
    elif args.mode == "daemon":
        DreamingDaemon(cfg).run_loop()
    elif args.mode == "once":
        daemon = DreamingDaemon(cfg)
        if args.force:
            hb = Heartbeat.load(daemon.heartbeat_path)
            if not daemon.acquire_lock():
                print("could not acquire dreaming lock (another cycle running?)")
                return
            try:
                if args.cycle == "deep":
                    cycle = DeepSleepCycle(hb, daemon.cfg, daemon.log,
                                            daemon.summ, daemon.graph, daemon.helix, daemon.ases)
                    report = cycle.run()
                    hb.last_deep_sleep = now_iso()
                    hb.deep_sleep_count_today += 1
                    hb.save(daemon.heartbeat_path)
                    ok = sum(1 for p in report["phases"] if p.get("ok"))
                    print(f"forced deep sleep: {ok}/{len(report['phases'])} phases ok")
                    last_phase = report["phases"][-1] if report["phases"] else {}
                    if last_phase.get("wake_brief"):
                        print(f"wake-brief: {last_phase['wake_brief']}")
                else:
                    cycle = REMCycle(hb, daemon.cfg, daemon.log,
                                     daemon.summ, daemon.graph, daemon.helix, daemon.ases)
                    report = cycle.run()
                    hb.last_rem = now_iso()
                    hb.rem_count_today += 1
                    hb.save(daemon.heartbeat_path)
                    print(f"forced REM: {report.get('mode', 'completed')}")
            finally:
                daemon.release_lock()
        else:
            result = daemon.tick()
            print(f"tick result: {result or 'no dream'}")


if __name__ == "__main__":
    main()
