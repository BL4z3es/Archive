"""M1 demo day (T-020): a scripted multitasking day against a live Archive service, over HTTP.

    env/bin/python scripts/demo_day.py --base-url http://127.0.0.1:8796 --token <token>

Plays evals/datasets/demo_day/scenario.json for a fresh fictional person: three
tasks opened by triggers (email, calendar, scheduler), episodes, verified
outcomes, a knowledge update mid-day, recall at each step, isolation checks
between the parallel tasks, a signal, rehydrate, and the tasks closed. Every
call is timed. Prints a JSON summary (`--json PATH` writes it) and exits 1 if
any expectation failed. The service needs job workers (ARCHIVE_WORKERS >= 1).
"""

from __future__ import annotations

import argparse
import json
import secrets
import statistics
import sys
import time
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

SCENARIO = Path(__file__).resolve().parent.parent / "evals/datasets/demo_day/scenario.json"


class Day:
    def __init__(self, base_url: str, token: str, person: str) -> None:
        self.http = httpx.Client(
            base_url=base_url, timeout=30, headers={"Authorization": f"Bearer {token}"}
        )
        self.base = f"/v1/persons/{person}"
        self.timings: dict[str, list[float]] = defaultdict(list)
        self.failures: list[str] = []
        self.notes: list[str] = []
        # yesterday's clock times: every step is in the past (no future-dated episodes)
        today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        self.day = today - timedelta(days=1)

    def call(self, op: str, method: str, path: str, body: Any = None) -> httpx.Response:
        start = time.perf_counter()
        r = self.http.request(method, self.base + path, json=body)
        self.timings[op].append((time.perf_counter() - start) * 1000)
        return r

    def at(self, hhmm: str) -> str:
        h, m = hhmm.split(":")
        return (self.day + timedelta(hours=int(h), minutes=int(m))).isoformat()

    def expect(self, ok: bool, what: str) -> None:
        if not ok:
            self.failures.append(what)

    def wait_job(self, job_id: str, step: str, limit_s: float = 30.0) -> None:
        start = time.perf_counter()
        while time.perf_counter() - start < limit_s:
            r = self.call("job_status", "GET", f"/jobs/{job_id}")
            status = r.json().get("status")
            if status in ("done", "failed"):
                self.timings["commit_processed"].append((time.perf_counter() - start) * 1000)
                self.expect(
                    status == "done", f"{step}: commit job {status}: {r.json().get('error')}"
                )
                return
            time.sleep(0.1)
        self.failures.append(f"{step}: commit job not done after {limit_s}s")

    def run(self, step: dict[str, Any]) -> None:
        do, task, label = (
            step["do"],
            step.get("task"),
            f"{step['at']} {step['do']} {step.get('task')}",
        )
        if do == "open":
            body = {"task_id": task, "goal": step["goal"], "token_budget": 2000}
            r = self.call("working_set_open", "POST", "/working-sets", body)
            self.expect(r.status_code == 201, f"{label}: open -> {r.status_code}")
        elif do == "episode":
            body = {
                "occurred_at": self.at(step["at"]),
                "source": step["source"],
                "actor": step["actor"],
                "content": step["content"],
                "task_id": task,
            }
            r = self.call("log_episode", "POST", "/episodes", body)
            self.expect(r.status_code == 201, f"{label}: episode -> {r.status_code}")
        elif do == "commit":
            body = {
                "outcome_id": f"demo-{step['id']}",
                "verified_by": "user",
                "task_id": task,
                "occurred_at": self.at(step["at"]),
                "summary": step["summary"],
                "learnings": [dict(lr, valid_from=self.at(step["at"])) for lr in step["learnings"]],
            }
            r = self.call("commit_accept", "POST", "/outcomes", body)
            self.expect(r.status_code == 202, f"{label}: commit -> {r.status_code}")
            if r.status_code == 202:
                self.wait_job(r.json()["job_id"], label)
        elif do == "note":
            r = self.call(
                "working_set_add",
                "POST",
                f"/working-sets/{task}/items",
                {"inline_text": step["text"], "pinned": True},
            )
            self.expect(r.status_code == 200, f"{label}: note -> {r.status_code}")
        elif do == "recall":
            r = self.call(
                "recall", "POST", "/recall", {"text": step["query"], "k": 5, "task_id": task}
            )
            texts = (
                [m["text"] for m in r.json().get("memories", [])] if r.status_code == 200 else []
            )
            top3 = " | ".join(texts[:3])
            for want in step.get("expect", []):
                self.expect(
                    any(want in t for t in texts[:3]), f"{label}: {want!r} not in top 3: {top3}"
                )
            for bad in step.get("forbid", []):
                self.expect(not any(bad in t for t in texts), f"{label}: stale {bad!r} returned")
        elif do == "isolation":
            r = self.call("working_set_get", "GET", f"/working-sets/{task}")
            items = [i["text"] for i in r.json().get("items", [])]
            for bad in step["forbid"]:
                self.expect(
                    not any(bad in t for t in items), f"{label}: {bad!r} leaked into {task}"
                )
        elif do == "signal":
            r = self.call(
                "signal",
                "POST",
                "/signals",
                {"kind": step["kind"], "occurred_at": self.at(step["at"]), "task_id": task},
            )
            self.expect(r.status_code == 201, f"{label}: signal -> {r.status_code}")
        elif do == "rehydrate":
            body = {"task_id": task, "token_budget": 1500}
            r = self.call("rehydrate", "POST", "/rehydrate", body)
            self.expect(r.status_code == 200, f"{label}: rehydrate -> {r.status_code}")
            content = r.json().get("content", "") if r.status_code == 200 else ""
            for want in step.get("expect", []):
                self.expect(want in content, f"{label}: {want!r} missing from the pack")
            for bad in step.get("forbid", []):
                self.expect(bad not in content, f"{label}: {bad!r} in the pack")
        elif do == "close":
            r = self.call("working_set_close", "DELETE", f"/working-sets/{task}")
            self.expect(r.status_code == 204, f"{label}: close -> {r.status_code}")


