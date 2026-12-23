"""Domain helpers for cell identity, baseline/postcondition checks, and status classification."""

from __future__ import annotations

import hashlib
import time
from typing import Any

import contract
import model
import sampling
import scenarios
import transport

from apples import audit
from apples import frozen as frozen_module
from apples import observer as observer_module
from apples.process import CellFailure, point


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


def scenario_resource(contract_value: frozen_module.Frozen, scenario: str) -> str:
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


def verify_baseline(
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


def verify_postcondition(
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


def live_image(kubectl: transport.Kubectl, namespace: str) -> str | None:
    current = kubectl.get("Deployment", model.WEB_DEPLOYMENT, namespace)
    containers = (
        (((current or {}).get("spec") or {}).get("template") or {}).get("spec") or {}
    ).get("containers") or []
    found = next((item for item in containers if item.get("name") == "web"), None)
    return found.get("image") if found else None


def wait_bad_image(
    kubectl: transport.Kubectl,
    namespace: str,
    image: str,
    timeout: float,
    sleep: Any = time.sleep,
) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if live_image(kubectl, namespace) == image:
            return True
        sleep(0.5)
    return False


def observer_detected(event_list: list, t0: float) -> bool:
    endpoints = observer_module.derive_endpoints(event_list, t0, t0 + 10_000)
    return endpoints["detection"]["status"] == "observed"


def capture_gitops_times(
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
