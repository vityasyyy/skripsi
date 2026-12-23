#!/usr/bin/env python3
"""Run 5 repetitions of GitOps rollback with ArgoCD /api/webhook delivery.

Uses the exact frozen render, neutral observer, and rollback contract from
apples-live-20261203, adding a real GitHub-format push webhook POST to
argocd-server /api/webhook immediately after git push of the revert commit.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

LIVE_ROOT = Path(__file__).resolve().parents[1]
if str(LIVE_ROOT) not in sys.path:
    sys.path.insert(0, str(LIVE_ROOT))

import model  # noqa: E402
import transport  # noqa: E402

from apples import frozen as frozen_module  # noqa: E402
from apples import gitops  # noqa: E402
from apples import observer as observer_module  # noqa: E402
from apples import preflight as preflight_module  # noqa: E402
from apples import process as process_module  # noqa: E402

RENDER_FILE = (
    LIVE_ROOT.parent / "evidence-local" / "freeze-20261203-nohook" / "invenio-frozen-render.json"
)
RENDER_SHA256 = "84ab51f27301557effc1b2925a69323fe642e22adc8e6be8bb3f717a47129682"
SOURCE_REVISION = "ab7fd096f32e0423d94de9e19ed68d0ab91e83a1"
EXPERIMENT_BRANCH = "exp/apparatus-no-hook-20261203"
STACK_REPO = Path("/Users/miapalovaara/invenio-rdm-gitops")
APP = "invenio-bootstrap"
ARGOCD_NS = "argocd"
WORKLOAD_NS = "invenio"
BATCH_ID = "webhook-rollback-20261210c"
OUT_DIR = LIVE_ROOT / "runs" / BATCH_ID
REPS = 5
COOLDOWN = 10.0
PORT = 18080


def send_github_webhook(port: int, branch: str, commit: str, clock: model.Clock) -> dict:
    payload = {
        "ref": f"refs/heads/{branch}",
        "after": commit,
        "repository": {
            "html_url": "https://github.com/vityasyyy/invenio-rdm-gitops",
            "clone_url": "https://github.com/vityasyyy/invenio-rdm-gitops.git",
            "full_name": "vityasyyy/invenio-rdm-gitops",
            "default_branch": "main",
        },
        "commits": [
            {
                "id": commit,
                "modified": ["k8s/apps/invenio/image-pin/kustomization.yaml"],
            }
        ],
    }
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/api/webhook",
        data=data,
        headers={
            "Content-Type": "application/json",
            "X-GitHub-Event": "push",
            "User-Agent": "GitHub-Hookshot/thesis-webhook-exp",
        },
        method="POST",
    )
    started = clock.now()
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            status = resp.status
            body = resp.read().decode("utf-8", errors="replace")[:500]
    except urllib.error.HTTPError as err:
        status = err.code
        body = err.read().decode("utf-8", errors="replace")[:500]
    finished = clock.now()
    return {
        "status": status,
        "body": body,
        "started_mono": started.mono,
        "finished_mono": finished.mono,
        "latency_seconds": round(finished.mono - started.mono, 4),
    }


def _probe_healthz(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=2) as resp:
            return resp.status == 200
    except Exception:
        return False


def wait_port_forward(port: int, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if _probe_healthz(port):
            return
        time.sleep(0.25)
    raise RuntimeError(f"port-forward on {port} did not become ready")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 -m experiments webhook",
        description=(
            "Run live GitOps webhook rollback verification (Scenario H with POST /api/webhook)."
        ),
    )
    parser.add_argument(
        "--confirm-live",
        action="store_true",
        required=True,
        help="Required confirmation flag before mutating live cluster/Git state.",
    )
    parser.add_argument("--render-file", default=str(RENDER_FILE))
    parser.add_argument("--render-sha256", default=RENDER_SHA256)
    parser.add_argument("--source-revision", default=SOURCE_REVISION)
    parser.add_argument("--experiment-branch", default=EXPERIMENT_BRANCH)
    parser.add_argument("--stack-repo", default=str(STACK_REPO))
    parser.add_argument("--batch-id", default=BATCH_ID)
    parser.add_argument("--reps", type=int, default=REPS)
    parser.add_argument("--cooldown-seconds", type=float, default=COOLDOWN)
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--bad-image", default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
    render_file = Path(args.render_file)
    render_sha256 = args.render_sha256
    source_revision = args.source_revision
    experiment_branch = args.experiment_branch
    stack_repo = Path(args.stack_repo)
    batch_id = args.batch_id
    reps = args.reps
    cooldown = args.cooldown_seconds
    port = args.port
    out_dir = LIVE_ROOT / "runs" / batch_id
    out_dir.mkdir(parents=True, exist_ok=True)
    clock = model.Clock()
    kubectl = transport.Kubectl(clock)
    contract_value = frozen_module.load(render_file, render_sha256, source_revision, WORKLOAD_NS)
    repo = gitops.GitRepo(stack_repo, clock)

    pf = subprocess.Popen(
        ["kubectl", "-n", ARGOCD_NS, "port-forward", "svc/argocd-server", f"{port}:8080"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    isolation = None
    rows = []
    try:
        wait_port_forward(port)
        print(f"[ready] port-forward to argocd-server active on :{port}", flush=True)

        isolation = gitops.isolate_target_revision(kubectl, APP, ARGOCD_NS, clock)
        gitops.set_target_revision(kubectl, APP, ARGOCD_NS, experiment_branch)
        if not gitops.wait_for_revision(kubectl, APP, ARGOCD_NS, source_revision, 180.0, clock):
            raise RuntimeError("Application did not sync to experiment branch")
        print(
            f"[ready] Application synced to {experiment_branch} ({source_revision[:8]})",
            flush=True,
        )

        bad_image = preflight_module._bad_image(contract_value, batch_id, args.bad_image)
        for rep in range(1, reps + 1):
            run_id = f"{batch_id}-H-webhook-r{rep:02d}"
            cell_dir = out_dir / run_id
            cell_dir.mkdir(parents=True, exist_ok=True)
            observer_out = cell_dir / "observer.jsonl"
            stale_files = (
                observer_out,
                Path(str(observer_out) + ".stop"),
                observer_out.with_suffix(".pid"),
            )
            for stale in stale_files:
                with contextlib.suppress(FileNotFoundError):
                    stale.unlink()
            observer_proc = process_module.launch(
                "observer",
                "apples.observer",
                [
                    "--namespace",
                    WORKLOAD_NS,
                    "--render-file",
                    str(render_file),
                    "--source-revision",
                    source_revision,
                    "--render-sha256",
                    render_sha256,
                    "--out",
                    str(observer_out),
                    "--interval",
                    "1.0",
                    "--horizon",
                    "600",
                ],
                observer_out,
                clock,
            )
            release = None
            try:
                process_module.wait_ready(observer_proc, 15.0)
                branch = f"exp/rollback-{batch_id}-r{rep:02d}"
                t0 = process_module.point(clock)
                t0_mono = t0["mono"]
                release = gitops.create_release(
                    repo,
                    branch,
                    bad_image,
                    kubectl,
                    APP,
                    ARGOCD_NS,
                    source_revision,
                    experiment_branch,
                )
                if not preflight_module.wait_bad_image(kubectl, WORKLOAD_NS, bad_image, 180):
                    raise RuntimeError(f"rep {rep}: ArgoCD did not sync bad release")
                process_module.wait_for(
                    lambda out=observer_out, t0m=t0_mono: preflight_module.observer_detected(
                        process_module.events(out), t0m
                    ),
                    30,
                )
                gitops.wait_for_operation_clear(kubectl, APP, ARGOCD_NS, WORKLOAD_NS, clock, 180)

                if not _probe_healthz(port):
                    with contextlib.suppress(Exception):
                        pf.terminate()
                        pf.wait(timeout=3)
                    pf = subprocess.Popen(
                        [
                            "kubectl",
                            "-n",
                            ARGOCD_NS,
                            "port-forward",
                            "svc/argocd-server",
                            f"{port}:8080",
                        ],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.PIPE,
                        text=True,
                    )
                    wait_port_forward(port)
                rollback_request = process_module.point(clock)
                rollback_request_mono = rollback_request["mono"]
                gitops.rollback_release(repo, release)
                after_push = process_module.point(clock)
                webhook_res = send_github_webhook(port, branch, release.revert_commit or "", clock)

                deadline = rollback_request_mono + 120.0
                endpoints = None
                while clock.now().mono < deadline:
                    if not observer_proc.alive():
                        raise RuntimeError(f"rep {rep}: observer exited early")
                    events = process_module.events(observer_out)
                    endpoints = observer_module.derive_endpoints(
                        events, t0_mono, deadline, rollback_request_mono
                    )
                    if endpoints["rollback"]["status"] == "confirmed":
                        break
                    time.sleep(0.15)
                events = process_module.events(observer_out)
                endpoints = observer_module.derive_endpoints(
                    events, t0_mono, deadline, rollback_request_mono
                )
                rb = endpoints["rollback"]
                rb_sec = (
                    round(rb["first_mono"] - rollback_request_mono, 4)
                    if rb.get("first_mono") is not None
                    else None
                )
                rb_watch_sec = (
                    round(rb["watch_first_mono"] - rollback_request_mono, 4)
                    if rb.get("watch_first_mono") is not None
                    else None
                )
                rb_conf_sec = (
                    round(rb["confirmed_mono"] - rollback_request_mono, 4)
                    if rb.get("confirmed_mono") is not None
                    else None
                )
                git_push_sec = round(after_push["mono"] - rollback_request_mono, 4)
                post_webhook_sec = (
                    round(rb["first_mono"] - webhook_res["finished_mono"], 4)
                    if rb.get("first_mono") is not None
                    else None
                )
                post_webhook_watch_sec = (
                    round(rb["watch_first_mono"] - webhook_res["finished_mono"], 4)
                    if rb.get("watch_first_mono") is not None
                    else None
                )
                row = {
                    "run_id": run_id,
                    "rep": rep,
                    "branch": branch,
                    "experiment_branch": experiment_branch,
                    "bad_image": bad_image,
                    "bad_commit": release.bad_commit,
                    "revert_commit": release.revert_commit,
                    "status": rb.get("status"),
                    "rollback_seconds": rb_sec,
                    "rollback_watch_seconds": rb_watch_sec,
                    "rollback_confirm_seconds": rb_conf_sec,
                    "git_revert_push_seconds": git_push_sec,
                    "webhook_http_status": webhook_res["status"],
                    "webhook_latency_seconds": webhook_res["latency_seconds"],
                    "post_webhook_to_rollback_seconds": post_webhook_sec,
                    "post_webhook_to_rollback_watch_seconds": post_webhook_watch_sec,
                }
                rows.append(row)
                print(
                    f"[rep {rep}/{reps}] status={row['status']} rollback={rb_sec}s "
                    f"(watch={rb_watch_sec}s, git_push={git_push_sec}s, "
                    f"webhook_http={webhook_res['status']}, post_webhook={post_webhook_sec}s)",
                    flush=True,
                )
            finally:
                observer_proc.stop(Path(str(observer_out) + ".stop"))
                if release is not None:
                    gitops.restore_target(
                        release,
                        kubectl,
                        APP,
                        ARGOCD_NS,
                        WORKLOAD_NS,
                        experiment_branch,
                        source_revision,
                        180.0,
                        clock,
                    )
                    gitops.wait_for_operation_clear(
                        kubectl, APP, ARGOCD_NS, WORKLOAD_NS, clock, 120
                    )
            if rep < reps:
                time.sleep(cooldown)
    finally:
        with contextlib.suppress(Exception):
            gitops.set_target_revision(kubectl, APP, ARGOCD_NS, "main")
            gitops.wait_for_revision(kubectl, APP, ARGOCD_NS, repo.head("main"), 180.0, clock)
        if isolation is not None:
            with contextlib.suppress(Exception):
                gitops.restore_target_revision_isolation(kubectl, ARGOCD_NS, isolation)
        with contextlib.suppress(Exception):
            pf.terminate()
            pf.wait(timeout=5)

    valid = [r["rollback_seconds"] for r in rows if r["rollback_seconds"] is not None]
    valid_watch = [
        r["rollback_watch_seconds"] for r in rows if r["rollback_watch_seconds"] is not None
    ]
    post_wh = [
        r["post_webhook_to_rollback_seconds"]
        for r in rows
        if r["post_webhook_to_rollback_seconds"] is not None
    ]
    git_push = [r["git_revert_push_seconds"] for r in rows]
    summary = {
        "batch_id": batch_id,
        "experiment_branch": experiment_branch,
        "source_revision": source_revision,
        "bad_image": bad_image,
        "reps": reps,
        "observed": len(valid),
        "rollback_seconds": {
            "values": valid,
            "median": round(statistics.median(valid), 4) if valid else None,
            "min": round(min(valid), 4) if valid else None,
            "max": round(max(valid), 4) if valid else None,
        },
        "rollback_watch_seconds": {
            "values": valid_watch,
            "median": round(statistics.median(valid_watch), 4) if valid_watch else None,
            "min": round(min(valid_watch), 4) if valid_watch else None,
            "max": round(max(valid_watch), 4) if valid_watch else None,
        },
        "git_revert_push_seconds": {
            "values": git_push,
            "median": round(statistics.median(git_push), 4) if git_push else None,
        },
        "post_webhook_to_rollback_seconds": {
            "values": post_wh,
            "median": round(statistics.median(post_wh), 4) if post_wh else None,
            "min": round(min(post_wh), 4) if post_wh else None,
            "max": round(max(post_wh), 4) if post_wh else None,
        },
        "rows": rows,
    }
    out_path = out_dir / "results.json"
    out_path.write_text(json.dumps(summary, indent=2) + "\n")
    print("\n=== SUMMARY ===", flush=True)
    print(json.dumps(summary, indent=2), flush=True)
    return 0 if len(valid) == reps else 1


if __name__ == "__main__":
    raise SystemExit(main())
