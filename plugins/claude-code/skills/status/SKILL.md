---
name: status
description: Show whether the Archive memory daemon is running and ready.
disable-model-invocation: true
allowed-tools: Bash(archive daemon status)
---

Archive daemon status:

!`archive daemon status`

Report this to the user in one or two lines:
- JSON with `"ready": true`: memory is working; say which embedder and how many sessions are open.
- `"ready": false`: the model is still loading (the first start downloads it); prompts get memory once it is ready.
- `"error"` not null: memory is off; show the error and point to `~/.archive/daemon.log`.
- `not running`: the daemon starts at the next session start, or with `archive daemon start` in a terminal.
If this skill failed before it ran, the `archive` command is not on PATH: Archive must be installed in a Python environment whose scripts folder is on PATH (see the plugin README).
