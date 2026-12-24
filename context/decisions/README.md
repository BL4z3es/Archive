# Architecture Decision Records

| ADR | Title | Status |
|---|---|---|
| [0001](ADR-0001-stack.md) | Python + PostgreSQL/pgvector as the whole stack | Parked by ADR-0010 |
| [0002](ADR-0002-tenancy.md) | One database per person on one server | Parked by ADR-0010 |
| [0003](ADR-0003-bitemporal.md) | Bitemporal facts and memories; supersede, never overwrite | Accepted (simplified: node versions, closed edges) |
| [0004](ADR-0004-embeddings.md) | Archive owns a versioned embedding model | Accepted (hashing@v1, model2vec) |
| [0005](ADR-0005-verified-commits.md) | Only verified outcomes become memories | Parked by ADR-0010 |
| [0006](ADR-0006-audit-separation.md) | Archive is not the audit log; outbox | Parked by ADR-0010 |
| [0007](ADR-0007-hybrid-retrieval-eval-gate.md) | Hybrid retrieval; changes are eval-gated | Accepted (gate now R11, `evals/README.md`) |
| [0008](ADR-0008-interface.md) | Library first, thin HTTP service | Parked by ADR-0010 (library only) |
| [0009](ADR-0009-deployment.md) | Native Postgres clusters, easy-deploy, Remote Manager | Parked by ADR-0010 |
| [0010](ADR-0010-research-poc.md) | Research PoC: three-tier memory (STM, Limbo, LTM), SQLite, public-benchmark evidence | Accepted |
| [0011](ADR-0011-budget-backfill.md) | Limbo v2: budget backfill so the loaded amount grows with the window (post-hoc) | Accepted |
| [0018](ADR-0018-plugin-core.md) | Plugin core: one local daemon, agent write tools, MCP connector, code memos | Accepted; partly superseded by 0019 |
| [0019](ADR-0019-mcp-service-only.md) | Archive is a hosted MCP service only | Accepted |
| [0020](ADR-0020-remote-plugin.md) | A remote-only Claude Code plugin on top of the MCP service | Proposed |
| [0021](ADR-0021-oauth.md) | OAuth 2.1 on the MCP endpoint for Claude Desktop and claude.ai | Proposed |
| [0022](ADR-0022-judge-change-v7.md) | New AMB judge model; Archive v7 frozen for held-out (ADR-0018 on `2204a`) | Accepted |
| [0023](ADR-0023-vb5.md) | vB5 joins main: library, schema 2, extra `files`, license | Accepted |
| [0024](ADR-0024-explicit-delete.md) | Permanent delete only on a user's explicit request, never by an agent | Accepted |
| [0025](ADR-0025-conversations-in-the-service.md) | vB5's conversations and files in the MCP service, in a second memory file | Accepted |
| [0026](ADR-0026-client-tokens.md) | A token, a name and rights for each client; nodes record who wrote them | Proposed |
| [0028](ADR-0028-dashboard.md) | Numbers for Remote Manager on two local routes without a token | Proposed |

## Template

```
# ADR-XXXX: <title>
Status: Proposed | Accepted | Parked | Superseded by ADR-YYYY
Date: YYYY-MM-DD
## Context
## Decision
## Consequences
## Alternatives rejected
```
