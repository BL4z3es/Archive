---
name: code
description: Keep code knowledge in Archive. Use when you start working in a repository (to load and, if needed, index it), after you read or change a function, class or file whose purpose or traps are not obvious, and when the user asks to index a repository.
allowed-tools:
  - Bash(sh "${CLAUDE_PLUGIN_ROOT}/scripts/archive" index *)
---

# Code memory

Archive keeps one node per file, class and function (signature, first docstring paragraph) plus memos you write. It never stores file contents.

## Index a repository

- Python repositories on this machine: `sh "${CLAUDE_PLUGIN_ROOT}/scripts/archive" index <repo path>` sends the Python files to the server in batches (`code_index_files`). Unchanged code is skipped, so re-running after big changes is cheap.
- Folders that are on the Archive server itself: `code_index(path)`.
- Other languages are not parsed: their nodes come from memos (below).
- Check first: `ltm_search("<repo name> repository")`. If the repo has an `entity` node and code nodes, do not re-index unless the code changed a lot.

## Memos

After you read or change something non-obvious, call `code_memo(path, qualname, memo, language)`:

- `path` relative to the repo root, `qualname` like `Class.method` (empty for the whole file).
- 1 to 3 sentences: what it does, why it exists, its traps. Not a paraphrase of the code.
- A node marked `memo_stale` means the code changed after the memo: check and rewrite it.

## Repository node

Each repository should have one `entity` node, label `<Name> (repository)`: purpose, stack, where it runs, how to build/test/deploy, remote URL. Create or revise it when you learn these.
