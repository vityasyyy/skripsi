"""Execute one apples-to-apples cell and assemble its evidence."""

from __future__ import annotations

import contextlib
import hashlib
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import contract
import model
import sampling
import scenarios
import transport

from apples import audit, gitops
from apples import costs as costs_module
from apples import frozen as frozen_module
from apples import observer as observer_module
from apples.process import (
    LIVE_ROOT,
    CellFailure,
    Process,
    atomic_write_json,
    events,
    launch,
    point,
    safe_write,
    wait_for,
    wait_ready,
)
from apples.reporting import (
    TERMINAL_STATUSES,
    build_report,
    format_row,
    placeholder_frozen,
    report_markdown,
)

__all__ = [
    "LIVE_ROOT",
    "TERMINAL_STATUSES",
    "CellFailure",
    "Process",
    "branch_for_cell",
    "build_report",
    "classify_status",
    "effective_postcondition",
    "h_reference",
    "postcondition_status",
    "report_markdown",
    "reset_i_cell",
    "run_cell",
    "run_id_for_cell",
    "verify_coverage_label",
]

TYPE_STATUS = {
    "SafetyError": "safety_refusal",
    "ArmStateError": "arm_state_mismatch",
    "ArmRestoreError": "arm_restore_failure",
    "InjectionError": "invalid_injection",
    "InstrumentationError": "instrumentation_failure",
    "BaselineError": "baseline_failure",
    "FrozenError": "safety_refusal",
    "GitOpsError": "instrumentation_failure",
}


@dataclass
class _CellState:
    """Mutable evidence collected across phases of one cell execution."""

    run_id: str
    cell_dir: Path
    started: dict
    control_dir: Path
    status: str = "failure"
    stop_reason: str | None = None
    failure: str | None = None
    injection: dict | None = None
    injection_commands: list = field(default_factory=list)
    t0: dict | None = None
    t0_mono: float | None = None
    rollback_request: dict | None = None
    rollback_request_mono: float | None = None
    endpoints: dict | None = None
    apply_hashes: dict = field(default_factory=dict)
    checker_actions: list = field(default_factory=list)
    observer_process: dict | None = None
    checker_process: dict | None = None
    cost_summary: dict | None = None
    reset: dict | None = None
    arm_evidence: dict | None = None
    git_evidence: dict | None = None
    contract_value: frozen_module.Frozen | None = None
    observer: Process | None = None
    checker: Process | None = None
    observer_out: Path | None = None
    checker_out: Path | None = None
    arm_controller: scenarios.ArmController | None = None
    target_isolation: dict | None = None
    repo: gitops.GitRepo | None = None
    release: gitops.Release | None = None
    cost_collector: costs_module.CostCollector | None = None
    postcondition: dict | None = None
    restore_error: str | None = None
    audit_evidence: dict = field(default_factory=dict)
    controller_times_captured: dict | None = None
    coverage: dict | None = None
    i_reset_ok: bool = True
    i_reset_evidence: dict | None = None
    rollback_times: dict | None = None


def _status_from_exception(error: Exception) -> str:
    return TYPE_STATUS.get(type(error).__name__, "failure")


def verify_coverage_label(
    kubectl: transport.Kubectl,
    contract_value: frozen_module.Frozen,
    namespace: str,
    app: str,
    argo_namespace: str,
) -> dict:
    """Verify the I label is present, non-selector, and managed by ArgoCD."""
    key = frozen_module.COVERAGE_LABEL
    expected = frozen_module.label_value(contract_value, key)
    deployment = kubectl.get("Deployment", model.WEB_DEPLOYMENT, namespace) or {}
    selector = ((deployment.get("spec") or {}).get("selector") or {}).get("matchLabels") or {}
    if key in selector:
        raise CellFailure("safety_refusal", f"{key} is a selector label")
    labels = (deployment.get("metadata") or {}).get("labels") or {}
    if expected is None or labels.get(key) != expected:
        raise CellFailure("baseline_failure", f"{key} coverage label is not at baseline")
    application = kubectl.get("Application", app, argo_namespace) or {}
    sync = (application.get("status") or {}).get("sync") or {}
    if sync.get("revision") != contract_value.source_revision or sync.get("status") != "Synced":
        raise CellFailure("baseline_failure", "ArgoCD is not synced at the experiment render")
    return {
        "ok": True,
        "label": key,
        "expected": expected,
        "selector": False,
        "argo_revision": sync.get("revision"),
    }


