"""Baseline stabilization, drift injection, repair, and cleanup."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

if __package__:
    from . import contract as _contract
else:  # direct script execution
    import contract as _contract  # type: ignore[no-redef]

if __package__:
    from . import model as _model
else:  # direct script execution
    import model as _model  # type: ignore[no-redef]

if __package__:
    from . import sampling as _sampling
else:  # direct script execution
    import sampling as _sampling  # type: ignore[no-redef]

if __package__:
    from . import transport as _transport
else:  # direct script execution
    import transport as _transport  # type: ignore[no-redef]

APP_OF_APPS = _model.APP_OF_APPS
ARGO_NAMESPACE = _model.ARGO_NAMESPACE
ARMS = _model.ARMS
CONFIG_DRIFT = _model.CONFIG_DRIFT
CONFIG_KEY = _model.CONFIG_KEY
CONFIG_PREFIX = _model.CONFIG_PREFIX
DEFAULT_APP = _model.DEFAULT_APP
DRIFT_ANNOTATION = _model.DRIFT_ANNOTATION
FUTURE_SAMPLE_TOLERANCE_SECONDS = _model.FUTURE_SAMPLE_TOLERANCE_SECONDS
MAX_AGGREGATION_WINDOW_SECONDS = _model.MAX_AGGREGATION_WINDOW_SECONDS
MAX_SAMPLE_END_AGE_SECONDS = _model.MAX_SAMPLE_END_AGE_SECONDS
MEMORY_LIMIT_DRIFT = _model.MEMORY_LIMIT_DRIFT
MEMORY_LIMIT_DRIFT_FALLBACK = _model.MEMORY_LIMIT_DRIFT_FALLBACK
SCENARIOS = _model.SCENARIOS
SEALED_SECRET = _model.SEALED_SECRET
WEB_DEPLOYMENT = _model.WEB_DEPLOYMENT
WEB_SERVICE = _model.WEB_SERVICE
ArmEvidence = _model.ArmEvidence
ArmRestoreError = _model.ArmRestoreError
ArmStateError = _model.ArmStateError
BaselineError = _model.BaselineError
CleanupReport = _model.CleanupReport
Clock = _model.Clock
CommandResult = _model.CommandResult
Contract = _model.Contract
HarnessError = _model.HarnessError
Injection = _model.Injection
InjectionError = _model.InjectionError
InstrumentationError = _model.InstrumentationError
Observation = _model.Observation
Point = _model.Point
SafetyError = _model.SafetyError
_point_dict = _model._point_dict
_short = _model._short

Snapshotter = _sampling.Snapshotter
_container = _sampling._container
_observation_key = _sampling._observation_key
recovery_manifest = _sampling.recovery_manifest
sanitize_application = _sampling.sanitize_application

_field_matches = _contract._field_matches
field_diffs = _contract.field_diffs
hpa_settled = _contract.hpa_settled
hpa_telemetry_valid = _contract.hpa_telemetry_valid

Kubectl = _transport.Kubectl
_point_bounds = _transport._point_bounds
_timestamp_instant = _transport._timestamp_instant
validate_namespace = _transport.validate_namespace


if __package__:
    from . import baseline as _baseline
else:  # direct script execution
    import baseline as _baseline  # type: ignore[no-redef]

ArmController = _baseline.ArmController
_baseline_issues = _baseline._baseline_issues
_instrumentation_record = _baseline._instrumentation_record
_raise_readiness = _baseline._raise_readiness
_readiness_record = _baseline._readiness_record
baseline_gate = _baseline.baseline_gate
stabilize_baseline = _baseline.stabilize_baseline


def _field(contract: Contract, resource_id_value: str, path: str) -> Any:
    resource = next((item for item in contract.resources if item["id"] == resource_id_value), None)
    if resource is None:
        raise InjectionError(f"baseline resource {resource_id_value} is missing")
    if path not in resource["fields"]:
        raise InjectionError(f"baseline field {path} is missing")
    return resource["fields"][path]


def _configmap_name(contract: Contract) -> str:
    if not contract.configmap_name:
        raise InjectionError("generated invenio-app-config ConfigMap is missing")
    return contract.configmap_name


@dataclass
class _InjectionPlan:
    """One scenario's mutation commands and the read-back they must satisfy."""

    expected_path: str
    commands: list = field(default_factory=list)
    expected_value: Any = None
    expected_baseline: Any = None
    effect: str = "value_changed"


