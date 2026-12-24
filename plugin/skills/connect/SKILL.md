---
name: connect
description: Connect this Claude Code to an Archive memory server, or install Archive locally. Use when the user runs /archive:connect, asks to set up or reconnect Archive, or when Archive says it is not connected.
argument-hint: "[--url URL --token TOKEN | --local]"
allowed-tools:
  - Bash(sh "${CLAUDE_PLUGIN_ROOT}/scripts/archive" *)
---

# Connect Archive

Goal: the user is connected in under a minute. Keep your messages short.

The launcher is `sh "${CLAUDE_PLUGIN_ROOT}/scripts/archive"` (below: `ARCHIVE`).

## If the user gave a URL and token (or asked for a local install) in the arguments

Run `ARCHIVE connect --url <URL> --token <TOKEN>` or `ARCHIVE connect --local` (local can take a few minutes: use a 10-minute timeout). Skip to "After it connects".

## Otherwise: the connect page

1. Run `ARCHIVE connect start`. It prints a pairing code and a link, and opens the link in the browser when it can.
2. Tell the user in two lines: the link (as a clickable link) and the pairing code, and that the page offers **Connect to a server** (URL + token) or **Install locally**. Do not wait for them to reply.
3. Immediately run `ARCHIVE connect wait` with a 10-minute Bash timeout (600000 ms). It waits for the choice on the page, checks the server, saves the settings and registers the `archive` MCP server in Claude Code. The page shows progress and the result.
4. If it prints that it timed out, ask whether to keep waiting, and run `ARCHIVE connect wait` again if so. If the link expired, start over at step 1.

## After it connects

- If the output says the MCP server could not be registered automatically, show the user the exact `claude mcp add ...` command it printed and ask them to run it in a terminal.
- Tell the user: **start a new Claude Code session** (or restart it) so the Archive tools load. From then on, memory is recalled before each prompt and saved to Archive instead of local memory files.
- Suggest, once: `/archive:import` brings existing memory files, past sessions and repositories into Archive.

Never print the token back to the user, and never save it anywhere other than through these commands.
