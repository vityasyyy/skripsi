"""Separate imperative checker process.

The checker watches the same four contract resources in its own process. It
receives a frozen render and generic control files only; it never receives a
scenario name or injection label. On a watch event it compares the cached live
state with the desired contract and applies the full frozen manifest for every
affected resource. A one-shot full-state read initializes the cache; there is no
periodic resource poll.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, TextIO

import model
import transport

from apples import frozen as frozen_module

REAPPLY_COOLDOWN_SECONDS = 5.0
CONTROL_POLL_SECONDS = 0.25


class CheckerError(Exception):
    """The checker could not enforce the desired state."""


def _read_json(path: Path, attempts: int = 3) -> dict | None:
    for attempt in range(attempts):
        try:
            text = path.read_text()
        except FileNotFoundError:
            return None
        except OSError as error:
            raise CheckerError(f"cannot read {path.name}: {type(error).__name__}") from None
        try:
            value = json.loads(text)
        except ValueError:
            if attempt + 1 == attempts:
                raise CheckerError(f"{path.name} is not valid JSON") from None
            time.sleep(0.01)
            continue
        if not isinstance(value, dict):
            raise CheckerError(f"{path.name} must be a JSON object")
        return value
    return None


def _drain_stderr(process: Any, sink: list) -> None:
    stream = getattr(process, "stderr", None)
    if stream is None:
        return
    try:
        for line in stream:
            text = str(line).strip()
            if text:
                sink.append(text[:300])
                del sink[:-20]
    except (OSError, ValueError):
        return


def release_image(control_dir: Path) -> str | None:
    payload = _read_json(control_dir / "release.json")
    if payload is None:
        return None
    image = payload.get("image")
    if not isinstance(image, str) or not image.strip():
        raise CheckerError("release.json must contain a non-empty image")
    return image


class Checker:
    """Watch the scoped resources and apply full manifests on mismatch."""

    def __init__(
        self,
        contract: frozen_module.Frozen,
        kubectl: transport.Kubectl,
        clock: model.Clock,
        control_dir: Path,
        out_path: Path,
        interval: float,
        horizon: float,
        watch_launcher: Any = subprocess.Popen,
        initial_added_timeout: float = 20.0,
    ) -> None:
        self.contract = contract
        self.kubectl = kubectl
        self.clock = clock
        self.control_dir = control_dir
        self.out_path = out_path
        self.interval = interval
        self.horizon = horizon
        self.watch_launcher = watch_launcher
        self.initial_added_timeout = initial_added_timeout
        self._stop = False
        self._stop_event = threading.Event()
        self._writer: TextIO | None = None
        self._lock = threading.Lock()
        self._apply_lock = threading.Lock()
        self._cache: dict[str, dict] = {}
        self._last_mode: str | None = None
        self._last_apply: dict[tuple, float] = {}
        self._handles: list = []
        self._threads: list = []
        self._first_added = {item["id"]: threading.Event() for item in contract.contract.resources}
        self._watch_last_event: dict[str, float] = {}
        self._watch_exit: dict[str, float] = {}
        self._watch_failures = 0
        self.reads = 0
        self.writes = 0
        self.failures = 0
        self.error: Exception | None = None

    def _write(self, payload: dict) -> None:
        assert self._writer is not None
        with self._lock:
            self._writer.write(json.dumps(payload, sort_keys=True, default=str) + "\n")
            self._writer.flush()

    def _expected(self) -> dict:
        return {item["id"]: item for item in self.contract.contract.resources}

    def _read_objects(self) -> list:
        objects = []
        for resource in self.contract.contract.resources:
            payload, _ = self.kubectl.read(
                resource["kind"], resource["name"], self.contract.namespace
            )
            if payload is not None:
                objects.append(payload)
        self.reads += 1
        return objects

    def _desired(self, image: str | None) -> tuple[list, str]:
        resources = frozen_module.desired_contract(self.contract, image)
        return resources, "release" if image else "frozen"

    def _manifest(self, resource_id: str, image: str | None) -> dict:
        return frozen_module.apply_manifest(
            self.contract, resource_id, image if resource_id.startswith("Deployment/") else None
        )

    def _apply(self, resource_id: str, image: str | None, diffs: list) -> None:
        with self._apply_lock:
            manifest = self._manifest(resource_id, image)
            digest = frozen_module.manifest_sha256(manifest)
            replace = resource_id.startswith("SealedSecret/") and any(
                str(diff.get("path", "")).startswith("/metadata/annotations/")
                for diff in diffs
                if diff.get("resource") == resource_id
            )
            started = self.clock.now()
            result = self.kubectl.replace(manifest) if replace else self.kubectl.apply(manifest)
            finished = self.clock.now()
            self.writes += 1
            self._last_apply[(resource_id, digest)] = finished.mono
            if not result.ok:
                self.failures += 1
            self._write(
                {
                    "type": "apply",
                    "resource": resource_id,
                    "mode": "full-manifest",
                    "method": "replace" if replace else "apply",
                    "manifest_sha256": digest,
                    "argv": list(result.argv),
                    "returncode": result.returncode,
                    "ok": result.ok,
                    "started_mono": started.mono,
                    "started_utc": started.utc,
                    "finished_mono": finished.mono,
                    "finished_utc": finished.utc,
                    "stderr": result.stderr[:300],
                    "release_image": image,
                }
            )

    def _evaluate(self, trigger: str) -> None:
        image = release_image(self.control_dir)
        resources, mode = self._desired(image)
        if mode != self._last_mode:
            self._write(
                {
                    "type": "mode",
                    "mode": mode,
                    "release_image": image,
                    "mono": self.clock.now().mono,
                    "utc": self.clock.now().utc,
                }
            )
            self._last_mode = mode
        with self._lock:
            objects = list(self._cache.values())
        diffs, _ = frozen_module.diffs_against(resources, objects)
        if not diffs:
            return
        self._write(
            {
                "type": "read",
                "armed": (self.control_dir / "armed.json").exists(),
                "diff_count": len(diffs),
                "resources": frozen_module.affected_resources(diffs),
                "trigger": trigger,
                "mono": self.clock.now().mono,
                "utc": self.clock.now().utc,
            }
        )
        if not (self.control_dir / "armed.json").exists():
            return
        for resource_id in frozen_module.affected_resources(diffs):
            manifest = self._manifest(resource_id, image)
            digest = frozen_module.manifest_sha256(manifest)
            last = self._last_apply.get((resource_id, digest))
            now = self.clock.now().mono
            if last is not None and now - last < REAPPLY_COOLDOWN_SECONDS:
                continue
            self._apply(resource_id, image, diffs)

    def cycle(self) -> None:
        """Initialize the cache and evaluate once; retained for unit tests."""
        objects = self._read_objects()
        with self._lock:
            self._cache = {
                frozen_module.object_identity(obj): obj
                for obj in objects
                if frozen_module.object_identity(obj)
            }
        self._evaluate("full-state")

    def _watch_loop(self, resource_id: str, kind: str, name: str) -> None:
        argv = [
            "kubectl",
            "get",
            kind,
            name,
            "-n",
            self.contract.namespace,
            "--watch",
            "--output-watch-events",
            "-o",
            "json",
            "--request-timeout=300s",
        ]
        started = self.clock.now().mono
        restart = 0
        while not self._stop_event.is_set():
            restart += 1
            now = self.clock.now().mono
            last_exit = self._watch_exit.get(resource_id)
            self._write(
                {
                    "type": "watch_health",
                    "resource": resource_id,
                    "event": "start" if restart == 1 else "restart",
                    "restart": restart,
                    "downtime_seconds": (None if last_exit is None else max(0.0, now - last_exit)),
                    "mono": now,
                    "utc": self.clock.now().utc,
                }
            )
            try:
                process = self.watch_launcher(
                    argv,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    bufsize=1,
                )
            except OSError as error:
                self._watch_failures += 1
                self._write(
                    {
                        "type": "watch_health",
                        "resource": resource_id,
                        "event": "error",
                        "error": f"{type(error).__name__}: {error}",
                        "mono": self.clock.now().mono,
                        "utc": self.clock.now().utc,
                    }
                )
                if self._watch_failures >= 3:
                    self.error = CheckerError("watch could not start repeatedly")
                    self._stop_event.set()
                    return
                self._stop_event.wait(0.5)
                continue
            with self._lock:
                self._handles.append(process)
            stderr_lines: list = []
            drain = threading.Thread(
                target=_drain_stderr, args=(process, stderr_lines), daemon=True
            )
            drain.start()
            try:
                for line in process.stdout or []:
                    if self._stop_event.is_set():
                        break
                    try:
                        payload = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(payload, dict):
                        continue
                    event_type = payload.get("type")
                    obj = payload.get("object")
                    if event_type not in ("ADDED", "MODIFIED", "DELETED"):
                        continue
                    now = self.clock.now().mono
                    last = self._watch_last_event.get(resource_id)
                    self._watch_last_event[resource_id] = now
                    with self._lock:
                        if event_type == "DELETED" or not isinstance(obj, dict):
                            self._cache.pop(resource_id, None)
                        else:
                            self._cache[resource_id] = obj
                    if event_type == "ADDED" and not self._first_added[resource_id].is_set():
                        self._first_added[resource_id].set()
                        self._write(
                            {
                                "type": "watch_health",
                                "resource": resource_id,
                                "event": "first_added",
                                "mono": now,
                                "utc": self.clock.now().utc,
                                "silence_seconds": None if last is None else now - last,
                            }
                        )
                    self._evaluate("watch:" + str(event_type))
                if not self._first_added[resource_id].is_set():
                    self._watch_failures += 1
                if self._watch_failures >= 3:
                    self.error = CheckerError("watch failed before its initial ADDED")
                    self._stop_event.set()
            finally:
                with contextlib.suppress(OSError):
                    process.terminate()
                drain.join(timeout=1.0)
                finished = self.clock.now().mono
                last = self._watch_last_event.get(resource_id)
                self._write(
                    {
                        "type": "watch_health",
                        "resource": resource_id,
                        "event": "exit",
                        "started_mono": started,
                        "finished_mono": finished,
                        "gap_seconds": (None if last is None else max(0.0, finished - last)),
                        "returncode": process.poll(),
                        "stderr": " | ".join(stderr_lines),
                    }
                )
            if not self._stop_event.is_set():
                self._stop_event.wait(0.5)

    def _check_stop(self) -> bool:
        if self._stop_event.is_set():
            return True
        if (self.control_dir / "stop").exists():
            self._stop_event.set()
            return True
        if self.clock.now().mono >= self._deadline:
            self._stop_event.set()
            return True
        return False

    def run(self) -> int:
        self.out_path.parent.mkdir(parents=True, exist_ok=True)
        self._deadline = self.clock.now().mono + self.horizon
        try:
            self._writer = self.out_path.open("w")
            self._write(
                {
                    "type": "ready",
                    "pid": os.getpid(),
                    "mono": self.clock.now().mono,
                    "utc": self.clock.now().utc,
                }
            )
            objects = self._read_objects()
            with self._lock:
                self._cache = {
                    frozen_module.object_identity(obj): obj
                    for obj in objects
                    if frozen_module.object_identity(obj)
                }
            for resource_id, resource in self._expected().items():
                thread = threading.Thread(
                    target=self._watch_loop,
                    args=(resource_id, resource["kind"], resource["name"]),
                    daemon=True,
                )
                thread.start()
                self._threads.append(thread)
            self._evaluate("startup")
            deadline = self.clock.now().mono + self.initial_added_timeout
            for event in self._first_added.values():
                remaining = max(0.0, deadline - self.clock.now().mono)
                if not event.wait(remaining):
                    self.error = CheckerError("watch did not deliver an initial ADDED in time")
                    self._stop_event.set()
                    break
            while not self._check_stop():
                self._evaluate("control")
                time.sleep(CONTROL_POLL_SECONDS)
            if self.error is not None:
                with contextlib.suppress(Exception):
                    self._write(
                        {
                            "type": "error",
                            "error": f"{type(self.error).__name__}: {self.error}",
                            "mono": self.clock.now().mono,
                            "utc": self.clock.now().utc,
                        }
                    )
                return 1
            return 0
        except Exception as error:
            self.error = error
            with contextlib.suppress(Exception):
                self._write(
                    {
                        "type": "error",
                        "error": f"{type(error).__name__}: {error}",
                        "mono": self.clock.now().mono,
                        "utc": self.clock.now().utc,
                    }
                )
            return 1
        else:
            return 0
        finally:
            self._stop_event.set()
            for process in self._handles:
                with contextlib.suppress(OSError):
                    process.terminate()
            for thread in self._threads:
                thread.join(timeout=2.0)
            if self._writer is not None:
                try:
                    self._write(
                        {
                            "type": "stop",
                            "pid": os.getpid(),
                            "read_count": self.reads,
                            "write_count": self.writes,
                            "failure_count": self.failures,
                            "error": f"{type(self.error).__name__}: {self.error}"
                            if self.error
                            else None,
                            "mono": self.clock.now().mono,
                            "utc": self.clock.now().utc,
                        }
                    )
                finally:
                    self._writer.close()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--namespace", required=True)
    parser.add_argument("--render-file", required=True)
    parser.add_argument("--render-sha256", required=True)
    parser.add_argument("--source-revision", required=True)
    parser.add_argument("--control-dir", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--interval", type=float, default=1.0)
    parser.add_argument("--horizon", type=float, default=420.0)
    parser.add_argument("--pid-file")
    args = parser.parse_args(argv)
    if args.interval <= 0 or args.horizon <= 0:
        parser.error("--interval and --horizon must be positive")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        contract_value = frozen_module.load(
            args.render_file, args.render_sha256, args.source_revision, args.namespace
        )
    except frozen_module.FrozenError as error:
        print(f"checker refused: {error}", file=sys.stderr)
        return 2
    clock = model.Clock()
    control_dir = Path(args.control_dir)
    control_dir.mkdir(parents=True, exist_ok=True)
    if args.pid_file:
        Path(args.pid_file).write_text(str(os.getpid()) + "\n")
    checker = Checker(
        contract_value,
        transport.Kubectl(clock),
        clock,
        control_dir,
        Path(args.out),
        args.interval,
        args.horizon,
    )

    def stop_handler(_signum: int, _frame: object) -> None:
        checker._stop_event.set()

    signal.signal(signal.SIGTERM, stop_handler)
    signal.signal(signal.SIGINT, stop_handler)
    return checker.run()


if __name__ == "__main__":
    sys.exit(main())
