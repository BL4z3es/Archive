---
id: T-128
title: Hermes and OpenClaw adapters over the daemon API
executor: manager
depends_on: [T-126]
status: todo
---
# T-128: Hermes and OpenClaw adapters (ADR-0018, step 3)

## Goal
Thin adapters that make Archive the memory provider of Hermes-style and OpenClaw-style agents, as clients of the daemon HTTP API (API.md §7).

## First step
Read each framework's memory-plugin interface from its own docs and source. Their APIs are UNVERIFIED in this repo. Record the interface and the mapping (their calls -> `/v1/call` and `/v1/hook/*`) here before writing code.

## Owns
To be set when the interfaces are known (expected: `plugins/hermes/`, `plugins/openclaw/`).
