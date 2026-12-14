"""Archive as a shared service for many agents (ADR-0018).

Modules: `config` (paths, env), `client` (stdlib client, Python agents),
`daemon` (the shared process), `sessions` (STM + Limbo per agent session),
`agent_tools` (write, task and code tools), `mcp_server` (`archive mcp`),
`hooks` (Claude Code), `guide` (usage text for agents).
Nothing is imported here: hooks must start without numpy.
"""
