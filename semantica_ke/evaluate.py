"""Measure retrieval over a labeled question set using the context API."""

import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import mean
from time import perf_counter

import requests

from .context_api import MODES
from .demo import request_context


def evaluate(session, base_url, cases, modes):
    runs = []
    for mode in modes:
        for case in cases:
            start = perf_counter()
            context = request_context(session, base_url, case["prompt"], mode, 5)
            elapsed = round((perf_counter() - start) * 1000, 1)
            evidence = context["evidence"]
            found = []
            for expected in case["expected"]:
                if any(
                    row["section"].removeprefix("G") == expected["section"]
                    and expected["text"].casefold() in row["excerpt"].casefold()
                    for row in evidence
                ):
                    found.append(expected)
            runs.append({
                "case": case["id"], "category": case["category"], "prompt": case["prompt"],
                "mode_requested": mode, "mode_used": context["mode_used"],
                "snapshot_id": context["snapshot_id"], "latency_ms": elapsed,
                "recall_at_5": len(found) / len(case["expected"]) if case["expected"] else None,
                "missing": [expected for expected in case["expected"] if expected not in found],
                "returned": [{"chunk_id": row["chunk_id"], "section": row["section"],
                              "url": row["url"], "graph_hops": len(row["graph_path"])}
                             for row in evidence],
            })
    snapshots = {run["snapshot_id"] for run in runs}
    if len(snapshots) != 1:
        raise ValueError("Evaluation requires exactly one snapshot")
    summary = {}
    for mode in modes:
        subset = [run for run in runs if run["mode_requested"] == mode]
        recalls = [run["recall_at_5"] for run in subset if run["recall_at_5"] is not None]
        summary[mode] = {
            "mean_recall_at_5": round(mean(recalls), 3) if recalls else None,
            "mean_latency_ms": round(mean(run["latency_ms"] for run in subset), 1),
            "modes_used": dict(Counter(run["mode_used"] for run in subset)),
            "no_evidence_cases_returning_excerpts": sum(
                run["recall_at_5"] is None and bool(run["returned"]) for run in subset
            ),
        }
    return {"snapshot_id": snapshots.pop(), "summary": summary, "runs": runs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--mode", choices=(*MODES, "auto"), action="append")
    args = parser.parse_args()
    cases = json.loads(args.cases.read_text(encoding="utf-8"))
    with requests.Session() as session:
        result = evaluate(session, args.url, cases, args.mode or [*MODES, "auto"])
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(result, output, ensure_ascii=False, indent=2)
        output.write("\n")
    print(json.dumps(result["summary"], indent=2))


if __name__ == "__main__":
    main()