def _plan_a(
    kubectl: Kubectl,
    contract: Contract,
    short: str,  # noqa: ARG001 - uniform dispatch
) -> _InjectionPlan:
    baseline_replicas = (contract.baseline_hpa or {}).get("deployment_spec_replicas")
    if type(baseline_replicas) is not int:
        raise InjectionError("baseline HPA did not retain the observed replicas")
    minimum = (contract.baseline_hpa or {}).get("min") or 2
    target = max(1, int(minimum) - 1) if int(minimum) > 1 else int(minimum) + 1
    if target == baseline_replicas:
        candidates = (max(1, int(minimum) - 1), int(minimum) + 1)
        target = next(value for value in candidates if value != baseline_replicas)
    command = kubectl.patch(
        "Deployment",
        WEB_DEPLOYMENT,
        contract.namespace,
        {"spec": {"replicas": target}},
        "merge",
    )
    return _InjectionPlan(
        expected_path="/spec/replicas",
        commands=[command],
        expected_value=target,
        expected_baseline=baseline_replicas,
    )


def _plan_b(kubectl: Kubectl, contract: Contract, short: str) -> _InjectionPlan:
    image = _field(
        contract, "Deployment/" + WEB_DEPLOYMENT, "/spec/template/spec/containers/web/image"
    )
    repository = image.split("@")[0]
    if ":" in repository.rsplit("/", 1)[-1]:
        repository = repository.rsplit(":", 1)[0]
    target = repository + ":drift-" + short
    if target == image:
        raise InjectionError("drift image is identical to the declared image")
    command = kubectl.patch(
        "Deployment",
        WEB_DEPLOYMENT,
        contract.namespace,
        {"spec": {"template": {"spec": {"containers": [{"name": "web", "image": target}]}}}},
        "strategic",
    )
    return _InjectionPlan(
        expected_path="/spec/template/spec/containers/web/image",
        commands=[command],
        expected_value=target,
        expected_baseline=image,
    )


def _plan_c(kubectl: Kubectl, contract: Contract, short: str) -> _InjectionPlan:
    name = _configmap_name(contract)
    key = CONFIG_KEY
    expected_baseline = _field(contract, "ConfigMap/" + name, "/data/" + key)
    target = CONFIG_DRIFT + "-" + short
    if target == expected_baseline:
        raise InjectionError("drift ConfigMap value is identical to the declared value")
    command = kubectl.patch("ConfigMap", name, contract.namespace, {"data": {key: target}}, "merge")
    return _InjectionPlan(
        expected_path="/data/" + key,
        commands=[command],
        expected_value=target,
        expected_baseline=expected_baseline,
    )


def _plan_d(
    kubectl: Kubectl,
    contract: Contract,
    short: str,  # noqa: ARG001 - uniform dispatch
) -> _InjectionPlan:
    command = kubectl.delete("Deployment", WEB_DEPLOYMENT, contract.namespace, wait=True)
    return _InjectionPlan(
        expected_path="/metadata/name",
        commands=[command],
        expected_baseline="present",
        effect="deleted",
    )


def _plan_e(
    kubectl: Kubectl,
    contract: Contract,
    short: str,  # noqa: ARG001 - uniform dispatch
) -> _InjectionPlan:
    path = "/spec/template/spec/containers/web/resources/limits/memory"
    baseline = _field(contract, "Deployment/" + WEB_DEPLOYMENT, path)
    target = next(
        (
            candidate
            for candidate in (MEMORY_LIMIT_DRIFT, MEMORY_LIMIT_DRIFT_FALLBACK)
            if not _field_matches(path, baseline, candidate)
        ),
        None,
    )
    if target is None:  # pragma: no cover - the two drift limits are distinct
        raise InjectionError(
            "no distinct memory limit drift quantity is available"
        )  # pragma: no cover
    command = kubectl.patch(
        "Deployment",
        WEB_DEPLOYMENT,
        contract.namespace,
        {
            "spec": {
                "template": {
                    "spec": {
                        "containers": [{"name": "web", "resources": {"limits": {"memory": target}}}]
                    }
                }
            }
        },
        "strategic",
    )
    return _InjectionPlan(
        expected_path=path,
        commands=[command],
        expected_value=target,
        expected_baseline=baseline,
    )


