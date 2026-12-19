"""Neutral observer process and its endpoint derivation.

The observer reads only the four contract resources. It never reads ArgoCD
status and never mutates the cluster.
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
from pathlib import Path
from typing import Any, TextIO, cast

import model
import transport

from apples import frozen as frozen_module

RESOURCE_ARGV = {
    "Deployment": "Deployment",
    "ConfigMap": "ConfigMap",
    "Service": "Service",
    "SealedSecret": "SealedSecret",
}
MAX_WATCH_BACKOFF_SECONDS = 2.0


class ObserverError(Exception):
    """The observer could not produce trustworthy evidence."""


def _utc(clock: model.Clock) -> tuple[float, str]:
    point = clock.now()
    return point.mono, point.utc


def _event_time(event: dict, key: str) -> float | None:
    value = event.get(key)
    if not frozen_module.finite_seconds(value):
        return None
    return float(cast(float, value))


def derive_endpoints(
    events: list, t0: float, deadline: float, rollback_request: float | None = None
) -> dict:
    """Derive detection and confirmed recovery from observer events only."""
    detections = []
    for index, event in enumerate(events):
        if event.get("match") is not False:
            continue
        if event.get("type") == "watch":
            observed = _event_time(event, "observed_mono")
            if observed is not None and observed >= t0:
                detections.append((observed, "watch", event, index))
        elif event.get("type") == "sample":
            started = _event_time(event, "started_mono")
            finished = _event_time(event, "finished_mono")
            if started is not None and finished is not None and started >= t0 and finished >= t0:
                detections.append((finished, "sample", event, index))
    detection = None
    detection_status = "not_observed"
    if detections:
        detection = min(detections, key=lambda item: item[0])
        detection_status = "observed"

    def confirm(start: float, finish: float | None = None) -> dict:
        ordered = [
            (index, event)
            for index, event in enumerate(events)
            if event.get("type") == "sample"
            and _event_time(event, "started_mono") is not None
            and _event_time(event, "finished_mono") is not None
        ]
        ordered.sort(key=lambda item: float(item[1]["started_mono"]))
        eligible = [
            (index, event)
            for index, event in ordered
            if float(event["started_mono"]) >= start
            and float(event["finished_mono"]) <= (deadline if finish is None else finish)
        ]
        isolated = []
        for position, (event_index, event) in enumerate(eligible):
            if event.get("match") is not True:
                continue
            if position + 1 < len(eligible) and eligible[position + 1][1].get("match") is True:
                confirmed_index, confirmed = eligible[position + 1]
                confirmed_mono = float(confirmed["finished_mono"])
                watch_matches = [
                    (w_idx, w_ev)
                    for w_idx, w_ev in enumerate(events)
                    if w_ev.get("type") == "watch"
                    and w_ev.get("match") is True
                    and _event_time(w_ev, "observed_mono") is not None
                    and start <= float(w_ev["observed_mono"]) <= confirmed_mono
                ]
                watch_first = (
                    min(watch_matches, key=lambda item: float(item[1]["observed_mono"]))
                    if watch_matches
                    else None
                )
                return {
                    "status": "confirmed",
                    "first_mono": float(event["finished_mono"]),
                    "first_utc": event.get("utc"),
                    "first_index": event_index,
                    "confirmed_mono": confirmed_mono,
                    "confirmed_utc": confirmed.get("utc"),
                    "confirmed_index": confirmed_index,
                    "watch_first_mono": float(watch_first[1]["observed_mono"])
                    if watch_first is not None
                    else None,
                    "watch_first_utc": watch_first[1].get("utc")
                    if watch_first is not None
                    else None,
                    "watch_first_index": watch_first[0] if watch_first is not None else None,
                }
            isolated.append(
                {
                    "index": event_index,
                    "mono": float(event["finished_mono"]),
                    "utc": event.get("utc"),
                }
            )
        if isolated:
            return {"status": "unconfirmed", "isolated": isolated}
        return {"status": "not_observed"}

    recovery = {"status": "not_observed"}
    if detection is not None:
        recovery = confirm(detection[0])
    rollback = None
    if rollback_request is not None:
        rollback = confirm(rollback_request)
    return {
        "detection": {
            "status": detection_status,
            "mono": detection[0] if detection else None,
            "utc": detection[2].get("utc") if detection else None,
            "source": detection[1] if detection else None,
            "event_index": detection[3] if detection else None,
            "resource": detection[2].get("resource") if detection else None,
            "diffs": detection[2].get("diffs") if detection else None,
        },
        "recovery": recovery,
        "rollback": rollback,
    }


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


def _parse_watch_line(line: str) -> dict | None:
    line = line.strip()
    if not line:
        return None
    try:
        payload = json.loads(line)
    except ValueError:
        return None
    return payload if isinstance(payload, dict) else None


class Observer:
    """Watch four resources and write a bounded event log."""

    def __init__(
        self,
        contract: frozen_module.Frozen,
        kubectl: transport.Kubectl,
        clock: model.Clock,
        out_path: Path,
        interval: float,
        stop_file: Path,
        horizon: float,
        include_label: str | None = None,
        watch_launcher: Any = subprocess.Popen,
    ) -> None:
        self.contract = contract
        self.kubectl = kubectl
        self.clock = clock
        self.out_path = out_path
        self.interval = interval
        self.stop_file = stop_file
        self.horizon = horizon
        self.include_label = include_label
        self.watch_launcher = watch_launcher
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._cache: dict[str, dict] = {}
        self._seen: set[str] = set()
        self._handles: list = []
        self._threads: list = []
        self._last_watch: dict[str, float] = {}
        self._writer: TextIO | None = None
        self.error: Exception | None = None

    def _expected(self) -> dict:
        return {item["id"]: item for item in self.contract.contract.resources}

    def _write(self, payload: dict) -> None:
        with self._lock:
            assert self._writer is not None
            self._writer.write(json.dumps(payload, sort_keys=True, default=str) + "\n")
            self._writer.flush()

    def _match(self) -> tuple[bool | None, list]:
        expected = self._expected()
        with self._lock:
            seen = set(self._seen)
            cache = dict(self._cache)
        if not set(expected).issubset(seen):
            return None, []
        objects = [cache[key] for key in sorted(cache)]
        diffs, _ = frozen_module.diffs_for(self.contract, objects)
        if self.include_label is not None:
            expected = frozen_module.label_value(self.contract, self.include_label)
            deployment = cache.get("Deployment/" + model.WEB_DEPLOYMENT) or {}
            labels = (deployment.get("metadata") or {}).get("labels") or {}
            actual = labels.get(self.include_label)
            if actual != expected:
                diffs.append(
                    {
                        "resource": "Deployment/" + model.WEB_DEPLOYMENT,
                        "path": f"/metadata/labels/{self.include_label}",
                        "expected": expected,
                        "actual": actual,
                    }
                )
        return not diffs, diffs

    def _record_watch(self, resource_id: str, event_type: str, obj: dict | None) -> None:
        observed_mono, observed_utc = _utc(self.clock)
        with self._lock:
            previous = self._last_watch.get(resource_id)
            self._last_watch[resource_id] = observed_mono
            self._seen.add(resource_id)
            if event_type == "DELETED" or obj is None:
                self._cache.pop(resource_id, None)
            else:
                self._cache[resource_id] = obj
        match, diffs = self._match()
        clean = frozen_module.sanitized_evidence(obj)
        self._write(
            {
                "type": "watch",
                "resource": resource_id,
                "event": event_type,
                "observed_mono": observed_mono,
                "utc": observed_utc,
                "gap_seconds": (observed_mono - previous if previous is not None else None),
                "match": match,
                "diffs": diffs,
                "fields": clean["fields"] if clean else {},
                "manifest_sha256": clean["manifest_sha256"] if clean else None,
            }
        )

    def _record_sample(self) -> None:
        started_mono, started_utc = _utc(self.clock)
        objects = []
        bounds = {}
        for resource_id, resource in self._expected().items():
            try:
                payload, read_bounds = self.kubectl.read(
                    resource["kind"], resource["name"], self.contract.namespace, guard=self._guard
                )
            except model.ReadStopped:
                return
            bounds[resource_id] = read_bounds
            if payload is not None:
                objects.append(payload)
        finished_mono, finished_utc = _utc(self.clock)
        with self._lock:
            for resource_id in self._expected():
                self._seen.add(resource_id)
                self._cache.pop(resource_id, None)
            for obj in objects:
                identity = frozen_module.object_identity(obj)
                if identity in self._expected():
                    self._cache[identity] = obj
        match, diffs = self._match()
        resources = {}
        manifests = {}
        for obj in objects:
            identity = frozen_module.object_identity(obj)
            resources[identity] = frozen_module.observed_fields(obj)
            clean = frozen_module.sanitized_evidence(obj)
            manifests[identity] = clean["manifest_sha256"] if clean else None
        self._write(
            {
                "type": "sample",
                "started_mono": started_mono,
                "started_utc": started_utc,
                "finished_mono": finished_mono,
                "utc": finished_utc,
                "resources": resources,
                "manifest_sha256": manifests,
                "match": match,
                "diffs": diffs,
                "reads": bounds,
            }
        )

    def _guard(self) -> str | None:
        if self._stop.is_set():
            return "stop"
        if self.clock.now().mono >= self._deadline:
            return "deadline"
        return None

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
        backoff = 0.2
        while not self._stop.is_set():
            try:
                process = self.watch_launcher(
                    argv,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    bufsize=1,
                )
            except OSError as error:
                self.error = ObserverError(f"watch could not start: {type(error).__name__}")
                return
            with self._lock:
                self._handles.append(process)
            stderr_lines: list = []
            drain = threading.Thread(
                target=_drain_stderr, args=(process, stderr_lines), daemon=True
            )
            drain.start()
            watch_started = self.clock.now().mono
            try:
                for raw_line in process.stdout or []:
                    if self._stop.is_set():
                        break
                    payload = _parse_watch_line(raw_line)
                    if payload is None:
                        continue
                    event_type = payload.get("type")
                    obj = payload.get("object")
                    if event_type not in ("ADDED", "MODIFIED", "DELETED"):
                        continue
                    self._record_watch(
                        resource_id,
                        event_type,
                        obj if event_type != "DELETED" else None,
                    )
                backoff = 0.2
            finally:
                with contextlib.suppress(OSError):
                    process.terminate()
                drain.join(timeout=1.0)
                watch_finished = self.clock.now().mono
                self._write(
                    {
                        "type": "watch_health",
                        "resource": resource_id,
                        "event": "exit",
                        "started_mono": watch_started,
                        "finished_mono": watch_finished,
                        "gap_seconds": watch_finished - watch_started,
                        "returncode": process.poll(),
                        "stderr": " | ".join(stderr_lines),
                    }
                )
            if not self._stop.is_set():
                self._stop.wait(backoff)
                backoff = min(MAX_WATCH_BACKOFF_SECONDS, backoff * 2)

    def _check_stop(self) -> bool:
        if self._stop.is_set():
            return True
        if self.stop_file.exists():
            self._stop.set()
            return True
        if self.clock.now().mono >= self._deadline:
            self._stop.set()
            return True
        return False

    def run(self) -> int:
        self.out_path.parent.mkdir(parents=True, exist_ok=True)
        self._deadline = self.clock.now().mono + self.horizon
        try:
            self._writer = self.out_path.open("w")
            self._record_sample()
            for resource_id, resource in self._expected().items():
                thread = threading.Thread(
                    target=self._watch_loop,
                    args=(resource_id, resource["kind"], resource["name"]),
                    daemon=True,
                )
                thread.start()
                self._threads.append(thread)
            self._write(
                {
                    "type": "ready",
                    "pid": os.getpid(),
                    "mono": self.clock.now().mono,
                    "utc": self.clock.now().utc,
                }
            )
            while not self._check_stop():
                started = self.clock.now().mono
                self._record_sample()
                elapsed = self.clock.now().mono - started
                self._stop.wait(max(0.0, self.interval - elapsed))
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
            self._stop.set()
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
                            "mono": self.clock.now().mono,
                            "utc": self.clock.now().utc,
                            "error": f"{type(self.error).__name__}: {self.error}"
                            if self.error
                            else None,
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
    parser.add_argument("--out", required=True)
    parser.add_argument("--interval", type=float, default=1.0)
    parser.add_argument("--horizon", type=float, default=300.0)
    parser.add_argument("--include-label")
    parser.add_argument("--pid-file")
    args = parser.parse_args(argv)
    if args.interval <= 0 or args.horizon <= 0:
        parser.error("--interval and --horizon must be positive")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    stop_file = Path(args.out + ".stop")
    try:
        contract_value = frozen_module.load(
            args.render_file, args.render_sha256, args.source_revision, args.namespace
        )
    except frozen_module.FrozenError as error:
        print(f"observer refused: {error}", file=sys.stderr)
        return 2
    clock = model.Clock()
    if args.pid_file:
        Path(args.pid_file).write_text(str(os.getpid()) + "\n")
    observer = Observer(
        contract_value,
        transport.Kubectl(clock),
        clock,
        Path(args.out),
        args.interval,
        stop_file,
        args.horizon,
        args.include_label,
    )

    def stop_handler(_signum: int, _frame: object) -> None:
        observer._stop.set()

    signal.signal(signal.SIGTERM, stop_handler)
    signal.signal(signal.SIGINT, stop_handler)
    return observer.run()


if __name__ == "__main__":
    sys.exit(main())
