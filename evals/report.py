"""Markdown report with a machine-readable ```json block (read by --compare)."""

from __future__ import annotations

import json

from evals.harness import CORE, SuiteResult

SHOWN = (*CORE[:5], "abstention_precision", "p50_ms", "p95_ms")


NA_IN = {"abstention": ("recall@5", "recall@10", "mrr", "stale_rate"),
         "task_isolation": ("recall@5", "recall@10", "mrr", "stale_rate")}  # fmt: skip


def _fmt(name: str, v: float) -> str:
    return f"{v:.1f}" if name.endswith("_ms") else f"{v:.3f}" if v % 1 else f"{v:.0f}"


def render(res: SuiteResult, gate: list[str] | None = None) -> str:
    m = res.meta
    lines = [
        f"# Eval report: {m.get('suite')} ({m.get('target')})",
        "",
        "| Field | Value |",
        "|---|---|",
        *(f"| {k} | {m[k]} |" for k in sorted(m)),
        "",
        "## Metrics",
        "",
        "| Metric | Value |",
        "|---|---|",
        *(f"| {k} | {_fmt(k, res.metrics[k])} |" for k in SHOWN),
        "",
        "## Per category",
        "",
        "| Category | n | recall@5 | recall@10 | mrr | stale_rate | isolation_violations |",
        "|---|---|---|---|---|---|---|",
    ]
    for cat, cm in res.by_category.items():
        cols = ("recall@5", "recall@10", "mrr", "stale_rate", "isolation_violations")
        cells = ["n/a" if c in NA_IN.get(cat, ()) else _fmt(c, cm[c]) for c in cols]
        lines.append(f"| {cat} | {cm['questions']:.0f} | " + " | ".join(cells) + " |")
    worst = sorted(
        res.questions,
        key=lambda q: (
            q.stale() is not True,
            q.reciprocal_rank() if q.reciprocal_rank() is not None else 2,
        ),
    )[:10]
    lines += [
        "",
        "## 10 worst queries",
        "",
        "| id | category | query | rr | stale | top why |",
        "|---|---|---|---|---|---|",
    ]
    for q in worst:
        rr = q.reciprocal_rank()
        why = json.dumps({k: round(v, 4) for k, v in (q.why[0] if q.why else {}).items()})
        text = q.query["text"].replace("|", "/")
        rr_s = "" if rr is None else f"{rr:.2f}"
        lines.append(f"| {q.id} | {q.category} | {text} | {rr_s} | {q.stale()} | `{why}` |")
    if res.replay_errors:
        lines += ["", "## Replay errors", "", *(f"- {e}" for e in res.replay_errors)]
    if gate is not None:
        lines += ["", "## Gate", "", "PASS" if not gate else "FAIL", *(f"- {g}" for g in gate)]
    payload = {"meta": m, "metrics": res.metrics, "by_category": res.by_category}
    lines += [
        "",
        "```json",
        json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False),
        "```",
        "",
    ]
    return "\n".join(lines)