def _plan_f(
    kubectl: Kubectl,
    contract: Contract,
    short: str,  # noqa: ARG001 - uniform dispatch
) -> _InjectionPlan:
    path = "/spec/ports/0/targetPort"
    port = _field(contract, "Service/" + WEB_SERVICE, "/spec/ports/0/port")
    expected_baseline = _field(contract, "Service/" + WEB_SERVICE, path)
    expected_value = expected_baseline % 65535 + 1 if type(expected_baseline) is int else 65535
    if _field_matches(
        path, expected_baseline, expected_value
    ):  # pragma: no cover - derived value differs
        raise InjectionError(
            "no distinct Service targetPort drift value is available"
        )  # pragma: no cover
    command = kubectl.patch(
        "Service",
        WEB_SERVICE,
        contract.namespace,
        {"spec": {"ports": [{"port": port, "targetPort": expected_value}]}},
        "strategic",
    )
    return _InjectionPlan(
        expected_path=path,
        commands=[command],
        expected_value=expected_value,
        expected_baseline=expected_baseline,
    )


def _plan_g(kubectl: Kubectl, contract: Contract, short: str) -> _InjectionPlan:
    target = "scenario-g-" + short
    command = kubectl.annotate(
        "SealedSecret", SEALED_SECRET, contract.namespace, DRIFT_ANNOTATION, target
    )
    return _InjectionPlan(
        expected_path="/metadata/annotations/" + DRIFT_ANNOTATION,
        commands=[command],
        expected_value=target,
    )


def inject_i(kubectl: Kubectl, contract: Contract, run_id: str, clock: Clock) -> Injection:
    """Change a non-selector Deployment label that the imperative contract omits."""
    key = "app.kubernetes.io/part-of"
    started = clock.now()
    current = kubectl.get("Deployment", WEB_DEPLOYMENT, contract.namespace) or {}
    before = ((current.get("metadata") or {}).get("labels") or {}).get(key)
    target = "invenio-rdm-coverage-" + _short(run_id)
    command = kubectl.patch(
        "Deployment",
        WEB_DEPLOYMENT,
        contract.namespace,
        {"metadata": {"labels": {key: target}}},
        "merge",
    )
    acknowledged = clock.now()
    if not command.ok:
        error = InjectionError(f"kubectl mutation failed with exit {command.returncode}")
        error.injection = Injection(started, acknowledged, None, False, [], [command], str(error))
        raise error
    observed = kubectl.get("Deployment", WEB_DEPLOYMENT, contract.namespace) or {}
    actual = ((observed.get("metadata") or {}).get("labels") or {}).get(key)
    if actual != target:
        error = InjectionError("Deployment label did not change")
        error.injection = Injection(
            started, acknowledged, None, False, [], [command], str(error), acknowledged
        )
        raise error
    return Injection(
        started=started,
        acknowledged=acknowledged,
        verified=clock.now(),
        accepted=True,
        changed=[
            {
                "resource": "Deployment/" + WEB_DEPLOYMENT,
                "path": "/metadata/labels/" + key,
                "before": before,
                "after": actual,
            }
        ],
        commands=[command],
        verification_started=acknowledged,
    )


def reset_i(kubectl: Kubectl, contract: Contract, value: str | None) -> CommandResult:
    key = "app.kubernetes.io/part-of"
    if value is None:
        raise InjectionError("frozen Deployment has no coverage label")
    return kubectl.patch(
        "Deployment",
        WEB_DEPLOYMENT,
        contract.namespace,
        {"metadata": {"labels": {key: value}}},
        "merge",
    )


_INJECTORS: dict[str, Callable[[Kubectl, Contract, str], _InjectionPlan]] = {
    "A": _plan_a,
    "B": _plan_b,
    "C": _plan_c,
    "D": _plan_d,
    "E": _plan_e,
    "F": _plan_f,
    "G": _plan_g,
}


def _changed_record(resource: str, plan: _InjectionPlan, actual: Any) -> dict:
    return {
        "resource": resource,
        "path": plan.expected_path,
        "effect": plan.effect,
        "matches_desired": False,
        "expected": plan.expected_baseline,
        "actual": actual,
    }


