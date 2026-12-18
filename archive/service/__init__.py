"""Archive as a hosted MCP service for many agents (ADR-0018, ADR-0019).

Modules: `config` (paths, env), `daemon` (the service process and its HTTP
server), `mcp_http` (MCP over Streamable HTTP), `sessions` (STM + Limbo per
agent session), `agent_tools` (write, task and code tools), `guide` (usage
text for agents), `redact` (secrets out of stored text).
"""
