"""Execute one apples-to-apples cell and assemble its evidence."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import contract
import model
import sampling
import scenarios
import transport

from apples import audit, gitops
from apples import costs as costs_module
from apples import frozen as frozen_module
from apples import observer as observer_module

LIVE_ROOT = Path(__file__).resolve().parents[1]
TERMINAL_STATUSES = {
    "observed",
    "right_censored",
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


class CellFailure(Exception):
    """A cell failure that maps to one row status."""

    def __init__(self, status: str, message: str, evidence: dict | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.evidence = evidence or {}


@dataclass
class Process:
    name: str
    process: subprocess.Popen
    pid: int
    out: Path
    pid_file: Path
    stderr: Any
    started_mono: float

    def alive(self) -> bool:
        return self.process.poll() is None

    def stop(self, stop_file: Path | None = None) -> dict:
        if stop_file is not None:
            with contextlib.suppress(OSError):
                stop_file.write_text("stop\n")
        try:
            self.process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=5)
        stderr = ""
        with contextlib.suppress(OSError, ValueError):
            stderr = (self.process.stderr.read() if self.process.stderr else "") or ""
        summary = _last_event(self.out, "stop")
        return {
            "name": self.name,
            "pid": self.pid,
            "ppid": os.getpid(),
            "returncode": self.process.returncode,
            "stderr": stderr[-2000:],
            "summary": summary,
        }


def _parse_line(line: str) -> dict | None:
    line = line.strip()
    if not line:
        return None
    try:
        payload = json.loads(line)
    except ValueError:
        return None
    return payload if isinstance(payload, dict) else None


def _last_event(path: Path, event_type: str) -> dict | None:
    if not path.exists():
        return None
    found = None
    try:
        with path.open() as handle:
            for raw_line in handle:
                payload = _parse_line(raw_line)
                if payload is not None and payload.get("type") == event_type:
                    found = payload
    except OSError:
        return None
    return found


def _events(path: Path) -> list:
    events: list = []
    if not path.exists():
        return events
    try:
        with path.open() as handle:
            for raw_line in handle:
                payload = _parse_line(raw_line)
                if payload is not None:
                    events.append(payload)
    except OSError:
        return events
    return events


def _wait_for(predicate: Any, timeout: float, sleep: float = 0.2) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(sleep)
    return False


def _wait_ready(process: Process, timeout: float = 15.0) -> dict:
    def ready() -> bool:
        return _last_event(process.out, "ready") is not None

    if not _wait_for(ready, timeout):
        summary = process.stop()
        raise CellFailure(
            "instrumentation_failure",
            f"{process.name} did not become ready",
            {"process": summary},
        )
    return _last_event(process.out, "ready") or {}


def _launch(
    name: str,
    module: str,
    argv: list,
    out: Path,
    clock: model.Clock,
) -> Process:
    pid_file = out.with_suffix(".pid")
    with contextlib.suppress(FileNotFoundError):
        pid_file.unlink()
    command = [sys.executable, "-m", module, *argv, "--pid-file", str(pid_file)]
    process = subprocess.Popen(
        command,
        cwd=str(LIVE_ROOT),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and not pid_file.exists():
        if process.poll() is not None:
            break
        time.sleep(0.02)
    pid = process.pid
    if pid_file.exists():
        try:
            pid = int(pid_file.read_text().strip())
        except ValueError:
            pid = process.pid
    return Process(
        name=name,
        process=process,
        pid=pid,
        out=out,
        pid_file=pid_file,
        stderr=process.stderr,
        started_mono=clock.now().mono,
    )


def _point(clock: model.Clock) -> dict:
    value = clock.now()
    return {"mono": value.mono, "utc": value.utc}


def _relative(value: float | None, t0: float | None) -> float | None:
    if value is None or t0 is None:
        return None
    return value - t0


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True, default=str) + "\n")


def _atomic_write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w") as handle:
        handle.write(json.dumps(payload, indent=2, sort_keys=True, default=str) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def _safe_write(path: Path, payload: object) -> None:
    with contextlib.suppress(OSError):
        _write_json(path, payload)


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
    if scenario in ("B", "D", "E"):
        return "Deployment/" + model.WEB_DEPLOYMENT
    if scenario == "C":
        return "ConfigMap/" + contract_value.configmap_name
    if scenario == "F":
        return "Service/" + model.WEB_SERVICE
    if scenario == "G":
        return "SealedSecret/" + model.SEALED_SECRET
    if scenario in ("H", "I"):
        return "Deployment/" + model.WEB_DEPLOYMENT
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
) -> tuple:
    """Map raw endpoint status to the cell status, keeping a detection miss distinct."""
    if detection_status != "observed":
        return "detection_missed", "detection_missed"
    if scenario == "H":
        if rollback_status != "confirmed":
            return "right_censored", "timeout"
        return "observed", "rollback"
    if recovery_status != "confirmed":
        return "right_censored", "timeout"
    return "observed", "recovery"


def run_id_for_cell(batch_id: str, cell: Any) -> str:
    """Return a cell identity; the interval separates fast and slow cells."""
    return f"{batch_id}-{cell.scenario}-{cell.arm}-r{cell.rep:02d}-{cell.interval:g}s"


def branch_for_cell(branch_prefix: str, batch_id: str, cell: Any) -> str:
    """Return a cell-unique rollback branch name."""
    return f"{branch_prefix}{batch_id}-{cell.scenario}-r{cell.rep:02d}-{cell.interval:g}s"


def _release_tag(batch_id: str) -> str:
    return "rollback-" + hashlib.sha256(batch_id.encode()).hexdigest()[:8]


def h_reference(contract_value: frozen_module.Frozen, batch_id: str) -> dict:
    good = frozen_module.image_from_declaration(contract_value)
    bad = _bad_image(contract_value, batch_id)
    good_digest = good.split("@", 1)[1] if "@" in good else None
    bad_digest = bad.split("@", 1)[1] if "@" in bad else None
    return {
        "kind": "image-reference rollback (same digest)",
        "good_image": good,
        "bad_image": bad,
        "digest": bad_digest or good_digest,
        "bad_image_equals_good": bad_digest is not None and bad_digest == good_digest,
    }


def _bad_image(contract_value: frozen_module.Frozen, batch_id: str) -> str:
    image = frozen_module.image_from_declaration(contract_value)
    repository, _, digest = image.partition("@")
    if ":" in repository.rsplit("/", 1)[-1]:
        repository = repository.rsplit(":", 1)[0]
    reference = repository + ":" + _release_tag(batch_id)
    return reference + ("@" + digest if digest else "")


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
    last = None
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
        last = {"at": _point(clock), "ok": ok}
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


def _observer_detected(events: list, t0: float) -> bool:
    endpoints = observer_module.derive_endpoints(events, t0, t0 + 10_000)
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


def _format_row(
    *,
    run_id: str,
    batch_id: str,
    cell: Any,
    namespace: str,
    app: str,
    contract_value: frozen_module.Frozen,
    started: dict,
    ended: dict,
    status: str,
    stop_reason: str | None,
    injection: dict | None,
    t0: dict | None,
    endpoints: dict | None,
    rollback_request: dict | None,
    corrector: str,
    apply_hashes: dict,
    checker_actions: list,
    injection_commands: list,
    observer_process: dict | None,
    checker_process: dict | None,
    costs: dict | None,
    reset: dict | None,
    arm: dict | None,
    git: dict | None,
    failure: str | None,
    secret_scan: dict,
    audit_evidence: dict | None = None,
    extra: dict | None = None,
) -> dict:
    t0_mono = t0["mono"] if t0 else None
    detection = (endpoints or {}).get("detection") or {}
    recovery = (endpoints or {}).get("recovery") or {}
    rollback = (endpoints or {}).get("rollback") or {}
    if cell.scenario == "H":
        recovery = {"status": "not_applicable"}
    detection_seconds = _relative(detection.get("mono"), t0_mono)
    recovery_seconds = _relative(recovery.get("first_mono"), t0_mono)
    recovery_confirm_seconds = _relative(recovery.get("confirmed_mono"), t0_mono)
    rollback_seconds = (
        _relative(rollback.get("first_mono"), rollback_request["mono"])
        if rollback_request and rollback.get("first_mono") is not None
        else None
    )
    rollback_confirm_seconds = (
        _relative(rollback.get("confirmed_mono"), rollback_request["mono"])
        if rollback_request and rollback.get("confirmed_mono") is not None
        else None
    )
    audit_evidence = audit_evidence or {}
    checker_evidence = audit_evidence.get("checker") or {}
    observer_evidence = audit_evidence.get("observer") or {}
    detection_evidence = audit_evidence.get("detection") or {}
    observed_manifest = audit_evidence.get("observed_manifest_sha256")
    expected_manifest = audit_evidence.get("expected_manifest_sha256")
    expected_observed_manifest = audit_evidence.get("expected_observed_manifest_sha256")
    observed_manifest_matches = bool(
        observed_manifest
        and expected_observed_manifest
        and observed_manifest == expected_observed_manifest
    )
    separate = bool(
        observer_process
        and (checker_process is None or observer_process.get("pid") != checker_process.get("pid"))
    )
    row = {
        "schema_version": "apples-v1",
        "run_id": run_id,
        "batch_id": batch_id,
        "cell_index": cell.index,
        "phase": cell.phase,
        "arm": cell.arm,
        "scenario": cell.scenario,
        "rep": cell.rep,
        "interval_seconds": cell.interval,
        "namespace": namespace,
        "app": app,
        "source_revision": contract_value.source_revision,
        "render_sha256": contract_value.render_sha256,
        "baseline_sha256": contract_value.contract.baseline_sha256,
        "started": started,
        "ended": ended,
        "status": status,
        "stop_reason": stop_reason,
        "error": failure,
        "injection": injection,
        "t0": t0,
        "detection": detection,
        "detection_status": detection.get("status", "not_observed"),
        "detection_source": "observer" if detection.get("status") == "observed" else None,
        "detection_seconds": detection_seconds,
        "recovery": recovery,
        "recovery_status": recovery.get("status", "not_observed"),
        "recovery_seconds": recovery_seconds,
        "recovery_confirm_seconds": recovery_confirm_seconds,
        "rollback_request": rollback_request,
        "rollback": rollback,
        "rollback_seconds": rollback_seconds,
        "rollback_confirm_seconds": rollback_confirm_seconds,
        "corrector": corrector,
        "apply_mode": "full-manifest" if corrector == "imperative" else "argocd-sync",
        "apply_manifest_sha256": apply_hashes,
        "checker_actions": checker_actions,
        "injection_commands": injection_commands,
        "observer": observer_process,
        "checker": checker_process,
        "costs": costs,
        "reset": reset,
        "arm_evidence": arm,
        "git": git,
        "secret_scan": secret_scan,
        "audit": audit_evidence,
        "t_s": audit_evidence.get("t_s"),
        "t_a": audit_evidence.get("t_a"),
        "release_t_s": audit_evidence.get("release_t_s"),
        "release_t_a": audit_evidence.get("release_t_a"),
        "observed_manifest_sha256": observed_manifest,
        "expected_manifest_sha256": expected_manifest,
        "expected_observed_manifest_sha256": expected_observed_manifest,
        "checker_audit": checker_evidence,
        "observer_audit": observer_evidence,
        "detection_audit": detection_evidence,
        "fairness": {
            "detection_from_observer_only": bool(detection_evidence.get("ok"))
            and bool(observer_evidence.get("ok")),
            "observer_reads_argo": int(observer_evidence.get("argo_fields", 0)) > 0,
            "full_manifest_apply": bool(checker_evidence.get("ok"))
            if corrector == "imperative"
            else observed_manifest_matches,
            "no_targeted_patch": bool(checker_evidence.get("ok"))
            if corrector == "imperative"
            else observed_manifest_matches,
            "separate_processes": separate,
            "observed_manifest_matches": observed_manifest_matches,
        },
    }
    if extra:
        row.update(extra)
    return row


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
) -> dict:
    """Run one cell and return its row, preserving evidence on every failure."""
    clock = model.Clock()
    run_id = run_id_for_cell(batch_id, cell)
    cell_dir = out / run_id
    cell_dir.mkdir(parents=True, exist_ok=True)
    started = _point(clock)
    status = "failure"
    stop_reason = None
    failure: str | None = None
    injection: dict | None = None
    injection_commands: list = []
    t0: dict | None = None
    rollback_request: dict | None = None
    endpoints: dict | None = None
    apply_hashes: dict = {}
    checker_actions: list = []
    observer_process: dict | None = None
    checker_process: dict | None = None
    cost_summary: dict | None = None
    reset: dict | None = None
    arm_evidence: dict | None = None
    git_evidence: dict | None = None
    secret_scan: dict = {"ok": True, "hits": [], "scanned": []}
    contract_value: frozen_module.Frozen | None = None
    observer: Process | None = None
    checker: Process | None = None
    arm_controller: scenarios.ArmController | None = None
    target_isolation: dict | None = None
    repo: gitops.GitRepo | None = None
    release: gitops.Release | None = None
    cost_collector: costs_module.CostCollector | None = None
    t0_mono: float | None = None
    rollback_request_mono: float | None = None
    postcondition: dict | None = None
    restore_error: str | None = None
    observer_out: Path | None = None
    checker_out: Path | None = None
    audit_evidence: dict = {}
    controller_times_captured: dict | None = None
    coverage: dict | None = None
    i_reset_ok = True
    i_injected = False
    i_reset_evidence: dict | None = None
    rollback_times: dict | None = None

    try:
        contract_value = frozen_module.load(render_file, render_sha256, source_revision, namespace)
        transport.validate_namespace(namespace)
        transport.verify_one_stack(transport.Kubectl(clock), namespace, app, argocd_namespace)
        kubectl = transport.Kubectl(clock)
        if experiment_branch is not None:
            application = kubectl.get("Application", app, argocd_namespace) or {}
            revision = ((application.get("status") or {}).get("sync") or {}).get("revision")
            if revision != contract_value.source_revision:
                raise CellFailure(
                    "safety_refusal",
                    "Application does not point at the experiment render revision",
                )
        arm_controller = scenarios.ArmController(kubectl, app=app, argo_namespace=argocd_namespace)
        arm_evidence = arm_controller.activate(cell.arm).as_dict()
        setup_cleanup = gitops.wait_for_clean_setup(kubectl, namespace, clock, 60)
        _safe_write(cell_dir / "setup-cleanup.json", setup_cleanup)
        if cell.scenario == "G":
            _safe_write(
                cell_dir / "g-cleanup.json",
                scenarios.cleanup_g_annotation(kubectl, namespace).as_dict(),
            )
        if cell.scenario == "H" and cell.arm == "gitops":
            target_isolation = gitops.isolate_target_revision(kubectl, app, argocd_namespace, clock)
            arm_evidence["target_isolation"] = {
                key: value for key, value in target_isolation.items() if key != "command"
            }
        baseline_arm = cell.arm
        _baseline(
            kubectl,
            contract_value,
            namespace,
            app,
            argocd_namespace,
            baseline_arm,
            baseline_timeout,
            cell.interval,
            clock,
        )
        _safe_write(cell_dir / "baseline.json", {"matched": True, "at": _point(clock)})
        control_dir = cell_dir / "control"
        control_dir.mkdir(exist_ok=True)
        for name in ("armed.json", "release.json", "stop", "rollback.json"):
            with contextlib.suppress(FileNotFoundError):
                (control_dir / name).unlink()

        observer_out = cell_dir / "observer.jsonl"
        with contextlib.suppress(FileNotFoundError):
            Path(str(observer_out) + ".stop").unlink()
        observer = _launch(
            "observer",
            "apples.observer",
            [
                "--namespace",
                namespace,
                "--render-file",
                render_file,
                "--render-sha256",
                render_sha256,
                "--source-revision",
                source_revision,
                "--out",
                str(observer_out),
                "--interval",
                str(cell.interval),
                "--horizon",
                str(horizon + 120),
                "--include-label",
                frozen_module.COVERAGE_LABEL,
            ],
            observer_out,
            clock,
        )
        observer_ready = _wait_ready(observer)
        observer_process = {
            "pid": observer.pid,
            "ppid": os.getpid(),
            "ready": observer_ready,
        }

        if cell.arm == "imperative":
            checker_out = cell_dir / "checker.jsonl"
            checker = _launch(
                "checker",
                "apples.checker",
                [
                    "--namespace",
                    namespace,
                    "--render-file",
                    render_file,
                    "--render-sha256",
                    render_sha256,
                    "--source-revision",
                    source_revision,
                    "--control-dir",
                    str(control_dir),
                    "--out",
                    str(checker_out),
                    "--interval",
                    str(cell.interval),
                    "--horizon",
                    str(horizon + 120),
                ],
                checker_out,
                clock,
            )
            checker_ready = _wait_ready(checker)
            checker_process = {
                "pid": checker.pid,
                "ppid": os.getpid(),
                "ready": checker_ready,
            }

        if collect_costs:
            cost_collector = costs_module.CostCollector(
                costs_module.Prometheus(kubectl),
                checker.pid if checker is not None else None,
            )
            cost_collector.mark_start()

        if cell.scenario == "H":
            bad_image = _bad_image(contract_value, batch_id)
            if cell.arm == "imperative":
                _atomic_write_json(control_dir / "armed.json", {"at": _point(clock)})
                t0 = _point(clock)
                t0_mono = t0["mono"]
                _atomic_write_json(control_dir / "release.json", {"image": bad_image})
                if not _wait_bad_image(kubectl, namespace, bad_image, 120):
                    raise CellFailure("invalid_injection", "bad release image was not observed")
                _wait_for(lambda: _observer_detected(_events(observer_out), t0_mono), 20)
                rollback_request = _point(clock)
                rollback_request_mono = rollback_request["mono"]
                with contextlib.suppress(FileNotFoundError):
                    (control_dir / "release.json").unlink()
                _atomic_write_json(control_dir / "rollback.json", rollback_request)
                injection = {
                    "kind": "release",
                    "bad_image": bad_image,
                    "release_request": t0,
                    "rollback_request": rollback_request,
                }
            else:
                repo = gitops.GitRepo(stack_repo, clock)
                branch = branch_for_cell(branch_prefix, batch_id, cell)
                t0 = _point(clock)
                t0_mono = t0["mono"]
                release = gitops.create_release(
                    repo,
                    branch,
                    bad_image,
                    kubectl,
                    app,
                    argocd_namespace,
                    contract_value.source_revision,
                    experiment_branch or "main",
                )
                gitops.verify_branch_render(repo, branch, contract_value, bad_image)
                git_evidence = release.as_dict()
                injection = {
                    "kind": "release",
                    "bad_image": bad_image,
                    "branch": branch,
                    "release_request": t0,
                }
                if not _wait_bad_image(kubectl, namespace, bad_image, 240):
                    raise CellFailure("invalid_injection", "Argo did not sync the bad release")
                _wait_for(lambda: _observer_detected(_events(observer_out), t0_mono), 30)
                if controller_times_captured is None:
                    application = (
                        transport.Kubectl(clock).get("Application", app, argocd_namespace) or {}
                    )
                    candidate = audit.argocd_times(application, t0.get("utc") if t0 else None)
                    if candidate.get("t_s") is not None:
                        controller_times_captured = candidate
                hook_recovery = gitops.wait_for_operation_clear(
                    kubectl, app, argocd_namespace, namespace, clock, 240
                )
                injection["hook_recovery"] = hook_recovery
                rollback_request = _point(clock)
                rollback_request_mono = rollback_request["mono"]
                gitops.rollback_release(repo, release)
                git_evidence = release.as_dict()
                injection["rollback_request"] = rollback_request
        else:
            if cell.scenario == "I":
                _safe_write(
                    cell_dir / "i-preflight.json",
                    verify_coverage_label(
                        kubectl, contract_value, namespace, app, argocd_namespace
                    ),
                )
            injection_value = (
                scenarios.inject_i(kubectl, contract_value.contract, run_id, clock)
                if cell.scenario == "I"
                else scenarios.inject(
                    kubectl, contract_value.contract, cell.scenario, run_id, clock
                )
            )
            injection = injection_value.as_dict()
            if cell.scenario == "I" and injection_value.accepted:
                i_injected = True
            injection_commands = [command.as_dict() for command in injection_value.commands]
            t0 = {
                "mono": injection_value.started.mono,
                "utc": injection_value.started.utc,
            }
            t0_mono = t0["mono"]
            if cell.arm == "imperative":
                _atomic_write_json(control_dir / "armed.json", {"at": _point(clock)})

        if t0_mono is None:
            raise CellFailure("invalid_injection", "cell has no injection start")
        deadline = t0_mono + horizon
        while clock.now().mono < deadline:
            if observer is not None and not observer.alive():
                raise CellFailure("instrumentation_failure", "observer exited early")
            if checker is not None and not checker.alive():
                raise CellFailure("instrumentation_failure", "checker exited early")
            events = _events(observer_out)
            endpoints = observer_module.derive_endpoints(
                events, t0_mono, deadline, rollback_request_mono
            )
            done = (
                endpoints["rollback"]["status"] == "confirmed"
                if cell.scenario == "H"
                else endpoints["recovery"]["status"] == "confirmed"
            )
            if done:
                break
            if cell.arm == "gitops" and controller_times_captured is None:
                application = kubectl.get("Application", app, argocd_namespace) or {}
                candidate = audit.argocd_times(application, t0.get("utc") if t0 else None)
                if candidate.get("t_s") is not None:
                    controller_times_captured = candidate
            time.sleep(0.25)
        events = _events(observer_out)
        endpoints = observer_module.derive_endpoints(
            events, t0_mono, deadline, rollback_request_mono
        )
        status, stop_reason = classify_status(
            endpoints["detection"]["status"],
            cell.scenario,
            endpoints["recovery"]["status"],
            (endpoints.get("rollback") or {}).get("status"),
        )
        if cell.scenario == "I":
            covered = endpoints["recovery"]["status"] == "confirmed"
            coverage = {
                "applicable": True,
                "success": covered,
                "seconds": (
                    endpoints["recovery"].get("first_mono") - t0_mono
                    if covered and t0_mono is not None
                    else None
                ),
                "primary_timing": False,
            }
        if cell.arm == "gitops" and controller_times_captured is None:
            application = transport.Kubectl(clock).get("Application", app, argocd_namespace) or {}
            candidate = audit.argocd_times(application, t0.get("utc") if t0 else None)
            if candidate.get("t_s") is not None:
                controller_times_captured = candidate
    except CellFailure as error:
        status = error.status
        stop_reason = "failure"
        failure = str(error)
    except model.HarnessError as error:
        status = _status_from_exception(error)
        stop_reason = "failure"
        failure = str(error)
        attachment = getattr(error, "injection", None)
        if attachment is not None:
            injection = attachment.as_dict()
            injection_commands = [command.as_dict() for command in attachment.commands]
    except gitops.GitOpsError as error:
        status = "instrumentation_failure"
        stop_reason = "failure"
        failure = str(error)
    except frozen_module.FrozenError as error:
        status = "safety_refusal"
        stop_reason = "failure"
        failure = str(error)
    except Exception as error:
        status = "failure"
        stop_reason = "failure"
        failure = f"{type(error).__name__}: {error}"
    finally:
        if cost_collector is not None:
            try:
                cost_collector.mark_end()
                cost_summary = cost_collector.summary(
                    clock.now().mono - (t0_mono or clock.now().mono)
                )
            except Exception as error:
                cost_summary = {"status": "failed", "error": str(error)}
        if checker is not None:
            checker_process = checker_process or {}
            summary = checker.stop(control_dir / "stop")
            checker_process.update(summary)
            checker_actions = [item for item in _events(checker.out) if item.get("type") == "apply"]
        if observer is not None:
            observer_process = observer_process or {}
            summary = observer.stop(Path(str(observer_out) + ".stop"))
            observer_process.update(summary)
        if contract_value is not None and contract_value.apply_manifests:
            affected = _scenario_resource(contract_value, cell.scenario)
            if cell.scenario == "H":
                apply_hashes = {
                    "good": frozen_module.manifest_sha256(contract_value.manifest(affected)),
                    "bad": frozen_module.manifest_sha256(
                        frozen_module.apply_manifest(
                            contract_value, affected, _bad_image(contract_value, batch_id)
                        )
                    ),
                }
            else:
                apply_hashes = frozen_module.manifest_sha256(contract_value.manifest(affected))
                apply_hashes = {affected: apply_hashes}
        if cell.scenario == "H" and rollback_request is not None:
            if cell.arm == "imperative":
                rollback_times = audit.checker_times(
                    _events(checker_out) if checker_out is not None else [],
                    t0_mono or 0.0,
                    rollback_request_mono,
                )
            else:
                application = (
                    transport.Kubectl(clock).get("Application", app, argocd_namespace) or {}
                )
                rollback_times = audit.argocd_times(application, rollback_request.get("utc"))
        try:
            if contract_value is not None and observer_out is not None:
                observer_events = _events(observer_out)
                contract_ids = {item["id"] for item in contract_value.contract.resources}
                observer_evidence = audit.observer_integrity(observer_events, contract_ids)
                endpoints_value = endpoints or {}
                detection_evidence = audit.detection_audit(
                    observer_events, endpoints_value.get("detection") or {}
                )
                resource_id = _scenario_resource(contract_value, cell.scenario)
                endpoint = (
                    endpoints_value.get("rollback") or {}
                    if cell.scenario == "H"
                    else endpoints_value.get("recovery") or {}
                )
                observed_manifest = audit.observed_manifest_hash(
                    observer_events, endpoint, resource_id
                )
                expected_manifest = audit.expected_hash_for(apply_hashes, resource_id)
                expected_observed_manifest = frozen_module.observed_manifest_sha256(
                    contract_value, resource_id
                )
                checker_evidence = audit.checker_audit(
                    checker_actions,
                    apply_hashes,
                    [resource_id],
                    (
                        [apply_hashes.get("bad"), apply_hashes.get("good")]
                        if cell.scenario == "H"
                        else [expected_manifest]
                    ),
                )
                if cell.arm == "imperative":
                    controller_times = audit.checker_times(
                        _events(checker_out) if checker_out is not None else [],
                        t0_mono or 0.0,
                    )
                elif controller_times_captured is not None:
                    controller_times = controller_times_captured
                else:
                    application = (
                        transport.Kubectl(clock).get("Application", app, argocd_namespace) or {}
                    )
                    controller_times = audit.argocd_times(
                        application, t0.get("utc") if t0 else None
                    )
                audit_evidence = {
                    "observer": observer_evidence,
                    "detection": detection_evidence,
                    "checker": checker_evidence,
                    "observed_manifest_sha256": observed_manifest,
                    "expected_manifest_sha256": expected_manifest,
                    "expected_observed_manifest_sha256": expected_observed_manifest,
                    "t_s": controller_times.get("t_s"),
                    "t_a": controller_times.get("t_a"),
                }
                if cell.scenario == "H" and rollback_times is not None:
                    audit_evidence["release_t_s"] = controller_times.get("t_s")
                    audit_evidence["release_t_a"] = controller_times.get("t_a")
                    audit_evidence["t_s"] = rollback_times.get("t_s")
                    audit_evidence["t_a"] = rollback_times.get("t_a")
        except Exception as error:
            audit_evidence = {
                "ok": False,
                "error": f"{type(error).__name__}: {error}",
            }
        if cell.scenario == "I" and i_injected and contract_value is not None:
            try:
                kubectl = transport.Kubectl(clock)
                expected_label = frozen_module.label_value(
                    contract_value, frozen_module.COVERAGE_LABEL
                )
                command = scenarios.reset_i(kubectl, contract_value.contract, expected_label)
                reset_deployment = kubectl.get("Deployment", model.WEB_DEPLOYMENT, namespace) or {}
                reset_labels = (reset_deployment.get("metadata") or {}).get("labels") or {}
                i_reset_ok = bool(
                    command.ok and reset_labels.get(frozen_module.COVERAGE_LABEL) == expected_label
                )
                i_reset_evidence = {
                    "ok": i_reset_ok,
                    "command": command.as_dict(),
                    "expected": expected_label,
                }
                _safe_write(cell_dir / "i-reset.json", i_reset_evidence)
            except Exception as error:
                i_reset_ok = False
                i_reset_evidence = {"ok": False, "error": f"{type(error).__name__}: {error}"}
                _safe_write(cell_dir / "i-reset.json", i_reset_evidence)
        if cell.arm == "gitops":
            try:
                kubectl = transport.Kubectl(clock)
                hook_recovery = gitops.wait_for_operation_clear(
                    kubectl, app, argocd_namespace, namespace, clock, 60
                )
                if cell.scenario == "H" and contract_value is not None:
                    if repo is None:
                        repo = gitops.GitRepo(stack_repo, clock)
                    if release is not None:
                        target_revision = experiment_branch or "main"
                        expected_revision = (
                            contract_value.source_revision
                            if experiment_branch is not None
                            else repo.head("main")
                        )
                        gitops.restore_target(
                            release,
                            kubectl,
                            app,
                            argocd_namespace,
                            namespace,
                            target_revision,
                            expected_revision,
                            180,
                            clock,
                        )
                        git_evidence = release.as_dict()
                        hook_recovery = gitops.wait_for_operation_clear(
                            kubectl, app, argocd_namespace, namespace, clock, 180
                        )
                if arm_evidence is not None:
                    arm_evidence["hook_recovery"] = hook_recovery
            except Exception as error:
                restore_error = str(error)
            finally:
                if target_isolation is not None:
                    try:
                        gitops.restore_target_revision_isolation(
                            transport.Kubectl(clock), argocd_namespace, target_isolation
                        )
                    except Exception as error:
                        restore_error = restore_error or str(error)
        elif arm_controller is not None:
            try:
                if arm_controller.original:
                    arm_controller.restore()
            except Exception as error:
                restore_error = str(error)
        if contract_value is not None and status in ("observed", "right_censored"):
            try:
                kubectl = transport.Kubectl(clock)
                gitops.wait_for_operation_clear(
                    kubectl, app, argocd_namespace, namespace, clock, 60
                )
                gitops.wait_for_clean_setup(kubectl, namespace, clock, 60)
                if cell.scenario == "G":
                    _safe_write(
                        cell_dir / "g-cleanup.json",
                        scenarios.cleanup_g_annotation(kubectl, namespace).as_dict(),
                    )
                postcondition = _postcondition(
                    kubectl,
                    contract_value,
                    namespace,
                    app,
                    argocd_namespace,
                    cell.arm,
                    reset_timeout,
                    cell.interval,
                    clock,
                )
                postcondition = effective_postcondition(postcondition, i_reset_ok)
                reset = postcondition
            except Exception as error:
                postcondition = {"verified": False, "error": f"{type(error).__name__}: {error}"}
                reset = postcondition
        if restore_error:
            status = "arm_restore_failure"
            failure = restore_error
        elif (
            postcondition is not None
            and not postcondition.get("verified")
            and status in ("observed", "right_censored")
        ):
            status = "reset_failure"
        if cell.arm == "gitops" and not (audit_evidence or {}).get("t_s"):
            times = _capture_gitops_times(transport.Kubectl(clock), app, argocd_namespace, t0, 5.0)
            if times.get("t_s") is not None:
                audit_evidence["t_s"] = times["t_s"]
                audit_evidence["t_a"] = times["t_a"]
        ended = _point(clock)
        evidence_paths = sorted(str(path) for path in cell_dir.glob("*") if path.is_file())
        secret_scan = frozen_module.scan_for_secrets(
            [*evidence_paths, str(cell_dir / "observer.jsonl"), str(cell_dir / "checker.jsonl")]
        )
        row = _format_row(
            run_id=run_id,
            batch_id=batch_id,
            cell=cell,
            namespace=namespace,
            app=app,
            contract_value=contract_value
            or _placeholder(render_sha256, source_revision, namespace),
            started=started,
            ended=ended,
            status=status if status in TERMINAL_STATUSES else "failure",
            stop_reason=stop_reason,
            injection=injection,
            t0=t0,
            endpoints=endpoints,
            rollback_request=rollback_request,
            corrector="argocd" if cell.arm == "gitops" else "imperative",
            apply_hashes=apply_hashes,
            checker_actions=checker_actions,
            injection_commands=injection_commands,
            observer_process=observer_process,
            checker_process=checker_process,
            costs=cost_summary,
            reset=reset,
            arm=arm_evidence,
            git=git_evidence,
            failure=failure,
            secret_scan=secret_scan,
            audit_evidence=audit_evidence,
            extra={
                "coverage": coverage,
                "i_reset": i_reset_evidence,
                "h_reference": (
                    h_reference(contract_value, batch_id)
                    if cell.scenario == "H" and contract_value is not None
                    else None
                ),
            }
            if coverage is not None or i_reset_evidence is not None or cell.scenario == "H"
            else None,
        )
        _safe_write(cell_dir / "row.json", row)
        _safe_write(cell_dir / "costs.json", cost_summary)
        _safe_write(cell_dir / "report.json", row)
    return row


def _placeholder(render_sha256: str, source_revision: str, namespace: str) -> frozen_module.Frozen:
    resources: list = []
    contract_value = model.Contract(
        namespace=namespace,
        quarantine_namespace="unvalidated",
        resources=resources,
        hpa_targets=[],
        configmap_name="unvalidated",
        source_revision=source_revision,
        render_sha256=render_sha256,
        baseline_sha256="unvalidated",
        baseline_hpa=None,
    )
    return frozen_module.Frozen(
        declaration=cast(Any, None),
        contract=contract_value,
        apply_manifests={},
        path="",
        namespace=namespace,
        source_revision=source_revision,
        render_sha256=render_sha256,
    )


def build_report(batch_id: str, plan: dict, rows: list, cooldowns: list, out: Path) -> dict:
    """Verify fairness from raw observer/checker evidence, not runner labels."""
    planned = [cell.as_dict() for cell in plan["cells"]]
    terminal = [row for row in rows if row.get("status") in TERMINAL_STATUSES]
    non_terminal = [row for row in rows if row.get("status") not in TERMINAL_STATUSES]
    observed = [row for row in rows if row.get("status") in ("observed", "right_censored")]
    analyzed = [
        row
        for row in observed
        if row.get("detection_status") == "observed"
        and (
            (row.get("rollback") or {}).get("status") == "confirmed"
            if row.get("scenario") == "H"
            else row.get("recovery_status") == "confirmed"
        )
    ]
    censored = [row for row in rows if row.get("status") == "right_censored"]
    detection_missed = [row for row in rows if row.get("status") == "detection_missed"]
    imperative = [row for row in rows if row.get("arm") == "imperative"]
    audited_rows = [row for row in rows if row.get("observer_audit")]
    observer_ok = bool(audited_rows) and all(
        (row.get("observer_audit") or {}).get("ok") is True for row in audited_rows
    )
    detector_ok = (
        bool(rows)
        and observer_ok
        and all(
            (row.get("fairness") or {}).get("detection_from_observer_only") is True
            for row in rows
            if row.get("detection_status") == "observed"
        )
    )
    separate_ok = bool(imperative) and all(
        (row.get("fairness") or {}).get("separate_processes") is True for row in imperative
    )
    imperative_observed = [
        row
        for row in imperative
        if row.get("status") in ("observed", "right_censored") and row.get("scenario") != "I"
    ]
    full_manifest_ok = bool(imperative_observed) and all(
        (row.get("checker_audit") or {}).get("ok") is True and bool(row.get("checker_actions"))
        for row in imperative_observed
    )
    same_pairs: dict = {}
    for row in rows:
        key = (row.get("scenario"), row.get("rep"), row.get("interval_seconds"))
        same_pairs.setdefault(key, {})[row.get("arm")] = row
    same_mismatches = []
    same_unverified = []
    same_complete = 0
    for key, pair in same_pairs.items():
        if len(pair) != 2:
            continue
        left = pair.get("gitops") or {}
        right = pair.get("imperative") or {}
        if not (left.get("observed_manifest_sha256") and right.get("observed_manifest_sha256")):
            same_unverified.append(key)
            continue
        same_complete += 1
        if left.get("observed_manifest_sha256") != right.get(
            "observed_manifest_sha256"
        ) or left.get("observed_manifest_sha256") != left.get("expected_observed_manifest_sha256"):
            same_mismatches.append(key)
    same_manifest = bool(same_complete) and not same_mismatches
    h_rows = [row for row in rows if row.get("scenario") == "H" and row.get("arm") == "gitops"]
    target_main = bool(h_rows) and all(
        bool((row.get("git") or {}).get("restored_target_revision")) for row in h_rows
    )
    branch_ok = bool(h_rows) and all(
        bool((row.get("git") or {}).get("branch"))
        and bool((row.get("git") or {}).get("bad_commit"))
        and bool((row.get("git") or {}).get("revert_commit"))
        for row in h_rows
    )
    h_references = [row.get("h_reference") for row in h_rows if row.get("h_reference")]
    h_reference_ok = bool(h_references) and all(
        item.get("bad_image_equals_good") is True for item in h_references
    )
    reset_ok = (
        bool(analyzed)
        and all((row.get("reset") or {}).get("verified") is True for row in analyzed)
        and all(
            (row.get("i_reset") or {}).get("ok") is True
            for row in rows
            if row.get("scenario") == "I" and row.get("i_reset") is not None
        )
    )
    secret_hits: list = []
    for row in rows:
        scan = row.get("secret_scan") or {}
        secret_hits.extend(scan.get("hits") or [])
    if out.exists():
        secret_hits.extend(
            frozen_module.scan_for_secrets([path for path in out.rglob("*") if path.is_file()])[
                "hits"
            ]
        )
    coverage_rows = [row for row in rows if row.get("scenario") == "I"]
    coverage_summary = {}
    for arm in ("gitops", "imperative"):
        arm_rows = [row for row in coverage_rows if row.get("arm") == arm]
        coverage_summary[arm] = {
            "n": len(arm_rows),
            "success": sum(
                1 for row in arm_rows if (row.get("coverage") or {}).get("success") is True
            ),
            "seconds": [
                (row.get("coverage") or {}).get("seconds")
                for row in arm_rows
                if (row.get("coverage") or {}).get("seconds") is not None
            ],
        }
    counts = {
        "planned": len(planned),
        "terminal": len(terminal),
        "analyzed": len(analyzed),
        "excluded": len(rows) - len(analyzed),
        "censored": len(censored),
        "detection_missed": len(detection_missed),
    }
    checks = {
        "batch_counts_reconcile": bool(rows) and len(planned) == len(rows) and not non_terminal,
        "detection_observer_only": detector_ok,
        "observer_no_argo": observer_ok,
        "observer_checker_separate_processes": separate_ok,
        "imperative_full_manifest_only": full_manifest_ok,
        "same_manifest_both_arms": same_manifest,
        "rollback_branch_and_revert_recorded": bool(target_main and branch_ok),
        "h_reference_same_digest": h_reference_ok,
        "postcondition_reset_verified": reset_ok,
        "secrets_not_logged": bool(rows) and not secret_hits,
    }
    return {
        "batch_id": batch_id,
        "seed": plan["seed"],
        "plan_sha256": plan.get("plan_sha256"),
        "counts": counts,
        "checks": checks,
        "same_manifest_unverified_pairs": [list(key) for key in same_unverified],
        "same_manifest_mismatches": [list(key) for key in same_mismatches],
        "coverage": coverage_summary,
        "h_references": h_references,
        "secret_hits": secret_hits,
        "rows": rows,
        "cooldowns": cooldowns,
        "out": str(out),
        "ok": audit.batch_ok(counts, checks, rows),
    }


def report_markdown(report: dict) -> str:
    lines = [
        f"# Apples-to-apples dry run {report['batch_id']}",
        "",
        f"- planned: {report['counts']['planned']}",
        f"- terminal: {report['counts']['terminal']}",
        f"- analyzed: {report['counts']['analyzed']}",
        f"- excluded: {report['counts']['excluded']}",
        f"- censored: {report['counts']['censored']}",
        "",
        "| Check | Result |",
        "|---|---|",
    ]
    for name, value in report["checks"].items():
        lines.append(f"| {name} | {'PASS' if value else 'FAIL'} |")
    lines.append("")
    lines.append(
        "| Cell | Arm | Scenario | Rep | Status | Detection (s) | Recovery (s) | Rollback (s) |"
    )
    lines.append("|---|---|---|---|---|---|---|---|")
    lines.extend(
        "| {run_id} | {arm} | {scenario} | {rep} | {status} | {d} | {r} | {b} |".format(
            run_id=row.get("run_id"),
            arm=row.get("arm"),
            scenario=row.get("scenario"),
            rep=row.get("rep"),
            status=row.get("status"),
            d=row.get("detection_seconds"),
            r=row.get("recovery_seconds"),
            b=row.get("rollback_seconds"),
        )
        for row in report["rows"]
    )
    return "\n".join(lines) + "\n"
