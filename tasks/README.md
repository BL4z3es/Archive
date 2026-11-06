# Tasks

## Protocol

| Step | Who | What |
|---|---|---|
| 1 | Manager | Marks task `ready` when all `depends_on` are `done` on the integration branch |
| 2 | Manager | Dispatches per `executor`: does it (`manager`), spawns a local sub-agent (`local`), opens a Claude Tasks session with the brief built from the task file (`worker`), or sends Unal the commands and expected outputs (`human`) |
| 3 | Executor | Works only in `Owns`, meets every acceptance criterion, commits, reports |
| 4 | Reviewer | Independent review (`reviewer` agent), verdict ACCEPT/REJECT |
| 5 | Manager | Merges into the integration branch, runs full suite + eval gate, marks `done` |
| 6 | Manager | Max 2 follow-up rounds per task, then takes it over (`taken_over`) |

## Task file schema

Frontmatter: `id`, `title`, `milestone`, `wave`, `agent`, `executor`, `depends_on`, `status`. Sections: Goal, Read first, Owns, Contract, Requirements, Acceptance criteria, Out of scope, Report.

Status in frontmatter mirrors BOARD.md; BOARD.md wins on conflict.

## Rules
- No work without a task. New work goes to BOARD.md **Proposed**.
- A task never edits another task's owned files. If it must, it reports `BLOCKED` with the exact diff it needs.
