"""The R11 gate (evals/README.md): does `current` regress against `baseline`?

Regression if any core quality metric (recall@5, recall@10, mrr) drops by more
than 0.02 absolute, `stale_rate` rises by more than 0.02, `isolation_violations`
is above 0, or `p95_ms` rises by more than 25%. Tolerances change only by ADR.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

QUALITY = ("recall@5", "recall@10", "mrr")
TOL = 0.02
P95_TOL = 0.25
JSON_BLOCK = re.compile(r"```json\n(.*?)\n```", re.S)


def failures(current: dict[str, float], baseline: dict[str, float]) -> list[str]:
    out = []
    for m in QUALITY:
        if current[m] < baseline[m] - TOL:
            out.append(f"{m} dropped {baseline[m]:.3f} -> {current[m]:.3f} (tolerance {TOL})")
    if current["stale_rate"] > baseline["stale_rate"] + TOL:
        out.append(f"stale_rate rose {baseline['stale_rate']:.3f} -> {current['stale_rate']:.3f}")
    if current["isolation_violations"] > 0:
        out.append(f"isolation_violations = {current['isolation_violations']:.0f} (must be 0)")
    if baseline["p95_ms"] > 0 and current["p95_ms"] > baseline["p95_ms"] * (1 + P95_TOL):
        out.append(f"p95_ms rose {baseline['p95_ms']:.1f} -> {current['p95_ms']:.1f} (> 25%)")
    return out


def read_metrics(report: Path) -> dict[str, float]:
    """The metrics dict from a report's fenced json block."""
    m = JSON_BLOCK.search(report.read_text(encoding="utf-8"))
    if not m:
        raise ValueError(f"{report}: no ```json metrics block")
    return json.loads(m.group(1))["metrics"]