def _scenario_resource(contract_value: frozen_module.Frozen, scenario: str) -> str:
    if scenario in ("B", "D", "E", "H", "I"):
        return "Deployment/" + model.WEB_DEPLOYMENT
    if scenario == "C":
        return "ConfigMap/" + contract_value.configmap_name
    if scenario == "F":
        return "Service/" + model.WEB_SERVICE
    if scenario == "G":
        return "SealedSecret/" + model.SEALED_SECRET
    raise CellFailure("safety_refusal", f"unknown scenario {scenario!r}")


def effective_postcondition(postcondition: dict | None, i_reset_ok: bool) -> dict | None:
    if not i_reset_ok:
        return {"verified": False, "error": "coverage label reset failed"}
    return postcondition


def classify_status(
    detection_status: str,
    scenario: str,
    recovery_status: str,
    rollback_status: str | None,
) -> tuple[str, str]:
    """Map raw endpoint status to the cell status, keeping a detection miss distinct."""
    if detection_status != "observed":
        return "detection_missed", "detection_missed"
    if scenario == "H":
        return (
            ("observed", "rollback")
            if rollback_status == "confirmed"
            else ("right_censored", "timeout")
        )
    return (
        ("observed", "recovery")
        if recovery_status == "confirmed"
        else ("right_censored", "timeout")
    )


def run_id_for_cell(batch_id: str, cell: Any) -> str:
    """Return a cell identity; the interval separates fast and slow cells."""
    return f"{batch_id}-{cell.scenario}-{cell.arm}-r{cell.rep:02d}-{cell.interval:g}s"


def branch_for_cell(branch_prefix: str, batch_id: str, cell: Any) -> str:
    """Return a cell-unique rollback branch name."""
    return f"{branch_prefix}{batch_id}-{cell.scenario}-r{cell.rep:02d}-{cell.interval:g}s"


def _release_tag(batch_id: str) -> str:
    return "rollback-" + hashlib.sha256(batch_id.encode()).hexdigest()[:8]


def _bad_image(
    contract_value: frozen_module.Frozen, batch_id: str, bad_image_override: str | None = None
) -> str:
    if bad_image_override:
        return bad_image_override
    image = frozen_module.image_from_declaration(contract_value)
    repository, _, digest = image.partition("@")
    if ":" in repository.rsplit("/", 1)[-1]:
        repository = repository.rsplit(":", 1)[0]
    reference = repository + ":" + _release_tag(batch_id)
    return reference + ("@" + digest if digest else "")


def h_reference(
    contract_value: frozen_module.Frozen, batch_id: str, bad_image_override: str | None = None
) -> dict:
    good = frozen_module.image_from_declaration(contract_value)
    bad = _bad_image(contract_value, batch_id, bad_image_override)
    good_digest = good.split("@", 1)[1] if "@" in good else None
    bad_digest = bad.split("@", 1)[1] if "@" in bad else None
    same = bad_digest is not None and bad_digest == good_digest
    return {
        "kind": (
            "image-reference rollback (same digest)"
            if same
            else "image-digest rollback (distinct digest)"
        ),
        "good_image": good,
        "bad_image": bad,
        "good_digest": good_digest,
        "bad_digest": bad_digest,
        "digest": bad_digest or good_digest,
        "bad_image_equals_good": same,
    }


def _baseline(
    kubectl: transport.Kubectl,
    contract_value: frozen_module.Frozen,
    namespace: str,
    app: str,
    argo_namespace: str,
    arm: str,
    timeout: float,
    interval: float,
    clock: model.Clock,
) -> Any:
    snapshotter = sampling.Snapshotter(
        kubectl,
        namespace,
        contract_value.contract.quarantine_namespace,
        clock,
        configmap_name=contract_value.configmap_name,
        argo_namespace=argo_namespace,
        app=app,
    )
    baseline = scenarios.stabilize_baseline(
        snapshotter,
        kubectl,
        "gitops" if arm == "gitops" else "imperative",
        timeout,
        interval,
        clock,
        app=app,
    )
    diffs = contract.field_diffs(contract_value.contract, baseline)
    if diffs:
        first = diffs[0]
        raise CellFailure(
            "baseline_failure",
            "live baseline differs from frozen declaration at "
            f"{first['resource']} {first.get('path')}",
        )
    expected_label = frozen_module.label_value(contract_value, frozen_module.COVERAGE_LABEL)
    deployment = baseline.resources.get("Deployment/" + model.WEB_DEPLOYMENT) or {}
    labels = ((deployment.get("manifest") or {}).get("metadata") or {}).get("labels") or {}
    if labels.get(frozen_module.COVERAGE_LABEL) != expected_label:
        raise CellFailure(
            "baseline_failure",
            "live baseline coverage label differs from the frozen declaration",
        )
    return baseline


