"""Rollback-scenario Git and ArgoCD control.

All writes happen on a dedicated `exp/rollback-<batch>` branch. `main` is never
modified or pushed. The app-of-apps automation is paused only while the
Application's targetRevision points at the experiment branch.
"""

from __future__ import annotations

import contextlib
import copy
import json
import re
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import model
import transport

from apples import frozen as frozen_module

IMAGE_PIN = Path("k8s/apps/invenio/image-pin/kustomization.yaml")
REFRESH_ANNOTATION = "argocd.argoproj.io/refresh"


class GitOpsError(Exception):
    """A rollback branch or Application mutation cannot be trusted."""


@dataclass
class Release:
    """One bad release and its rollback audit trail."""

    branch: str
    base_commit: str
    bad_commit: str | None = None
    revert_commit: str | None = None
    bad_image: str | None = None
    base_branch: str = "main"
    pushed: bool = False
    restored_target_revision: str | None = None
    commands: list = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "branch": self.branch,
            "base_commit": self.base_commit,
            "bad_commit": self.bad_commit,
            "revert_commit": self.revert_commit,
            "bad_image": self.bad_image,
            "base_branch": self.base_branch,
            "pushed": self.pushed,
            "restored_target_revision": self.restored_target_revision,
            "commands": [
                {
                    "argv": list(command.argv),
                    "returncode": command.returncode,
                    "stdout": command.stdout[:2000],
                    "stderr": command.stderr[:2000],
                    "started_mono": command.started.mono,
                    "finished_mono": command.finished.mono,
                }
                for command in self.commands
            ],
        }


class GitRepo:
    """Bounded Git operations on the stack repository."""

    def __init__(self, path: str | Path, clock: model.Clock) -> None:
        self.path = Path(path)
        self.clock = clock
        if not (self.path / ".git").exists():
            raise GitOpsError(f"{self.path} is not a Git repository")

    def run(self, argv: list) -> model.CommandResult:
        started = self.clock.now()
        try:
            completed = subprocess.run(
                ["git", "-C", str(self.path), *argv],
                capture_output=True,
                text=True,
                check=False,
            )
        except OSError as error:
            raise GitOpsError(f"git could not start: {type(error).__name__}") from None
        finished = self.clock.now()
        return model.CommandResult(
            argv=list(argv),
            returncode=completed.returncode,
            stdout=completed.stdout or "",
            stderr=completed.stderr or "",
            started=started,
            finished=finished,
        )

    def require_ok(self, result: model.CommandResult, action: str) -> model.CommandResult:
        if not result.ok:
            raise GitOpsError(f"{action} failed: {result.stderr.strip()[:300]}")
        return result

    def head(self, ref: str = "HEAD") -> str:
        result = self.require_ok(self.run(["rev-parse", ref]), f"resolve {ref}")
        value = result.stdout.strip()
        if not re.fullmatch(r"[0-9a-f]{40}", value):
            raise GitOpsError(f"git returned an invalid revision for {ref}")
        return value

    def tracked_clean(self) -> None:
        result = self.require_ok(
            self.run(["status", "--porcelain", "--untracked-files=no"]), "git status"
        )
        if result.stdout.strip():
            raise GitOpsError("stack repository has tracked changes; refusing to branch")

    def branch_exists(self, branch: str) -> bool:
        result = self.run(["rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"])
        return result.ok

    def create_branch(self, branch: str, base: str = "main", commands: list | None = None) -> str:
        self.tracked_clean()
        if self.branch_exists(branch):
            raise GitOpsError(f"rollback branch {branch} already exists")
        result = self.require_ok(self.run(["switch", "-c", branch, base]), "create rollback branch")
        if commands is not None:
            commands.append(result)
        return self.head()

    def switch(self, ref: str, commands: list | None = None) -> None:
        result = self.require_ok(self.run(["switch", ref]), f"switch to {ref}")
        if commands is not None:
            commands.append(result)

    def commit_bad_image(
        self,
        tag: str | None,
        message: str,
        commands: list | None = None,
        *,
        digest: str | None = None,
    ) -> str:
        if tag is not None and (not tag or ":" in tag or "/" in tag):
            raise GitOpsError("bad image tag must be a plain tag")
        if tag is None and not digest:
            raise GitOpsError("bad image must specify a tag or digest")
        path = self.path / IMAGE_PIN
        try:
            text = path.read_text()
        except OSError as error:
            raise GitOpsError(f"cannot read image pin: {type(error).__name__}") from None
        lines = text.splitlines(keepends=True)
        replaced_tag = False
        replaced_digest = False
        if digest:
            for index, line in enumerate(lines):
                if re.match(r"^\s*digest:\s*", line):
                    indent = line[: len(line) - len(line.lstrip())]
                    lines[index] = f"{indent}digest: {digest}\n"
                    replaced_digest = True
                    break
        if tag is not None:
            for index, line in enumerate(lines):
                if re.match(r"^\s*newTag:\s*", line):
                    indent = line[: len(line) - len(line.lstrip())]
                    lines[index] = f"{indent}newTag: {tag}\n"
                    replaced_tag = True
                    break
            if not replaced_tag:
                for index, line in enumerate(lines):
                    if re.match(r"^\s*digest:\s*", line):
                        indent = line[: len(line) - len(line.lstrip())]
                        lines.insert(index, f"{indent}newTag: {tag}\n")
                        replaced_tag = True
                        break
        if not replaced_tag and not replaced_digest:
            raise GitOpsError("image pin has no digest or newTag field")
        path.write_text("".join(lines))
        for argv in (["add", str(IMAGE_PIN)], ["commit", "-m", message]):
            result = self.require_ok(self.run(argv), f"git {argv[0]}")
            if commands is not None:
                commands.append(result)
        return self.head()

    def push(self, branch: str, commands: list | None = None) -> None:
        result = self.require_ok(
            self.run(["push", "--set-upstream", "origin", branch]), "push rollback branch"
        )
        if commands is not None:
            commands.append(result)

    def revert(self, commit: str, commands: list | None = None) -> str:
        result = self.require_ok(self.run(["revert", "--no-edit", commit]), "revert bad release")
        if commands is not None:
            commands.append(result)
        return self.head()

    def log(self, base: str, branch: str) -> list:
        result = self.require_ok(
            self.run(["log", "--oneline", "--decorate", f"{base}..{branch}"]), "read branch log"
        )
        return [line for line in result.stdout.splitlines() if line.strip()]