def _verify_a(kubectl: Kubectl, contract: Contract, plan: _InjectionPlan) -> dict:
    observed = kubectl.get("Deployment", WEB_DEPLOYMENT, contract.namespace)
    actual = (observed or {}).get("spec", {}).get("replicas")
    if actual != plan.expected_value:
        raise InjectionError("/spec/replicas did not change")
    return _changed_record("Deployment/" + WEB_DEPLOYMENT, plan, actual)


def _verify_b(kubectl: Kubectl, contract: Contract, plan: _InjectionPlan) -> dict:
    observed = kubectl.get("Deployment", WEB_DEPLOYMENT, contract.namespace)
    container = _container(observed or {})
    actual = container.get("image") if container else None
    if actual != plan.expected_value:
        raise InjectionError("/spec/template/spec/containers/web/image did not change")
    return _changed_record("Deployment/" + WEB_DEPLOYMENT, plan, actual)


def _verify_c(kubectl: Kubectl, contract: Contract, plan: _InjectionPlan) -> dict:
    name = _configmap_name(contract)
    observed = kubectl.get("ConfigMap", name, contract.namespace)
    actual = (observed or {}).get("data", {}).get(CONFIG_KEY)
    if actual != plan.expected_value:
        raise InjectionError("/data/" + CONFIG_KEY + " did not change")
    return _changed_record("ConfigMap/" + name, plan, actual)


def _verify_d(kubectl: Kubectl, contract: Contract, plan: _InjectionPlan) -> dict:
    if kubectl.get("Deployment", WEB_DEPLOYMENT, contract.namespace) is not None:
        raise InjectionError("Deployment/invenio-web was not deleted")
    return _changed_record("Deployment/" + WEB_DEPLOYMENT, plan, "deleted")


def _verify_e(kubectl: Kubectl, contract: Contract, plan: _InjectionPlan) -> dict:
    observed = kubectl.get("Deployment", WEB_DEPLOYMENT, contract.namespace)
    container = _container(observed or {})
    actual = (container or {}).get("resources", {}).get("limits", {}).get("memory")
    if actual is None or not _field_matches(plan.expected_path, plan.expected_value, actual):
        raise InjectionError(
            "/spec/template/spec/containers/web/resources/limits/memory did not change"
        )
    return _changed_record("Deployment/" + WEB_DEPLOYMENT, plan, actual)


def _verify_f(kubectl: Kubectl, contract: Contract, plan: _InjectionPlan) -> dict:
    observed = kubectl.get("Service", WEB_SERVICE, contract.namespace)
    ports = ((observed or {}).get("spec") or {}).get("ports") or []
    actual = ports[0].get("targetPort") if ports else None
    if actual != plan.expected_value:
        raise InjectionError("/spec/ports/0/targetPort did not change")
    return _changed_record("Service/" + WEB_SERVICE, plan, actual)


def _verify_g(kubectl: Kubectl, contract: Contract, plan: _InjectionPlan) -> dict:
    observed = kubectl.get("SealedSecret", SEALED_SECRET, contract.namespace)
    actual = ((observed or {}).get("metadata", {}).get("annotations") or {}).get(DRIFT_ANNOTATION)
    if actual != plan.expected_value:
        raise InjectionError("metadata annotation did not change")
    return _changed_record("SealedSecret/" + SEALED_SECRET, plan, actual)


_VERIFIERS: dict[str, Callable[[Kubectl, Contract, _InjectionPlan], dict]] = {
    "A": _verify_a,
    "B": _verify_b,
    "C": _verify_c,
    "D": _verify_d,
    "E": _verify_e,
    "F": _verify_f,
    "G": _verify_g,
}


