#!/usr/bin/env python3
"""Paired/effect/cost reporting for an apples-to-apples batch.

Reads the frozen rows and plan, writes JSON plus LaTeX tables. It never mutates
the batch or talks to the cluster. Run from the repository root:

    python3 experiments/analysis/analyze_apples_paired.py \
      --in experiments/live/runs/apples-live-20261203.rows.jsonl \
      --plan experiments/live/runs/apples-live-20261203.plan.json \
      --out-dir experiments/live/runs/apples-live-20261203-analysis \
      --bootstrap 2000 --seed 20261203
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections.abc import Callable
from pathlib import Path
from statistics import median
from typing import Any

if __package__:
    from . import core, formatting, stats
else:  # direct script execution
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import core  # type: ignore[no-redef]
    import formatting  # type: ignore[no-redef]
    import stats  # type: ignore[no-redef]

SCENARIOS = ("B", "C", "D", "E")
METRICS = (("detection_seconds", "detection"), ("recovery_seconds", "recovery"))
DEFAULT_SEED = 20261203


def load_rows(path: Path) -> list[dict]:
    with path.open() as handle:
        return [json.loads(line) for line in handle if line.strip()]


def load_plan(path: Path) -> dict:
    payload = json.loads(path.read_text())
    if not isinstance(payload, dict):
        raise TypeError("plan is not a JSON object")
    return payload


def finite(value: Any) -> bool:
    return type(value) in (int, float) and math.isfinite(float(value))


def paired_comparisons(
    rows: list[dict],
    bootstrap: int,
    seed: int,
    expected_reps: int | None = None,
    metrics: tuple[tuple[str, str], ...] = METRICS,
) -> tuple[list[dict], list[float], list[float | None]]:
    comparisons: list[dict] = []
    for scenario in SCENARIOS:
        for metric, label in metrics:
            arms: dict[int, dict[str, float]] = {}
            for row in rows:
                if row.get("scenario") != scenario or row.get("status") != "observed":
                    continue
                value = row.get(metric)
                if not isinstance(value, (int, float)) or not math.isfinite(float(value)):
                    continue
                arms.setdefault(int(row["rep"]), {})[str(row["arm"])] = float(value)
            pairs = [
                (rep, block["imperative"], block["gitops"])
                for rep, block in sorted(arms.items())
                if "imperative" in block and "gitops" in block
            ]
            imperative = [pair[1] for pair in pairs]
            gitops = [pair[2] for pair in pairs]
            differences = [left - right for left, right in zip(imperative, gitops)]
            target_reps = expected_reps if expected_reps is not None else len(arms)
            paired = len(pairs) >= core.MIN_PAIRS and (
                target_reps <= 0 or len(pairs) == target_reps
            )
            if paired:
                test = stats.wilcoxon_signed_rank(differences)
                method = "wilcoxon_signed_rank"
            else:
                test = stats.mann_whitney_u(imperative, gitops)
                method = "mann_whitney_fallback"
            delta = stats.cliffs_delta(imperative, gitops) if imperative and gitops else None
            delta_ci = (
                stats._bootstrap_cliff(
                    imperative,
                    gitops,
                    bootstrap,
                    seed,
                    pairs=list(zip(imperative, gitops)) if paired else None,
                )
                if delta is not None
                else None
            )
            median_diff = median(differences) if differences else None
            median_ci = (
                stats._bootstrap_median(differences, bootstrap, seed) if differences else None
            )
            comparisons.append(
                {
                    "scenario": scenario,
                    "metric": label,
                    "metric_field": metric,
                    "n_pairs": len(pairs),
                    "n_imperative": len(imperative),
                    "n_gitops": len(gitops),
                    "method": method,
                    "paired_complete": paired,
                    "median_imperative": median(imperative) if imperative else None,
                    "median_gitops": median(gitops) if gitops else None,
                    "median_difference": median_diff,
                    "median_difference_ci": median_ci,
                    "wilcoxon": test if method == "wilcoxon_signed_rank" else None,
                    "mann_whitney": test if method == "mann_whitney_fallback" else None,
                    "cliffs_delta": delta,
                    "cliffs_delta_ci": delta_ci,
                    "p_value": test.get("p_value"),
                }
            )
    p_values = [item["p_value"] if finite(item["p_value"]) else 1.0 for item in comparisons]
    adjusted = stats.holm_adjust(p_values, len(comparisons))
    for item, value in zip(comparisons, adjusted):
        item["holm_adjusted_p"] = value
    return comparisons, p_values, adjusted


def cost_summary(rows: list[dict], batch_id: str, seed: int) -> dict:
    def values(arm: str, getter: Callable[[dict], Any]) -> list[float]:
        result: list[float] = []
        for row in rows:
            if row.get("arm") != arm:
                continue
            value = getter(row)
            if finite(value):
                result.append(float(value))
        return result

    def resident(row: dict) -> tuple[float | None, float | None]:
        costs = row.get("costs") or {}
        resident_value = costs.get("resident") or {}
        cpu_values = [
            float(value)
            for value in (resident_value.get("cpu_cores") or {}).values()
            if isinstance(value, (int, float)) and math.isfinite(float(value))
        ]
        memory_values = [
            float(value)
            for value in (resident_value.get("memory_bytes") or {}).values()
            if isinstance(value, (int, float)) and math.isfinite(float(value))
        ]
        return (
            sum(cpu_values) if cpu_values else None,
            sum(memory_values) if memory_values else None,
        )

    def cost_field(name: str) -> Callable[[dict], Any]:
        def getter(row: dict) -> Any:
            costs = row.get("costs") or {}
            if name.startswith("incremental."):
                return (costs.get("incremental") or {}).get(name.split(".", 1)[1])
            if name.startswith("checker."):
                return (costs.get("checker") or {}).get(name.split(".", 1)[1])
            return None

        return getter

    summary: dict[str, Any] = {
        "batch_id": batch_id,
        "seed": seed,
        "per_arm": {},
        "measurement": {
            "prometheus_scrape_seconds": 30,
            "method": (
                "Prometheus instant queries at cell start/end via kubectl exec; "
                "checker ps snapshots"
            ),
            "observer_excluded": True,
            "resolution_note": (
                "30 s scrape interval; per-cell counter increments and resident "
                "snapshots are resolution-limited and not exact attribution. "
                "Zero increments are not evidence of zero events."
            ),
            "resolution_limited": True,
        },
        "warnings": [],
    }
    for arm in ("gitops", "imperative"):
        arm_rows = [row for row in rows if row.get("arm") == arm]
        cpu: list[float] = []
        memory: list[float] = []
        for row in arm_rows:
            cpu_value, memory_value = resident(row)
            if cpu_value is not None:
                cpu.append(cpu_value)
            if memory_value is not None:
                memory.append(memory_value)
        checker_cpu = values(arm, cost_field("checker.cpu_seconds_delta"))
        checker_rss_start = values(arm, cost_field("checker.rss_bytes_start"))
        checker_rss_end = values(arm, cost_field("checker.rss_bytes_end"))
        inc: dict[str, dict[str, Any]] = {}
        for name in (
            "argocd_app_reconcile_count",
            "argocd_app_reconcile_sum",
            "argocd_app_k8s_request_total",
            "argocd_cluster_events_total",
        ):
            vals = values(arm, cost_field("incremental." + name))
            inc[name] = {
                "n": len(vals),
                "median": median(vals) if vals else None,
                "total": sum(vals) if vals else None,
                "min": min(vals) if vals else None,
                "max": max(vals) if vals else None,
                "zero_cells": sum(1 for value in vals if value == 0),
                "resolution_limited": True,
            }
        gauge_vals = values(arm, cost_field("incremental.argocd_cluster_api_resource_objects"))
        summary["per_arm"][arm] = {
            "n_cells": len(arm_rows),
            "resident_cpu_cores": {
                "n": len(cpu),
                "median": median(cpu) if cpu else None,
                "min": min(cpu) if cpu else None,
                "max": max(cpu) if cpu else None,
            },
            "resident_memory_bytes": {
                "n": len(memory),
                "median": median(memory) if memory else None,
                "min": min(memory) if memory else None,
                "max": max(memory) if memory else None,
            },
            "checker_cpu_seconds_delta": {
                "n": len(checker_cpu),
                "median": median(checker_cpu) if checker_cpu else None,
                "total": sum(checker_cpu) if checker_cpu else None,
            },
            "checker_rss_bytes_start": {
                "n": len(checker_rss_start),
                "median": median(checker_rss_start) if checker_rss_start else None,
            },
            "checker_rss_bytes_end": {
                "n": len(checker_rss_end),
                "median": median(checker_rss_end) if checker_rss_end else None,
            },
            "incremental": inc,
            "cluster_api_resource_objects_gauge": {
                "n": len(gauge_vals),
                "median": median(gauge_vals) if gauge_vals else None,
                "note": "gauge, not an additive counter; excluded from incremental totals",
            },
        }
        if arm == "imperative" and len(checker_cpu) != len(arm_rows):
            summary["warnings"].append("imperative checker CPU/RSS missing for some cells")
        summary["warnings"].extend(
            f"{arm}: {name} has zero increments in {inc[name]['zero_cells']} cells"
            for name in inc
            if inc[name]["zero_cells"]
        )
    return summary


def paired_tex(comparisons: list[dict]) -> str:
    lines = [
        "\\begin{table}[H]",
        "  \\centering",
        (
            "  \\caption{Perbandingan berpasangan B--E: selisih median "
            "(imperatif - GitOps), uji, dan Cliff's "
            "\\texorpdfstring{$\\delta$}{delta}.}"
        ),
        "  \\label{tab:apples-paired}",
        "  \\begin{tabular}{llrrrlrr}",
        "    \\hline",
        "    Skenario & Metrik & n & Median I & Median G & Selisih [95\\% CI] & p & Holm \\\\",
        "    \\hline",
    ]
    lines.extend(
        "    {scenario} & {metric} & {n} & {mi} & {mg} & {diff} & {p} & {holm} \\\\".format(
            scenario=item["scenario"],
            metric=item["metric"],
            n=item["n_pairs"],
            mi=formatting.format_num(item["median_imperative"]),
            mg=formatting.format_num(item["median_gitops"]),
            diff=formatting.format_interval(
                item["median_difference"], item["median_difference_ci"]
            ),
            p=formatting.format_p(item["p_value"]),
            holm=formatting.format_p(item["holm_adjusted_p"]),
        )
        for item in comparisons
    )
    lines += [
        "    \\hline",
        "  \\end{tabular}",
        "  \\par\\smallskip",
        (
            "  \\footnotesize Selisih positif berarti imperatif lebih lambat. "
            "Uji Wilcoxon signed-rank bila 10 blok berpasangan lengkap; "
            "Mann--Whitney fallback bila tidak. Holm atas 8 perbandingan "
            "(4 skenario x deteksi/pemulihan)."
        ),
        "\\end{table}",
    ]
    lines += [
        "\\begin{table}[H]",
        "  \\centering",
        (
            "  \\caption{Ukuran efek Cliff's \\texorpdfstring{$\\delta$}{delta} "
            "dengan CI bootstrap untuk B--E.}"
        ),
        "  \\label{tab:apples-effects}",
        "  \\begin{tabular}{llrr}",
        "    \\hline",
        "    Skenario & Metrik & $\\delta$ [95\\% CI] & Arah \\\\",
        "    \\hline",
    ]
    for item in comparisons:
        direction = "I lebih lambat" if (item["cliffs_delta"] or 0) > 0 else "I lebih cepat"
        lines.append(
            "    {scenario} & {metric} & {delta} & {direction} \\\\".format(
                scenario=item["scenario"],
                metric=item["metric"],
                delta=formatting.format_interval(item["cliffs_delta"], item["cliffs_delta_ci"]),
                direction=direction,
            )
        )
    lines += ["    \\hline", "  \\end{tabular}", "\\end{table}"]
    return "\n".join(lines) + "\n"


def cost_tex(cost: dict) -> str:
    lines = [
        "\\begin{table}[H]",
        "  \\centering",
        (
            "  \\caption{Ringkasan biaya per lengan. Nilai resident adalah median "
            "snapshot 30 s; checker hanya pada lengan imperatif.}"
        ),
        "  \\label{tab:apples-costs}",
        "  \\begin{tabular}{lrr}",
        "    \\hline",
        "    Metrik & GitOps & Imperatif \\\\",
        "    \\hline",
    ]
    g = cost["per_arm"]["gitops"]
    i = cost["per_arm"]["imperative"]

    def row(label: str, gv: Any, iv: Any, fmt: Callable[[Any], str]) -> None:
        lines.append(f"    {label} & {fmt(gv)} & {fmt(iv)} \\\\")

    row("Sel (n)", g["n_cells"], i["n_cells"], str)
    row(
        "ArgoCD CPU (cores)",
        g["resident_cpu_cores"]["median"],
        i["resident_cpu_cores"]["median"],
        lambda x: formatting.format_num(x, 4),
    )
    row(
        "ArgoCD memori (MiB)",
        g["resident_memory_bytes"]["median"],
        i["resident_memory_bytes"]["median"],
        lambda x: formatting.format_num(x / (1024 * 1024), 1) if x is not None else "--",
    )
    row(
        "Checker CPU total (s)",
        None,
        i["checker_cpu_seconds_delta"]["total"],
        lambda x: formatting.format_num(x, 3),
    )
    row(
        "Checker CPU median (s)",
        None,
        i["checker_cpu_seconds_delta"]["median"],
        lambda x: formatting.format_num(x, 3),
    )
    row(
        "Checker RSS median (MiB)",
        None,
        i["checker_rss_bytes_end"]["median"],
        lambda x: formatting.format_num(x / (1024 * 1024), 1) if x is not None else "--",
    )

    def counter_cell(entry: dict | None) -> str:
        if entry is None or entry.get("total") is None:
            return "--"
        return (
            f"{formatting.format_num(entry['total'], 0)} ({entry['zero_cells']}/{entry['n']} zero)"
        )

    for label, key in (
        ("Reconcile count total (zero cells)", "argocd_app_reconcile_count"),
        ("Reconcile duration total", "argocd_app_reconcile_sum"),
        ("API requests total (zero cells)", "argocd_app_k8s_request_total"),
        ("Cluster events total (zero cells)", "argocd_cluster_events_total"),
    ):
        row(label, g["incremental"].get(key), i["incremental"].get(key), counter_cell)
    lines += [
        "    \\hline",
        "  \\end{tabular}",
        "  \\par\\smallskip",
        (
            "  \\footnotesize Prometheus scrape 30 s; snapshot/rate dan increment "
            "per sel bersifat resolution-limited; sel nol bukan bukti nol event. "
            "ArgoCD resident adalah lantai bersama, bukan atribusi perlakuan."
        ),
        "\\end{table}",
    ]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--in", dest="input", required=True)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--bootstrap", type=int, default=core.DEFAULT_BOOTSTRAP)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = parser.parse_args(argv)
    if args.bootstrap < 1:
        parser.error("--bootstrap must be positive")
    rows = load_rows(Path(args.input))
    plan = load_plan(Path(args.plan))
    batch_id = str(plan.get("batch_id") or "apples")
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    expected_reps = int(plan.get("core_reps") or 0) or None
    if expected_reps is None:
        core_cells = [
            cell
            for cell in (plan.get("cells") or [])
            if cell.get("scenario") == "B" and cell.get("arm") == "gitops"
        ]
        expected_reps = len(core_cells) or 10
    comparisons, p_values, adjusted = paired_comparisons(
        rows, args.bootstrap, args.seed, expected_reps=expected_reps
    )
    watch_comparisons, _, _ = paired_comparisons(
        rows,
        args.bootstrap,
        args.seed,
        expected_reps=expected_reps,
        metrics=(("recovery_watch_seconds", "recovery_watch"),),
    )
    controller_comparisons, _, _ = paired_comparisons(
        rows,
        args.bootstrap,
        args.seed,
        expected_reps=expected_reps,
        metrics=(
            ("controller_signal_seconds", "controller_signal"),
            ("controller_write_seconds", "controller_write"),
        ),
    )
    cost = cost_summary(rows, batch_id, args.seed)
    paired = {
        "batch_id": batch_id,
        "plan_sha256": plan.get("plan_sha256"),
        "expected_core_reps": expected_reps,
        "rows": len(rows),
        "seed": args.seed,
        "bootstrap_resamples": args.bootstrap,
        "alpha": core.DEFAULT_ALPHA,
        "family_size": len(comparisons),
        "method_note": (
            "Wilcoxon signed-rank with complete B-E pairs; Mann-Whitney fallback "
            "otherwise; Cliff's delta with paired bootstrap CI; Holm across 8 "
            "comparisons."
        ),
        "comparisons": comparisons,
        "watch_recovery_comparisons": watch_comparisons,
        "controller_timing_comparisons": controller_comparisons,
        "p_values": p_values,
        "holm_adjusted": adjusted,
        "warnings": [],
    }
    if any(item["n_pairs"] != expected_reps for item in comparisons):
        paired["warnings"].append(
            f"not every B-E scenario/metric has {expected_reps} complete pairs"
        )
    (out / "apples_live_paired.json").write_text(
        json.dumps(paired, indent=2, sort_keys=True) + "\n"
    )
    (out / "apples_live_paired.tex").write_text(paired_tex(comparisons))
    (out / "apples_live_costs.json").write_text(json.dumps(cost, indent=2, sort_keys=True) + "\n")
    (out / "apples_live_costs.tex").write_text(cost_tex(cost))
    print(
        json.dumps(
            {"paired": len(comparisons), "costs_arms": list(cost["per_arm"]), "out": str(out)},
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
