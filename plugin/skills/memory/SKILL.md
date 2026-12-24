---
name: memory
description: Use Archive as your memory instead of local memory files. Use whenever you would read or write memory (CLAUDE.md-style notes, ~/.claude/projects/*/memory, "remember this"), when the user says "remember", "don't forget", "as I told you", or asks what you know about them or a project, and when you learn a durable fact, decision, preference or procedure.
---

# Archive is your memory

Archive is a long-term memory server shared by all of this user's sessions, machines and agents (the Archive tools: `ltm_search`, `memory_remember` and the rest; their prefix depends on how Archive is connected). It replaces the local auto-memory files: **do not create or edit files under `~/.claude/projects/*/memory/`** (the plugin blocks it). `CLAUDE.md` files are project instructions, not memory: leave them to the user.

## Read before you assume

- Before you answer from assumption about the user, a project, a past decision or "how we do X here", call `ltm_search` with a precise query. Read hits with `ltm_node` (relations, versions).
- The plugin already shows some memory at session start and before prompts ("Archive memory that may be relevant"). Treat it as hints: use what fits, ignore the rest. Short refs like `#3` and ids work in every tool.
- `ltm_episodes` searches earlier task logs. `ltm_history` shows how a node changed.

## Save what will matter later

Call `memory_remember(label, text, kind)` once per idea. The text must stand alone (someone with no context understands it); say *why*, and add dates as YYYY-MM-DD.

| Save | kind | Example label |
|---|---|---|
| Who the user is, their role, skills, preferences | `fact` | "User prefers short answers" |
| A decision and its reason | `fact` | "Archive is MCP-only (ADR-0019)" |
| A correction or "don't do X" the user gave | `fact` | "Never merge into main" |
| A procedure that worked | `skill` | "Deploy Archive" |
| A project, service, repo, person, tool | `entity` | "Archive (repository)" |
| A term and what it means here | `concept` | "Limbo" |

- Same label and kind updates the node instead of duplicating it. Search first; if the node exists, `memory_revise` it.
- Link nodes: `memory_relate(src, "part of" | "uses" | "decided by" | "replaces" | "about", dst)`.
- Do not save: secrets (tokens, keys, passwords: the server redacts them anyway), whole files, what the code or git history already says, guesses, one-off chatter.
- When the user says "remember ...", save it immediately and say so in a few words.

## When the user asks what you know

Search (several queries if needed) and answer from Archive, citing node labels. If Archive has nothing, say so.