def inject(
    kubectl: Kubectl, contract: Contract, scenario: str, run_id: str, clock: Clock
) -> Injection:
    """Apply exactly one scenario drift and verify that it changed."""
    if scenario not in SCENARIOS:
        raise SafetyError(f"unknown scenario {scenario!r}")
    started = clock.now()
    short = _short(run_id)
    try:
        plan = _INJECTORS[scenario](kubectl, contract, short)
    except HarnessError:
        raise
    except Exception as error:
        raise InjectionError(f"injection command failed: {type(error).__name__}") from None

    acknowledged = clock.now()
    failed = next((command for command in plan.commands if not command.ok), None)
    if failed is not None:
        mutation_error = InjectionError(f"kubectl mutation failed with exit {failed.returncode}")
        mutation_error.injection = Injection(
            started=started,
            acknowledged=acknowledged,
            verified=None,
            accepted=False,
            changed=[],
            commands=plan.commands,
            error=str(mutation_error),
        )
        raise mutation_error

    changed: list = []
    try:
        changed.append(_VERIFIERS[scenario](kubectl, contract, plan))
    except HarnessError as error:
        error.injection = Injection(
            started=started,
            acknowledged=acknowledged,
            verified=None,
            accepted=False,
            changed=changed,
            commands=plan.commands,
            error=str(error),
            verification_started=acknowledged,
        )
        raise
    except Exception as error:
        raise InjectionError(f"injection verification failed: {type(error).__name__}") from None

    return Injection(
        started=started,
        acknowledged=acknowledged,
        verified=clock.now(),
        accepted=True,
        changed=changed,
        commands=plan.commands,
        error=None,
        verification_started=acknowledged,
    )


def repair(
    kubectl: Kubectl,
    contract: Contract,
    observation: Observation,
    clock: Clock,  # noqa: ARG001 - kept for call-site symmetry
) -> list:
    """Reverse observed drift using the declared baselines."""
    commands = []
    for expected in contract.resources:
        actual = observation.resources.get(expected["id"])
        if actual is None:
            if expected["kind"] == "SealedSecret":
                continue
            manifest = recovery_manifest(
                expected["manifest"], hpa_owned=expected["id"] in contract.hpa_targets
            )
            commands.append(kubectl.apply(manifest))
            continue
        values = actual.get("fields") or {}
        diffs = [
            diff
            for diff in field_diffs(contract, observation)
            if diff["resource"] == expected["id"] and not diff.get("missing")
        ]
        if not diffs:
            continue
        if expected["kind"] == "Deployment":
            fields = {diff["path"]: diff["expected"] for diff in diffs}
            container_patch: dict[str, Any] = {"name": "web"}
            image = fields.get("/spec/template/spec/containers/web/image")
            if image is not None:
                container_patch["image"] = image
            resources: dict[str, dict[str, Any]] = {}
            for path, value in fields.items():
                prefix = "/spec/template/spec/containers/web/resources/"
                if path.startswith(prefix):
                    parts = path[len(prefix) :].split("/")
                    if len(parts) == 2:  # pragma: no branch - resource paths always have two parts
                        resources.setdefault(parts[0], {})[parts[1]] = value
            if resources:
                container_patch["resources"] = resources
            if len(container_patch) > 1:
                commands.append(
                    kubectl.patch(
                        "Deployment",
                        expected["name"],
                        contract.namespace,
                        {"spec": {"template": {"spec": {"containers": [container_patch]}}}},
                        "strategic",
                    )
                )
            else:  # pragma: no cover - Deployment drift always selects image or resources
                commands.append(
                    kubectl.apply(
                        recovery_manifest(
                            expected["manifest"], hpa_owned=expected["id"] in contract.hpa_targets
                        )
                    )
                )
        elif expected["kind"] == "ConfigMap":
            patch = {}
            for diff in diffs:
                if diff["path"].startswith(
                    "/data/"
                ):  # pragma: no branch - ConfigMap fields are data keys
                    patch[diff["path"][len("/data/") :]] = diff["expected"]
            if patch:  # pragma: no cover - every ConfigMap diff is a data key
                commands.append(
                    kubectl.patch(
                        "ConfigMap", expected["name"], contract.namespace, {"data": patch}, "merge"
                    )
                )
        elif expected["kind"] == "SealedSecret":
            for diff in diffs:
                if diff["path"].startswith(
                    "/metadata/annotations/"
                ):  # pragma: no branch - only annotation field
                    key = diff["path"][len("/metadata/annotations/") :]
                    if values.get(diff["path"]) is not None:
                        commands.append(
                            kubectl.annotate(
                                "SealedSecret", expected["name"], contract.namespace, key, None
                            )
                        )
        else:
            commands.append(
                kubectl.apply(
                    recovery_manifest(
                        expected["manifest"], hpa_owned=expected["id"] in contract.hpa_targets
                    )
                )
            )
    return commands


