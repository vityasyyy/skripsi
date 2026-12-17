"""Subprocess, JSONL event log, and atomic file helpers for apples cells."""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import model

LIVE_ROOT = Path(__file__).resolve().parents[1]


class CellFailure(Exception):
    """A cell failure that maps to one terminal row status."""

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
        summary = last_event(self.out, "stop")
        return {
            "name": self.name,
            "pid": self.pid,
            "ppid": os.getpid(),
            "returncode": self.process.returncode,
            "stderr": stderr[-2000:],
            "summary": summary,
        }


def parse_line(line: str) -> dict | None:
    line = line.strip()
    if not line:
        return None
    try:
        payload = json.loads(line)
    except ValueError:
        return None
    return payload if isinstance(payload, dict) else None


def last_event(path: Path, event_type: str) -> dict | None:
    if not path.exists():
        return None
    found = None
    try:
        with path.open() as handle:
            for raw_line in handle:
                payload = parse_line(raw_line)
                if payload is not None and payload.get("type") == event_type:
                    found = payload
    except OSError:
        return None
    return found


def events(path: Path) -> list:
    items: list = []
    if not path.exists():
        return items
    try:
        with path.open() as handle:
            for raw_line in handle:
                payload = parse_line(raw_line)
                if payload is not None:
                    items.append(payload)
    except OSError:
        return items
    return items


def wait_for(predicate: Any, timeout: float, sleep: float = 0.2) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(sleep)
    return False


def wait_ready(process: Process, timeout: float = 15.0) -> dict:
    if not wait_for(lambda: last_event(process.out, "ready") is not None, timeout):
        summary = process.stop()
        raise CellFailure(
            "instrumentation_failure",
            f"{process.name} did not become ready",
            {"process": summary},
        )
    return last_event(process.out, "ready") or {}


def launch(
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
    proc = subprocess.Popen(
        command,
        cwd=str(LIVE_ROOT),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and not pid_file.exists():
        if proc.poll() is not None:
            break
        time.sleep(0.02)
    pid = proc.pid
    if pid_file.exists():
        try:
            pid = int(pid_file.read_text().strip())
        except ValueError:
            pid = proc.pid
    return Process(
        name=name,
        process=proc,
        pid=pid,
        out=out,
        pid_file=pid_file,
        stderr=proc.stderr,
        started_mono=clock.now().mono,
    )


def point(clock: model.Clock) -> dict:
    value = clock.now()
    return {"mono": value.mono, "utc": value.utc}


def relative(value: float | None, t0: float | None) -> float | None:
    if value is None or t0 is None:
        return None
    return value - t0


def write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True, default=str) + "\n")


def atomic_write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w") as handle:
        handle.write(json.dumps(payload, indent=2, sort_keys=True, default=str) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def safe_write(path: Path, payload: object) -> None:
    with contextlib.suppress(OSError):
        write_json(path, payload)
