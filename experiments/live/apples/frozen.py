"""Frozen four-resource contract shared by the observer and the checker."""

from __future__ import annotations

import copy
import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import contract
import declaration
import model
import sampling
import transport


class FrozenError(ValueError):
    """A frozen render or observed document cannot be trusted."""


@dataclass(frozen=True)
class Frozen:
    """Validated render plus the two representations each process needs."""

    declaration: declaration.Declaration
    contract: model.Contract
    apply_manifests: dict
    path: str
    namespace: str
    source_revision: str
    render_sha256: str

    @property
    def resources(self) -> list:
        return list(self.contract.resources)

    @property
    def configmap_name(self) -> str:
        return self.contract.configmap_name

    def resource(self, resource_id: str) -> dict:
        for item in self.contract.resources:
            if item["id"] == resource_id:
                return item
        raise FrozenError(f"frozen contract has no {resource_id}")

    def manifest(self, resource_id: str) -> dict:
        try:
            return self.apply_manifests[resource_id]
        except KeyError:
            raise FrozenError(f"frozen render has no apply manifest for {resource_id}") from None


def load(path: str | Path, expected_sha256: str, expected_revision: str, namespace: str) -> Frozen:
    """Load and validate a frozen render without emitting secret material."""
    try:
        raw = declaration.load(path, expected_sha256, expected_revision, namespace)
        clean = contract._prepare_declaration(raw)
    except declaration.DeclarationError as error:
        raise FrozenError(str(error)) from None
    resources = []
    for item in clean.resources:
        manifest = sampling.recovery_manifest(item["manifest"])
        resources.append(
            {
                "id": item["id"],
                "kind": item["kind"],
                "name": item["name"],
                "namespace": item["namespace"],
                "fields": copy.deepcopy(item["fields"]),
                "manifest": copy.deepcopy(manifest),
            }
        )
    if len(resources) != 4:
        raise FrozenError("frozen render must select exactly four contract resources")
    digest_payload = {
        "resources": [
            {key: item[key] for key in ("id", "kind", "name", "namespace", "fields")}
            for item in resources
        ],
        "configmap_name": clean.configmap_name,
        "source_revision": clean.source_revision,
        "render_sha256": clean.render_sha256,
    }
    contract_value = model.Contract(
        namespace=namespace,
        quarantine_namespace=transport.quarantine_namespace(namespace),
        resources=resources,
        hpa_targets=[],
        configmap_name=clean.configmap_name,
        source_revision=clean.source_revision,
        render_sha256=clean.render_sha256,
        baseline_sha256=hashlib.sha256(canonical(digest_payload).encode()).hexdigest(),
        baseline_hpa=None,
    )
    apply_manifests = {
        item["id"]: sampling.recovery_manifest(item["manifest"]) for item in raw.resources
    }
    return Frozen(
        declaration=raw,
        contract=contract_value,
        apply_manifests=apply_manifests,
        path=str(path),
        namespace=namespace,
        source_revision=raw.source_revision,
        render_sha256=raw.render_sha256,
    )


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def manifest_sha256(manifest: dict) -> str:
    return hashlib.sha256(canonical(manifest).encode()).hexdigest()


def object_identity(obj: dict | None) -> str | None:
    if not isinstance(obj, dict):
        return None
    kind = obj.get("kind")
    name = (obj.get("metadata") or {}).get("name")
    if not kind or not name:
        return None
    return f"{kind}/{name}"


def observed_fields(obj: dict) -> dict:
    """Return only the frozen contract's selected fields for one object."""
    return declaration.selected_fields(obj)


def observed_resource(obj: dict) -> dict:
    identity = object_identity(obj)
    if identity is None:
        raise FrozenError("observed object has no kind/name identity")
    return {
        "id": identity,
        "kind": obj.get("kind"),
        "name": (obj.get("metadata") or {}).get("name"),
        "namespace": (obj.get("metadata") or {}).get("namespace"),
        "fields": observed_fields(obj),
    }


def diffs_for(frozen: Frozen, objects: list) -> tuple[list, dict]:
    """Return field diffs and the matched resource ids for a full object set."""
    actual = {}
    for obj in objects:
        if not isinstance(obj, dict) or not obj.get("kind"):
            continue
        item = observed_resource(obj)
        if item["id"] in actual:
            raise FrozenError(f"duplicate observed resource {item['id']}")
        actual[item["id"]] = item
    diffs = []
    matched = {}
    for expected in frozen.contract.resources:
        resource_diffs = contract._resource_diffs(expected, actual.get(expected["id"]))
        matched[expected["id"]] = not resource_diffs
        diffs.extend(resource_diffs)
    return diffs, matched


def matches(frozen: Frozen, objects: list) -> tuple[bool, list]:
    diffs, _ = diffs_for(frozen, objects)
    return not diffs, diffs


