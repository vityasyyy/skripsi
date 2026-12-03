#!/usr/bin/env python3
"""Analyze apples-to-apples rows without touching the frozen live analysis."""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

ANALYZED_STATUS = "observed"
CENSORED_STATUS = "right_censored"
TERMINAL_STATUSES = frozenset(
    {
        ANALYZED_STATUS,
        CENSORED_STATUS,
        "detection_missed",
        "invalid_injection",
        "instrumentation_failure",
        "baseline_failure",
        "safety_refusal",
        "reset_failure",
        "arm_restore_failure",
        "arm_state_mismatch",
        "failure",
    }
)


class AnalysisError(ValueError):
    """Input rows cannot support an analysis."""


def read_rows(path: str | Path) -> list:
    rows = []
    seen = set()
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
                run_id = row.get("run_id")
                if not isinstance(run_id, str) or not run_id:
                    raise AnalysisError(f"line {line_number} has no run_id")
                if run_id in seen:
                    raise AnalysisError(f"duplicate run_id {run_id}")
                seen.add(run_id)
                rows.append(row)
    except OSError as error:
        raise AnalysisError(f"cannot read rows: {error.strerror or type(error).__name__}") from None
    if not rows:
        raise AnalysisError("rows file is empty")
    return rows


def read_plan(path: str | Path | None) -> int | None:
    if path is None:
        return None
    try:
        payload = json.loads(Path(path).read_text())
    except (OSError, ValueError) as error:
        raise AnalysisError(f"cannot read plan: {type(error).__name__}") from None
    counts = payload.get("counts") if isinstance(payload, dict) else None
    if isinstance(counts, dict) and type(counts.get("total")) is int:
        return counts["total"]
    cells = payload.get("cells") if isinstance(payload, dict) else None
    if isinstance(cells, list):
        return len(cells)
    raise AnalysisError("plan has no total count")


def _median(values: list) -> float | None:
    clean = [float(value) for value in values if type(value) in (int, float)]
    return statistics.median(clean) if clean else None


def _confirmed(row: dict) -> bool:
    if row.get("status") != ANALYZED_STATUS or row.get("detection_status") != "observed":
        return False
    if row.get("scenario") == "H":
        return (row.get("rollback") or {}).get("status") == "confirmed"
    return row.get("recovery_status") == "confirmed"


def _group(rows: list) -> dict:
    groups = defaultdict(list)
    for row in rows:
        if row.get("scenario") == "I":
            continue
        groups[(row.get("scenario"), row.get("arm"), row.get("interval_seconds"))].append(row)
    result = {}
    for key, items in sorted(groups.items()):
        scenario, arm, interval = key
        observed = [item for item in items if _confirmed(item)]
        result[f"{scenario}-{arm}-{interval}"] = {
            "scenario": scenario,
            "arm": arm,
            "interval_seconds": interval,
            "n": len(items),
            "observed": len(observed),
            "censored": sum(1 for item in items if item.get("status") == CENSORED_STATUS),
            "detection_missed": sum(
                1 for item in items if item.get("status") == "detection_missed"
            ),
            "detection_seconds_median": _median(
                [item.get("detection_seconds") for item in observed]
            ),
            "recovery_seconds_median": _median([item.get("recovery_seconds") for item in observed]),
            "rollback_seconds_median": _median([item.get("rollback_seconds") for item in observed]),
        }
    return result


def _coverage(rows: list) -> dict:
    result = {}
    for arm in ("gitops", "imperative"):
        arm_rows = [row for row in rows if row.get("scenario") == "I" and row.get("arm") == arm]
        seconds = [
            (row.get("coverage") or {}).get("seconds")
            for row in arm_rows
            if (row.get("coverage") or {}).get("seconds") is not None
        ]
        result[arm] = {
            "n": len(arm_rows),
            "success": sum(
                1 for row in arm_rows if (row.get("coverage") or {}).get("success") is True
            ),
            "seconds_median": _median(seconds),
            "primary_timing": False,
        }
    return result


