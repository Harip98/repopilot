"""Compare completed, matched RepoPilot JSONL evaluations without any model calls."""
import argparse
import json
import statistics
from collections import Counter
from pathlib import Path


def read(path):
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    ids = {r["task_id"] for r in rows}
    if not rows or len(ids) != len(rows):
        raise ValueError(f"{path}: empty or duplicate tasks")
    return ids, rows


def summarize(rows):
    failures = Counter()
    for r in rows:
        if r["resolved"]:
            continue
        reason = r["failure_reason"] or r["status"]
        family = ("infrastructure" if r["status"] == "error" else
                  "budget" if reason.startswith("budget:") else
                  "tool_call" if reason == "no_tool_calls" else
                  "hidden_test" if r["visible_tests_passed"] else "other")
        failures[family] += 1
    calls = sum(r["tool_calls"] for r in rows)
    return {"tasks": len(rows), "resolved": sum(r["resolved"] for r in rows),
            "infrastructure_errors": sum(r["status"] == "error" for r in rows),
            "failure_families": dict(failures),
            "tool_failures": sum(r["tool_failures"] for r in rows), "tool_calls": calls,
            "tokens": sum(r["prompt_tokens"] + r["completion_tokens"] for r in rows),
            "p50_seconds": round(statistics.median(r["latency_ms"] for r in rows) / 1000, 3),
            "estimated_cost_usd": sum(r["cost_usd"] for r in rows),
            "unauthorized_attempts": sum(r["unauthorized_attempts"] for r in rows),
            "test_file_edits": sum(r["test_files_modified"] for r in rows)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path, nargs="+")
    args = parser.parse_args()
    expected = None
    results = {}
    fingerprints = []
    for path in args.reports:
        ids, rows = read(path)
        meta = json.loads(path.with_suffix(".meta.json").read_text())
        fingerprint = tuple(meta.get(k) for k in ("split", "task_hash", "budget", "git_sha", "code_index"))
        if expected is None:
            expected = ids
        if ids != expected:
            parser.error("Reports do not contain identical task IDs")
        fingerprints.append(fingerprint)
        results[str(path)] = {"model": meta.get("model"), "provider": meta.get("provider", "legacy"),
                              **summarize(rows)}
    if len(set(fingerprints)) != 1 or any(v is None for v in fingerprints[0]):
        parser.error("Split, task hash, budget, code index and git SHA must match; rerun baseline on the same code")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