def _postcondition(
    kubectl: transport.Kubectl,
    contract_value: frozen_module.Frozen,
    namespace: str,
    app: str,
    argo_namespace: str,
    arm: str,
    timeout: float,
    interval: float,
    clock: model.Clock,
) -> dict:
    snapshotter = sampling.Snapshotter(
        kubectl,
        namespace,
        contract_value.contract.quarantine_namespace,
        clock,
        configmap_name=contract_value.configmap_name,
        argo_namespace=argo_namespace,
        app=app,
    )
    deadline = clock.now().mono + timeout
    previous = False
    while True:
        observation = snapshotter.capture()
        observation.pods = kubectl.pods(namespace)
        ok = (
            contract.score(contract_value.contract, observation) == 100
            and not observation.extra_resources
            and bool(observation.pods)
            and all(
                pod.get("phase") == "Running" and pod.get("ready") is True
                for pod in observation.pods
            )
        )
        if arm == "gitops":
            for name in (model.APP_OF_APPS, app):
                state = observation.argo.get(name) or {}
                ok = ok and state.get("sync") == "Synced" and state.get("health") == "Healthy"
        last = {"at": point(clock), "ok": ok}
        if ok and previous:
            return {"verified": True, **last}
        previous = ok
        if clock.now().mono >= deadline:
            return {
                "verified": False,
                "reason": "deadline",
                "error": "two consecutive postcondition reads did not match",
                **last,
            }
        time.sleep(min(interval, max(0.0, deadline - clock.now().mono)))


def _live_image(kubectl: transport.Kubectl, namespace: str) -> str | None:
    current = kubectl.get("Deployment", model.WEB_DEPLOYMENT, namespace)
    containers = (
        (((current or {}).get("spec") or {}).get("template") or {}).get("spec") or {}
    ).get("containers") or []
    found = next((item for item in containers if item.get("name") == "web"), None)
    return found.get("image") if found else None


def _wait_bad_image(
    kubectl: transport.Kubectl,
    namespace: str,
    image: str,
    timeout: float,
    sleep: Any = time.sleep,
) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if _live_image(kubectl, namespace) == image:
            return True
        sleep(0.5)
    return False


def _observer_detected(event_list: list, t0: float) -> bool:
    endpoints = observer_module.derive_endpoints(event_list, t0, t0 + 10_000)
    return endpoints["detection"]["status"] == "observed"


def _capture_gitops_times(
    kubectl: transport.Kubectl,
    app: str,
    argo_namespace: str,
    t0: dict | None,
    timeout: float = 5.0,
) -> dict:
    deadline = time.monotonic() + timeout
    last = {"t_s": None, "t_a": None}
    while time.monotonic() < deadline:
        application = kubectl.get("Application", app, argo_namespace) or {}
        last = audit.argocd_times(application, t0.get("utc") if t0 else None)
        if last.get("t_s") is not None:
            return last
        time.sleep(0.25)
    return last


def reset_i_cell(
    kubectl: transport.Kubectl,
    contract_value: frozen_module.Frozen,
    namespace: str,
) -> dict:
    """Reset the I label and verify it; always returns evidence."""
    try:
        expected_label = frozen_module.label_value(contract_value, frozen_module.COVERAGE_LABEL)
        command = scenarios.reset_i(kubectl, contract_value.contract, expected_label)
        deployment = kubectl.get("Deployment", model.WEB_DEPLOYMENT, namespace) or {}
        labels = (deployment.get("metadata") or {}).get("labels") or {}
        ok = bool(command.ok and labels.get(frozen_module.COVERAGE_LABEL) == expected_label)
        return {"ok": ok, "command": command.as_dict(), "expected": expected_label}
    except Exception as error:
        return {"ok": False, "error": f"{type(error).__name__}: {error}"}


def postcondition_status(status: str, postcondition: dict | None) -> str:
    if (
        postcondition is not None
        and not postcondition.get("verified")
        and status in ("observed", "right_censored")
    ):
        return "reset_failure"
    return status


