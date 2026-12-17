"""Edge coverage for frozen render declaration validation; all bundles are synthetic."""

import copy
import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIVE = ROOT / "live"
sys.path.insert(0, str(LIVE))

import declaration  # noqa: E402

REVISION = "a" * 40
NAMESPACE = "exp-a"


def render_bundle():
    return {
        "format": declaration.FORMAT,
        "source_revision": REVISION,
        "objects": [
            {
                "apiVersion": "apps/v1",
                "kind": "Deployment",
                "metadata": {"name": "invenio-web", "namespace": NAMESPACE},
                "spec": {
                    "template": {
                        "spec": {
                            "containers": [
                                {
                                    "name": "web",
                                    "image": "ghcr.io/example/invenio:1",
                                    "envFrom": [
                                        {"configMapRef": {"name": "invenio-app-config-abc123"}}
                                    ],
                                    "resources": {
                                        "requests": {"cpu": "250m", "memory": "512Mi"},
                                        "limits": {"cpu": "1", "memory": "2Gi"},
                                    },
                                }
                            ]
                        }
                    }
                },
            },
            {
                "apiVersion": "v1",
                "kind": "ConfigMap",
                "metadata": {"name": "invenio-app-config-abc123", "namespace": NAMESPACE},
                "data": {"INSTANCE_TAGLINE": "frozen"},
            },
            {
                "apiVersion": "v1",
                "kind": "Service",
                "metadata": {"name": "invenio-web", "namespace": NAMESPACE},
                "spec": {
                    "selector": {"app.kubernetes.io/name": "invenio-web"},
                    "ports": [{"port": 8000, "targetPort": "http"}],
                },
            },
            {
                "apiVersion": "bitnami.com/v1alpha1",
                "kind": "SealedSecret",
                "metadata": {"name": "invenio-app-secrets", "namespace": NAMESPACE},
                "spec": {"encryptedData": {"key": "SECRET-MUST-NOT-LEAK"}},
            },
        ],
    }


def object_of(bundle, kind):
    return next(item for item in bundle["objects"] if item["kind"] == kind)


def load(bundle, *, sha=None, revision=REVISION, namespace=NAMESPACE):
    data = json.dumps(bundle, sort_keys=True).encode()
    digest = hashlib.sha256(data).hexdigest()
    return declaration.loads(data, sha or digest, revision, namespace)


