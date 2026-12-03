"""Resident and incremental cost collection for one experiment cell."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any
from urllib import parse as urlparse

import transport

ARGO_PODS = (
    "argocd-application-controller-0",
    "argocd-repo-server",
    "argocd-redis",
    "argocd-server",
)
ARGO_POD_FILTER = (
    "argocd-application-controller-0|argocd-repo-server.*|argocd-redis.*|argocd-server.*"
)
RESIDENT_CPU = (
    'sum by (pod) (rate(container_cpu_usage_seconds_total{namespace="argocd",'
    'container!="",pod=~"' + ARGO_POD_FILTER + '"}[1m]))'
)
RESIDENT_MEMORY = (
    'sum by (pod) (container_memory_working_set_bytes{namespace="argocd",'
    'container!="",pod=~"' + ARGO_POD_FILTER + '"})'
)
COUNTERS = {
    "argocd_app_reconcile_count": "sum(argocd_app_reconcile_count)",
    "argocd_app_reconcile_sum": "sum(argocd_app_reconcile_sum)",
    "argocd_app_k8s_request_total": "sum(argocd_app_k8s_request_total)",
    "argocd_cluster_events_total": "sum(argocd_cluster_events_total)",
    "argocd_cluster_api_resource_objects": "sum(argocd_cluster_api_resource_objects)",
}


class CostError(Exception):
    """A cost source is unavailable or malformed."""


def _value(item: dict) -> float:
    try:
        return float(item["value"][1])
    except (KeyError, IndexError, TypeError, ValueError):
        raise CostError("Prometheus sample has no numeric value") from None


class Prometheus:
    """Minimal Prometheus instant-query client through kubectl exec."""

    def __init__(
        self,
        kubectl: transport.Kubectl,
        namespace: str = "monitoring",
        selector: str = "app.kubernetes.io/name=prometheus",
        container: str = "prometheus",
    ) -> None:
        self.kubectl = kubectl
        self.namespace = namespace
        self.selector = selector
        self.container = container
        self.pod: str | None = None

    def _discover(self) -> str:
        if self.pod:
            return self.pod
        payload = self.kubectl.get("Pod", namespace=self.namespace, selector=self.selector)
        if not isinstance(payload, list) or not payload:
            raise CostError("Prometheus pod is not discoverable")
        names: list[str] = []
        for item in payload:
            name = (item.get("metadata") or {}).get("name")
            if isinstance(name, str) and name:
                names.append(name)
        names.sort()
        if not names:
            raise CostError("Prometheus pod has no name")
        self.pod = names[0]
        return self.pod

    def query(self, expression: str) -> list:
        pod = self._discover()
        target = "http://localhost:9090/api/v1/query?query=" + urlparse.quote(expression, safe="")
        result = self.kubectl.run(
            [
                "exec",
                "-n",
                self.namespace,
                pod,
                "-c",
                self.container,
                "--",
                "wget",
                "-qO-",
                target,
            ]
        )
        if not result.ok:
            raise CostError(f"Prometheus query failed: {result.stderr.strip()[:200]}")
        try:
            payload = json.loads(result.stdout)
        except ValueError:
            raise CostError("Prometheus response is not JSON") from None
        if payload.get("status") != "success":
            raise CostError("Prometheus query was not successful")
        data = payload.get("data") or {}
        items = data.get("result")
        if not isinstance(items, list):
            raise CostError("Prometheus response has no result list")
        return items

    def scalar(self, expression: str) -> float | None:
        items = self.query(expression)
        return _value(items[0]) if items else None

    def by_pod(self, expression: str) -> dict:
        values = {}
        for item in self.query(expression):
            pod = (item.get("metric") or {}).get("pod")
            if pod:
                values[pod] = _value(item)
        return values

    def resident(self) -> dict:
        return {
            "cpu_cores": self.by_pod(RESIDENT_CPU),
            "memory_bytes": self.by_pod(RESIDENT_MEMORY),
        }

    def counters(self) -> dict:
        values = {}
        for name, expression in COUNTERS.items():
            values[name] = self.scalar(expression)
        return values


def parse_ps_time(value: str) -> float:
    """Parse `ps -o time` into seconds."""
    value = value.strip()
    match = re.fullmatch(r"(?:(\d+)-)?(?:(\d+):)?(\d+):(\d+(?:\.\d+)?)", value)
    if match is None:
        raise CostError(f"invalid process CPU time {value!r}")
    days = int(match.group(1) or 0)
    hours = int(match.group(2) or 0)
    minutes = int(match.group(3))
    seconds = float(match.group(4))
    return days * 86400 + hours * 3600 + minutes * 60 + seconds


def process_stats(pid: int) -> dict | None:
    result = subprocess.run(
        ["ps", "-o", "pid=,rss=,time=", "-p", str(pid)],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0 or not result.stdout.strip():
        return None
    parts = result.stdout.strip().split(None, 2)
    if len(parts) != 3:
        raise CostError("unexpected ps output")
    return {
        "pid": int(parts[0]),
        "rss_bytes": int(parts[1]) * 1024,
        "cpu_seconds": parse_ps_time(parts[2]),
    }


def _delta(before: float | None, after: float | None) -> float | None:
    if before is None or after is None:
        return None
    return after - before


def _role_value(values: dict, role: str) -> float | None:
    matches = [value for pod, value in values.items() if pod == role or pod.startswith(role + "-")]
    return sum(matches) if matches else None


class CostCollector:
    """Take a start/end snapshot and summarize resident and incremental cost."""

    def __init__(self, prometheus: Prometheus, checker_pid: int | None = None) -> None:
        self.prometheus = prometheus
        self.checker_pid = checker_pid
        self.start: dict | None = None
        self.end: dict | None = None
        self.errors: list = []

    def _snapshot(self) -> dict:
        payload: dict[str, Any] = {"prometheus": None, "checker": None}
        try:
            payload["prometheus"] = {
                "resident": self.prometheus.resident(),
                "counters": self.prometheus.counters(),
            }
        except (CostError, transport.InstrumentationError) as error:
            self.errors.append(f"prometheus: {type(error).__name__}: {error}")
        if self.checker_pid is not None:
            try:
                payload["checker"] = process_stats(self.checker_pid)
            except CostError as error:
                self.errors.append(f"checker: {type(error).__name__}: {error}")
        return payload

    def mark_start(self) -> None:
        self.start = self._snapshot()

    def mark_end(self) -> None:
        self.end = self._snapshot()

    def summary(self, elapsed_seconds: float) -> dict:
        start = self.start or {"prometheus": None, "checker": None}
        end = self.end or {"prometheus": None, "checker": None}
        resident: dict = {"cpu_cores": {}, "memory_bytes": {}}
        if start.get("prometheus") and end.get("prometheus"):
            for pod in ARGO_PODS:
                before_cpu = _role_value(start["prometheus"]["resident"]["cpu_cores"], pod)
                after_cpu = _role_value(end["prometheus"]["resident"]["cpu_cores"], pod)
                before_mem = _role_value(start["prometheus"]["resident"]["memory_bytes"], pod)
                after_mem = _role_value(end["prometheus"]["resident"]["memory_bytes"], pod)
                resident["cpu_cores"][pod] = (
                    (before_cpu + after_cpu) / 2
                    if before_cpu is not None and after_cpu is not None
                    else None
                )
                resident["memory_bytes"][pod] = (
                    max(before_mem, after_mem)
                    if before_mem is not None and after_mem is not None
                    else None
                )
        incremental = {}
        if start.get("prometheus") and end.get("prometheus"):
            for name in COUNTERS:
                incremental[name] = _delta(
                    start["prometheus"]["counters"].get(name),
                    end["prometheus"]["counters"].get(name),
                )
        checker = {"pid": self.checker_pid}
        if start.get("checker"):
            checker["rss_bytes_start"] = start["checker"]["rss_bytes"]
            checker["cpu_seconds_start"] = start["checker"]["cpu_seconds"]
        if end.get("checker"):
            checker["rss_bytes_end"] = end["checker"]["rss_bytes"]
            checker["cpu_seconds_end"] = end["checker"]["cpu_seconds"]
        if start.get("checker") and end.get("checker"):
            checker["cpu_seconds_delta"] = (
                end["checker"]["cpu_seconds"] - start["checker"]["cpu_seconds"]
            )
        return {
            "status": "ok" if not self.errors else "partial",
            "errors": list(self.errors),
            "scope": {
                "resident_floor": list(ARGO_PODS),
                "observer_excluded": True,
                "prometheus_namespace": self.prometheus.namespace,
                "prometheus_scrape_seconds": 30,
                "method": "Prometheus instant queries via kubectl exec; process stats via ps",
            },
            "elapsed_seconds": elapsed_seconds,
            "resident": resident,
            "incremental": incremental,
            "checker": checker,
            "start": start,
            "end": end,
        }


def read_cost_evidence(path: str | Path) -> dict | None:
    try:
        payload = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None