def sanitized_evidence(obj: dict | None) -> dict | None:
    """Sanitize an object for evidence; secret material never enters output."""
    if obj is None:
        return None
    clean = sampling.sanitize_object(obj)
    return {
        "id": object_identity(obj),
        "fields": observed_fields(obj),
        "manifest_sha256": manifest_sha256(clean),
    }


def apply_manifest(frozen: Frozen, resource_id: str, image: str | None = None) -> dict:
    """Return the full frozen manifest for a resource, optionally re-imaged."""
    manifest = copy.deepcopy(frozen.manifest(resource_id))
    if image is not None:
        if not isinstance(image, str) or not image.strip():
            raise FrozenError("release image must be a non-empty string")
        if not resource_id.startswith("Deployment/"):
            raise FrozenError("an image override only applies to a Deployment")
        containers = (
            manifest.get("spec", {}).get("template", {}).get("spec", {}).get("containers") or []
        )
        found = False
        for container in containers:
            if isinstance(container, dict) and container.get("name") == "web":
                container["image"] = image
                found = True
                break
        if not found:
            raise FrozenError("frozen Deployment has no web container")
    return sampling.recovery_manifest(manifest)


def expected_fields(frozen: Frozen, resource_id: str, image: str | None = None) -> dict:
    fields = copy.deepcopy(frozen.resource(resource_id)["fields"])
    if image is not None:
        fields["/spec/template/spec/containers/web/image"] = image
    return fields


def desired_contract(frozen: Frozen, image: str | None = None) -> list:
    """Return contract resources for the current desired state."""
    resources = []
    for item in frozen.contract.resources:
        adjusted = {key: copy.deepcopy(item[key]) for key in ("id", "kind", "name", "namespace")}
        adjusted["fields"] = expected_fields(
            frozen,
            item["id"],
            image if item["kind"] == "Deployment" else None,
        )
        resources.append(adjusted)
    return resources


def diffs_against(resources: list, objects: list) -> tuple[list, dict]:
    actual = {}
    for obj in objects:
        if not isinstance(obj, dict) or not obj.get("kind"):
            continue
        item = observed_resource(obj)
        actual[item["id"]] = item
    diffs = []
    matched = {}
    for expected in resources:
        resource_diffs = contract._resource_diffs(expected, actual.get(expected["id"]))
        matched[expected["id"]] = not resource_diffs
        diffs.extend(resource_diffs)
    return diffs, matched


def affected_resources(diffs: list) -> list:
    return sorted({item["resource"] for item in diffs})


def scan_for_secrets(paths: list[str | Path]) -> dict:
    """Scan emitted evidence for fields that must never be serialized."""
    markers = (
        '"encryptedData"',
        '"stringData"',
        '"client-key-data"',
        "PRIVATE KEY",
        "SECRET-MUST-NOT-LEAK",
    )
    hits: list = []
    for item in paths:
        path = Path(item)
        try:
            text = path.read_text(errors="replace")
        except OSError:
            continue
        hits.extend({"path": str(path), "marker": marker} for marker in markers if marker in text)
    return {"ok": not hits, "hits": hits, "scanned": [str(Path(item)) for item in paths]}


def finite_seconds(value: Any) -> bool:
    return type(value) in (int, float) and float(value) >= 0


def normalized_fields(fields: dict) -> dict:
    return {path: contract._normalized_value(path, value) for path, value in fields.items()}


def field_sha256(fields: dict) -> str:
    """Hash the normalized selected fields the observer records."""
    return hashlib.sha256(canonical(normalized_fields(fields)).encode()).hexdigest()


def observed_manifest_sha256(frozen: Frozen, resource_id: str, image: str | None = None) -> str:
    """Hash the selected fields the observer should emit after convergence."""
    return field_sha256(expected_fields(frozen, resource_id, image))


COVERAGE_LABEL = "app.kubernetes.io/part-of"


def label_value(frozen: Frozen, key: str) -> str | None:
    resource = frozen.resource("Deployment/" + declaration.WEB_DEPLOYMENT)
    labels = ((resource.get("manifest") or {}).get("metadata") or {}).get("labels") or {}
    value = labels.get(key)
    return value if isinstance(value, str) else None


def label_field(frozen: Frozen, key: str) -> tuple:
    value = label_value(frozen, key)
    return (
        f"/metadata/labels/{key}",
        value,
    )


def image_from_declaration(frozen: Frozen) -> str:
    image = frozen.resource("Deployment/" + declaration.WEB_DEPLOYMENT)["fields"].get(
        "/spec/template/spec/containers/web/image"
    )
    if not isinstance(image, str) or not image:
        raise FrozenError("frozen Deployment has no image")
    return image


def revision_pattern(value: str) -> bool:
    return bool(re.fullmatch(r"[0-9a-f]{40}", value))
