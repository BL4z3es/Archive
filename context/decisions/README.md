# Architecture Decision Records

| ADR | Title | Status |
|---|---|---|
| [0001](ADR-0001-stack.md) | Python + PostgreSQL/pgvector as the whole stack; dependency allowlist | Accepted |
| [0002](ADR-0002-tenancy.md) | One database per person on one server | Accepted |
| [0003](ADR-0003-bitemporal.md) | Bitemporal facts and memories; supersede, never overwrite | Accepted |
| [0004](ADR-0004-embeddings.md) | Archive owns a versioned embedding model | Accepted (MiniLM-L12 via fastembed, T-008) |
| [0005](ADR-0005-verified-commits.md) | Only verified outcomes become memories; episodes are evidence | Accepted |
| [0006](ADR-0006-audit-separation.md) | Archive is not the audit log; transactional outbox | Accepted |
| [0007](ADR-0007-hybrid-retrieval-eval-gate.md) | Hybrid retrieval with RRF; changes are eval-gated | Accepted |
| [0008](ADR-0008-interface.md) | Library first, thin HTTP service; OpenAI-compatible extractor adapter | Accepted |
| [0009](ADR-0009-deployment.md) | Native Postgres clusters, easy-deploy, Remote Manager, claude-tasks workers; no containers | Accepted |
| [0010](ADR-0010-encryption-at-rest.md) | Encryption at rest: volume-level for the production cluster and encrypted backups; no field-level encryption of searchable text | Proposed |
| [0011](ADR-0011-runtime-policy.md) | Runtime policy store: limits and switches changeable while Archive runs, audited | Accepted |

## Template

```
# ADR-XXXX: <title>
Status: Proposed | Accepted | Superseded by ADR-YYYY
Date: YYYY-MM-DD
## Context
## Decision
## Consequences
## Alternatives rejected
```

New ADRs are written by the `architect` agent (or proposed by any agent as `Proposed`) and become `Accepted` only when the manager records approval in `tasks/BOARD.md`. Changes to frozen contracts (R1) always need one.
