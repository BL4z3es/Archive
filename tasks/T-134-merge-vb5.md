---
id: T-134
title: vB5 joins main
executor: manager
depends_on: [T-126, T-124]
status: review
---
# T-134: merge vB5 (ADR-0023, ADR-0024)

## Goal
`main` holds bnBurned's conversation library (vB4.3 plus vB5's corrections) together with the hosted service, the plugin, the rules and the paper evidence.

## Owns
The merge of `2204a` and `vB5`; `archive/service/daemon.py` (model fetch, copy before upgrade), `archive/modelhome.py`, `archive/ltm/sqlite_store.py` and `textrank.py` (default ranking), `archive/service/guide.py`, `tests/integration/test_service_upgrade.py`, `LICENSE`, `pyproject.toml`, `requirements.txt`, `main.py`, the documents named in the ADRs.

## Found and corrected on the way
| Problem in vB5 as delivered | Effect | Correction |
|---|---|---|
| tf-idf as SQLite's default ranking | -7 points recall at 4k in the service and the AMB runs | `text_rank="fts5"` stays the default |
| Model lookup raised `PermissionError` on an unreadable home | the hosted service (`ProtectHome=true`) would not have loaded | counts as absent |
| No model download on open | every new local install of the plugin fails | the service fetches its default model |
| Schema 1 -> 2 is one-way | a rollback cannot open the memory | copy before the upgrade |
| `license = { file = ... }` | setuptools drops it on 2027-02-18, then deploys fail | SPDX field |
| Tests passed silently without models, one only on ARM | green said little | visible skips; run with models for this merge |

## Known gaps
- The MCP service has none of vB5's features (files, `no_match`, `date_search`, `updates`, users).
- vB5's recipe (`bm25` ranking plus speaker prior) beats the service's config on LoCoMo dev (4k 0.834 vs 0.812, 8k 0.921 vs 0.887, model2vec, no confidence interval computed): a candidate for the service, needs its own gate.
- The deploy health check does not look at `ready` or `error`.
- An agent cannot close a wrong link.
- Sessions of one date stored within one clock tick (about 15 ms on Windows) are shown in id order, not in stored order.
- vB5's file features with OCR, speech and photo models were not run here.
- LongMemEval dev and TaskWorld dev were not run for the gate; LoCoMo dev and the smoke suite were.
