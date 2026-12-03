"""Derive fairness checks from raw observer and checker evidence."""

from __future__ import annotations

from datetime import datetime, timedelta

from apples import frozen as frozen_module


def observer_integrity(events: list, contract_ids: set) -> dict:
    """Check that the observer emitted only contract-resource, non-Argo events."""
    invalid = []
    argo_fields = 0
    for index, event in enumerate(events):
        if not isinstance(event, dict):
            invalid.append({"index": index, "reason": "not an object"})
            continue
        if any(key in event for key in ("argo", "argocd", "application")):
            argo_fields += 1
        if event.get("type") == "watch":
            resource = event.get("resource")
            if resource is not None and resource not in contract_ids:
                invalid.append({"index": index, "reason": f"non-contract {resource}"})
        elif event.get("type") == "sample":
            invalid.extend(
                {"index": index, "reason": f"non-contract {resource}"}
                for resource in (event.get("resources") or {})
                if resource not in contract_ids
            )
    has_observation = any(
        isinstance(event, dict) and event.get("type") in ("watch", "sample") for event in events
    )
    return {
        "ok": bool(events) and has_observation and not invalid and argo_fields == 0,
        "argo_fields": argo_fields,
        "invalid": invalid,
        "event_count": len(events),
    }


def detection_audit(events: list, detection: dict) -> dict:
    """Verify a detection endpoint is backed by a raw observer event."""
    if detection.get("status") != "observed":
        return {"ok": detection.get("status") == "not_observed", "reason": "not detected"}
    index = detection.get("event_index")
    if type(index) is not int or not 0 <= index < len(events):
        return {"ok": False, "reason": "detection event index is missing"}
    event = events[index]
    expected_type = detection.get("source")
    if event.get("type") != expected_type:
        return {"ok": False, "reason": "detection source does not match event type"}
    if event.get("match") is not False:
        return {"ok": False, "reason": "detection event does not show a mismatch"}
    return {"ok": True, "event_index": index, "event_type": expected_type}


def checker_audit(
    actions: list,
    expected_hashes: dict,
    required_resources: list,
    required_hashes: list | None = None,
) -> dict:
    """Verify the imperative correction used full manifests and covered the target."""
    hashes = set()
    resources = set()
    methods = []
    full_manifest = True
    for action in actions:
        if not isinstance(action, dict):
            full_manifest = False
            continue
        argv = action.get("argv") or []
        method = argv[0] if argv else None
        methods.append(method)
        if method not in ("apply", "replace"):
            full_manifest = False
        digest = action.get("manifest_sha256")
        if isinstance(digest, str):
            hashes.add(digest)
        resource = action.get("resource")
        if isinstance(resource, str):
            resources.add(resource)
    expected = set(expected_hashes.values())
    expected.discard(None)
    required = set(required_resources)
    required_digests = set(required_hashes or [])
    return {
        "ok": bool(actions)
        and full_manifest
        and hashes <= expected
        and required.issubset(resources)
        and (not required_digests or required_digests.issubset(hashes)),
        "count": len(actions),
        "methods": methods,
        "full_manifest": full_manifest,
        "hashes_match": hashes <= expected and bool(hashes),
        "covered": required.issubset(resources),
        "required_hashes_present": not required_digests or required_digests.issubset(hashes),
    }


def observed_manifest_hash(events: list, endpoint: dict, resource_id: str) -> str | None:
    index = endpoint.get("first_index")
    if type(index) is not int or not 0 <= index < len(events):
        return None
    fields = (events[index].get("resources") or {}).get(resource_id)
    if not isinstance(fields, dict):
        return None
    return frozen_module.field_sha256(fields)


def expected_hash_for(apply_hashes: dict, resource_id: str) -> str | None:
    value = apply_hashes.get(resource_id)
    if isinstance(value, str):
        return value
    good = apply_hashes.get("good")
    return good if isinstance(good, str) else None


def checker_times(events: list, t0_mono: float, after: float | None = None) -> dict:
    signal = None
    write = None
    for event in events:
        if not isinstance(event, dict):
            continue
        if event.get("type") == "read" and event.get("diff_count") and signal is None:
            mono = event.get("mono")
            if (
                isinstance(mono, (int, float))
                and float(mono) >= t0_mono
                and (after is None or float(mono) >= after)
            ):
                signal = {
                    "mono": float(mono),
                    "utc": event.get("utc"),
                    "source": "checker-read",
                }
        if event.get("type") == "apply" and write is None:
            mono = event.get("started_mono")
            if (
                isinstance(mono, (int, float))
                and float(mono) >= t0_mono
                and (after is None or float(mono) >= after)
            ):
                write = {
                    "mono": float(mono),
                    "utc": event.get("started_utc"),
                    "source": "checker-apply",
                }
        if signal is not None and write is not None:
            break
    return {"t_s": signal, "t_a": write}


def argocd_times(application: dict, t0_utc: str | None) -> dict:
    status = application.get("status") if isinstance(application, dict) else None
    started_at = None
    if isinstance(status, dict):
        try:
            started_at = status["operationState"]["startedAt"]
        except (KeyError, TypeError):
            started_at = None
        if not isinstance(started_at, str):
            history = status.get("history")
            if isinstance(history, list) and history:
                last = history[-1] if isinstance(history[-1], dict) else {}
                started_at = last.get("deployStartedAt") or last.get("deployedAt")
    if not isinstance(started_at, str):
        return {"t_s": None, "t_a": None}
    if t0_utc is not None:
        try:
            if datetime.fromisoformat(started_at.replace("Z", "+00:00")) < (
                datetime.fromisoformat(t0_utc.replace("Z", "+00:00")) - timedelta(seconds=2)
            ):
                return {"t_s": None, "t_a": None}
        except ValueError:
            return {"t_s": None, "t_a": None}
    point = {"utc": started_at, "mono": None, "source": "argocd-operation"}
    return {"t_s": point, "t_a": point}


def batch_ok(counts_value: dict, checks: dict, rows: list) -> bool:
    return (
        bool(rows)
        and counts_value.get("planned") == counts_value.get("terminal")
        and counts_value.get("analyzed", 0) > 0
        and all(bool(value) for value in checks.values())
    )