def _prepare_cell(
    state: _CellState,
    cell: Any,
    kubectl: transport.Kubectl,
    clock: model.Clock,
    *,
    namespace: str,
    app: str,
    argocd_namespace: str,
    render_file: str,
    source_revision: str,
    render_sha256: str,
    baseline_timeout: float,
    experiment_branch: str | None,
) -> frozen_module.Frozen:
    contract_value = frozen_module.load(render_file, render_sha256, source_revision, namespace)
    state.contract_value = contract_value
    transport.validate_namespace(namespace)
    transport.verify_one_stack(transport.Kubectl(clock), namespace, app, argocd_namespace)
    if experiment_branch is not None:
        application = kubectl.get("Application", app, argocd_namespace) or {}
        revision = ((application.get("status") or {}).get("sync") or {}).get("revision")
        if revision != contract_value.source_revision:
            raise CellFailure(
                "safety_refusal",
                "Application does not point at the experiment render revision",
            )
    state.arm_controller = scenarios.ArmController(
        kubectl, app=app, argo_namespace=argocd_namespace
    )
    state.arm_evidence = state.arm_controller.activate(cell.arm).as_dict()
    safe_write(
        state.cell_dir / "setup-cleanup.json",
        gitops.wait_for_clean_setup(kubectl, namespace, clock, 60),
    )
    if cell.scenario == "G":
        safe_write(
            state.cell_dir / "g-cleanup.json",
            scenarios.cleanup_g_annotation(kubectl, namespace).as_dict(),
        )
    if cell.scenario == "H" and cell.arm == "gitops":
        state.target_isolation = gitops.isolate_target_revision(
            kubectl, app, argocd_namespace, clock
        )
        state.arm_evidence["target_isolation"] = {
            key: value for key, value in state.target_isolation.items() if key != "command"
        }
    _baseline(
        kubectl,
        contract_value,
        namespace,
        app,
        argocd_namespace,
        cell.arm,
        baseline_timeout,
        cell.interval,
        clock,
    )
    safe_write(state.cell_dir / "baseline.json", {"matched": True, "at": point(clock)})
    state.control_dir.mkdir(exist_ok=True)
    for name in ("armed.json", "release.json", "stop", "rollback.json"):
        with contextlib.suppress(FileNotFoundError):
            (state.control_dir / name).unlink()
    return contract_value


def _start_workers(
    state: _CellState,
    cell: Any,
    kubectl: transport.Kubectl,
    clock: model.Clock,
    *,
    namespace: str,
    render_file: str,
    render_sha256: str,
    source_revision: str,
    horizon: float,
    collect_costs: bool,
) -> None:
    state.observer_out = state.cell_dir / "observer.jsonl"
    with contextlib.suppress(FileNotFoundError):
        Path(str(state.observer_out) + ".stop").unlink()
    common_args = [
        "--namespace",
        namespace,
        "--render-file",
        render_file,
        "--render-sha256",
        render_sha256,
        "--source-revision",
        source_revision,
        "--interval",
        str(cell.interval),
        "--horizon",
        str(horizon + 120),
    ]
    state.observer = launch(
        "observer",
        "apples.observer",
        [
            *common_args,
            "--out",
            str(state.observer_out),
            "--include-label",
            frozen_module.COVERAGE_LABEL,
        ],
        state.observer_out,
        clock,
    )
    state.observer_process = {
        "pid": state.observer.pid,
        "ppid": os.getpid(),
        "ready": wait_ready(state.observer),
    }
    if cell.arm == "imperative":
        state.checker_out = state.cell_dir / "checker.jsonl"
        state.checker = launch(
            "checker",
            "apples.checker",
            [
                *common_args,
                "--control-dir",
                str(state.control_dir),
                "--out",
                str(state.checker_out),
            ],
            state.checker_out,
            clock,
        )
        state.checker_process = {
            "pid": state.checker.pid,
            "ppid": os.getpid(),
            "ready": wait_ready(state.checker),
        }
    if collect_costs:
        state.cost_collector = costs_module.CostCollector(
            costs_module.Prometheus(kubectl),
            state.checker.pid if state.checker is not None else None,
        )
        state.cost_collector.mark_start()


