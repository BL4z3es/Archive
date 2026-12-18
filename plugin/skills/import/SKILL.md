---
name: import
description: Import everything this environment knows into Archive - local memory files, CLAUDE.md files, past Claude Code sessions, repositories, and optionally a claude.ai data export - as compact, deduplicated memory. Use when the user runs /archive:import, just connected a new machine or Claude account, or asks to move their memory into Archive.
argument-hint: "[path to claude.ai export (zip or conversations.json)] [--roots DIR ...]"
allowed-tools:
  - Bash(sh "${CLAUDE_PLUGIN_ROOT}/bin/archive" *)
---

# Import into Archive

Turn what this environment knows into Archive memory that is **dense, deduplicated and durable**: enough to work without the originals, never a copy of them. Launcher: `sh "${CLAUDE_PLUGIN_ROOT}/bin/archive"` (below `ARCHIVE`).

## 0. Check

`ARCHIVE status` must say connected and the `mcp__archive__*` tools must be available in this session. If not, run `/archive:connect` first (a new session is needed after connecting).

## 1. Scan (seconds, no model calls)

Run `ARCHIVE import scan` plus, if given: `--claude-export <path>` (a claude.ai export from Settings, Privacy, Export data), `--roots <dirs>` (where repositories live; default: home folder, 4 levels deep). It writes digests to a folder and prints the manifest path, how much is new in each group, the digest files and the Python repositories to index. Already imported items are skipped automatically (re-runs are incremental; `--all` redoes everything).

Digest groups, in import order:

| Group | Contains | Typical yield |
|---|---|---|
| `memory` | `~/.claude/CLAUDE.md`, local auto-memory files, repo CLAUDE.md/AGENTS.md | curated: about one node per memory file, merged |
| `repos` | each git repo: remote, branch, size, languages, README start | one `entity` node per repo |
| `sessions` | past Claude Code sessions: prompts, results, files changed, commands | 0 to 3 nodes per session; most sessions yield nothing new |
| `chats` | claude.ai conversations (if an export was given) | 0 to 2 nodes per chat |

Tell the user the counts in one line and continue. If the total digest is above about 2 MB, say roughly how long it will take and ask before continuing.

## 2. What to store (the budget)

Store knowledge someone would need to work with this user next month; drop the rest.

- **Keep**: who the user is (role, skills, languages, preferences, how they want answers); each project/service/repo (what, where it runs, stack, how to deploy/test, status); decisions with reasons; corrections and rules the user gave ("never X", "always Y"); procedures that worked; traps and their fixes; people and organisations and their role; ports, hosts, paths, URLs (not secrets).
- **Drop**: secrets (anything `[REDACTED]` or credential-like), raw logs and stack traces, step-by-step chatter, things that were tried and abandoned (unless the lesson matters), anything superseded by a later session, file contents, what git history already records.
- **Size**: one idea per node, 1 to 5 sentences (aim under 80 words), self-contained, with dates (YYYY-MM-DD) when timing matters. A project with months of sessions usually ends up as 1 entity node + 5 to 20 fact/skill nodes, not hundreds.
- **Dedupe**: before writing, `ltm_search` the label/topic. If a node exists, `memory_revise` it with merged text instead of adding another. Later sessions override earlier ones when they conflict; say "since <date>".
- **Link**: `memory_relate` each fact/skill to its project entity (`part of` / `about`), and user preferences to nothing (they stand alone).

Kinds: `fact` (decisions, preferences, rules, states), `skill` (procedures), `entity` (projects, repos, services, people), `concept` (terms).

## 3. Import

1. **memory** digest files: read them yourself (they are small). Each local memory file usually maps to one node (kind from its `type`: user/feedback -> `fact`, project -> `fact` or `entity`, reference -> `concept` or `entity`). Merge duplicates across files. Skip `MEMORY.md` index files (they only list the others).
2. **repos**: for each new repo, write or revise its `<Name> (repository)` entity node from the digest. For each Python repo listed by the scan, run `ARCHIVE index <path>` (you can run several in the background).
3. **sessions** and **chats**: digest files are about 40 KB each. With more than 3 files, hand them to subagents (Agent tool, general-purpose), up to 4 in parallel, each with 1 to 3 files. Give each subagent: the file paths, section 2 of this skill verbatim, the list of entity labels you created in steps 1 and 2 (to relate to), and the instruction to `ltm_search` before every write, write directly with the `mcp__archive__*` tools, and return only the labels it created or revised. With 3 files or fewer, do it yourself.
4. After each group (or each subagent) finishes, record it: `ARCHIVE import mark <manifest> --chunks <digest file names>` (no `--chunks` marks everything in the manifest). Then an interrupted import resumes where it stopped.

## 4. Finish

- Report in 3 to 5 lines: nodes created/revised per group, repos indexed, anything skipped and why.
- Ask the user whether to retire the local memory files now that Archive has them (for example move `~/.claude/projects/*/memory/` into a backup folder). Do not delete or move anything without a yes.
- Note: the digests in `~/.archive/import/` contain excerpts of past sessions; offer to delete that folder.