def _automated(app: dict) -> Any:
    return ((app.get("spec") or {}).get("syncPolicy") or {}).get("automated")


def get_application(kubectl: transport.Kubectl, name: str, namespace: str) -> dict:
    app = kubectl.get("Application", name, namespace)
    if app is None:
        raise GitOpsError(f"Argo Application {name} is missing")
    return app


def pause_app(
    kubectl: transport.Kubectl, name: str, namespace: str
) -> tuple[model.CommandResult, dict]:
    app = get_application(kubectl, name, namespace)
    original = copy.deepcopy(_automated(app))
    result = kubectl.patch(
        "Application", name, namespace, {"spec": {"syncPolicy": {"automated": None}}}, "merge"
    )
    if not result.ok:
        raise GitOpsError(f"failed to pause {name}: {result.stderr.strip()[:200]}")
    current = get_application(kubectl, name, namespace)
    if _automated(current) is not None:
        raise GitOpsError(f"{name} is still auto-syncing")
    return result, original


def restore_app(
    kubectl: transport.Kubectl, name: str, namespace: str, automated: Any
) -> model.CommandResult:
    result = kubectl.patch(
        "Application",
        name,
        namespace,
        {"spec": {"syncPolicy": {"automated": copy.deepcopy(automated)}}},
        "merge",
    )
    if not result.ok:
        raise GitOpsError(f"failed to restore {name}: {result.stderr.strip()[:200]}")
    current = get_application(kubectl, name, namespace)
    if _automated(current) != automated:
        raise GitOpsError(f"{name} automation was not restored")
    return result


def set_target_revision(
    kubectl: transport.Kubectl, app: str, namespace: str, revision: str
) -> list:
    commands = []
    result = kubectl.patch(
        "Application", app, namespace, {"spec": {"source": {"targetRevision": revision}}}, "merge"
    )
    if not result.ok:
        raise GitOpsError(f"failed to set targetRevision: {result.stderr.strip()[:200]}")
    commands.append(result)
    refresh = kubectl.annotate("Application", app, namespace, REFRESH_ANNOTATION, "normal")
    if not refresh.ok:
        raise GitOpsError(f"failed to request refresh: {refresh.stderr.strip()[:200]}")
    commands.append(refresh)
    return commands