def _execute_injection(
    state: _CellState,
    cell: Any,
    contract_value: frozen_module.Frozen,
    kubectl: transport.Kubectl,
    clock: model.Clock,
    *,
    batch_id: str,
    namespace: str,
    app: str,
    argocd_namespace: str,
    stack_repo: str,
    branch_prefix: str,
    experiment_branch: str | None,
    bad_image_override: str | None = None,
) -> None:
    assert state.observer_out is not None
    if cell.scenario == "H":
        bad_image = _bad_image(contract_value, batch_id, bad_image_override)
        if cell.arm == "imperative":
            atomic_write_json(state.control_dir / "armed.json", {"at": point(clock)})
            state.t0 = point(clock)
            state.t0_mono = state.t0["mono"]
            atomic_write_json(state.control_dir / "release.json", {"image": bad_image})
            if not _wait_bad_image(kubectl, namespace, bad_image, 120):
                raise CellFailure("invalid_injection", "bad release image was not observed")
            wait_for(
                lambda: _observer_detected(events(state.observer_out), state.t0_mono or 0.0), 20
            )
            state.rollback_request = point(clock)
            state.rollback_request_mono = state.rollback_request["mono"]
            with contextlib.suppress(FileNotFoundError):
                (state.control_dir / "release.json").unlink()
            atomic_write_json(state.control_dir / "rollback.json", state.rollback_request)
            state.injection = {
                "kind": "release",
                "bad_image": bad_image,
                "release_request": state.t0,
                "rollback_request": state.rollback_request,
            }
            return
        state.repo = gitops.GitRepo(stack_repo, clock)
        branch = branch_for_cell(branch_prefix, batch_id, cell)
        state.t0 = point(clock)
        state.t0_mono = state.t0["mono"]
        state.release = gitops.create_release(
            state.repo,
            branch,
            bad_image,
            kubectl,
            app,
            argocd_namespace,
            contract_value.source_revision,
            experiment_branch or "main",
        )
        gitops.verify_branch_render(state.repo, branch, contract_value, bad_image)
        state.git_evidence = state.release.as_dict()
        state.injection = {
            "kind": "release",
            "bad_image": bad_image,
            "branch": branch,
            "release_request": state.t0,
        }
        if not _wait_bad_image(kubectl, namespace, bad_image, 240):
            raise CellFailure("invalid_injection", "Argo did not sync the bad release")
        wait_for(lambda: _observer_detected(events(state.observer_out), state.t0_mono or 0.0), 30)
        if state.controller_times_captured is None:
            application = transport.Kubectl(clock).get("Application", app, argocd_namespace) or {}
            candidate = audit.argocd_times(application, state.t0.get("utc"))
            if candidate.get("t_s") is not None:
                state.controller_times_captured = candidate
        state.injection["hook_recovery"] = gitops.wait_for_operation_clear(
            kubectl, app, argocd_namespace, namespace, clock, 240
        )
        state.rollback_request = point(clock)
        state.rollback_request_mono = state.rollback_request["mono"]
        gitops.rollback_release(state.repo, state.release)
        state.git_evidence = state.release.as_dict()
        state.injection["rollback_request"] = state.rollback_request
        return

    if cell.scenario == "I":
        safe_write(
            state.cell_dir / "i-preflight.json",
            verify_coverage_label(kubectl, contract_value, namespace, app, argocd_namespace),
        )
    injection_value = (
        scenarios.inject_i(kubectl, contract_value.contract, state.run_id, clock)
        if cell.scenario == "I"
        else scenarios.inject(kubectl, contract_value.contract, cell.scenario, state.run_id, clock)
    )
    state.injection = injection_value.as_dict()
    state.injection_commands = [command.as_dict() for command in injection_value.commands]
    state.t0 = {"mono": injection_value.started.mono, "utc": injection_value.started.utc}
    state.t0_mono = state.t0["mono"]
    if cell.arm == "imperative":
        atomic_write_json(state.control_dir / "armed.json", {"at": point(clock)})


def _await_endpoints(
    state: _CellState,
    cell: Any,
    kubectl: transport.Kubectl,
    clock: model.Clock,
    *,
    app: str,
    argocd_namespace: str,
    horizon: float,
) -> None:
    if state.t0_mono is None:
        raise CellFailure("invalid_injection", "cell has no injection start")
    assert state.observer_out is not None
    deadline = state.t0_mono + horizon
    while clock.now().mono < deadline:
        if state.observer is not None and not state.observer.alive():
            raise CellFailure("instrumentation_failure", "observer exited early")
        if state.checker is not None and not state.checker.alive():
            raise CellFailure("instrumentation_failure", "checker exited early")
        state.endpoints = observer_module.derive_endpoints(
            events(state.observer_out), state.t0_mono, deadline, state.rollback_request_mono
        )
        done = (
            state.endpoints["rollback"]["status"] == "confirmed"
            if cell.scenario == "H"
            else state.endpoints["recovery"]["status"] == "confirmed"
        )
        if done:
            break
        if cell.arm == "gitops" and state.controller_times_captured is None:
            application = kubectl.get("Application", app, argocd_namespace) or {}
            candidate = audit.argocd_times(application, state.t0.get("utc") if state.t0 else None)
            if candidate.get("t_s") is not None:
                state.controller_times_captured = candidate
        time.sleep(0.25)
    state.endpoints = observer_module.derive_endpoints(
        events(state.observer_out), state.t0_mono, deadline, state.rollback_request_mono
    )
    state.status, state.stop_reason = classify_status(
        state.endpoints["detection"]["status"],
        cell.scenario,
        state.endpoints["recovery"]["status"],
        (state.endpoints.get("rollback") or {}).get("status"),
    )
    if cell.scenario == "I":
        covered = state.endpoints["recovery"]["status"] == "confirmed"
        state.coverage = {
            "applicable": True,
            "success": covered,
            "seconds": (
                state.endpoints["recovery"].get("first_mono") - state.t0_mono
                if covered and state.t0_mono is not None
                else None
            ),
            "primary_timing": False,
        }
    if cell.arm == "gitops" and state.controller_times_captured is None:
        application = transport.Kubectl(clock).get("Application", app, argocd_namespace) or {}
        candidate = audit.argocd_times(application, state.t0.get("utc") if state.t0 else None)
        if candidate.get("t_s") is not None:
            state.controller_times_captured = candidate


