"""Plan and run the 180-cell apples-to-apples matrix.

The full matrix is 140 cells at 1.0 s (B--H, 10 reps, both arms) plus 40 cells
at 5.0 s (B--E, 5 reps, both arms). The default execution plan is the 8-cell
dry run (B, C, D, H x 2 arms x 1 rep). A full run needs an explicit override.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

FAST_SCENARIOS = tuple("BCDEFGH")
SLOW_SCENARIOS = tuple("BCDE")
ARMS = ("gitops", "imperative")
FAST_REPS = 10
SLOW_REPS = 5
FAST_INTERVAL = 1.0
SLOW_INTERVAL = 5.0
DRY_SCENARIOS = tuple("BCDH")
DRY_REPS = 1
DEFAULT_SEED = 20261203
DEFAULT_COOLDOWN_SECONDS = 60.0
DEFAULT_HORIZON = 300.0


class BatchError(Exception):
    """A batch output or identity cannot be reused."""


FAST_CELLS = len(FAST_SCENARIOS) * len(ARMS) * FAST_REPS
SLOW_CELLS = len(SLOW_SCENARIOS) * len(ARMS) * SLOW_REPS
FULL_CELLS = FAST_CELLS + SLOW_CELLS


@dataclass(frozen=True)
class Cell:
    index: int
    phase: str
    scenario: str
    arm: str
    rep: int
    interval: float

    def as_dict(self) -> dict:
        return {
            "index": self.index,
            "phase": self.phase,
            "scenario": self.scenario,
            "arm": self.arm,
            "rep": self.rep,
            "interval": self.interval,
        }

    @property
    def run_id(self) -> str:
        return f"{self.scenario}-{self.arm}-r{self.rep:02d}-{self.interval:g}s"


def _ordered_cells(scenarios: tuple, reps: int, interval: float, rng: random.Random) -> list:
    scenario_order = list(scenarios)
    rng.shuffle(scenario_order)
    cells: list = []
    for scenario in scenario_order:
        for rep in range(1, reps + 1):
            arms = list(ARMS)
            rng.shuffle(arms)
            cells.extend((scenario, arm, rep, interval) for arm in arms)
    return cells


def build_matrix(seed: int = DEFAULT_SEED) -> dict:
    """Return the recorded full plan; the order is deterministic from the seed."""
    rng = random.Random(seed)
    fast = _ordered_cells(FAST_SCENARIOS, FAST_REPS, FAST_INTERVAL, rng)
    slow = _ordered_cells(SLOW_SCENARIOS, SLOW_REPS, SLOW_INTERVAL, rng)
    cells = [
        Cell(index=index, phase=phase, scenario=scenario, arm=arm, rep=rep, interval=interval)
        for index, (phase, (scenario, arm, rep, interval)) in enumerate(
            [("fast", item) for item in fast] + [("slow", item) for item in slow]
        )
    ]
    if len(cells) != FULL_CELLS:
        raise ValueError(f"full matrix must have {FULL_CELLS} cells")
    return {
        "seed": seed,
        "cells": cells,
        "counts": {"fast": FAST_CELLS, "slow": SLOW_CELLS, "total": FULL_CELLS},
        "arms": list(ARMS),
        "fast_scenarios": list(FAST_SCENARIOS),
        "slow_scenarios": list(SLOW_SCENARIOS),
        "cooldown_seconds": DEFAULT_COOLDOWN_SECONDS,
        "horizon_seconds": DEFAULT_HORIZON,
    }


def build_dry_run(seed: int = DEFAULT_SEED) -> dict:
    """Return the 8-cell live trial plan (B, C, D, H x 2 arms x 1 rep)."""
    rng = random.Random(seed)
    cells: list = []
    for scenario in DRY_SCENARIOS:
        arms = list(ARMS)
        rng.shuffle(arms)
        for arm in arms:
            cells.append(
                Cell(
                    index=len(cells),
                    phase="dry",
                    scenario=scenario,
                    arm=arm,
                    rep=DRY_REPS,
                    interval=FAST_INTERVAL,
                )
            )
    if len(cells) != 8:
        raise ValueError("dry run must have 8 cells")
    return {
        "seed": seed,
        "cells": cells,
        "counts": {"dry": 8, "total": 8},
        "arms": list(ARMS),
        "scenarios": list(DRY_SCENARIOS),
        "cooldown_seconds": DEFAULT_COOLDOWN_SECONDS,
        "horizon_seconds": DEFAULT_HORIZON,
    }


def build_dry_run_extended(seed: int = DEFAULT_SEED) -> dict:
    """Return the 8-cell dry run plus one G cell per arm."""
    plan = build_dry_run(seed)
    extra_rng = random.Random(seed + 1)
    for scenario in ("G",):
        arms = list(ARMS)
        extra_rng.shuffle(arms)
        for arm in arms:
            plan["cells"].append(
                Cell(
                    index=len(plan["cells"]),
                    phase="dry",
                    scenario=scenario,
                    arm=arm,
                    rep=DRY_REPS,
                    interval=FAST_INTERVAL,
                )
            )
    plan["counts"] = {"dry": len(plan["cells"]), "total": len(plan["cells"])}
    plan["scenarios"] = [*list(DRY_SCENARIOS), "G"]
    return plan


def plan_digest(plan: dict) -> str:
    payload = [cell.as_dict() for cell in plan["cells"]]
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def plan_json(plan: dict) -> dict:
    return {
        "seed": plan["seed"],
        "counts": plan["counts"],
        "arms": plan["arms"],
        "cooldown_seconds": plan["cooldown_seconds"],
        "horizon_seconds": plan["horizon_seconds"],
        "plan_sha256": plan_digest(plan),
        "cells": [cell.as_dict() for cell in plan["cells"]],
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", choices=("dry", "dry-extended", "full"), default="dry")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--confirm-single-stack", action="store_true")
    parser.add_argument("--confirm-full-batch", action="store_true")
    parser.add_argument("--batch-id")
    parser.add_argument("--namespace", default="invenio")
    parser.add_argument("--app", default="invenio-bootstrap")
    parser.add_argument("--argocd-namespace", default="argocd")
    parser.add_argument("--render-file")
    parser.add_argument("--source-revision")
    parser.add_argument("--render-sha256")
    parser.add_argument("--out", default="runs")
    parser.add_argument("--stack-repo", default="/Users/miapalovaara/invenio-rdm-gitops")
    parser.add_argument("--cooldown-seconds", type=float, default=DEFAULT_COOLDOWN_SECONDS)
    parser.add_argument("--horizon", type=float, default=DEFAULT_HORIZON)
    parser.add_argument("--baseline-timeout", type=float, default=180.0)
    parser.add_argument("--reset-timeout", type=float, default=180.0)
    parser.add_argument("--branch-prefix", default="exp/rollback-")
    parser.add_argument("--no-costs", action="store_true")
    args = parser.parse_args(argv)
    if args.plan == "full" and args.run and not args.confirm_full_batch:
        parser.error("a full 180-cell run requires --confirm-full-batch")
    if args.run and not (args.render_file and args.source_revision and args.render_sha256):
        parser.error("--run requires --render-file, --source-revision, and --render-sha256")
    if args.run and not args.live:
        parser.error("--run requires --live")
    if args.live and not args.confirm_single_stack:
        parser.error("--live requires --confirm-single-stack")
    if args.cooldown_seconds < 0 or args.horizon <= 0:
        parser.error("--cooldown-seconds must be >= 0 and --horizon positive")
    return args


def batch_exit_code(report: dict) -> int:
    return 0 if report.get("ok") else 1


def validate_plan_ids(batch_id: str, cells: list, run_id_for_cell: Any) -> list:
    ids = [run_id_for_cell(batch_id, cell) for cell in cells]
    if len(set(ids)) != len(ids):
        raise BatchError("planned run ids are not unique")
    return ids


def validate_new_batch(out: Path, rows_path: Path, manifest_path: Path) -> None:
    """Refuse an existing batch; there is no implicit resume or overwrite."""
    if out.exists() or rows_path.exists() or manifest_path.exists():
        raise BatchError(f"batch output already exists: {out}")


def _batch_id(args: argparse.Namespace, plan: dict) -> str:
    if args.batch_id:
        return args.batch_id
    return f"apples-{args.plan}-{plan['seed']}"


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        return _main(args)
    except BatchError as error:
        print(f"batch refused: {error}", file=sys.stderr)
        return 2


def _main(args: argparse.Namespace) -> int:
    if args.plan == "dry":
        plan = build_dry_run(args.seed)
    elif args.plan == "dry-extended":
        plan = build_dry_run_extended(args.seed)
    else:
        plan = build_matrix(args.seed)
    plan["plan_sha256"] = plan_digest(plan)
    batch_id = _batch_id(args, plan)
    if not args.run:
        print(json.dumps({"batch_id": batch_id, **plan_json(plan)}, indent=2, sort_keys=True))
        return 0
    from apples import runner  # local import keeps planning cluster-free

    out = Path(args.out) / batch_id
    rows_path = Path(str(out) + ".rows.jsonl")
    manifest_path = Path(str(out) + ".plan.json")
    validate_plan_ids(batch_id, plan["cells"], runner.run_id_for_cell)
    validate_new_batch(out, rows_path, manifest_path)
    out.mkdir(parents=True, exist_ok=False)
    manifest_path.write_text(
        json.dumps({"batch_id": batch_id, **plan_json(plan)}, indent=2, sort_keys=True) + "\n"
    )
    rows = []
    cooldowns = []
    seen_run_ids = set()
    started = time.monotonic()
    for position, cell in enumerate(plan["cells"]):
        row = runner.run_cell(
            cell,
            batch_id=batch_id,
            out=out,
            namespace=args.namespace,
            app=args.app,
            argocd_namespace=args.argocd_namespace,
            render_file=args.render_file,
            source_revision=args.source_revision,
            render_sha256=args.render_sha256,
            stack_repo=args.stack_repo,
            horizon=args.horizon,
            baseline_timeout=args.baseline_timeout,
            reset_timeout=args.reset_timeout,
            branch_prefix=args.branch_prefix,
            collect_costs=not args.no_costs,
        )
        if row["run_id"] in seen_run_ids:
            raise BatchError(f"duplicate run id {row['run_id']}")
        seen_run_ids.add(row["run_id"])
        rows.append(row)
        with rows_path.open("a") as handle:
            handle.write(json.dumps(row, sort_keys=True, default=str) + "\n")
        if position + 1 < len(plan["cells"]) and args.cooldown_seconds > 0:
            cooldown_started = time.monotonic()
            time.sleep(args.cooldown_seconds)
            cooldowns.append(
                {
                    "after_run_id": row["run_id"],
                    "next_run_id": runner.run_id_for_cell(batch_id, plan["cells"][position + 1]),
                    "requested_seconds": args.cooldown_seconds,
                    "elapsed_seconds": time.monotonic() - cooldown_started,
                }
            )
    report = runner.build_report(batch_id, plan, rows, cooldowns, out)
    (Path(str(out) + ".report.json")).write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n"
    )
    (Path(str(out) + ".report.md")).write_text(runner.report_markdown(report))
    print(
        json.dumps(
            {
                "batch_id": batch_id,
                "cells": len(rows),
                "rows": str(Path(str(out) + ".rows.jsonl")),
                "report": str(Path(str(out) + ".report.json")),
                "elapsed_seconds": time.monotonic() - started,
            },
            sort_keys=True,
        )
    )
    return batch_exit_code(report)


if __name__ == "__main__":
    sys.exit(main())