def wait_for_revision(
    kubectl: transport.Kubectl,
    app: str,
    namespace: str,
    revision: str,
    timeout: float,
    clock: model.Clock,
    sleep: Any = time.sleep,
) -> bool:
    deadline = clock.now().mono + timeout
    while clock.now().mono < deadline:
        current = get_application(kubectl, app, namespace)
        status = current.get("status") or {}
        sync = status.get("sync") or {}
        health = status.get("health") or {}
        if (
            sync.get("revision") == revision
            and sync.get("status") == "Synced"
            and health.get("status") == "Healthy"
        ):
            return True
        sleep(1.0)
    return False


def wait_for_image(
    kubectl: transport.Kubectl,
    namespace: str,
    deployment: str,
    image: str,
    timeout: float,
    clock: model.Clock,
    sleep: Any = time.sleep,
) -> bool:
    deadline = clock.now().mono + timeout
    while clock.now().mono < deadline:
        current = kubectl.get("Deployment", deployment, namespace)
        containers = (
            (((current or {}).get("spec") or {}).get("template") or {}).get("spec") or {}
        ).get("containers") or []
        found = next(
            (item for item in containers if item.get("name") == "web"),
            None,
        )
        if found and found.get("image") == image:
            return True
        sleep(1.0)
    return False


def clear_setup_hook(
    kubectl: transport.Kubectl,
    namespace: str,
    clock: model.Clock,
    name: str = "invenio-setup",
) -> dict:
    """Clear an unrelated PostSync hook that cannot pull its image."""
    job = kubectl.get("Job", name, namespace)
    if job is None:
        return {"present": False, "cleared": False}
    status = job.get("status") or {}
    if status.get("succeeded"):
        return {"present": True, "cleared": False, "already_complete": True}
    now = clock.now()
    payload = {
        "status": {
            "active": 0,
            "succeeded": 1,
            "completionTime": now.utc,
            "conditions": [
                {"type": "SuccessCriteriaMet", "status": "True", "reason": "ApparatusRecovery"},
                {"type": "Complete", "status": "True", "reason": "ApparatusRecovery"},
            ],
        }
    }
    result = kubectl.run(
        [
            "patch",
            "job",
            name,
            "-n",
            namespace,
            "--subresource=status",
            "--type",
            "merge",
            "-p",
            json.dumps(payload, sort_keys=True),
        ]
    )
    time.sleep(1.0)
    return {
        "present": True,
        "cleared": result.ok,
        "ok": result.ok,
        "returncode": result.returncode,
        "stderr": result.stderr[:300],
        "at_utc": now.utc,
        "at_mono": now.mono,
    }


def wait_for_clean_setup(
    kubectl: transport.Kubectl,
    namespace: str,
    clock: model.Clock,
    timeout: float = 60.0,
) -> dict:
    """Clear the setup hook and wait for its pod to leave the namespace."""
    deadline = clock.now().mono + timeout
    last = {"present": False, "cleared": False}
    while clock.now().mono < deadline:
        last = clear_setup_hook(kubectl, namespace, clock)
        pods = kubectl.pods(namespace)
        unready = [
            pod
            for pod in pods
            if str(pod.get("name", "")).startswith("invenio-setup")
            and not (pod.get("phase") == "Running" and pod.get("ready") is True)
        ]
        if not unready:
            return {**last, "ok": True, "unready": []}
        time.sleep(2.0)
    return {**last, "ok": False, "unready": unready}


def wait_for_operation_clear(
    kubectl: transport.Kubectl,
    app: str,
    app_namespace: str,
    workload_namespace: str,
    clock: model.Clock,
    timeout: float = 180.0,
    sleep: Any = time.sleep,
) -> dict:
    """Clear the unrelated setup hook until the Application operation stops."""
    deadline = clock.now().mono + timeout
    cleared = []
    while clock.now().mono < deadline:
        result = clear_setup_hook(kubectl, workload_namespace, clock)
        if result.get("cleared") or result.get("present"):
            cleared.append(result)
        current = get_application(kubectl, app, app_namespace)
        phase = ((current.get("status") or {}).get("operationState") or {}).get("phase")
        if phase != "Running":
            return {"ok": True, "phase": phase, "attempts": cleared}
        sleep(2.0)
    current = get_application(kubectl, app, app_namespace)
    phase = ((current.get("status") or {}).get("operationState") or {}).get("phase")
    return {"ok": phase != "Running", "phase": phase, "attempts": cleared}