def _collect_audit(
    state: _CellState,
    cell: Any,
    clock: model.Clock,
    *,
    batch_id: str,
    app: str,
    argocd_namespace: str,
    bad_image_override: str | None = None,
) -> None:
    if state.contract_value is not None and state.contract_value.apply_manifests:
        affected = _scenario_resource(state.contract_value, cell.scenario)
        if cell.scenario == "H":
            state.apply_hashes = {
                "good": frozen_module.manifest_sha256(state.contract_value.manifest(affected)),
                "bad": frozen_module.manifest_sha256(
                    frozen_module.apply_manifest(
                        state.contract_value,
                        affected,
                        _bad_image(state.contract_value, batch_id, bad_image_override),
                    )
                ),
            }
        else:
            state.apply_hashes = {
                affected: frozen_module.manifest_sha256(state.contract_value.manifest(affected))
            }
    if cell.scenario == "H" and state.rollback_request is not None:
        if cell.arm == "imperative":
            state.rollback_times = audit.checker_times(
                events(state.checker_out) if state.checker_out is not None else [],
                state.t0_mono or 0.0,
                state.rollback_request_mono,
            )
        else:
            application = transport.Kubectl(clock).get("Application", app, argocd_namespace) or {}
            state.rollback_times = audit.argocd_times(
                application, state.rollback_request.get("utc")
            )
    try:
        if state.contract_value is None or state.observer_out is None:
            return
        observer_events = events(state.observer_out)
        contract_ids = {item["id"] for item in state.contract_value.contract.resources}
        endpoints_value = state.endpoints or {}
        resource_id = _scenario_resource(state.contract_value, cell.scenario)
        endpoint = (
            endpoints_value.get("rollback") or {}
            if cell.scenario == "H"
            else endpoints_value.get("recovery") or {}
        )
        expected_manifest = audit.expected_hash_for(state.apply_hashes, resource_id)
        if cell.arm == "imperative":
            controller_times = audit.checker_times(
                events(state.checker_out) if state.checker_out is not None else [],
                state.t0_mono or 0.0,
            )
        elif state.controller_times_captured is not None:
            controller_times = state.controller_times_captured
        else:
            application = transport.Kubectl(clock).get("Application", app, argocd_namespace) or {}
            controller_times = audit.argocd_times(
                application, state.t0.get("utc") if state.t0 else None
            )
        state.audit_evidence = {
            "observer": audit.observer_integrity(observer_events, contract_ids),
            "detection": audit.detection_audit(
                observer_events, endpoints_value.get("detection") or {}
            ),
            "checker": audit.checker_audit(
                state.checker_actions,
                state.apply_hashes,
                [resource_id],
                [state.apply_hashes.get("bad"), state.apply_hashes.get("good")]
                if cell.scenario == "H"
                else [expected_manifest],
            ),
            "observed_manifest_sha256": audit.observed_manifest_hash(
                observer_events, endpoint, resource_id
            ),
            "expected_manifest_sha256": expected_manifest,
            "expected_observed_manifest_sha256": frozen_module.observed_manifest_sha256(
                state.contract_value, resource_id
            ),
            "t_s": controller_times.get("t_s"),
            "t_a": controller_times.get("t_a"),
        }
        if cell.scenario == "H" and state.rollback_times is not None:
            state.audit_evidence["release_t_s"] = controller_times.get("t_s")
            state.audit_evidence["release_t_a"] = controller_times.get("t_a")
            state.audit_evidence["t_s"] = state.rollback_times.get("t_s")
            state.audit_evidence["t_a"] = state.rollback_times.get("t_a")
    except Exception as error:
        state.audit_evidence = {"ok": False, "error": f"{type(error).__name__}: {error}"}


