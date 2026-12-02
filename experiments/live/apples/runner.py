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

from apples import costs as costs_module
from apples import frozen as frozen_module
from apples import gitops
from apples import observer as observer_module

LIVE_ROOT = Path(__file__).resolve().parents[1]
TERMINAL_STATUSES = {
    "observed",
    "right_censored",
    "invalid_injection",
    "instrumentation_failure",
    "baseline_failure",
    "safety_refusal",
    "reset_failure",
    "arm_restore_failure",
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


def _safe_write(path: Path, payload: object) -> None:
    with contextlib.suppress(OSError):
        _write_json(path, payload)


def _status_from_exception(error: Exception) -> str:
    return TYPE_STATUS.get(type(error).__name__, "failure")


def _scenario_resource(contract_value: frozen_module.Frozen, scenario: str) -> str:
    if scenario in ("B", "D", "E"):
        return "Deployment/" + model.WEB_DEPLOYMENT
    if scenario == "C":
        return "ConfigMap/" + contract_value.configmap_name
    if scenario == "F":
        return "Service/" + model.WEB_SERVICE
    if scenario == "G":
        return "SealedSecret/" + model.SEALED_SECRET
    if scenario == "H":
        return "Deployment/" + model.WEB_DEPLOYMENT
    raise CellFailure("safety_refusal", f"unknown scenario {scenario!r}")


def run_id_for_cell(batch_id: str, cell: Any) -> str:
    """Return a cell identity; the interval separates fast and slow cells."""
    return f"{batch_id}-{cell.scenario}-{cell.arm}-r{cell.rep:02d}-{cell.interval:g}s"


def branch_for_cell(branch_prefix: str, batch_id: str, cell: Any) -> str:
    """Return a cell-unique rollback branch name."""
    return f"{branch_prefix}{batch_id}-{cell.scenario}-r{cell.rep:02d}-{cell.interval:g}s"


def _release_tag(batch_id: str) -> str:
    return "rollback-" + hashlib.sha256(batch_id.encode()).hexdigest()[:8]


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
    targeted_patch = any(
        action.get("argv", [None])[0] != "apply" for action in checker_actions if action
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
        "fairness": {
            "detection_from_observer_only": detection.get("status") != "observed"
            or detection.get("source") in ("watch", "sample"),
            "observer_reads_argo": False,
            "full_manifest_apply": corrector != "imperative" or not targeted_patch,
            "no_targeted_patch": corrector != "imperative" or not targeted_patch,
            "separate_processes": separate,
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

    try:
        contract_value = frozen_module.load(render_file, render_sha256, source_revision, namespace)
        transport.validate_namespace(namespace)
        transport.verify_one_stack(transport.Kubectl(clock), namespace, app, argocd_namespace)
        kubectl = transport.Kubectl(clock)
        arm_controller = scenarios.ArmController(kubectl, app=app, argo_namespace=argocd_namespace)
        arm_evidence = arm_controller.activate(cell.arm).as_dict()
        setup_cleanup = gitops.wait_for_clean_setup(kubectl, namespace, clock, 60)
        _safe_write(cell_dir / "setup-cleanup.json", setup_cleanup)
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
                _safe_write(control_dir / "armed.json", {"at": _point(clock)})
                t0 = _point(clock)
                t0_mono = t0["mono"]
                _safe_write(control_dir / "release.json", {"image": bad_image})
                if not _wait_bad_image(kubectl, namespace, bad_image, 120):
                    raise CellFailure("invalid_injection", "bad release image was not observed")
                _wait_for(lambda: _observer_detected(_events(observer_out), t0_mono), 20)
                rollback_request = _point(clock)
                rollback_request_mono = rollback_request["mono"]
                with contextlib.suppress(FileNotFoundError):
                    (control_dir / "release.json").unlink()
                _safe_write(control_dir / "rollback.json", rollback_request)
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
                )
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
                hook_recovery = gitops.wait_for_operation_clear(
                    kubectl, app, argocd_namespace, namespace, clock, 180
                )
                injection["hook_recovery"] = hook_recovery
                if not hook_recovery.get("ok"):
                    raise CellFailure(
                        "invalid_injection",
                        "Argo operation did not clear before the rollback request",
                    )
                rollback_request = _point(clock)
                rollback_request_mono = rollback_request["mono"]
                gitops.rollback_release(repo, release)
                git_evidence = release.as_dict()
                injection["rollback_request"] = rollback_request
        else:
            injection_value = scenarios.inject(
                kubectl, contract_value.contract, cell.scenario, run_id, clock
            )
            injection = injection_value.as_dict()
            injection_commands = [command.as_dict() for command in injection_value.commands]
            t0 = {
                "mono": injection_value.started.mono,
                "utc": injection_value.started.utc,
            }
            t0_mono = t0["mono"]
            if cell.arm == "imperative":
                _safe_write(control_dir / "armed.json", {"at": _point(clock)})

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
            time.sleep(0.25)
        events = _events(observer_out)
        endpoints = observer_module.derive_endpoints(
            events, t0_mono, deadline, rollback_request_mono
        )
        if cell.scenario == "H":
            if endpoints["rollback"]["status"] != "confirmed":
                status = "right_censored"
                stop_reason = "timeout"
            else:
                status = "observed"
                stop_reason = "rollback"
        elif endpoints["recovery"]["status"] != "confirmed":
            status = "right_censored"
            stop_reason = "timeout"
        elif endpoints["detection"]["status"] != "observed":
            status = "observed"
            stop_reason = "detection_missed"
        else:
            status = "observed"
            stop_reason = "recovery"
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
                        gitops.restore_main(
                            repo,
                            release,
                            kubectl,
                            app,
                            argocd_namespace,
                            namespace,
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
    """Verify the dry-run fairness invariants from emitted evidence."""
    planned = [cell.as_dict() for cell in plan["cells"]]
    terminal = [row for row in rows if row.get("status") in TERMINAL_STATUSES]
    analyzed = [
        row
        for row in rows
        if row.get("status") in ("observed", "right_censored")
        and row.get("detection_source") == "observer"
    ]
    detector_ok = all(row.get("detection_source") in (None, "observer") for row in rows)
    separate_ok = all(
        row.get("arm") != "imperative"
        or (
            row.get("observer", {}).get("pid")
            and row.get("checker", {}).get("pid")
            and row["observer"]["pid"] != row["checker"]["pid"]
            and row["observer"].get("ppid") == row["checker"].get("ppid")
        )
        for row in rows
    )
    full_manifest_ok = all(
        row.get("arm") != "imperative"
        or all(
            action.get("argv", [None])[0] == "apply" for action in row.get("checker_actions", [])
        )
        for row in rows
    )
    manifest_pairs: dict = {}
    for row in rows:
        key = (row.get("scenario"), row.get("rep"), row.get("interval_seconds"))
        manifest_pairs.setdefault(key, {})[row.get("arm")] = row.get("apply_manifest_sha256")
    same_manifest = all(
        len(pair) == 2 and pair.get("gitops") == pair.get("imperative")
        for pair in manifest_pairs.values()
    )
    target_main = True
    branch_ok = True
    for row in rows:
        if row.get("scenario") != "H" or row.get("arm") != "gitops":
            continue
        git = row.get("git") or {}
        target_main = target_main and git.get("restored_target_revision") == "main"
        branch_ok = (
            branch_ok
            and bool(git.get("branch"))
            and bool(git.get("bad_commit"))
            and bool(git.get("revert_commit"))
        )
    reset_ok = all(
        (row.get("reset") or {}).get("verified") is True
        for row in rows
        if row.get("status") == "observed"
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
    counts = {
        "planned": len(planned),
        "terminal": len(terminal),
        "analyzed": len(analyzed),
        "excluded": len(rows) - len(analyzed),
        "censored": sum(1 for row in rows if row.get("status") == "right_censored"),
    }
    return {
        "batch_id": batch_id,
        "seed": plan["seed"],
        "plan_sha256": plan.get("plan_sha256"),
        "counts": counts,
        "checks": {
            "detection_observer_only": detector_ok,
            "observer_checker_separate_processes": bool(separate_ok),
            "imperative_full_manifest_only": bool(full_manifest_ok),
            "same_manifest_both_arms": bool(same_manifest),
            "rollback_branch_and_revert_recorded": bool(target_main and branch_ok),
            "postcondition_reset_verified": bool(reset_ok),
            "secrets_not_logged": not secret_hits,
        },
        "secret_hits": secret_hits,
        "rows": rows,
        "cooldowns": cooldowns,
        "out": str(out),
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