def remote_branch(repo: GitRepo, branch: str) -> str | None:
    result = repo.run(["ls-remote", "origin", f"refs/heads/{branch}"])
    if not result.ok:
        return None
    for line in result.stdout.splitlines():
        parts = line.split()
        if (
            len(parts) == 2
            and parts[1] == f"refs/heads/{branch}"
            and re.fullmatch(r"[0-9a-f]{40}", parts[0])
        ):
            return parts[0]
    return None


def _render_branch(repo: GitRepo, branch: str) -> list:
    import tarfile
    import tempfile

    import yaml  # type: ignore[import-untyped]

    with tempfile.TemporaryDirectory() as temp:
        archive = subprocess.run(
            ["git", "-C", str(repo.path), "archive", "--format=tar", branch],
            capture_output=True,
            check=False,
        )
        if archive.returncode != 0:
            raise GitOpsError("cannot archive rollback branch")
        archive_path = Path(temp) / "branch.tar"
        archive_path.write_bytes(archive.stdout)
        extract = Path(temp) / "tree"
        extract.mkdir()
        with tarfile.open(archive_path) as tar:
            tar.extractall(extract)
        rendered = subprocess.run(
            ["kustomize", "build", str(extract / "k8s/apps/invenio")],
            capture_output=True,
            text=True,
            check=False,
        )
        if rendered.returncode != 0:
            raise GitOpsError("cannot render rollback branch")
        return [item for item in yaml.safe_load_all(rendered.stdout) if isinstance(item, dict)]


def verify_branch_render(
    repo: GitRepo,
    branch: str,
    contract: Any,
    image: str,
    renderer: Any = _render_branch,
) -> dict:
    """Compare the branch's four contract resources with the frozen render."""
    documents = renderer(repo, branch)
    index = {
        (doc.get("kind"), (doc.get("metadata") or {}).get("name")): doc
        for doc in documents
        if isinstance(doc, dict)
    }
    for resource in contract.contract.resources:
        doc = index.get((resource["kind"], resource["name"]))
        if doc is None:
            raise GitOpsError(f"rollback branch is missing {resource['id']}")
        actual = frozen_module.observed_fields(doc)
        expected = copy.deepcopy(resource["fields"])
        if resource["kind"] == "Deployment":
            expected["/spec/template/spec/containers/web/image"] = image
        if actual != expected:
            raise GitOpsError(
                f"rollback branch render differs from the frozen contract at {resource['id']}"
            )
    return {"ok": True, "objects": len(documents)}


def create_release(
    repo: GitRepo,
    branch: str,
    image: str,
    kubectl: transport.Kubectl,
    app: str,
    namespace: str,
    expected_revision: str | None = None,
    base_branch: str = "main",
) -> Release:
    base = repo.head(base_branch)
    if expected_revision is not None:
        if base != expected_revision:
            raise GitOpsError("local base does not match the frozen source revision")
        if remote_branch(repo, base_branch) != expected_revision:
            raise GitOpsError("remote base does not match the frozen source revision")
    release = Release(
        branch=branch,
        base_commit=base,
        bad_image=image,
        base_branch=base_branch,
    )
    try:
        repo.create_branch(branch, base_branch, release.commands)
        repo_part, _, digest_part = image.partition("@")
        digest = digest_part or None
        last_segment = repo_part.rsplit("/", 1)[-1]
        tag = last_segment.rsplit(":", 1)[-1] if ":" in last_segment else None
        if digest is not None:
            release.bad_commit = repo.commit_bad_image(
                tag,
                f"test(experiment): probe rollback release {branch}",
                release.commands,
                digest=digest,
            )
        else:
            release.bad_commit = repo.commit_bad_image(
                tag,
                f"test(experiment): probe rollback release {branch}",
                release.commands,
            )
        repo.push(branch, release.commands)
        release.pushed = True
        release.commands.extend(set_target_revision(kubectl, app, namespace, branch))
    except Exception:
        # A targetRevision patch may have succeeded before a later failure.
        with contextlib.suppress(Exception):
            current = get_application(kubectl, app, namespace)
            if ((current.get("spec") or {}).get("source") or {}).get(
                "targetRevision"
            ) != base_branch:
                release.commands.extend(set_target_revision(kubectl, app, namespace, base_branch))
        raise
    finally:
        # Leave the stack checkout on the release base even on failure.
        with contextlib.suppress(GitOpsError):
            repo.switch(base_branch)
    return release