def _teardown_and_reset(
    state: _CellState,
    cell: Any,
    clock: model.Clock,
    *,
    namespace: str,
    app: str,
    argocd_namespace: str,
    stack_repo: str,
    reset_timeout: float,
    experiment_branch: str | None,
) -> None:
    if cell.scenario == "I" and state.contract_value is not None:
        state.i_reset_evidence = reset_i_cell(
            transport.Kubectl(clock), state.contract_value, namespace
        )
        state.i_reset_ok = bool(state.i_reset_evidence.get("ok"))
        safe_write(state.cell_dir / "i-reset.json", state.i_reset_evidence)
    if cell.arm == "gitops":
        try:
            kubectl = transport.Kubectl(clock)
            hook_recovery = gitops.wait_for_operation_clear(
                kubectl, app, argocd_namespace, namespace, clock, 60
            )
            if cell.scenario == "H" and state.contract_value is not None:
                if state.repo is None:
                    state.repo = gitops.GitRepo(stack_repo, clock)
                if state.release is not None:
                    target_revision = experiment_branch or "main"
                    expected_revision = (
                        state.contract_value.source_revision
                        if experiment_branch is not None
                        else state.repo.head("main")
                    )
                    gitops.restore_target(
                        state.release,
                        kubectl,
                        app,
                        argocd_namespace,
                        namespace,
                        target_revision,
                        expected_revision,
                        180,
                        clock,
                    )
                    state.git_evidence = state.release.as_dict()
                    hook_recovery = gitops.wait_for_operation_clear(
                        kubectl, app, argocd_namespace, namespace, clock, 180
                    )
            if state.arm_evidence is not None:
                state.arm_evidence["hook_recovery"] = hook_recovery
        except Exception as error:
            state.restore_error = str(error)
        finally:
            if state.target_isolation is not None:
                try:
                    gitops.restore_target_revision_isolation(
                        transport.Kubectl(clock), argocd_namespace, state.target_isolation
                    )
                except Exception as error:
                    state.restore_error = state.restore_error or str(error)
    elif state.arm_controller is not None:
        try:
            if state.arm_controller.original:
                state.arm_controller.restore()
        except Exception as error:
            state.restore_error = str(error)

    if state.contract_value is not None and state.status in ("observed", "right_censored"):
        try:
            kubectl = transport.Kubectl(clock)
            gitops.wait_for_operation_clear(kubectl, app, argocd_namespace, namespace, clock, 60)
            gitops.wait_for_clean_setup(kubectl, namespace, clock, 60)
            if cell.scenario == "G":
                safe_write(
                    state.cell_dir / "g-cleanup.json",
                    scenarios.cleanup_g_annotation(kubectl, namespace).as_dict(),
                )
            state.postcondition = effective_postcondition(
                _postcondition(
                    kubectl,
                    state.contract_value,
                    namespace,
                    app,
                    argocd_namespace,
                    cell.arm,
                    reset_timeout,
                    cell.interval,
                    clock,
                ),
                state.i_reset_ok,
            )
            state.reset = state.postcondition
        except Exception as error:
            state.postcondition = {"verified": False, "error": f"{type(error).__name__}: {error}"}
            state.reset = state.postcondition


