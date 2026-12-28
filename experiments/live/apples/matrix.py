#!/usr/bin/env python3
"""Plan and run the locked 100-cell apples-to-apples matrix.

The full matrix is B--E at 10 reps per arm (80 cells), plus H and I at 5 reps
per arm (20 cells). The default execution plan is the 10-cell dry run:
B, C, D, H, I x 2 arms x 1 rep. The 180/260/three-arm plans are retired.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import random
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

CORE_SCENARIOS = tuple("BCDE")
ROLLBACK_SCENARIO = "H"
COVERAGE_SCENARIO = "I"
DRY_SCENARIOS = ("B", "C", "D", "H", "I")
ARMS = ("gitops", "imperative")
CORE_REPS = 10
EDGE_REPS = 5
CELL_INTERVAL = 1.0
DEFAULT_SEED = 20261203
DEFAULT_COOLDOWN_SECONDS = 60.0
DEFAULT_HORIZON = 300.0
CORE_CELLS = len(CORE_SCENARIOS) * len(ARMS) * CORE_REPS
EDGE_CELLS = 2 * len(ARMS) * EDGE_REPS
FULL_CELLS = CORE_CELLS + EDGE_CELLS
DRY_CELLS = len(DRY_SCENARIOS) * len(ARMS)


class BatchError(Exception):
    """A batch output or identity cannot be reused."""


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
        return f"{self.scenario}-{self.arm}-r{self.rep:02d}"


def _ordered_cells(scenarios: tuple, reps_for: Any, rng: random.Random) -> list:
    scenario_order = list(scenarios)
    rng.shuffle(scenario_order)
    cells: list = []
    for scenario in scenario_order:
        reps = reps_for(scenario)
        for rep in range(1, reps + 1):
            arms = list(ARMS)
            rng.shuffle(arms)
            cells.extend((scenario, arm, rep, CELL_INTERVAL) for arm in arms)
    return cells


def build_matrix(seed: int = DEFAULT_SEED, core_reps: int = CORE_REPS) -> dict:
    """Return the locked full matrix plan (default 100 cells at 10 core reps)."""
    rng = random.Random(seed)
    cells = _ordered_cells(
        (*CORE_SCENARIOS, ROLLBACK_SCENARIO, COVERAGE_SCENARIO),
        lambda scenario: core_reps if scenario in CORE_SCENARIOS else EDGE_REPS,
        rng,
    )
    planned = [
        Cell(
            index=index,
            phase="core" if scenario in CORE_SCENARIOS else "edge",
            scenario=scenario,
            arm=arm,
            rep=rep,
            interval=interval,
        )
        for index, (scenario, arm, rep, interval) in enumerate(cells)
    ]
    core_cells = len(CORE_SCENARIOS) * len(ARMS) * core_reps
    full_cells = core_cells + EDGE_CELLS
    if len(planned) != full_cells:
        raise ValueError(f"full matrix must have {full_cells} cells")
    return {
        "seed": seed,
        "cells": planned,
        "counts": {"core": core_cells, "edge": EDGE_CELLS, "total": full_cells},
        "core_reps": core_reps,
        "edge_reps": EDGE_REPS,
        "arms": list(ARMS),
        "scenarios": [*CORE_SCENARIOS, ROLLBACK_SCENARIO, COVERAGE_SCENARIO],
        "cooldown_seconds": DEFAULT_COOLDOWN_SECONDS,
        "horizon_seconds": DEFAULT_HORIZON,
    }


def build_edge_plan(seed: int = DEFAULT_SEED) -> dict:
    """Return the 20-cell paired edge-scenario plan (H and I x 2 arms x 5 reps)."""
    rng = random.Random(seed)
    scenarios = (ROLLBACK_SCENARIO, COVERAGE_SCENARIO)
    cells = _ordered_cells(scenarios, lambda _scenario: EDGE_REPS, rng)
    planned = [
        Cell(index=index, phase="edge", scenario=scenario, arm=arm, rep=rep, interval=interval)
        for index, (scenario, arm, rep, interval) in enumerate(cells)
    ]
    if len(planned) != EDGE_CELLS:
        raise ValueError(f"edge plan must have {EDGE_CELLS} cells")
    return {
        "seed": seed,
        "cells": planned,
        "counts": {"edge": EDGE_CELLS, "total": EDGE_CELLS},
        "edge_reps": EDGE_REPS,
        "arms": list(ARMS),
        "scenarios": list(scenarios),
        "cooldown_seconds": DEFAULT_COOLDOWN_SECONDS,
        "horizon_seconds": DEFAULT_HORIZON,
    }


def build_dry_run(seed: int = DEFAULT_SEED) -> dict:
    """Return the 10-cell live trial plan (B, C, D, H, I x 2 arms x 1 rep)."""
    rng = random.Random(seed)
    cells = _ordered_cells(DRY_SCENARIOS, lambda _scenario: 1, rng)
    planned = [
        Cell(index=index, phase="dry", scenario=scenario, arm=arm, rep=rep, interval=interval)
        for index, (scenario, arm, rep, interval) in enumerate(cells)
    ]
    if len(planned) != DRY_CELLS:
        raise ValueError(f"dry run must have {DRY_CELLS} cells")
    return {
        "seed": seed,
        "cells": planned,
        "counts": {"dry": DRY_CELLS, "total": DRY_CELLS},
        "arms": list(ARMS),
        "scenarios": list(DRY_SCENARIOS),
        "cooldown_seconds": DEFAULT_COOLDOWN_SECONDS,
        "horizon_seconds": DEFAULT_HORIZON,
    }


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
    parser.add_argument("--plan", choices=("dry", "edge", "full"), default="dry")
    parser.add_argument("--core-reps", type=int, default=CORE_REPS)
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
    parser.add_argument("--experiment-branch")
    parser.add_argument("--stack-repo", default="/Users/miapalovaara/invenio-rdm-gitops")
    parser.add_argument("--out", default="runs")
    parser.add_argument("--cooldown-seconds", type=float, default=DEFAULT_COOLDOWN_SECONDS)
    parser.add_argument("--horizon", type=float, default=DEFAULT_HORIZON)
    parser.add_argument("--baseline-timeout", type=float, default=180.0)
    parser.add_argument("--reset-timeout", type=float, default=180.0)
    parser.add_argument("--branch-prefix", default="exp/rollback-")
    parser.add_argument("--bad-image", default=None)
    parser.add_argument("--no-costs", action="store_true")
    args = parser.parse_args(argv)
    if args.plan == "full" and args.run and not args.confirm_full_batch:
        parser.error("a full 100-cell run requires --confirm-full-batch")
    if args.run and not (args.render_file and args.source_revision and args.render_sha256):
        parser.error("--run requires --render-file, --source-revision, and --render-sha256")
    if args.run and not args.live:
        parser.error("--run requires --live")
    if args.live and not args.confirm_single_stack:
        parser.error("--live requires --confirm-single-stack")
    if args.cooldown_seconds < 0 or args.horizon <= 0:
        parser.error("--cooldown-seconds must be >= 0 and --horizon positive")
    return args


def _batch_id(args: argparse.Namespace, plan: dict) -> str:
    if args.batch_id:
        return args.batch_id
    return f"apples-{args.plan}-{plan['seed']}"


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


def _prepare_experiment_branch(args: argparse.Namespace, batch_id: str) -> dict | None:
    """Point the Application at the no-hook experiment branch, if supplied."""
    if not args.experiment_branch:
        return None
    import model
    import transport

    from apples import gitops

    clock = model.Clock()
    kubectl = transport.Kubectl(clock)
    isolation = gitops.isolate_target_revision(kubectl, args.app, args.argocd_namespace, clock)
    evidence = {
        "branch": args.experiment_branch,
        "isolation": isolation,
        "isolation_commands": [isolation["command"].as_dict()]
        if isolation.get("command") is not None
        else [],
        "commands": [],
        "batch_id": batch_id,
        "restored": False,
    }
    try:
        commands = gitops.set_target_revision(
            kubectl, args.app, args.argocd_namespace, args.experiment_branch
        )
        evidence["commands"] = [command.as_dict() for command in commands]
        if not gitops.wait_for_revision(
            kubectl,
            args.app,
            args.argocd_namespace,
            args.source_revision or "",
            180.0,
            clock,
        ):
            raise BatchError("experiment branch did not become the Application revision")
    except Exception:
        with contextlib.suppress(Exception):
            gitops.set_target_revision(kubectl, args.app, args.argocd_namespace, "main")
        with contextlib.suppress(Exception):
            gitops.restore_target_revision_isolation(kubectl, args.argocd_namespace, isolation)
        raise
    return evidence


def _application_snapshot(
    kubectl: Any, app: str, argo_namespace: str, apps_name: str = "apps"
) -> dict:
    application = kubectl.get("Application", app, argo_namespace) or {}
    apps = kubectl.get("Application", apps_name, argo_namespace) or {}
    status = application.get("status") or {}
    sync = status.get("sync") or {}
    health = status.get("health") or {}
    return {
        "target_revision": ((application.get("spec") or {}).get("source") or {}).get(
            "targetRevision"
        ),
        "sync_revision": sync.get("revision"),
        "sync_status": sync.get("status"),
        "health": health.get("status"),
        "apps_ignore_differences": ((apps.get("spec") or {}).get("ignoreDifferences") or []),
    }


def _setup_hook_state(kubectl: Any, namespace: str) -> dict:
    job = kubectl.get("Job", "invenio-setup", namespace)
    if job is None:
        return {"present": False}
    status = job.get("status") or {}
    return {
        "present": True,
        "succeeded": status.get("succeeded"),
        "failed": status.get("failed"),
        "active": status.get("active"),
    }


def _restore_experiment_branch(args: argparse.Namespace, evidence: dict | None) -> dict:
    if not evidence:
        return {"branch": None, "restored": False}
    import model
    import transport

    from apples import frozen as frozen_module
    from apples import gitops

    clock = model.Clock()
    kubectl = transport.Kubectl(clock)
    restore = {
        "branch": evidence.get("branch"),
        "restored": False,
        "error": None,
    }
    try:
        restore["setup_hook_before"] = _setup_hook_state(kubectl, args.namespace)
        gitops.set_target_revision(kubectl, args.app, args.argocd_namespace, "main")
        repo = gitops.GitRepo(args.stack_repo, clock)
        if not gitops.wait_for_revision(
            kubectl,
            args.app,
            args.argocd_namespace,
            repo.head("main"),
            180.0,
            clock,
        ):
            raise BatchError("Application did not return to main")
        restore["setup_hook_clear"] = gitops.wait_for_operation_clear(
            kubectl, args.app, args.argocd_namespace, args.namespace, clock, 90
        )
        restore["setup_hook_after"] = _setup_hook_state(kubectl, args.namespace)
        try:
            render = frozen_module.load(
                args.render_file or "",
                args.render_sha256 or "",
                args.source_revision or "",
                args.namespace,
            )
            expected_label = frozen_module.label_value(render, frozen_module.COVERAGE_LABEL)
            deployment = kubectl.get("Deployment", "invenio-web", args.namespace) or {}
            labels = (deployment.get("metadata") or {}).get("labels") or {}
            restore["baseline_label_ok"] = (
                labels.get(frozen_module.COVERAGE_LABEL) == expected_label
            )
            restore["baseline_label"] = expected_label
        except Exception as error:
            restore["baseline_label_ok"] = False
            restore["baseline_label_error"] = f"{type(error).__name__}: {error}"
        restore.update(_application_snapshot(kubectl, args.app, args.argocd_namespace))
        hook_clear = restore.get("setup_hook_clear")
        hook_ok = isinstance(hook_clear, dict) and hook_clear.get("ok") is True
        snapshot_ok = (
            restore.get("target_revision") == "main"
            and restore.get("sync_status") == "Synced"
            and restore.get("health") == "Healthy"
        )
        restore["restored"] = bool(
            hook_ok and restore.get("baseline_label_ok") is True and snapshot_ok
        )
        if not restore["restored"] and restore["error"] is None:
            restore["error"] = "experiment restore postcondition failed"
    except Exception as error:
        restore["error"] = f"{type(error).__name__}: {error}"
    finally:
        if evidence.get("isolation") is not None:
            try:
                gitops.restore_target_revision_isolation(
                    kubectl, args.argocd_namespace, evidence["isolation"]
                )
                restore["isolation_restored"] = True
            except Exception as error:
                restore["isolation_restored"] = False
                restore["isolation_error"] = f"{type(error).__name__}: {error}"
    return restore


def _write_experiment_artifact(
    out: Path,
    batch_id: str,
    prepared: dict | None,
    restored: dict | None,
) -> None:
    artifact = {
        "batch_id": batch_id,
        "branch": (prepared or {}).get("branch"),
        "isolation_commands": (prepared or {}).get("isolation_commands", []),
        "target_revision_commands": (prepared or {}).get("commands", []),
        "prepared": prepared,
        "restored": restored,
    }
    Path(str(out) + ".experiment.json").write_text(
        json.dumps(artifact, indent=2, sort_keys=True, default=str) + "\n"
    )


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
    elif args.plan == "edge":
        plan = build_edge_plan(args.seed)
    else:
        plan = build_matrix(args.seed, core_reps=getattr(args, "core_reps", CORE_REPS))
    plan["cooldown_seconds"] = args.cooldown_seconds
    plan["horizon_seconds"] = args.horizon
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
    experiment = None
    restored_experiment = None
    exit_code = 1
    try:
        experiment = _prepare_experiment_branch(args, batch_id)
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
                experiment_branch=args.experiment_branch,
                bad_image_override=getattr(args, "bad_image", None),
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
                        "next_run_id": runner.run_id_for_cell(
                            batch_id, plan["cells"][position + 1]
                        ),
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
                    "rows": str(rows_path),
                    "report": str(Path(str(out) + ".report.json")),
                    "elapsed_seconds": time.monotonic() - started,
                },
                sort_keys=True,
            )
        )
        exit_code = batch_exit_code(report)
    finally:
        try:
            restored_experiment = _restore_experiment_branch(args, experiment)
        finally:
            _write_experiment_artifact(out, batch_id, experiment, restored_experiment)
    if experiment is not None and not (
        (restored_experiment or {}).get("restored") is True
        and (restored_experiment or {}).get("isolation_restored") is True
        and (restored_experiment or {}).get("baseline_label_ok") is True
    ):
        exit_code = 1
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
