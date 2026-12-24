# ADR-0021: OAuth 2.1 on the MCP endpoint for Claude Desktop and claude.ai

Status: Proposed (Unal asked for Claude Desktop support, 2026-12-18)
Date: 2026-12-18
Amended by: ADR-0026 (items 2 and 5: any client's token)
Amends: ADR-0019 item 2 (auth is one fixed bearer token). The fixed token keeps working.

## Context

Claude Desktop asked to "reconnect" Archive endlessly. Desktop, claude.ai custom connectors and the mobile apps cannot send a fixed `Authorization` header to a remote MCP server; they sign in with OAuth. Archive answered 401 with no way to sign in, so every attempt failed again. claude-tasks solved the same problem (its `app/oauth.py`) and has been in use with claude.ai connectors since.

## Decision

1. `archive.service.oauth` ports the claude-tasks design to the stdlib daemon: protected-resource metadata (RFC 9728), authorization-server metadata (RFC 8414, also at `openid-configuration`), open dynamic client registration (RFC 7591), a consent page, and a token endpoint (authorization code with PKCE S256, rotating refresh tokens).
2. The consent page asks for the Archive token (`ARCHIVE_TOKEN`); whoever has it already has full access. Wrong answers are throttled (5 per address, 30 overall, per 15 minutes).
3. Registration accepts only Claude's callbacks (`https://claude.ai|claude.com/api/mcp/auth_callback`), loopback `http://` redirects and `claude*:` app schemes.
4. Access tokens last 1 hour, refresh tokens 30 days; a refresh token is replaced on every use, and a reused one ends its grant. Tokens are bound to the resource URL they were issued for. Only sha256 hashes are stored, in `ARCHIVE_HOME/oauth.json` (mode 600); codes live in memory for 5 minutes.
5. `/mcp` accepts the fixed token or a live OAuth access token. A 401 carries `WWW-Authenticate: Bearer resource_metadata="<base>/.well-known/oauth-protected-resource/mcp"`.
6. The issuer comes from the request: `X-Forwarded-Proto`, `Host`, `X-Forwarded-Prefix` (Caddy sends `/archive`). Plain http only on loopback.

## Consequences

- In Claude Desktop (and claude.ai, mobile): add the connector URL `https://mcp.nebula-studios.net/archive/mcp`, approve on the consent page with the Archive token, done. Claude Code keeps using the header (the plugin registers it that way).
- Caddy forwards `/archive/.well-known/*`, `/archive/oauth/*` and the root-relative discovery paths `/.well-known/oauth-protected-resource/archive/mcp` and `/.well-known/oauth-authorization-server/archive` (plus `openid-configuration`).
- A daemon restart keeps tokens (file) but drops pending codes (approve again).
- No new dependencies (R3).

## Alternatives rejected

- Token in the URL path (`/mcp/<token>`) for Desktop: works where a host lets you type a URL, but leaks the token into logs and history, and Desktop's plugin menu still offers OAuth on 401s.
- A separate OAuth proxy in front of Archive: one more service for about 400 lines that are already proven in claude-tasks.