class DeclarationEdgesTest(unittest.TestCase):
    def test_valid_bundle_selects_four_resources(self):
        frozen = load(render_bundle())
        self.assertEqual(len(frozen.resources), 4)
        self.assertEqual(frozen.configmap_name, "invenio-app-config-abc123")

    def test_parse_float_accepts_finite_values(self):
        bundle = render_bundle()
        bundle["extra"] = 1.5
        self.assertEqual(load(bundle).source_revision, REVISION)

    def test_load_reports_unreadable_file(self):
        with self.assertRaisesRegex(declaration.DeclarationError, "cannot read render bundle"):
            declaration.load("/nonexistent/render.json", "a" * 64, REVISION, NAMESPACE)

    def test_invalid_expected_identity_digests_are_rejected(self):
        bundle = render_bundle()
        data = json.dumps(bundle, sort_keys=True).encode()
        digest = hashlib.sha256(data).hexdigest()
        with self.assertRaisesRegex(declaration.DeclarationError, "render SHA-256"):
            declaration.loads(data, "not-a-digest", REVISION, NAMESPACE)
        with self.assertRaisesRegex(declaration.DeclarationError, "frozen source revision"):
            declaration.loads(data, digest, "not-a-revision", NAMESPACE)

    def test_objects_must_be_an_array(self):
        bundle = render_bundle()
        bundle["objects"] = {"kind": "Deployment"}
        with self.assertRaisesRegex(declaration.DeclarationError, "objects must be an array"):
            load(bundle)

    def test_selected_fields_return_empty_for_missing_web_container(self):
        doc = {"kind": "Deployment", "spec": {"template": {"spec": {"containers": []}}}}
        self.assertEqual(declaration.selected_fields(doc), {})
        doc["spec"]["template"]["spec"]["containers"] = "not-a-list"
        self.assertEqual(declaration.selected_fields(doc), {})

    def test_deployment_must_have_exactly_one_web_container(self):
        bundle = render_bundle()
        containers = object_of(bundle, "Deployment")["spec"]["template"]["spec"]["containers"]
        containers.append(copy.deepcopy(containers[0]))
        with self.assertRaisesRegex(declaration.DeclarationError, "exactly one web container"):
            load(bundle)

    def test_env_from_shape_is_validated(self):
        bundle = render_bundle()
        container = object_of(bundle, "Deployment")["spec"]["template"]["spec"]["containers"][0]
        container["envFrom"] = {"configMapRef": {"name": "invenio-app-config-abc123"}}
        with self.assertRaisesRegex(declaration.DeclarationError, "no envFrom"):
            load(bundle)
        container["envFrom"] = ["ignored", {"configMapRef": {"name": "other-config"}}]
        with self.assertRaisesRegex(declaration.DeclarationError, "exactly one generated"):
            load(bundle)

    def test_render_objects_require_kind_and_metadata(self):
        for change, message in (
            (lambda item: item.pop("kind"), "without kind"),
            (lambda item: item.pop("metadata"), "without metadata"),
        ):
            bundle = render_bundle()
            change(bundle["objects"][0])
            with (
                self.subTest(message=message),
                self.assertRaisesRegex(declaration.DeclarationError, message),
            ):
                load(bundle)

    def test_deployment_fields_must_be_non_empty_strings(self):
        bundle = render_bundle()
        container = object_of(bundle, "Deployment")["spec"]["template"]["spec"]["containers"][0]
        container["image"] = " "
        with self.assertRaisesRegex(declaration.DeclarationError, "non-empty string"):
            load(bundle)

    def test_configmap_values_must_be_strings(self):
        bundle = render_bundle()
        object_of(bundle, "ConfigMap")["data"]["INSTANCE_TAGLINE"] = 7
        with self.assertRaisesRegex(declaration.DeclarationError, "must be a string"):
            load(bundle)

    def test_service_type_selector_and_ports_are_validated(self):
        cases = (
            (lambda spec: spec.update(type=7), "field /spec/type must be a string"),
            (
                lambda spec: spec.update(selector={"app.kubernetes.io/name": ""}),
                "no app.kubernetes.io/name selector",
            ),
            (lambda spec: spec["ports"][0].update(port=0), "port must be an integer"),
            (lambda spec: spec["ports"][0].update(targetPort=70000), "targetPort is outside"),
            (lambda spec: spec["ports"][0].update(targetPort=["bad"]), "integer or name"),
        )
        for change, message in cases:
            bundle = render_bundle()
            change(object_of(bundle, "Service")["spec"])
            with (
                self.subTest(message=message),
                self.assertRaisesRegex(declaration.DeclarationError, message),
            ):
                load(bundle)

    def test_sealed_secret_rejects_a_preexisting_drift_annotation(self):
        bundle = render_bundle()
        object_of(bundle, "SealedSecret")["metadata"]["annotations"] = {
            declaration.DRIFT_ANNOTATION: "present"
        }
        with self.assertRaisesRegex(declaration.DeclarationError, "already carries"):
            load(bundle)

    def test_selected_fields_cover_non_deployment_kinds(self):
        self.assertEqual(declaration.selected_fields({"kind": "Secret", "data": {}}), {})
        self.assertEqual(declaration.selected_fields({"kind": "ConfigMap"}), {})
        service = render_bundle()["objects"][2]
        self.assertIn("/spec/ports/0/targetPort", declaration.selected_fields(service))

    def test_as_dict_exposes_declared_identity(self):
        payload = load(render_bundle()).as_dict()
        self.assertEqual(payload["format"], declaration.FORMAT)
        self.assertEqual(len(payload["resources"]), 4)

    def test_json_integrity_and_envelope_validation(self):
        raw_dup = b'{"a": 1, "a": 2}'
        with self.assertRaisesRegex(declaration.DeclarationError, "duplicate JSON keys"):
            declaration.loads(raw_dup, hashlib.sha256(raw_dup).hexdigest(), REVISION, "invenio")

        raw_nan = b'{"x": NaN}'
        with self.assertRaisesRegex(declaration.DeclarationError, "non-finite"):
            declaration.loads(raw_nan, hashlib.sha256(raw_nan).hexdigest(), REVISION, "invenio")

        raw_inf = b'{"x": 1e500}'
        with self.assertRaisesRegex(declaration.DeclarationError, "non-finite"):
            declaration.loads(raw_inf, hashlib.sha256(raw_inf).hexdigest(), REVISION, "invenio")

        raw_bad = b"{not-json"
        with self.assertRaisesRegex(declaration.DeclarationError, "not valid JSON"):
            declaration.loads(raw_bad, hashlib.sha256(raw_bad).hexdigest(), REVISION, "invenio")

        raw_list = b"[]"
        with self.assertRaisesRegex(declaration.DeclarationError, "not a JSON object"):
            declaration.loads(raw_list, hashlib.sha256(raw_list).hexdigest(), REVISION, "invenio")

        raw_ok = json.dumps(render_bundle()).encode()
        with self.assertRaisesRegex(declaration.DeclarationError, "SHA-256 does not match"):
            declaration.loads(raw_ok, "0" * 64, REVISION, "invenio")

        bad_fmt = render_bundle()
        bad_fmt["format"] = "wrong"
        with self.assertRaisesRegex(declaration.DeclarationError, "format must be"):
            load(bad_fmt)

        bad_rev_shape = render_bundle()
        bad_rev_shape["source_revision"] = "short"
        with self.assertRaisesRegex(declaration.DeclarationError, "40 lowercase hex"):
            load(bad_rev_shape)

        bad_rev_val = render_bundle()
        bad_rev_val["source_revision"] = "b" * 40
        with self.assertRaisesRegex(declaration.DeclarationError, "does not match"):
            load(bad_rev_val)

    def test_object_structure_and_target_validation(self):
        bundle = render_bundle()
        bundle["objects"].append("not-a-dict")
        with self.assertRaisesRegex(declaration.DeclarationError, "object dictionaries"):
            load(bundle)

        bundle = render_bundle()
        del bundle["objects"][0]["apiVersion"]
        with self.assertRaisesRegex(declaration.DeclarationError, "without apiVersion"):
            load(bundle)

        bundle = render_bundle()
        del bundle["objects"][0]["metadata"]["name"]
        with self.assertRaisesRegex(declaration.DeclarationError, "without a name"):
            load(bundle)

        bundle = render_bundle()
        bundle["objects"] = [o for o in bundle["objects"] if o["kind"] != "Service"]
        with self.assertRaisesRegex(declaration.DeclarationError, "missing Service"):
            load(bundle)

        bundle = render_bundle()
        bundle["objects"].append(copy.deepcopy(object_of(bundle, "Service")))
        with self.assertRaisesRegex(declaration.DeclarationError, "duplicate Service"):
            load(bundle)

        bundle = render_bundle()
        object_of(bundle, "Service")["metadata"]["namespace"] = "other"
        with self.assertRaisesRegex(declaration.DeclarationError, "not in namespace"):
            load(bundle)

        bundle = render_bundle()
        object_of(bundle, "Deployment")["spec"]["template"]["spec"]["containers"] = "bad"
        with self.assertRaisesRegex(declaration.DeclarationError, "no containers"):
            load(bundle)

        bundle = render_bundle()
        container = object_of(bundle, "Deployment")["spec"]["template"]["spec"]["containers"][0]
        container["envFrom"].insert(0, {"secretRef": {"name": "s"}})
        self.assertEqual(
            load(bundle).configmap_name, object_of(bundle, "ConfigMap")["metadata"]["name"]
        )

        bundle = render_bundle()
        object_of(bundle, "Service")["metadata"]["annotations"] = "bad"
        with self.assertRaisesRegex(declaration.DeclarationError, "annotations must be an object"):
            load(bundle)

        bundle = render_bundle()
        object_of(bundle, "ConfigMap")["data"] = {}
        with self.assertRaisesRegex(declaration.DeclarationError, "has no data fields"):
            load(bundle)

        bundle = render_bundle()
        object_of(bundle, "ConfigMap")["data"] = {"OTHER": "x"}
        with self.assertRaisesRegex(declaration.DeclarationError, "missing /data/INSTANCE_TAGLINE"):
            load(bundle)

        bundle = render_bundle()
        del object_of(bundle, "Service")["spec"]["ports"][0]["port"]
        with self.assertRaisesRegex(declaration.DeclarationError, "missing required field"):
            load(bundle)

        bundle = render_bundle()
        object_of(bundle, "Service")["spec"]["ports"][0]["targetPort"] = 8000
        self.assertEqual(load(bundle).resources[2]["fields"]["/spec/ports/0/targetPort"], 8000)

        import tempfile

        raw = json.dumps(render_bundle()).encode()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "render.json"
            path.write_bytes(raw)
            loaded = declaration.load(path, hashlib.sha256(raw).hexdigest(), REVISION, NAMESPACE)
            self.assertEqual(loaded.source_revision, REVISION)


if __name__ == "__main__":
    unittest.main()
