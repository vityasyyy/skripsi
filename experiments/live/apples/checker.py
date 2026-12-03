"""Separate imperative checker process.

The checker receives a frozen render and generic control files only. It never
receives a scenario name, a drift label, or an injection identifier. When it is
armed and the live state differs from the desired state, it applies the full
frozen manifest for every affected resource.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import signal
import sys
import time
from pathlib import Path
from typing import TextIO

import model
import transport

from apples import frozen as frozen_module

REAPPLY_COOLDOWN_SECONDS = 5.0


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


def release_image(control_dir: Path) -> str | None:
    payload = _read_json(control_dir / "release.json")
    if payload is None:
        return None
    image = payload.get("image")
    if not isinstance(image, str) or not image.strip():
        raise CheckerError("release.json must contain a non-empty image")
    return image


class Checker:
    """Poll the scoped resources and apply full manifests on mismatch."""

    def __init__(
        self,
        contract: frozen_module.Frozen,
        kubectl: transport.Kubectl,
        clock: model.Clock,
        control_dir: Path,
        out_path: Path,
        interval: float,
        horizon: float,
    ) -> None:
        self.contract = contract
        self.kubectl = kubectl
        self.clock = clock
        self.control_dir = control_dir
        self.out_path = out_path
        self.interval = interval
        self.horizon = horizon
        self._stop = False
        self._writer: TextIO | None = None
        self._last_mode: str | None = None
        self._last_apply: dict[tuple, float] = {}
        self.reads = 0
        self.writes = 0
        self.failures = 0
        self.error: Exception | None = None

    def _write(self, payload: dict) -> None:
        assert self._writer is not None
        self._writer.write(json.dumps(payload, sort_keys=True, default=str) + "\n")
        self._writer.flush()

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

    def _check_stop(self) -> bool:
        if self._stop:
            return True
        if (self.control_dir / "stop").exists():
            self._stop = True
            return True
        if self.clock.now().mono >= self._deadline:
            self._stop = True
            return True
        return False

    def cycle(self) -> None:
        """Run one read/evaluate/apply cycle."""
        started = self.clock.now().mono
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
        objects = self._read_objects()
        diffs, _ = frozen_module.diffs_against(resources, objects)
        armed = (self.control_dir / "armed.json").exists()
        if diffs:
            self._write(
                {
                    "type": "read",
                    "armed": armed,
                    "diff_count": len(diffs),
                    "resources": frozen_module.affected_resources(diffs),
                    "mono": self.clock.now().mono,
                    "utc": self.clock.now().utc,
                }
            )
        if diffs and armed:
            for resource_id in frozen_module.affected_resources(diffs):
                manifest = self._manifest(resource_id, image)
                digest = frozen_module.manifest_sha256(manifest)
                last = self._last_apply.get((resource_id, digest))
                now = self.clock.now().mono
                if last is not None and now - last < REAPPLY_COOLDOWN_SECONDS:
                    continue
                self._apply(resource_id, image, diffs)
        self._last_cycle_started = started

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
            while not self._check_stop():
                self.cycle()
                elapsed = self.clock.now().mono - self._last_cycle_started
                time.sleep(max(0.0, self.interval - elapsed))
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
        checker._stop = True

    signal.signal(signal.SIGTERM, stop_handler)
    signal.signal(signal.SIGINT, stop_handler)
    return checker.run()


if __name__ == "__main__":
    sys.exit(main())