def _checks(rows: list, counts: dict, planned: int | None, has_plan: bool) -> dict:
    imperative = [row for row in rows if row.get("arm") == "imperative"]
    pairs: dict = defaultdict(dict)
    for row in rows:
        pairs[(row.get("scenario"), row.get("rep"), row.get("interval_seconds"))][
            row.get("arm")
        ] = row
    mismatches = []
    complete_pairs = 0
    for pair in pairs.values():
        left = pair.get("gitops") or {}
        right = pair.get("imperative") or {}
        if not (left.get("observed_manifest_sha256") and right.get("observed_manifest_sha256")):
            continue
        complete_pairs += 1
        if (
            left["observed_manifest_sha256"] != right["observed_manifest_sha256"]
            or left["observed_manifest_sha256"] != left.get("expected_observed_manifest_sha256")
            or right["observed_manifest_sha256"] != right.get("expected_observed_manifest_sha256")
        ):
            mismatches.append(pair)
    return {
        "batch_counts_reconcile": bool(rows)
        and has_plan
        and planned is not None
        and counts["terminal"] == planned
        and counts["analyzed"] > 0,
        "detection_observer_only": bool(rows)
        and any(row.get("detection_status") == "observed" for row in rows)
        and all(
            (row.get("fairness") or {}).get("detection_from_observer_only") is True
            for row in rows
            if row.get("detection_status") == "observed"
        ),
        "observer_no_argo": bool(rows)
        and all((row.get("observer_audit") or {}).get("ok") is True for row in rows),
        "observer_checker_separate_processes": bool(imperative)
        and all(
            (row.get("fairness") or {}).get("separate_processes") is True for row in imperative
        ),
        "imperative_full_manifest_only": bool(
            [
                row
                for row in imperative
                if row.get("status") in (ANALYZED_STATUS, CENSORED_STATUS)
                and row.get("scenario") != "I"
            ]
        )
        and all(
            (row.get("checker_audit") or {}).get("ok") is True and bool(row.get("checker_actions"))
            for row in imperative
            if row.get("status") in (ANALYZED_STATUS, CENSORED_STATUS)
            and row.get("scenario") != "I"
        ),
        "same_manifest_both_arms": complete_pairs > 0 and not mismatches,
        "secrets_not_logged": bool(rows)
        and all((row.get("secret_scan") or {}).get("ok") is True for row in rows),
    }


def analyze(rows: list, planned: int | None = None, has_plan: bool = False) -> dict:
    planned = len(rows) if planned is None else planned
    analyzed = [row for row in rows if _confirmed(row)]
    exclusions = [
        {
            "run_id": row.get("run_id"),
            "status": row.get("status"),
            "detection_status": row.get("detection_status"),
            "error": row.get("error"),
        }
        for row in rows
        if not _confirmed(row)
    ]
    counts = {
        "planned": planned,
        "terminal": sum(1 for row in rows if row.get("status") in TERMINAL_STATUSES),
        "analyzed": len(analyzed),
        "excluded": len(rows) - len(analyzed),
        "censored": sum(1 for row in rows if row.get("status") == CENSORED_STATUS),
        "detection_missed": sum(1 for row in rows if row.get("status") == "detection_missed"),
    }
    checks = _checks(rows, counts, planned, has_plan)
    return {
        "counts": counts,
        "checks": checks,
        "ok": bool(rows)
        and counts["planned"] == counts["terminal"]
        and counts["analyzed"] > 0
        and all(checks.values()),
        "groups": _group(rows),
        "coverage": _coverage(rows),
        "exclusions": exclusions,
    }


def _inferred_plan(rows_path: str | Path) -> Path:
    text = str(rows_path)
    if text.endswith(".rows.jsonl"):
        return Path(text.replace(".rows.jsonl", ".plan.json"))
    return Path(text + ".plan.json")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--in", dest="input", required=True)
    parser.add_argument("--out", dest="output")
    parser.add_argument("--plan")
    args = parser.parse_args(argv)
    try:
        rows = read_rows(args.input)
        plan_path = Path(args.plan) if args.plan else _inferred_plan(args.input)
        has_plan = plan_path.exists()
        planned = read_plan(plan_path if has_plan else None)
        result = analyze(rows, planned, has_plan)
    except AnalysisError as error:
        print(f"invalid apples analysis: {error}", file=sys.stderr)
        return 1
    text = json.dumps(result, indent=2, sort_keys=True, default=str) + "\n"
    if args.output:
        Path(args.output).write_text(text)
    else:
        print(text, end="")
    return 0 if result.get("ok") else 2


if __name__ == "__main__":
    sys.exit(main())