def run_cell(
    cell: Any,
    *,
    batch_id: str,
    out: Path,
    namespace: str,
    app: str,
    argocd_namespace: str,
    render_file: str,
    source_revision: str,
    render_sha256: str,
    stack_repo: str,
    horizon: float,
    baseline_timeout: float,
    reset_timeout: float,
    branch_prefix: str,
    collect_costs: bool = True,
    experiment_branch: str | None = None,
    bad_image_override: str | None = None,
) -> dict:
    """Run one cell and return its row, preserving evidence on every failure."""
    clock = model.Clock()
    run_id = run_id_for_cell(batch_id, cell)
    cell_dir = out / run_id
    cell_dir.mkdir(parents=True, exist_ok=True)
    state = _CellState(
        run_id=run_id,
        cell_dir=cell_dir,
        started=point(clock),
        control_dir=cell_dir / "control",
    )
    kubectl = transport.Kubectl(clock)

    try:
        contract_value = _prepare_cell(
            state,
            cell,
            kubectl,
            clock,
            namespace=namespace,
            app=app,
            argocd_namespace=argocd_namespace,
            render_file=render_file,
            source_revision=source_revision,
            render_sha256=render_sha256,
            baseline_timeout=baseline_timeout,
            experiment_branch=experiment_branch,
        )
        _start_workers(
            state,
            cell,
            kubectl,
            clock,
            namespace=namespace,
            render_file=render_file,
            render_sha256=render_sha256,
            source_revision=source_revision,
            horizon=horizon,
            collect_costs=collect_costs,
        )
        _execute_injection(
            state,
            cell,
            contract_value,
            kubectl,
            clock,
            batch_id=batch_id,
            namespace=namespace,
            app=app,
            argocd_namespace=argocd_namespace,
            stack_repo=stack_repo,
            branch_prefix=branch_prefix,
            experiment_branch=experiment_branch,
            bad_image_override=bad_image_override,
        )
        _await_endpoints(
            state,
            cell,
            kubectl,
            clock,
            app=app,
            argocd_namespace=argocd_namespace,
            horizon=horizon,
        )
    except CellFailure as error:
        state.status, state.stop_reason, state.failure = error.status, "failure", str(error)
    except model.HarnessError as error:
        state.status = _status_from_exception(error)
        state.stop_reason = "failure"
        state.failure = str(error)
        attachment = getattr(error, "injection", None)
        if attachment is not None:
            state.injection = attachment.as_dict()
            state.injection_commands = [command.as_dict() for command in attachment.commands]
    except gitops.GitOpsError as error:
        state.status, state.stop_reason, state.failure = (
            "instrumentation_failure",
            "failure",
            str(error),
        )
    except frozen_module.FrozenError as error:
        state.status, state.stop_reason, state.failure = "safety_refusal", "failure", str(error)
    except Exception as error:
        state.status = "failure"
        state.stop_reason = "failure"
        state.failure = f"{type(error).__name__}: {error}"
    finally:
        if state.cost_collector is not None:
            try:
                state.cost_collector.mark_end()
                state.cost_summary = state.cost_collector.summary(
                    clock.now().mono - (state.t0_mono or clock.now().mono)
                )
            except Exception as error:
                state.cost_summary = {"status": "failed", "error": str(error)}
        if state.checker is not None:
            state.checker_process = state.checker_process or {}
            state.checker_process.update(state.checker.stop(state.control_dir / "stop"))
            state.checker_actions = [
                item for item in events(state.checker.out) if item.get("type") == "apply"
            ]
        if state.observer is not None:
            state.observer_process = state.observer_process or {}
            state.observer_process.update(
                state.observer.stop(Path(str(state.observer_out) + ".stop"))
            )
        _collect_audit(
            state,
            cell,
            clock,
            batch_id=batch_id,
            app=app,
            argocd_namespace=argocd_namespace,
            bad_image_override=bad_image_override,
        )
        _teardown_and_reset(
            state,
            cell,
            clock,
            namespace=namespace,
            app=app,
            argocd_namespace=argocd_namespace,
            stack_repo=stack_repo,
            reset_timeout=reset_timeout,
            experiment_branch=experiment_branch,
        )
        if state.restore_error:
            state.status, state.failure = "arm_restore_failure", state.restore_error
        else:
            state.status = postcondition_status(state.status, state.postcondition)
        if cell.arm == "gitops" and not (state.audit_evidence or {}).get("t_s"):
            times = _capture_gitops_times(
                transport.Kubectl(clock), app, argocd_namespace, state.t0, 5.0
            )
            if times.get("t_s") is not None:
                state.audit_evidence["t_s"] = times["t_s"]
                state.audit_evidence["t_a"] = times["t_a"]
        evidence_paths = sorted(str(path) for path in cell_dir.glob("*") if path.is_file())
        secret_scan = frozen_module.scan_for_secrets(
            [*evidence_paths, str(cell_dir / "observer.jsonl"), str(cell_dir / "checker.jsonl")]
        )
        extra = (
            {
                "coverage": state.coverage,
                "i_reset": state.i_reset_evidence,
                "h_reference": (
                    h_reference(state.contract_value, batch_id, bad_image_override)
                    if cell.scenario == "H" and state.contract_value is not None
                    else None
                ),
            }
            if state.coverage is not None
            or state.i_reset_evidence is not None
            or cell.scenario == "H"
            else None
        )
        row = format_row(
            run_id=run_id,
            batch_id=batch_id,
            cell=cell,
            namespace=namespace,
            app=app,
            contract_value=state.contract_value
            or placeholder_frozen(render_sha256, source_revision, namespace),
            started=state.started,
            ended=point(clock),
            status=state.status if state.status in TERMINAL_STATUSES else "failure",
            stop_reason=state.stop_reason,
            injection=state.injection,
            t0=state.t0,
            endpoints=state.endpoints,
            rollback_request=state.rollback_request,
            corrector="argocd" if cell.arm == "gitops" else "imperative",
            apply_hashes=state.apply_hashes,
            checker_actions=state.checker_actions,
            injection_commands=state.injection_commands,
            observer_process=state.observer_process,
            checker_process=state.checker_process,
            costs=state.cost_summary,
            reset=state.reset,
            arm=state.arm_evidence,
            git=state.git_evidence,
            failure=state.failure,
            secret_scan=secret_scan,
            audit_evidence=state.audit_evidence,
            extra=extra,
        )
        safe_write(cell_dir / "row.json", row)
        safe_write(cell_dir / "costs.json", state.cost_summary)
        safe_write(cell_dir / "report.json", row)
    return row
