#!/usr/bin/env python3
"""Analyze apples-to-apples rows without touching the frozen live analysis.

This sibling analyzer reads a batch `rows.jsonl` and reports planned, terminal,
analyzed, excluded, and censored cells plus the observer-derived timing
summaries. It also re-checks the fairness invariants recorded by the runner.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

ANALYSIS_STATUSES = frozenset({"observed", "right_censored"})
TERMINAL_STATUSES = ANALYSIS_STATUSES | frozenset(
    {
        "invalid_injection",
        "instrumentation_failure",
        "baseline_failure",
        "safety_refusal",
        "reset_failure",
        "arm_restore_failure",
        "failure",
    }
)


class AnalysisError(ValueError):
    """Input rows cannot support an analysis."""


def read_rows(path: str | Path) -> list:
    rows = []
    try:
        with Path(path).open() as handle:
            for line_number, raw_line in enumerate(handle, start=1):
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except ValueError:
                    raise AnalysisError(f"line {line_number} is not JSON") from None
                if not isinstance(row, dict):
                    raise AnalysisError(f"line {line_number} is not an object")
                rows.append(row)
    except OSError as error:
        raise AnalysisError(f"cannot read rows: {error.strerror or type(error).__name__}") from None
    if not rows:
        raise AnalysisError("rows file is empty")
    return rows


def _median(values: list) -> float | None:
    clean = [float(value) for value in values if type(value) in (int, float)]
    return statistics.median(clean) if clean else None


def _group(rows: list) -> dict:
    groups = defaultdict(list)
    for row in rows:
        groups[(row.get("scenario"), row.get("arm"), row.get("interval_seconds"))].append(row)
    result = {}
    for key, items in sorted(groups.items()):
        scenario, arm, interval = key
        observed = [item for item in items if item.get("status") in ANALYSIS_STATUSES]
        result[f"{scenario}-{arm}-{interval}"] = {
            "scenario": scenario,
            "arm": arm,
            "interval_seconds": interval,
            "n": len(items),
            "observed": len(observed),
            "censored": sum(1 for item in items if item.get("status") == "right_censored"),
            "detection_seconds_median": _median(
                [item.get("detection_seconds") for item in observed]
            ),
            "recovery_seconds_median": _median([item.get("recovery_seconds") for item in observed]),
            "rollback_seconds_median": _median([item.get("rollback_seconds") for item in observed]),
        }
    return result


def _checks(rows: list) -> dict:
    imperative = [row for row in rows if row.get("arm") == "imperative"]
    pairs: dict = defaultdict(dict)
    for row in rows:
        pairs[(row.get("scenario"), row.get("rep"), row.get("interval_seconds"))][
            row.get("arm")
        ] = row.get("apply_manifest_sha256")
    return {
        "detection_observer_only": all(
            row.get("detection_source") in (None, "observer") for row in rows
        ),
        "observer_checker_separate_processes": all(
            row.get("fairness", {}).get("separate_processes") is True for row in imperative
        ),
        "imperative_full_manifest_only": all(
            row.get("fairness", {}).get("no_targeted_patch") is True for row in imperative
        ),
        "same_manifest_both_arms": all(
            len(pair) == 2 and pair.get("gitops") == pair.get("imperative")
            for pair in pairs.values()
        ),
        "secrets_not_logged": all(row.get("secret_scan", {}).get("ok") is True for row in rows),
    }


def analyze(rows: list) -> dict:
    analyzed = [row for row in rows if row.get("status") in ANALYSIS_STATUSES]
    exclusions = []
    for row in rows:
        if row.get("status") in ANALYSIS_STATUSES:
            continue
        exclusions.append(
            {
                "run_id": row.get("run_id"),
                "status": row.get("status"),
                "error": row.get("error"),
            }
        )
    return {
        "counts": {
            "planned": len(rows),
            "terminal": sum(1 for row in rows if row.get("status") in TERMINAL_STATUSES),
            "analyzed": len(analyzed),
            "excluded": len(exclusions),
            "censored": sum(1 for row in rows if row.get("status") == "right_censored"),
        },
        "checks": _checks(rows),
        "groups": _group(rows),
        "exclusions": exclusions,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--in", dest="input", required=True)
    parser.add_argument("--out", dest="output")
    args = parser.parse_args(argv)
    try:
        rows = read_rows(args.input)
        result = analyze(rows)
    except AnalysisError as error:
        print(f"invalid apples analysis: {error}", file=sys.stderr)
        return 1
    text = json.dumps(result, indent=2, sort_keys=True, default=str) + "\n"
    if args.output:
        Path(args.output).write_text(text)
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
