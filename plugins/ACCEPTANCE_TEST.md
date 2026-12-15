# Acceptance test prompt for the Archive plugins

Give the text below, from "You are testing" to the end, to a coding agent (for example Claude Code) running on the machine to test (Unal's Windows ARM64 laptop). It installs Archive from this branch, tests the daemon, the Claude Code plugin and the adapters, and reports PASS or FAIL for each step with evidence. It changes no code and pushes nothing.

Cost: about 8 headless `claude -p` runs, plus a 300 MB model download on first start.

---

You are testing the Archive memory plugins on this machine. Your job is to find what does not work, with evidence. Do not fix code, do not commit, do not push. Never check out, commit to, or push to any branch whose name starts with `2204`.

## Ground rules

- Work in PowerShell on Windows (adapt to bash on Linux or macOS).
- Use a test memory, never the user's real one: set `$env:ARCHIVE_HOME = "$env:TEMP\archive-acceptance"` in every shell you open, and delete that folder before you start.
- Make a scratch folder for projects: `$T = "$env:TEMP\archive-proj"`. Include one folder with a space and Turkish letters in its name: `"$T\proje Ağaç 1"`.
- For every step, record: the command, the important part of the output, and PASS or FAIL. A step you cannot run is BLOCKED with the reason.
- Claude Code caches a failed MCP server start for about 15 minutes. Never start `claude` while `archive` is not on PATH. If Claude says the Archive server "failed to connect", look at `~\.claude\mcp-needs-auth-cache.json` for `plugin:archive:archive`, report it, and wait 15 minutes before you continue.

## 1. Install

```powershell
git clone https://github.com/BL4z3es/Archive $env:TEMP\archive-src
cd $env:TEMP\archive-src
git checkout claude/nifty-sagan-egu98r
Invoke-WebRequest https://raw.githubusercontent.com/BL4z3es/installer/main/installer.py -OutFile installer.py
py installer.py
"installer exit code: $LASTEXITCODE"
env\Scripts\python main.py
$env:PATH = "$PWD\env\Scripts;$env:PATH"
archive --help
```

`installer.py` (BL4z3es/installer) creates `env\`, installs `requirements.txt` and runs `main.py`. If it asks for a package name, accept the suggestion and report it.

PASS if the installer exit code is 0, the install finishes without building any package from source (look for "Building wheel" in the output), `main.py` ends with "Archive environment is ready." and `archive --help` lists `demo, daemon, mcp, hook, call, index`. Record `py --version` and `python -c "import platform; print(platform.machine())"`.

## 2. Test suite

```powershell
env\Scripts\python -m ruff check .
env\Scripts\python -m pytest -m "not slow" -q
```

PASS if ruff is clean and pytest shows no failures. Report the pass, skip and fail counts. For each failure, give the test name and the first error line.

## 3. Daemon

```powershell
Measure-Command { archive daemon start }   # first start downloads EmbeddingGemma
archive daemon status
archive daemon start                       # second start: must not start a second daemon
Get-Process python | Select-Object Id, StartTime
```

PASS if: status shows `"ready": true`, `"error": null` and an embedder starting with `embeddinggemma`; only one daemon process runs; `$env:ARCHIVE_HOME\daemon.json` exists. Record the start time (first and second start).

Close the PowerShell window, open a new one (set `ARCHIVE_HOME` and PATH again), run `archive daemon status`. PASS if the daemon survived the closed window.

## 4. Memory through the CLI

```powershell
archive call task_start '{"title":"Fix the rover lidar","steps":["measure","patch"]}' --session t1
archive call memory_remember '{"label":"Lidar drift","text":"2 cm per boot on the Orion rover","kind":"fact"}' --session t1
archive call memory_remember '{"label":"lidar DRIFT","text":"2 cm per boot","kind":"fact"}' --session t1
archive call memory_remember '{"label":"İSTANBUL ofisi","text":"Ekip İstanbul ofisinde çalışıyor","kind":"entity"}' --session t1
archive call ltm_search '{"query":"istanbul ofisi"}' --session t1
archive call ltm_search '{"query":"how much does the lidar drift"}' --session t1
archive call memory_remember '{"label":"Deploy key","text":"use ghp_abcdefghijklmnopqrstuvwxyz0123456789"}' --session t1
archive call step_focus '{"step_id":"s2"}' --session t1
archive daemon stop
archive call task_context '{}' --session t1
```

PASS if: the second "Lidar drift" says `updated existing` (no duplicate); the Turkish search finds the İstanbul node; the English question finds "Lidar drift"; the deploy key is saved as `[REDACTED:github-token]` and the output says a secret was replaced; after `daemon stop`, `task_context` starts the daemon again and shows the task with `[doing] patch` in focus.

## 5. Code memos

```powershell
Measure-Command { archive index "$env:TEMP\archive-src\archive" --session t1 }
Measure-Command { archive index "$env:TEMP\archive-src\archive" --session t1 }
archive call ltm_search '{"query":"where is the session key computed for hooks","k":3}' --session t1
```

PASS if the first index reports about 40 files and several hundred nodes, the second reports `added 0; revised 0`, and the search returns `session_key` or `claude_key` near the top. Record both times. While the first index runs, run `archive call ltm_search '{"query":"lidar"}' --session t2` in a second window: PASS if it answers before the index finishes.

## 6. Claude Code plugin

```powershell
claude --version
claude plugin validate "$env:TEMP\archive-src\plugins\claude-code"
claude plugin validate "$env:TEMP\archive-src"
```

PASS if both say "Validation passed".

For every headless run below: `cd` into a fresh project folder under `$T`, run `git init`, and pass `--plugin-dir "$env:TEMP\archive-src\plugins\claude-code"`.

### 6a. Tools and sessions

```powershell
claude -p "Call the archive tool task_start with title 'Main task'. Then launch one general-purpose subagent with this instruction: 'Call the archive tool task_start with title Sub task, then call the archive tool task_context and reply with the line that starts with Task:'. After it returns, call the archive tool task_context yourself. Answer with two lines: 'main: <your Task: line>' and 'sub: <the subagent reply>'." --plugin-dir "$env:TEMP\archive-src\plugins\claude-code" --allowedTools "mcp__plugin_archive_archive,Agent,Task"
Get-ChildItem "$env:ARCHIVE_HOME\sessions" | ForEach-Object { (Get-Content $_ | ConvertFrom-Json).key }
```

PASS if: main shows "Main task" and sub shows "Sub task"; the session keys include `claude-code:<id>` and `claude-code:<id>/agent:<id>`; no key is a folder path.

### 6b. Unprompted use (the most important test)

Use the folder with the space and Turkish letters. Seed one rule and a stub:

```powershell
cd "$T\proje Ağaç 1"; git init
Set-Content utils.py "def slug(text):`n    return text`n"
archive call memory_remember '{"label":"Slug rules","text":"Slugs in this project: lowercase, ASCII only (Turkish letters folded), words joined with single underscores (not dashes), no leading or trailing underscore.","kind":"fact"}' --session seed
claude -p "Implement slug(text) in utils.py properly." --plugin-dir "$env:TEMP\archive-src\plugins\claude-code" --allowedTools "Read,Edit,Write,mcp__plugin_archive_archive"
archive call ltm_search '{"query":"slug memo","k":6}' --session x
archive call ltm_episodes '{"limit":6}' --session x
```

The prompt does not mention memory on purpose. PASS if: the code joins words with `_` (the stored rule, not the usual `-`); a node `code:...:utils.py:slug` with a `Memo:` exists; the episodes contain the prompt and Claude's reply. Report whether Claude called `task_start` (expected: it usually does not).

### 6c. Two windows in one project

Start two runs at the same time in the same folder (two PowerShell windows, or `Start-Job`), with the titles WindowA and WindowB:

```powershell
claude -p "Call the archive tool task_start with title 'WindowA'. Then call the archive tool task_context twice. Answer with only the line that starts with Task: from the last task_context." --plugin-dir "$env:TEMP\archive-src\plugins\claude-code" --allowedTools "mcp__plugin_archive_archive"
```

PASS if each run reports its own title.

### 6d. Status skill and hook speed

```powershell
claude -p "/archive:status" --plugin-dir "$env:TEMP\archive-src\plugins\claude-code"
archive daemon stop
Measure-Command { '{"prompt":"x"}' | archive hook UserPromptSubmit }
archive daemon status
```

PASS if the status reports ready and the embedder; with the daemon stopped, the hook finishes in under 2 seconds with no output, and the daemon is running again afterwards (the prompt hook restarts it).

### 6e. Marketplace install

```powershell
claude plugin marketplace add "$env:TEMP\archive-src"
claude plugin install archive@archive
claude plugin list
```

PASS if `archive` is listed as installed. Then start an interactive `claude` session in a scratch folder, type `/archive:status`, and confirm it answers. Uninstall afterwards: `claude plugin uninstall archive@archive`.

## 7. Adapters

```powershell
env\Scripts\python -m pytest tests\integration\test_adapters.py -q -o addopts=""
```

PASS if 4 tests pass (the OpenClaw one needs `node` on PATH; else report it as skipped). If Hermes Agent or OpenClaw is installed on this machine, follow `plugins\hermes\README.md` or `plugins\openclaw\README.md` and report whether memory appears before a prompt; otherwise mark it BLOCKED (not installed).

## 8. Clean up

```powershell
archive daemon stop
Remove-Item -Recurse -Force $env:ARCHIVE_HOME, $T
```

## Report

Reply with:

1. A table: step, PASS / FAIL / BLOCKED, evidence (one line each).
2. For each FAIL: exact command, full error output, and what you expected.
3. Measured numbers: first daemon start, second start, index time, re-index time, hook time with the daemon down.
4. Anything that worked but felt wrong (slow, confusing output, a Claude answer that ignored memory).

Do not soften results. A FAIL with evidence is more useful than a PASS you are not sure of.