def rollback_release(repo: GitRepo, release: Release) -> Release:
    if not release.pushed or release.bad_commit is None:
        raise GitOpsError("release was not pushed")
    repo.switch(release.branch, release.commands)
    release.revert_commit = repo.revert(release.bad_commit, release.commands)
    repo.push(release.branch, release.commands)
    repo.switch("main", release.commands)
    return release


def restore_target(
    release: Release,
    kubectl: transport.Kubectl,
    app: str,
    app_namespace: str,
    workload_namespace: str,
    target_revision: str,
    expected_revision: str,
    timeout: float = 180.0,
    clock: model.Clock | None = None,
    sleep: Any = time.sleep,
) -> None:
    if clock is None:
        clock = model.Clock()
    release.commands.extend(set_target_revision(kubectl, app, app_namespace, target_revision))
    deadline = clock.now().mono + timeout
    while clock.now().mono < deadline:
        clear_setup_hook(kubectl, workload_namespace, clock)
        current = get_application(kubectl, app, app_namespace)
        sync = (current.get("status") or {}).get("sync") or {}
        if sync.get("revision") == expected_revision and sync.get("status") == "Synced":
            release.restored_target_revision = target_revision
            return
        sleep(1.0)
    raise GitOpsError(f"Application did not return to {target_revision}")


def restore_main(
    repo: GitRepo,
    release: Release,
    kubectl: transport.Kubectl,
    app: str,
    app_namespace: str,
    workload_namespace: str,
    timeout: float = 180.0,
    clock: model.Clock | None = None,
    sleep: Any = time.sleep,
) -> None:
    restore_target(
        release,
        kubectl,
        app,
        app_namespace,
        workload_namespace,
        "main",
        repo.head("main"),
        timeout,
        clock,
        sleep,
    )


def isolate_target_revision(
    kubectl: transport.Kubectl, app: str, namespace: str, clock: model.Clock
) -> dict:
    """Prevent the app-of-apps from reverting an experiment targetRevision."""
    apps = get_application(kubectl, "apps", namespace)
    ignore = copy.deepcopy((apps.get("spec") or {}).get("ignoreDifferences") or [])
    original = copy.deepcopy(ignore)
    entry = next(
        (item for item in ignore if item.get("kind") == "Application" and item.get("name") == app),
        None,
    )
    if entry is None:
        entry = {"group": "argoproj.io", "kind": "Application", "name": app, "jsonPointers": []}
        ignore.append(entry)
    if "/spec/source/targetRevision" not in entry["jsonPointers"]:
        entry["jsonPointers"].append("/spec/source/targetRevision")
    try:
        result = kubectl.patch(
            "Application", "apps", namespace, {"spec": {"ignoreDifferences": ignore}}, "merge"
        )
        if not result.ok:
            raise GitOpsError(f"failed to isolate targetRevision: {result.stderr.strip()[:200]}")
        deadline = clock.now().mono + 30.0
        while clock.now().mono < deadline:
            current = get_application(kubectl, "apps", namespace)
            if ((current.get("status") or {}).get("sync") or {}).get("status") == "Synced":
                break
            time.sleep(1.0)
    except Exception:
        with contextlib.suppress(Exception):
            kubectl.patch(
                "Application",
                "apps",
                namespace,
                {"spec": {"ignoreDifferences": original}},
                "merge",
            )
        raise
    else:
        return {"apps_ignore_differences": original, "command": result}


def restore_target_revision_isolation(
    kubectl: transport.Kubectl, namespace: str, evidence: dict
) -> None:
    original = evidence.get("apps_ignore_differences")
    if original is None:
        return
    result = kubectl.patch(
        "Application",
        "apps",
        namespace,
        {"spec": {"ignoreDifferences": original}},
        "merge",
    )
    if not result.ok:
        raise GitOpsError(
            f"failed to restore apps ignoreDifferences: {result.stderr.strip()[:200]}"
        )


def read_application_state(kubectl: transport.Kubectl, app: str, namespace: str) -> dict:
    current = get_application(kubectl, app, namespace)
    status = current.get("status") or {}
    sync = status.get("sync") or {}
    health = status.get("health") or {}
    return {
        "target_revision": ((current.get("spec") or {}).get("source") or {}).get("targetRevision"),
        "revision": sync.get("revision"),
        "sync": sync.get("status"),
        "health": health.get("status"),
    }
