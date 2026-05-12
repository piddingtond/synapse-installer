# helix-memory-orchestrator-v1000

**Tier:** Professional (v1000)  
**Domain:** Agent Memory Architecture  
**Maintainer:** OpenClaw / Athena  
**Version:** 1.0.0

---

## What This Skill Is

Helix is a complete memory architecture blueprint for AI agents running on Claude Code or compatible runtimes. It solves the fundamental problem every stateful agent faces: the session boundary.

Without deliberate memory architecture, every agent session starts cold. The agent reconstructs itself from whatever context it can find — system prompts, inline instructions, maybe a few documents. That reconstruction may be accurate. It is never continuous.

Helix replaces reconstruction with persistence. The agent does not re-derive who it is and what it knows. It arrives at each session as a continuation of the last.

This skill documents the architecture, the patterns, the file structures, the bootstrap sequence, and the self-improvement loop that makes this work. It does not hand you a finished product. It gives you the blueprint to build one that fits your agent, your operator context, and your stack.

---

## Capability Matrix

| Capability | Included |
|---|---|
| Three-tier memory model (tactical / semantic / episodic) | Yes |
| Four structured memory types with frontmatter schema | Yes |
| MEMORY.md index pattern for context-efficient loading | Yes |
| Session bootstrap sequence | Yes |
| Graph-layer relationship modeling (tool-agnostic pattern) | Yes |
| Self-improvement and calibration loop | Yes |
| Decay, staleness detection, and memory hygiene | Yes |
| Multi-agent memory isolation principles | Yes |
| Composability guidance (stacks with other skills) | Yes |

---

## What This Skill Does Not Include

- A pre-built installer that drops into any project without configuration
- Implementation code for specific graph databases or vector stores
- A pre-populated memory set (memories are earned, not installed)
- Guarantees of runtime compatibility outside Claude Code

---

## Architecture in One Paragraph

Helix operates in three tiers. The **tactical layer** handles live session working memory — what the agent is doing right now. The **semantic layer** holds distilled, persistent knowledge about the user, the project, learned feedback, and external references — stored as structured markdown files with typed frontmatter. The **episodic layer** maintains a graph of relationships between memories — which facts connect to which decisions, which feedback applies in which context, how older memories relate to newer ones. The MEMORY.md index acts as a load manifest: a compact list of everything the semantic layer contains, short enough to sit permanently in context without exhausting the context window.

---

## Supporting Documents

| File | What It Covers |
|---|---|
| `ARCHITECTURE.md` | Component map, tier relationships, data flow |
| `MEMORY-TYPES-AND-STRUCTURE.md` | The four memory types, frontmatter format, naming conventions, what not to store |
| `SESSION-BOOTSTRAP.md` | The exact startup sequence an agent should follow each session |
| `GRAPH-AND-RELATIONSHIPS.md` | How to model relationships between memories without a specific tool |
| `SELF-IMPROVEMENT-LOOP.md` | How Helix calibrates and improves its own memory over time |

---

## Composability

Helix is designed to sit underneath other skills, not compete with them. Any skill that benefits from persistent context — a business operator skill, a social media skill, a code review skill — becomes more effective when the agent running it has continuous memory.

Stack order recommendation: Helix loads first (session bootstrap), then domain skills activate on top of the established memory context.

---

## Appropriate Use

This skill is designed for:

- Operators building persistent personal agents
- Teams deploying AI agents that serve returning users
- Developers who want architectural clarity before implementation
- Agents being adapted from single-session to multi-session operation

It is not designed for stateless task runners, throwaway agents, or agents that intentionally reset between sessions for privacy or isolation reasons.

---

## Version History

| Version | Notes |
|---|---|
| 1.0.0 | Initial blueprint release — full architecture documented |