def summarize(day: Day, person: str) -> dict[str, Any]:
    lat = {}
    for op, values in sorted(day.timings.items()):
        ordered = sorted(values)
        p95 = statistics.quantiles(ordered, n=100)[94] if len(ordered) > 1 else ordered[0]
        lat[op] = {"n": len(ordered), "p50_ms": statistics.median(ordered), "p95_ms": p95}
    return {
        "person": person,
        "ok": not day.failures,
        "failures": day.failures,
        "notes": day.notes,
        "latency": lat,
    }


def aggregate(runs: list[dict[str, Any]]) -> dict[str, Any]:
    """p50 = median of the runs' p50; p95 = the worst run's p95; n summed."""
    ops = sorted({op for r in runs for op in r["latency"]})
    lat = {}
    for op in ops:
        rows = [r["latency"][op] for r in runs if op in r["latency"]]
        lat[op] = {
            "n": sum(x["n"] for x in rows),
            "p50_ms": statistics.median(x["p50_ms"] for x in rows),
            "p95_ms": max(x["p95_ms"] for x in rows),
        }
    return {
        "runs": len(runs),
        "ok": all(r["ok"] for r in runs),
        "failures": [f for r in runs for f in r["failures"]],
        "people": [r["person"] for r in runs],
        "latency": lat,
    }


def run_many(args: argparse.Namespace) -> int:
    scenario = json.loads(SCENARIO.read_text(encoding="utf-8"))
    out = args.out_dir
    if out:
        out.mkdir(parents=True, exist_ok=True)
    runs = []
    for n in range(1, max(args.runs, 1) + 1):
        person = f"demo-{secrets.token_hex(4)}"
        day = Day(args.base_url, args.token, person)
        for step in scenario["steps"]:
            day.run(step)
        summary = summarize(day, person)
        runs.append(summary)
        if out:
            (out / f"run-{n}.json").write_text(
                json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )
    agg = aggregate(runs)
    text = json.dumps(agg, indent=2, ensure_ascii=False)
    print(text)
    if out:
        (out / "aggregate.json").write_text(text + "\n", encoding="utf-8")
    return 0 if agg["ok"] else 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--base-url", required=True)
    p.add_argument("--token", required=True)
    p.add_argument("--person", default=f"demo-{secrets.token_hex(4)}")
    p.add_argument("--json", type=Path)
    p.add_argument("--runs", type=int, default=1, help="fresh people, one after another")
    p.add_argument("--out-dir", type=Path, help="write run-<n>.json and aggregate.json here")
    args = p.parse_args(argv)
    if args.runs > 1 or args.out_dir:
        return run_many(args)
    scenario = json.loads(SCENARIO.read_text(encoding="utf-8"))
    day = Day(args.base_url, args.token, args.person)
    health = httpx.get(args.base_url.rstrip("/") + "/v1/health", timeout=10)
    if health.status_code != 200:
        print(f"service unhealthy: {health.status_code} {health.text[:200]}", file=sys.stderr)
        return 2
    for step in scenario["steps"]:
        day.run(step)
    summary = summarize(day, args.person) | {"health": health.json()}
    text = json.dumps(summary, indent=2, ensure_ascii=False)
    print(text)
    if args.json:
        args.json.write_text(text + "\n", encoding="utf-8")
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