def cleanup_g_annotation(kubectl: Kubectl, namespace: str) -> CleanupReport:
    """Remove the test annotation from the Git-managed SealedSecret."""
    try:
        sealed = kubectl.get("SealedSecret", SEALED_SECRET, namespace)
        annotations = ((sealed or {}).get("metadata") or {}).get("annotations") or {}
        if DRIFT_ANNOTATION not in annotations:
            return CleanupReport(ok=True, results=[], errors=[])
        result = kubectl.annotate("SealedSecret", SEALED_SECRET, namespace, DRIFT_ANNOTATION, None)
        if not result.ok:
            return CleanupReport(
                ok=False,
                results=[result],
                errors=[f"remove {DRIFT_ANNOTATION} failed: {result.stderr.strip()[:200]}"],
            )
        return CleanupReport(ok=True, results=[result], errors=[])
    except HarnessError as error:
        return CleanupReport(ok=False, results=[], errors=[f"annotation cleanup failed: {error}"])


def cleanup_quarantine(
    kubectl: Kubectl,
    quarantine: str,
    owner: str | None = None,
    wait_seconds: float = 30.0,
) -> CleanupReport:
    """Delete the quarantine namespace after verifying ownership."""
    if not quarantine.startswith("exp-"):
        raise SafetyError("quarantine cleanup only accepts exp-* namespaces")
    validate_namespace(quarantine)
    results = []
    errors = []
    namespace = kubectl.get("Namespace", quarantine)
    if namespace is None:
        return CleanupReport(ok=True, results=[], errors=[])
    if owner is not None:
        label = ((namespace.get("metadata") or {}).get("labels") or {}).get(
            "experiment.invenio.ugm/run-id"
        )
        if label != owner:
            return CleanupReport(
                ok=False,
                results=[],
                errors=[f"refusing to delete {quarantine}: owner label mismatch"],
            )
    for kind, name in (("Deployment", WEB_DEPLOYMENT), ("Namespace", quarantine)):
        try:
            result = kubectl.delete(kind, name, quarantine if kind == "Deployment" else None)
            results.append(result)
            if not result.ok and "not found" not in result.stderr.lower():
                errors.append(f"delete {kind}/{name} failed: {result.stderr.strip()[:200]}")
        except HarnessError as error:  # noqa: PERF203 - one delete must not abort cleanup
            errors.append(f"delete {kind}/{name} failed: {error}")
    deadline = time.monotonic() + wait_seconds
    try:
        while kubectl.get("Namespace", quarantine) is not None:
            if time.monotonic() >= deadline:
                errors.append(f"quarantine namespace {quarantine} still exists")
                break
            time.sleep(0.5)
    except HarnessError as error:
        errors.append(f"quarantine verification failed: {error}")
    return CleanupReport(ok=not errors, results=results, errors=errors)


def read_diff_evidence(contract: Contract, observation: Observation) -> list:
    """Return sanitized field diffs for an evidence artifact."""
    diffs = field_diffs(contract, observation)
    sanitized = []
    for diff in diffs:
        item = {
            "resource": diff["resource"],
            "path": diff.get("path"),
            "missing": bool(diff.get("missing")),
        }
        if "expected" in diff:  # pragma: no branch - _resource_diffs always sets it
            item["expected"] = diff["expected"]
            item["actual"] = diff["actual"]
        sanitized.append(item)
    return sanitized


def planned_mutations(scenario: str) -> list:
    """Describe the single mutation each scenario would perform."""
    table = {
        "A": ["patch Deployment/invenio-web /spec/replicas (HPA-owned)"],
        "B": ["patch Deployment/invenio-web container web image"],
        "C": ["patch ConfigMap/invenio-app-config-<hash> data key"],
        "D": ["delete Deployment/invenio-web"],
        "E": ["patch Deployment/invenio-web container web memory limit"],
        "F": ["patch Service/invenio-web spec.ports[0].targetPort"],
        "G": ["annotate SealedSecret/invenio-app-secrets metadata only"],
        "I": ["patch Deployment/invenio-web non-selector label (observer-only field)"],
    }
    return table.get(scenario, [])


__all__ = [
    "ArmController",
    "_baseline_issues",
    "_configmap_name",
    "_field",
    "_instrumentation_record",
    "_raise_readiness",
    "_readiness_record",
    "baseline_gate",
    "cleanup_g_annotation",
    "cleanup_quarantine",
    "inject",
    "inject_i",
    "planned_mutations",
    "read_diff_evidence",
    "repair",
    "reset_i",
    "stabilize_baseline",
]
