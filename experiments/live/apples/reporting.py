"""Row formatting, fairness report assembly, and Markdown rendering for apples batches."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, cast

import model

from apples import audit
from apples import frozen as frozen_module
from apples.process import relative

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


def _relative_point(point: dict | None, origin: dict | None) -> float | None:
    if not isinstance(point, dict) or not isinstance(origin, dict):
        return None
    if point.get("mono") is not None and origin.get("mono") is not None:
        return relative(point.get("mono"), origin.get("mono"))
    p_utc = point.get("utc")
    o_utc = origin.get("utc")
    if isinstance(p_utc, str) and isinstance(o_utc, str):
        try:
            delta = (
                datetime.fromisoformat(p_utc.replace("Z", "+00:00"))
                - datetime.fromisoformat(o_utc.replace("Z", "+00:00"))
            ).total_seconds()
        except ValueError:
            return None
        else:
            return delta
    return None


def placeholder_frozen(
    render_sha256: str,
    source_revision: str,
    namespace: str,
) -> frozen_module.Frozen:
    contract_value = model.Contract(
        namespace=namespace,
        quarantine_namespace="unvalidated",
        resources=[],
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


def format_row(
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
    rollback_mono = rollback_request["mono"] if rollback_request else None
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
        "detection_seconds": relative(detection.get("mono"), t0_mono),
        "recovery": recovery,
        "recovery_status": recovery.get("status", "not_observed"),
        "recovery_seconds": relative(recovery.get("first_mono"), t0_mono),
        "recovery_watch_seconds": relative(recovery.get("watch_first_mono"), t0_mono),
        "recovery_confirm_seconds": relative(recovery.get("confirmed_mono"), t0_mono),
        "rollback_request": rollback_request,
        "rollback": rollback,
        "rollback_seconds": relative(rollback.get("first_mono"), rollback_mono),
        "rollback_watch_seconds": relative(rollback.get("watch_first_mono"), rollback_mono),
        "rollback_confirm_seconds": relative(rollback.get("confirmed_mono"), rollback_mono),
        "controller_signal_seconds": _relative_point(
            audit_evidence.get("t_s"), rollback_request if cell.scenario == "H" else t0
        ),
        "controller_write_seconds": _relative_point(
            audit_evidence.get("t_a"), rollback_request if cell.scenario == "H" else t0
        ),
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


def _check_same_manifest_pairs(rows: list) -> tuple[bool, list, list]:
    pairs: dict = {}
    for row in rows:
        key = (row.get("scenario"), row.get("rep"), row.get("interval_seconds"))
        pairs.setdefault(key, {})[row.get("arm")] = row
    mismatches = []
    unverified = []
    complete = 0
    for key, pair in pairs.items():
        if len(pair) != 2:
            continue
        left = pair.get("gitops") or {}
        right = pair.get("imperative") or {}
        if not (left.get("observed_manifest_sha256") and right.get("observed_manifest_sha256")):
            unverified.append(key)
            continue
        complete += 1
        if left.get("observed_manifest_sha256") != right.get(
            "observed_manifest_sha256"
        ) or left.get("observed_manifest_sha256") != left.get("expected_observed_manifest_sha256"):
            mismatches.append(key)
    return bool(complete) and not mismatches, unverified, mismatches


def _coverage_summary(rows: list) -> dict:
    coverage_rows = [row for row in rows if row.get("scenario") == "I"]
    summary = {}
    for arm in ("gitops", "imperative"):
        arm_rows = [row for row in coverage_rows if row.get("arm") == arm]
        summary[arm] = {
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
    return summary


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
    same_manifest, same_unverified, same_mismatches = _check_same_manifest_pairs(rows)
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
        bool(item.get("good_image")) and bool(item.get("bad_image")) for item in h_references
    )
    reset_ok = (
        bool(analyzed)
        and all((row.get("reset") or {}).get("verified") is True for row in analyzed)
        and all(
            (row.get("i_reset") or {}).get("ok") is True
            for row in rows
            if row.get("scenario") == "I"
        )
    )
    secret_hits: list = []
    for row in rows:
        secret_hits.extend((row.get("secret_scan") or {}).get("hits") or [])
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
        "coverage": _coverage_summary(rows),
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
