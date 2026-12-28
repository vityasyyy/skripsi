"""Offline regressions for the apples-to-apples observer/checker apparatus."""

import contextlib
import copy
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
LIVE = ROOT / "live"
sys.path.insert(0, str(LIVE))
sys.path.insert(0, str(ROOT / "analysis"))

import analyze_apples  # noqa: E402
import model  # noqa: E402
import scenarios  # noqa: E402
import transport  # noqa: E402
from apples import (  # noqa: E402
    audit,
    checker,
    costs,
    frozen,
    gitops,
    matrix,
    observer,
    runner,
)

REVISION = "a" * 40


def render_bundle(namespace="exp-apples", image="ghcr.io/example/invenio@sha256:" + "b" * 64):
    return {
        "format": "invenio-frozen-render-v1",
        "source_revision": REVISION,
        "objects": [
            {
                "apiVersion": "apps/v1",
                "kind": "Deployment",
                "metadata": {
                    "name": "invenio-web",
                    "namespace": namespace,
                    "labels": {"app.kubernetes.io/part-of": "invenio-rdm"},
                },
                "spec": {
                    "selector": {"matchLabels": {"app.kubernetes.io/name": "invenio-web"}},
                    "template": {
                        "spec": {
                            "containers": [
                                {
                                    "name": "web",
                                    "image": image,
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
                    },
                },
            },
            {
                "apiVersion": "v1",
                "kind": "ConfigMap",
                "metadata": {"name": "invenio-app-config-abc123", "namespace": namespace},
                "data": {"INSTANCE_TAGLINE": "frozen", "OTHER": "kept"},
            },
            {
                "apiVersion": "v1",
                "kind": "Service",
                "metadata": {"name": "invenio-web", "namespace": namespace},
                "spec": {
                    "selector": {"app.kubernetes.io/name": "invenio-web"},
                    "ports": [{"port": 8000, "targetPort": "http"}],
                },
            },
            {
                "apiVersion": "bitnami.com/v1alpha1",
                "kind": "SealedSecret",
                "metadata": {"name": "invenio-app-secrets", "namespace": namespace},
                "spec": {"encryptedData": {"SECRET": "SECRET-MUST-NOT-LEAK"}},
            },
        ],
    }


def write_frozen(directory, bundle=None):
    bundle = render_bundle() if bundle is None else bundle
    path = Path(directory) / "render.json"
    data = json.dumps(bundle, sort_keys=True).encode()
    path.write_bytes(data)
    import hashlib

    return path, hashlib.sha256(data).hexdigest()


def load_frozen(directory):
    path, digest = write_frozen(directory)
    return frozen.load(path, digest, REVISION, "exp-apples")


def observed(objects):
    return list(objects)


def sample(started, finished, match, *, observed_mono=None, utc=None):
    return {
        "type": "sample",
        "started_mono": started,
        "finished_mono": finished,
        "observed_mono": observed_mono if observed_mono is not None else finished,
        "utc": utc or "2026-12-03T00:00:00+00:00",
        "match": match,
        "diffs": [] if match else [{"resource": "ConfigMap/x", "path": "/data/x"}],
    }


def watch(at, match):
    return {
        "type": "watch",
        "observed_mono": at,
        "utc": "2026-12-03T00:00:00+00:00",
        "resource": "ConfigMap/x",
        "event": "MODIFIED",
        "match": match,
        "diffs": [] if match else [{"resource": "ConfigMap/x", "path": "/data/x"}],
    }


class ObserverEndpointTests(unittest.TestCase):
    def test_detection_uses_earliest_observer_event(self):
        events = [
            watch(0.5, False),
            watch(2.0, False),
            sample(2.2, 2.4, False),
            sample(3.0, 3.2, True),
            sample(4.0, 4.2, True),
        ]
        result = observer.derive_endpoints(events, 1.0, 10.0)
        self.assertEqual(result["detection"]["status"], "observed")
        self.assertEqual(result["detection"]["source"], "watch")
        self.assertAlmostEqual(result["detection"]["mono"], 2.0)
        self.assertEqual(result["recovery"]["status"], "confirmed")
        self.assertAlmostEqual(result["recovery"]["first_mono"], 3.2)
        self.assertAlmostEqual(result["recovery"]["confirmed_mono"], 4.2)

    def test_pre_t0_watch_and_straddling_sample_are_ignored(self):
        events = [
            watch(0.9, False),
            sample(0.5, 1.5, False),
            sample(2.0, 2.2, False),
            sample(3.0, 3.2, True),
            sample(4.0, 4.2, True),
        ]
        result = observer.derive_endpoints(events, 1.0, 10.0)
        self.assertAlmostEqual(result["detection"]["mono"], 2.2)
        self.assertEqual(result["recovery"]["status"], "confirmed")

    def test_unconfirmed_match_is_not_recovery(self):
        events = [
            sample(2.0, 2.2, False),
            sample(3.0, 3.2, True),
            sample(4.0, 4.2, False),
        ]
        result = observer.derive_endpoints(events, 1.0, 10.0)
        self.assertEqual(result["recovery"]["status"], "unconfirmed")
        self.assertEqual(len(result["recovery"]["isolated"]), 1)

    def test_isolated_match_does_not_hide_later_confirmed_pair(self):
        events = [
            sample(2.0, 2.2, False),
            sample(3.0, 3.2, True),
            sample(4.0, 4.2, False),
            sample(5.0, 5.2, True),
            sample(6.0, 6.2, True),
        ]
        result = observer.derive_endpoints(events, 1.0, 10.0)
        self.assertEqual(result["recovery"]["status"], "confirmed")
        self.assertAlmostEqual(result["recovery"]["first_mono"], 5.2)
        self.assertAlmostEqual(result["recovery"]["confirmed_mono"], 6.2)

    def test_rollback_uses_request_time_and_confirmation(self):
        events = [
            sample(2.0, 2.2, False),
            sample(6.0, 6.2, True),
            sample(7.0, 7.2, True),
        ]
        result = observer.derive_endpoints(events, 1.0, 10.0, rollback_request=5.0)
        self.assertEqual(result["rollback"]["status"], "confirmed")
        self.assertAlmostEqual(result["rollback"]["first_mono"], 6.2)
        self.assertAlmostEqual(result["rollback"]["confirmed_mono"], 7.2)


class FakeClock(model.Clock):
    def __init__(self, start=0.0, step=1.0):
        self.value = start
        self.step = step

    def now(self):
        self.value += self.step
        return model.Point(self.value, "2026-12-03T00:00:00+00:00")


class FakeKubectl:
    def __init__(self, objects, clock=None):
        self.objects = {frozen_mod_id(obj): obj for obj in objects}
        self.applied = []
        self.replaced = []
        self.clock = clock or FakeClock()

    def read(self, kind, name, namespace, selector=None, guard=None):
        obj = self.objects.get(f"{kind}/{name}")
        return obj, {
            "kind": kind,
            "name": name,
            "namespace": namespace,
            "ok": True,
            "present": obj is not None,
            "attempts": [],
        }

    def apply(self, manifest):
        self.applied.append(manifest)
        self.objects[frozen_mod_id(manifest)] = manifest
        now = self.clock.now()
        return model.CommandResult(
            argv=["apply", "-f", "-"],
            returncode=0,
            stdout="applied",
            stderr="",
            started=now,
            finished=now,
        )

    def get(self, kind, name=None, namespace=None):
        return self.objects.get(f"{kind}/{name}")

    def patch(self, kind, name, namespace, patch, patch_type="merge"):
        obj = self.objects[f"{kind}/{name}"]
        for section, value in patch.items():
            if isinstance(value, dict) and isinstance(obj.get(section), dict):
                for key, item in value.items():
                    if isinstance(item, dict) and isinstance(obj[section].get(key), dict):
                        obj[section][key].update(item)
                    else:
                        obj[section][key] = item
            else:
                obj[section] = value
        now = self.clock.now()
        return model.CommandResult(
            argv=["patch", kind, name],
            returncode=0,
            stdout="patched",
            stderr="",
            started=now,
            finished=now,
        )

    def replace(self, manifest):
        self.replaced.append(manifest)
        self.objects[frozen_mod_id(manifest)] = manifest
        now = self.clock.now()
        return model.CommandResult(
            argv=["replace", "-f", "-"],
            returncode=0,
            stdout="replaced",
            stderr="",
            started=now,
            finished=now,
        )

    def run(self, argv, **kwargs):
        now = self.clock.now()
        return model.CommandResult(
            argv=list(argv), returncode=0, stdout="", stderr="", started=now, finished=now
        )


def frozen_mod_id(obj):
    return f"{obj['kind']}/{obj['metadata']['name']}"


def command_result(argv=None):
    now = FakeClock().now()
    return model.CommandResult(
        argv=argv or ["patch"],
        returncode=0,
        stdout="",
        stderr="",
        started=now,
        finished=now,
    )


class CheckerTests(unittest.TestCase):
    def _checker(self, objects):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        frozen_value = load_frozen(temp.name)
        control = Path(temp.name) / "control"
        control.mkdir()
        (control / "armed.json").write_text("{}")
        out = Path(temp.name) / "checker.jsonl"
        fake = FakeKubectl(objects)
        value = checker.Checker(
            frozen_value,
            fake,
            FakeClock(),
            control,
            out,
            interval=0.01,
            horizon=10,
        )
        value._writer = out.open("w")
        self.addCleanup(value._writer.close)
        return value, fake, frozen_value, control, out

    def test_checker_has_no_scenario_argument(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            checker.parse_args(["--scenario", "B"])
        import inspect

        self.assertNotIn("scenario", inspect.signature(checker.Checker).parameters)

    def test_checker_applies_full_manifest_for_affected_resource(self):
        objects = [
            render_bundle()["objects"][0],
            {
                "apiVersion": "v1",
                "kind": "ConfigMap",
                "metadata": {"name": "invenio-app-config-abc123", "namespace": "exp-apples"},
                "data": {"INSTANCE_TAGLINE": "drifted", "OTHER": "kept"},
            },
            render_bundle()["objects"][2],
            render_bundle()["objects"][3],
        ]
        value, fake, frozen_value, _control, _out = self._checker(objects)
        value.cycle()
        self.assertEqual(len(fake.applied), 1)
        manifest = fake.applied[0]
        self.assertEqual(manifest["kind"], "ConfigMap")
        self.assertEqual(manifest["data"], {"INSTANCE_TAGLINE": "frozen", "OTHER": "kept"})
        self.assertEqual(
            frozen_module_hash(manifest),
            frozen_module_hash(frozen_value.manifest("ConfigMap/invenio-app-config-abc123")),
        )
        events = [json.loads(line) for line in _out.read_text().splitlines()]
        applies = [event for event in events if event["type"] == "apply"]
        self.assertEqual(applies[0]["mode"], "full-manifest")
        self.assertEqual(applies[0]["argv"][0], "apply")

    def test_release_control_changes_desired_image_and_rollback_restores_frozen(self):
        objects = [
            render_bundle()["objects"][0],
            render_bundle()["objects"][1],
            render_bundle()["objects"][2],
            render_bundle()["objects"][3],
        ]
        value, fake, frozen_value, control, _out = self._checker(objects)
        (control / "release.json").write_text(json.dumps({"image": "ghcr.io/example/invenio:bad"}))
        value.cycle()
        containers = fake.applied[-1]["spec"]["template"]["spec"]["containers"]
        self.assertEqual(containers[0]["image"], "ghcr.io/example/invenio:bad")
        (control / "release.json").unlink()
        value.cycle()
        expected = frozen_value.manifest("Deployment/invenio-web")
        self.assertEqual(fake.applied[-1], expected)

    def test_same_manifest_reapply_is_throttled(self):
        objects = [
            render_bundle()["objects"][0],
            {
                "apiVersion": "v1",
                "kind": "ConfigMap",
                "metadata": {"name": "invenio-app-config-abc123", "namespace": "exp-apples"},
                "data": {"INSTANCE_TAGLINE": "drifted", "OTHER": "kept"},
            },
            render_bundle()["objects"][2],
            render_bundle()["objects"][3],
        ]
        value, fake, frozen_value, _control, _out = self._checker(objects)
        resource = "ConfigMap/invenio-app-config-abc123"
        digest = frozen_module_hash(frozen_value.manifest(resource))
        value._last_apply[(resource, digest)] = value.clock.now().mono + 100
        value.cycle()
        self.assertEqual(fake.applied, [])

    def test_g_annotation_is_removed_by_full_replace(self):
        secret = copy.deepcopy(render_bundle()["objects"][3])
        secret["metadata"]["annotations"] = {"experiment.invenio.ugm/drift": "scenario-g"}
        objects = [
            render_bundle()["objects"][0],
            render_bundle()["objects"][1],
            render_bundle()["objects"][2],
            secret,
        ]
        value, fake, _frozen_value, _control, _out = self._checker(objects)
        value.cycle()
        self.assertEqual(fake.applied, [])
        self.assertEqual(len(fake.replaced), 1)
        self.assertNotIn(
            "experiment.invenio.ugm/drift",
            (fake.replaced[0].get("metadata") or {}).get("annotations") or {},
        )

    def test_watch_event_path_applies_full_manifest(self):
        objects = [
            render_bundle()["objects"][0],
            {
                "apiVersion": "v1",
                "kind": "ConfigMap",
                "metadata": {"name": "invenio-app-config-abc123", "namespace": "exp-apples"},
                "data": {"INSTANCE_TAGLINE": "drifted", "OTHER": "kept"},
            },
            render_bundle()["objects"][2],
            render_bundle()["objects"][3],
        ]
        value, fake, _frozen_value, _control, _out = self._checker(objects)
        value._cache = {frozen_mod_id(obj): obj for obj in objects}
        value._evaluate("watch:MODIFIED")
        self.assertEqual(len(fake.applied), 1)
        self.assertEqual(fake.applied[0]["data"]["INSTANCE_TAGLINE"], "frozen")

    def test_frozen_secret_is_present_in_memory_but_not_sanitized(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        value = load_frozen(temp.name)
        self.assertIn("encryptedData", value.manifest("SealedSecret/invenio-app-secrets")["spec"])
        clean = frozen.sanitized_evidence(render_bundle()["objects"][3])
        self.assertNotIn("encryptedData", json.dumps(clean))


def frozen_module_hash(manifest):
    return frozen.manifest_sha256(manifest)


class PostconditionTests(unittest.TestCase):
    def test_non_i_reset_gate_is_ignored(self):
        postcondition = {"verified": True}
        self.assertIs(runner.effective_postcondition(postcondition, True), postcondition)
        self.assertFalse(runner.effective_postcondition(postcondition, False)["verified"])


class StatusTests(unittest.TestCase):
    def test_detection_miss_is_not_censored(self):
        self.assertEqual(
            runner.classify_status("not_observed", "B", "not_observed", None),
            ("detection_missed", "detection_missed"),
        )
        self.assertEqual(
            runner.classify_status("observed", "B", "unconfirmed", None),
            ("right_censored", "timeout"),
        )
        self.assertEqual(
            runner.classify_status("observed", "H", "not_applicable", "unconfirmed"),
            ("right_censored", "timeout"),
        )
        self.assertEqual(
            runner.classify_status("observed", "H", "not_applicable", "confirmed"),
            ("observed", "rollback"),
        )


class TransportTests(unittest.TestCase):
    def test_kubectl_replace_uses_full_manifest_argv(self):
        kubectl = transport.Kubectl(FakeClock())
        with mock.patch.object(kubectl, "run", return_value=command_result(["replace"])) as run:
            result = kubectl.replace({"kind": "SealedSecret"})
        self.assertEqual(result.argv, ["replace"])
        argv = run.call_args.args[0]
        self.assertEqual(argv[:2], ["replace", "-f"])
        self.assertEqual(run.call_args.kwargs["input_text"], '{"kind": "SealedSecret"}')


class CheckerWatchTests(unittest.TestCase):
    def test_watch_loop_logs_added_restart_and_exit(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        contract = load_frozen(temp.name)
        control = Path(temp.name) / "control"
        control.mkdir()
        out = Path(temp.name) / "checker.jsonl"
        deployment = copy.deepcopy(render_bundle()["objects"][0])

        class FakeProc:
            def __init__(self, lines, stderr="watch err"):
                self.stdout = iter(lines)
                self.stderr = io.StringIO(stderr)
                self.rc = 0

            def terminate(self):
                return None

            def poll(self):
                return self.rc

        first = FakeProc(
            [
                json.dumps({"type": "ADDED", "object": deployment}) + "\n",
                json.dumps({"type": "MODIFIED", "object": deployment}) + "\n",
                json.dumps({"type": "DELETED", "object": deployment}) + "\n",
            ]
        )
        second = FakeProc([json.dumps({"type": "ADDED", "object": deployment}) + "\n"])
        calls = []

        def launcher(_argv, **_kwargs):
            calls.append(1)
            if len(calls) == 1:
                return first
            checker_holder[0]._stop_event.set()
            return second

        checker_holder = [None]
        value = checker.Checker(
            contract,
            FakeKubectl([deployment]),
            FakeClock(),
            control,
            out,
            interval=0.01,
            horizon=10,
            watch_launcher=launcher,
        )
        checker_holder[0] = value
        value._writer = out.open("w")
        self.addCleanup(value._writer.close)
        value._watch_loop("Deployment/invenio-web", "Deployment", "invenio-web")
        value._writer.close()
        events = [json.loads(line) for line in out.read_text().splitlines()]
        kinds = [event for event in events if event.get("type") == "watch_health"]
        self.assertTrue(any(event["event"] == "first_added" for event in kinds))
        self.assertTrue(any(event["event"] == "exit" for event in kinds))
        self.assertTrue(any(event["event"] == "restart" for event in kinds))
        self.assertIn("watch err", json.dumps(kinds))


class CheckerRunTests(unittest.TestCase):
    def test_run_fails_without_initial_added(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        contract = load_frozen(temp.name)
        control = Path(temp.name) / "control"
        control.mkdir()
        out = Path(temp.name) / "checker.jsonl"

        class FakeProc:
            def __init__(self):
                self.stdout = iter([])
                self.stderr = io.StringIO("")

            def terminate(self):
                return None

            def poll(self):
                return 0

        value = checker.Checker(
            contract,
            FakeKubectl(render_bundle()["objects"]),
            FakeClock(),
            control,
            out,
            interval=0.01,
            horizon=10,
            watch_launcher=lambda *_args, **_kwargs: FakeProc(),
            initial_added_timeout=0.01,
        )
        self.assertEqual(value.run(), 1)
        events = [json.loads(line) for line in out.read_text().splitlines()]
        self.assertTrue(any(event.get("type") == "error" for event in events))


class WatchHealthTests(unittest.TestCase):
    def test_stderr_is_drained_and_bounded(self):
        class FakeProcess:
            stderr = io.StringIO("one\ntwo\nthree\n")

        sink = []
        observer._drain_stderr(FakeProcess(), sink)
        self.assertEqual(sink, ["one", "two", "three"])


class ControlWriteTests(unittest.TestCase):
    def test_atomic_control_write_raises_on_replace_failure(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "armed.json"
        with (
            mock.patch.object(runner.os, "replace", side_effect=OSError("disk full")),
            self.assertRaises(OSError),
        ):
            runner.atomic_write_json(path, {"at": 1})

    def test_checker_handles_partial_json_with_retry(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "release.json"
        path.write_text('{"image":')
        with self.assertRaises(checker.CheckerError):
            checker._read_json(path)


class FieldHashTests(unittest.TestCase):
    def test_equivalent_quantities_hash_equal(self):
        left = {
            "/spec/template/spec/containers/web/resources/limits/cpu": "1000m",
            "/spec/template/spec/containers/web/resources/limits/memory": "2Gi",
        }
        right = {
            "/spec/template/spec/containers/web/resources/limits/cpu": "1",
            "/spec/template/spec/containers/web/resources/limits/memory": "2048Mi",
        }
        self.assertEqual(frozen.field_sha256(left), frozen.field_sha256(right))


class SecretScanTests(unittest.TestCase):
    def test_scan_flags_encrypted_data_and_accepts_clean_evidence(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        bad = Path(temp.name) / "bad.json"
        good = Path(temp.name) / "good.json"
        bad.write_text('{"spec": {"encryptedData": {"x": "y"}}}')
        good.write_text('{"fields": {"/data/INSTANCE_TAGLINE": "frozen"}}')
        self.assertFalse(frozen.scan_for_secrets([bad])["ok"])
        self.assertTrue(frozen.scan_for_secrets([good])["ok"])


class CostTests(unittest.TestCase):
    def test_resident_floor_and_incremental_deltas(self):
        class FakeProm:
            namespace = "monitoring"

            def __init__(self):
                self.calls = 0

            def resident(self):
                self.calls += 1
                return {
                    "cpu_cores": {"argocd-repo-server": 0.10 * self.calls},
                    "memory_bytes": {"argocd-repo-server": 1000 * self.calls},
                }

            def counters(self):
                return {
                    "argocd_app_reconcile_count": 10 * self.calls,
                    "argocd_app_reconcile_sum": 1.0 * self.calls,
                    "argocd_app_k8s_request_total": 100 * self.calls,
                    "argocd_cluster_events_total": 7 * self.calls,
                    "argocd_cluster_api_resource_objects": 50 + self.calls,
                }

        prom = FakeProm()
        collector = costs.CostCollector(prom, checker_pid=123)
        stats = [
            {"pid": 123, "rss_bytes": 1000, "cpu_seconds": 1.0},
            {"pid": 123, "rss_bytes": 1200, "cpu_seconds": 2.5},
        ]
        with mock.patch.object(costs, "process_stats", side_effect=stats):
            collector.mark_start()
            collector.mark_end()
        summary = collector.summary(5.0)
        self.assertEqual(summary["status"], "ok")
        self.assertEqual(summary["scope"]["observer_excluded"], True)
        self.assertAlmostEqual(summary["resident"]["cpu_cores"]["argocd-repo-server"], 0.15)
        self.assertEqual(summary["resident"]["memory_bytes"]["argocd-repo-server"], 2000)
        self.assertAlmostEqual(summary["incremental"]["argocd_app_reconcile_count"], 10.0)
        self.assertAlmostEqual(summary["checker"]["cpu_seconds_delta"], 1.5)

    def test_parse_ps_time(self):
        self.assertAlmostEqual(costs.parse_ps_time("1:02.50"), 62.5)
        self.assertAlmostEqual(costs.parse_ps_time("2-01:00:00"), 176400.0)


class MatrixTests(unittest.TestCase):
    def test_dry_run_plan_is_ten_cells_and_seeded(self):
        first = matrix.build_dry_run(7)
        second = matrix.build_dry_run(7)
        self.assertEqual(matrix.plan_digest(first), matrix.plan_digest(second))
        self.assertEqual(len(first["cells"]), 10)
        self.assertEqual({cell.scenario for cell in first["cells"]}, set("BCDH I".replace(" ", "")))
        self.assertEqual({cell.arm for cell in first["cells"]}, {"gitops", "imperative"})
        self.assertNotEqual(matrix.plan_digest(first), matrix.plan_digest(matrix.build_dry_run(8)))

    def test_full_plan_has_100_cells(self):
        plan = matrix.build_matrix(11)
        self.assertEqual(len(plan["cells"]), 100)
        self.assertEqual(plan["counts"], {"core": 80, "edge": 20, "total": 100})
        self.assertEqual({cell.scenario for cell in plan["cells"]}, set("BCDEHI"))
        self.assertEqual(sum(1 for cell in plan["cells"] if cell.scenario in "BCDE"), 80)
        self.assertEqual(sum(1 for cell in plan["cells"] if cell.scenario == "H"), 10)
        self.assertEqual(sum(1 for cell in plan["cells"] if cell.scenario == "I"), 10)

    def test_edge_plan_has_20_paired_cells(self):
        plan = matrix.build_edge_plan(20261228)
        cells = plan["cells"]
        self.assertEqual(len(cells), 20)
        self.assertEqual(plan["counts"], {"edge": 20, "total": 20})
        self.assertEqual([cell.index for cell in cells], list(range(20)))
        self.assertEqual({cell.scenario for cell in cells}, {"H", "I"})
        for scenario in ("H", "I"):
            for rep in range(1, 6):
                pair = {cell.arm for cell in cells if cell.scenario == scenario and cell.rep == rep}
                self.assertEqual(pair, {"gitops", "imperative"})
        args = matrix.parse_args(
            ["--plan", "edge", "--seed", "20261228", "--cooldown-seconds", "30", "--horizon", "120"]
        )
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            self.assertEqual(matrix._main(args), 0)
        emitted = json.loads(stdout.getvalue())
        self.assertEqual(emitted["cooldown_seconds"], 30.0)
        self.assertEqual(emitted["horizon_seconds"], 120.0)
        self.assertEqual(len(emitted["cells"]), 20)


class MatrixSafetyTests(unittest.TestCase):
    def test_duplicate_plan_ids_are_refused(self):
        cell = matrix.Cell(index=0, phase="dry", scenario="B", arm="gitops", rep=1, interval=1.0)
        with self.assertRaises(matrix.BatchError):
            matrix.validate_plan_ids("batch", [cell, cell], lambda _batch, _cell: "same")

    def test_existing_batch_is_refused(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        out = Path(temp.name) / "batch"
        out.mkdir()
        with self.assertRaises(matrix.BatchError):
            matrix.validate_new_batch(
                out,
                Path(temp.name) / "x.rows.jsonl",
                Path(temp.name) / "x.plan.json",
            )

    def test_batch_exit_code_follows_report(self):
        self.assertEqual(matrix.batch_exit_code({"ok": True}), 0)
        self.assertEqual(matrix.batch_exit_code({"ok": False}), 1)

    def test_empty_report_fails_closed(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        report = runner.build_report("empty", {"cells": [], "seed": 1}, [], [], Path(temp.name))
        self.assertFalse(report["ok"])
        self.assertFalse(report["checks"]["batch_counts_reconcile"])


class ExperimentBranchTests(unittest.TestCase):
    def _args(self):
        import argparse

        return argparse.Namespace(
            experiment_branch="exp/base",
            app="invenio-bootstrap",
            argocd_namespace="argocd",
            namespace="invenio",
            source_revision="a" * 40,
            render_file="/tmp/render.json",
            render_sha256="b" * 64,
            stack_repo="/tmp/repo",
        )

    def test_prepare_failure_restores_isolation(self):
        args = self._args()
        isolation = {"command": command_result(), "apps_ignore_differences": []}
        with (
            mock.patch.object(gitops, "isolate_target_revision", return_value=isolation),
            mock.patch.object(gitops, "set_target_revision", side_effect=RuntimeError("boom")),
            mock.patch.object(gitops, "restore_target_revision_isolation") as restore,
            self.assertRaises(RuntimeError),
        ):
            matrix._prepare_experiment_branch(args, "batch")
        restore.assert_called_once()

    def test_wait_for_revision_requires_synced_and_healthy(self):
        clock = FakeClock()
        states = [
            {
                "status": {
                    "sync": {"revision": "abc", "status": "Synced"},
                    "health": {"status": "Progressing"},
                }
            },
            {
                "status": {
                    "sync": {"revision": "abc", "status": "Synced"},
                    "health": {"status": "Healthy"},
                }
            },
        ]
        with mock.patch.object(gitops, "get_application", side_effect=states) as get_app:
            ok = gitops.wait_for_revision(
                mock.Mock(), "invenio-bootstrap", "argocd", "abc", 10.0, clock, sleep=lambda _: None
            )
        self.assertTrue(ok)
        self.assertEqual(get_app.call_count, 2)

        timeout_clock = FakeClock()
        progressing = {
            "status": {
                "sync": {"revision": "abc", "status": "Synced"},
                "health": {"status": "Progressing"},
            }
        }
        with mock.patch.object(gitops, "get_application", return_value=progressing):
            timed_out = gitops.wait_for_revision(
                mock.Mock(),
                "invenio-bootstrap",
                "argocd",
                "abc",
                2.0,
                timeout_clock,
                sleep=lambda _seconds: None,
            )
        self.assertFalse(timed_out)

    def test_main_returns_nonzero_on_restore_failure(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        args = self._args()
        args.plan = "dry"
        args.seed = 20261203
        args.run = True
        args.batch_id = "restore-failure"
        args.out = temp.name
        args.cooldown_seconds = 0
        args.no_costs = True
        args.horizon = 1
        args.baseline_timeout = 1
        args.reset_timeout = 1
        args.branch_prefix = "exp/rollback-"
        args.argocd_namespace = "argocd"
        args.app = "invenio-bootstrap"
        args.namespace = "invenio"
        args.render_file = "/tmp/render.json"
        args.render_sha256 = "b" * 64
        args.source_revision = "a" * 40
        args.stack_repo = "/tmp/repo"

        def fake_cell(cell, **kwargs):
            return {"run_id": runner.run_id_for_cell("restore-failure", cell), "status": "observed"}

        with (
            mock.patch.object(
                matrix,
                "_prepare_experiment_branch",
                return_value={"branch": "exp/base"},
            ),
            mock.patch.object(runner, "run_cell", side_effect=fake_cell),
            mock.patch.object(runner, "build_report", return_value={"ok": True}),
            mock.patch.object(runner, "report_markdown", return_value="report\n"),
            mock.patch.object(
                matrix,
                "_restore_experiment_branch",
                return_value={
                    "restored": False,
                    "isolation_restored": True,
                    "baseline_label_ok": True,
                },
            ),
        ):
            self.assertEqual(matrix._main(args), 1)

    def test_restore_timeout_records_isolation_restore(self):
        args = self._args()
        evidence = {"branch": "exp/base", "isolation": {}}
        with (
            mock.patch.object(gitops, "set_target_revision", return_value=[command_result()]),
            mock.patch.object(gitops, "wait_for_revision", return_value=False),
            mock.patch.object(gitops, "restore_target_revision_isolation") as restore,
            mock.patch.object(gitops, "GitRepo") as repo,
        ):
            repo.return_value.head.return_value = "c" * 40
            result = matrix._restore_experiment_branch(args, evidence)
        self.assertFalse(result["restored"])
        self.assertTrue(result["isolation_restored"])
        restore.assert_called_once()


class CellIdentityTests(unittest.TestCase):
    def test_full_matrix_run_ids_are_unique_across_intervals(self):
        plan = matrix.build_matrix(20261203)
        run_ids = [runner.run_id_for_cell("batch", cell) for cell in plan["cells"]]
        self.assertEqual(len(run_ids), 100)
        self.assertEqual(len(set(run_ids)), 100)

    def test_h_gitops_branches_are_unique_per_rep(self):
        plan = matrix.build_matrix(20261203)
        branches = [
            runner.branch_for_cell("exp/rollback-", "batch", cell)
            for cell in plan["cells"]
            if cell.scenario == "H" and cell.arm == "gitops"
        ]
        self.assertEqual(len(branches), 5)
        self.assertEqual(len(set(branches)), 5)
        self.assertTrue(all(branch.startswith("exp/rollback-batch-H-") for branch in branches))


class ResetGateTests(unittest.TestCase):
    def _contract(self, temp):
        return load_frozen(temp.name)

    def test_reset_after_injection_verification_get_failure(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        contract = self._contract(temp)
        objects = copy.deepcopy(render_bundle()["objects"])
        objects[0]["metadata"]["labels"]["app.kubernetes.io/part-of"] = "dirty"
        fake = FakeKubectl(objects)
        original_patch = fake.patch
        original_get = fake.get
        failed = {"value": False}

        def patch(*args, **kwargs):
            result = original_patch(*args, **kwargs)
            failed["value"] = True
            return result

        def get(*args, **kwargs):
            if failed["value"]:
                failed["value"] = False
                raise RuntimeError("verification read failed")
            return original_get(*args, **kwargs)

        fake.patch = patch
        fake.get = get
        evidence = runner.reset_i_cell(fake, contract, "exp-apples")
        self.assertFalse(evidence["ok"])
        self.assertEqual(
            fake.objects["Deployment/invenio-web"]["metadata"]["labels"][
                "app.kubernetes.io/part-of"
            ],
            "invenio-rdm",
        )

    def test_reset_failure_maps_to_reset_failure(self):
        self.assertEqual(
            runner.postcondition_status("observed", {"verified": False}),
            "reset_failure",
        )
        self.assertEqual(
            runner.postcondition_status("right_censored", {"verified": False}),
            "reset_failure",
        )
        self.assertEqual(
            runner.postcondition_status("observed", {"verified": True}),
            "observed",
        )


class CoverageScenarioTests(unittest.TestCase):
    def test_inject_i_changes_and_reset_restores_non_selector_label(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        contract = load_frozen(temp.name)
        objects = copy.deepcopy(render_bundle()["objects"])
        fake = FakeKubectl(objects)
        injection = scenarios.inject_i(fake, contract.contract, "run-i", FakeClock())
        self.assertTrue(injection.accepted)
        deployment = fake.objects["Deployment/invenio-web"]
        self.assertNotEqual(
            deployment["metadata"]["labels"]["app.kubernetes.io/part-of"],
            "invenio-rdm",
        )
        expected = frozen.label_value(contract, frozen.COVERAGE_LABEL)
        scenarios.reset_i(fake, contract.contract, expected)
        self.assertEqual(
            fake.objects["Deployment/invenio-web"]["metadata"]["labels"][
                "app.kubernetes.io/part-of"
            ],
            "invenio-rdm",
        )

    def test_inject_i_failure_and_missing_label_paths(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        contract = load_frozen(temp.name)
        objects = copy.deepcopy(render_bundle()["objects"])
        fake = FakeKubectl(objects)
        now = FakeClock().now()
        failed = model.CommandResult(
            argv=["patch"],
            returncode=1,
            stdout="",
            stderr="denied",
            started=now,
            finished=now,
        )
        with (
            mock.patch.object(fake, "patch", return_value=failed),
            self.assertRaises(model.InjectionError),
        ):
            scenarios.inject_i(fake, contract.contract, "run-i", FakeClock())
        with (
            mock.patch.object(fake, "get", return_value=objects[0]),
            mock.patch.object(fake, "patch", return_value=command_result()),
            self.assertRaises(model.InjectionError),
        ):
            scenarios.inject_i(fake, contract.contract, "run-i", FakeClock())
        with self.assertRaises(model.InjectionError):
            scenarios.reset_i(fake, contract.contract, None)

    def test_observer_includes_label_and_checker_contract_excludes_it(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        contract = load_frozen(temp.name)
        objects = copy.deepcopy(render_bundle()["objects"])
        objects[0]["metadata"]["labels"]["app.kubernetes.io/part-of"] = "drifted"
        detached = observer.Observer(
            contract,
            FakeKubectl(objects),
            FakeClock(),
            Path(temp.name) / "observer.jsonl",
            1.0,
            Path(temp.name) / "stop",
            10.0,
            include_label=frozen.COVERAGE_LABEL,
        )
        detached._cache = {frozen_mod_id(obj): obj for obj in objects}
        detached._seen = set(detached._cache)
        match, diffs = detached._match()
        self.assertFalse(match)
        self.assertTrue(
            any(diff.get("path") == "/metadata/labels/app.kubernetes.io/part-of" for diff in diffs)
        )
        checker_temp = tempfile.TemporaryDirectory()
        self.addCleanup(checker_temp.cleanup)
        checker_value = checker.Checker(
            contract,
            FakeKubectl(objects),
            FakeClock(),
            Path(checker_temp.name) / "control",
            Path(checker_temp.name) / "checker.jsonl",
            interval=0.01,
            horizon=10,
        )
        (Path(checker_temp.name) / "control").mkdir()
        checker_value._writer = (Path(checker_temp.name) / "checker.jsonl").open("w")
        self.addCleanup(checker_value._writer.close)
        checker_value._cache = {frozen_mod_id(obj): obj for obj in objects}
        checker_value._evaluate("watch:MODIFIED")
        self.assertEqual(checker_value.kubectl.applied, [])

    def test_restore_target_timeout_raises(self):
        class FakeKubectl:
            def get(self, kind, name=None, namespace=None):
                return {"status": {"sync": {"revision": "old", "status": "OutOfSync"}}}

            def patch(self, *args, **kwargs):
                return command_result()

            def annotate(self, *args, **kwargs):
                return command_result()

            def run(self, *args, **kwargs):
                return command_result()

        release = gitops.Release(branch="b", base_commit="a")
        with (
            mock.patch.object(gitops.time, "sleep", return_value=None),
            self.assertRaises(gitops.GitOpsError),
        ):
            gitops.restore_target(
                release,
                FakeKubectl(),
                "app",
                "argocd",
                "invenio",
                "main",
                "a" * 40,
                timeout=2.0,
                clock=FakeClock(),
            )

    def test_coverage_label_is_not_a_selector(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        contract = load_frozen(temp.name)
        deployment = copy.deepcopy(render_bundle()["objects"][0])
        deployment["metadata"]["labels"] = {"app.kubernetes.io/part-of": "invenio-rdm"}
        app = {"status": {"sync": {"revision": REVISION, "status": "Synced"}}}
        fake = FakeKubectl([deployment])
        fake.objects["Application/invenio-bootstrap"] = app
        result = runner.verify_coverage_label(
            fake, contract, "exp-apples", "invenio-bootstrap", "argocd"
        )
        self.assertTrue(result["ok"])
        deployment["spec"]["selector"]["matchLabels"]["app.kubernetes.io/part-of"] = "x"
        with self.assertRaises(runner.CellFailure):
            runner.verify_coverage_label(
                fake, contract, "exp-apples", "invenio-bootstrap", "argocd"
            )


class GitOpsTests(unittest.TestCase):
    def test_bad_image_commit_is_on_branch_not_main(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        repo_path = Path(temp.name)
        subprocess.run(["git", "init", "-q", "-b", "main", str(repo_path)], check=True)
        subprocess.run(
            ["git", "-C", str(repo_path), "config", "user.email", "test@example.com"],
            check=True,
        )
        subprocess.run(["git", "-C", str(repo_path), "config", "user.name", "Test"], check=True)
        pin = repo_path / gitops.IMAGE_PIN
        pin.parent.mkdir(parents=True)
        pin.write_text(
            "images:\n  - name: ghcr.io/example/invenio\n    digest: sha256:" + "a" * 64 + "\n"
        )
        subprocess.run(["git", "-C", str(repo_path), "add", "."], check=True)
        subprocess.run(["git", "-C", str(repo_path), "commit", "-qm", "init"], check=True)
        repo = gitops.GitRepo(repo_path, FakeClock())
        commands = []
        repo.create_branch("exp/rollback-test", "main", commands)
        commit = repo.commit_bad_image("rollback-test", "test(experiment): probe", commands)
        self.assertIn("newTag: rollback-test", pin.read_text())
        self.assertNotEqual(repo.head("main"), commit)
        repo.switch("main")
        self.assertNotIn("newTag: rollback-test", pin.read_text())


class GitOpsFailureTests(unittest.TestCase):
    def test_create_release_restores_target_revision_when_annotate_fails(self):
        class FakeRepo:
            path = Path("/tmp/fake")

            def head(self, ref="HEAD"):
                return "a" * 40

            def create_branch(self, *args):
                return "a" * 40

            def commit_bad_image(self, *args):
                return "b" * 40

            def push(self, *args):
                return None

            def switch(self, *args):
                return None

        class FakeKubectl:
            def get(self, kind, name=None, namespace=None):
                return {
                    "metadata": {"name": "invenio-bootstrap"},
                    "spec": {"source": {"targetRevision": "exp/rollback-test"}},
                }

        calls = []

        def fake_set(kubectl, app, namespace, revision):
            calls.append(revision)
            if len(calls) == 1:
                raise gitops.GitOpsError("annotate failed")
            return [command_result()]

        with (
            mock.patch.object(gitops, "set_target_revision", side_effect=fake_set),
            self.assertRaises(gitops.GitOpsError),
        ):
            gitops.create_release(
                FakeRepo(),
                "exp/rollback-test",
                "ghcr.io/example/invenio:bad",
                FakeKubectl(),
                "invenio-bootstrap",
                "argocd",
            )
        self.assertEqual(calls, ["exp/rollback-test", "main"])

    def test_isolate_restores_ignore_differences_when_read_fails(self):
        class FakeKubectl:
            def __init__(self):
                self.patches = []
                self.gets = 0

            def get(self, kind, name=None, namespace=None):
                self.gets += 1
                if self.gets > 1:
                    raise RuntimeError("read failed")
                return {
                    "metadata": {"name": "apps"},
                    "spec": {"ignoreDifferences": []},
                }

            def patch(self, kind, name, namespace, patch, patch_type="merge"):
                self.patches.append(patch)
                return command_result()

        fake = FakeKubectl()
        with (
            mock.patch.object(gitops.time, "sleep", return_value=None),
            self.assertRaises(RuntimeError),
        ):
            gitops.isolate_target_revision(fake, "invenio-bootstrap", "argocd", FakeClock())
        self.assertEqual(len(fake.patches), 2)
        self.assertEqual(fake.patches[-1]["spec"]["ignoreDifferences"], [])

    def test_branch_render_mismatch_is_rejected(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        contract = load_frozen(temp.name)
        bad_image = "ghcr.io/example/invenio:bad"
        documents = copy.deepcopy(render_bundle()["objects"])
        for doc in documents:
            if doc["kind"] == "Deployment":
                doc["spec"]["template"]["spec"]["containers"][0]["image"] = bad_image
        result = gitops.verify_branch_render(
            None, "branch", contract, bad_image, renderer=lambda _repo, _branch: documents
        )
        self.assertTrue(result["ok"])
        documents[1]["data"]["OTHER"] = "changed"
        with self.assertRaises(gitops.GitOpsError):
            gitops.verify_branch_render(
                None, "branch", contract, bad_image, renderer=lambda _repo, _branch: documents
            )


class AnalysisTests(unittest.TestCase):
    def _rows(self):
        base = {
            "scenario": "B",
            "rep": 1,
            "interval_seconds": 1.0,
            "status": "observed",
            "detection_status": "observed",
            "detection_source": "observer",
            "detection_seconds": 0.5,
            "recovery_status": "confirmed",
            "recovery_seconds": 2.0,
            "rollback_status": None,
            "rollback": None,
            "rollback_seconds": None,
            "apply_manifest_sha256": {"Deployment/invenio-web": "hash"},
            "observed_manifest_sha256": "hash",
            "expected_manifest_sha256": "hash",
            "expected_observed_manifest_sha256": "hash",
            "checker_actions": [{"argv": ["apply", "-f", "-"], "manifest_sha256": "hash"}],
            "checker_audit": {"ok": True},
            "observer_audit": {"ok": True},
            "secret_scan": {"ok": True},
            "fairness": {
                "separate_processes": True,
                "no_targeted_patch": True,
                "detection_from_observer_only": True,
            },
        }
        gitops_row = dict(base, arm="gitops", run_id="g")
        imperative_row = dict(base, arm="imperative", run_id="i")
        failed = dict(
            base,
            arm="gitops",
            run_id="f",
            status="invalid_injection",
            detection_status="not_observed",
            detection_source=None,
        )
        return [gitops_row, imperative_row, failed]

    def test_counts_and_fairness_checks_require_confirmed_recovery(self):
        rows = self._rows()
        result = analyze_apples.analyze(rows, planned=3, has_plan=True)
        self.assertEqual(
            result["counts"],
            {
                "planned": 3,
                "terminal": 3,
                "analyzed": 2,
                "excluded": 1,
                "censored": 0,
                "detection_missed": 0,
            },
        )
        self.assertTrue(result["checks"]["detection_observer_only"])
        self.assertTrue(result["checks"]["same_manifest_both_arms"])
        self.assertTrue(result["checks"]["imperative_full_manifest_only"])
        self.assertTrue(result["ok"])
        self.assertEqual(result["groups"]["B-imperative-1.0"]["n"], 1)

    def test_unconfirmed_recovery_is_censored_not_analyzed(self):
        rows = self._rows()
        rows[0]["status"] = "right_censored"
        rows[0]["recovery_status"] = "unconfirmed"
        result = analyze_apples.analyze(rows, planned=3, has_plan=True)
        self.assertEqual(result["counts"]["analyzed"], 1)
        self.assertEqual(result["counts"]["censored"], 1)

    def test_missing_plan_or_duplicate_rows_fail_closed(self):
        rows = self._rows()
        no_plan = analyze_apples.analyze(rows)
        self.assertFalse(no_plan["ok"])
        self.assertFalse(no_plan["checks"]["batch_counts_reconcile"])
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "rows.jsonl"
        path.write_text("\n".join(json.dumps(row) for row in rows + rows[:1]) + "\n")
        with self.assertRaises(analyze_apples.AnalysisError):
            analyze_apples.read_rows(path)

    def test_analyzer_fails_when_no_pair_has_observed_hashes(self):
        rows = self._rows()
        for row in rows:
            if row["arm"] == "gitops":
                row["observed_manifest_sha256"] = None
                row["status"] = "right_censored"
                row["recovery_status"] = "unconfirmed"
        result = analyze_apples.analyze(rows, planned=3, has_plan=True)
        self.assertFalse(result["checks"]["same_manifest_both_arms"])
        self.assertFalse(result["ok"])

    def test_analyzer_requires_an_observed_imperative_row(self):
        rows = self._rows()
        rows[1]["status"] = "baseline_failure"
        rows[1]["detection_status"] = "not_observed"
        result = analyze_apples.analyze(rows, planned=3, has_plan=True)
        self.assertFalse(result["checks"]["imperative_full_manifest_only"])
        self.assertFalse(result["ok"])

    def test_analyzer_exits_nonzero_without_plan(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        rows_path = Path(temp.name) / "rows.jsonl"
        rows_path.write_text("\n".join(json.dumps(row) for row in self._rows()) + "\n")
        out = Path(temp.name) / "analysis.json"
        self.assertEqual(analyze_apples.main(["--in", str(rows_path), "--out", str(out)]), 2)

    def test_detection_missed_is_terminal_not_analyzed(self):
        rows = self._rows()
        rows[0]["status"] = "detection_missed"
        rows[0]["detection_status"] = "not_observed"
        result = analyze_apples.analyze(rows, planned=3, has_plan=True)
        self.assertEqual(result["counts"]["detection_missed"], 1)
        self.assertEqual(result["counts"]["analyzed"], 1)

    def test_coverage_scenario_is_reported_separately(self):
        rows = self._rows()
        rows[0]["scenario"] = "I"
        rows[0]["coverage"] = {"success": True, "seconds": 2.0, "primary_timing": False}
        rows[1]["scenario"] = "I"
        rows[1]["status"] = "right_censored"
        rows[1]["recovery_status"] = "unconfirmed"
        rows[1]["coverage"] = {"success": False, "seconds": None, "primary_timing": False}
        result = analyze_apples.analyze(rows, planned=3, has_plan=True)
        self.assertEqual(result["coverage"]["gitops"]["success"], 1)
        self.assertEqual(result["coverage"]["imperative"]["success"], 0)
        self.assertNotIn("I-gitops-1.0", result["groups"])

    def test_terminal_count_excludes_running(self):
        rows = self._rows()
        rows[2]["status"] = "running"
        result = analyze_apples.analyze(rows, planned=3, has_plan=True)
        self.assertEqual(result["counts"]["terminal"], 2)
        self.assertFalse(result["checks"]["batch_counts_reconcile"])


class AuditTests(unittest.TestCase):
    def test_detection_audit_requires_raw_mismatch_event(self):
        events = [
            {"type": "watch", "match": True, "resource": "Deployment/invenio-web"},
            {"type": "watch", "match": False, "resource": "Deployment/invenio-web"},
        ]
        detection = {"status": "observed", "source": "watch", "event_index": 1}
        self.assertTrue(audit.detection_audit(events, detection)["ok"])
        detection["event_index"] = 0
        self.assertFalse(audit.detection_audit(events, detection)["ok"])

    def test_checker_audit_rejects_empty_and_wrong_hashes(self):
        expected = {"Deployment/invenio-web": "good"}
        empty = audit.checker_audit([], expected, ["Deployment/invenio-web"], ["good"])
        self.assertFalse(empty["ok"])
        wrong = audit.checker_audit(
            [{"argv": ["apply"], "resource": "Deployment/invenio-web", "manifest_sha256": "bad"}],
            expected,
            ["Deployment/invenio-web"],
            ["good"],
        )
        self.assertFalse(wrong["ok"])
        good = audit.checker_audit(
            [
                {
                    "argv": ["replace", "-f", "-"],
                    "resource": "Deployment/invenio-web",
                    "manifest_sha256": "good",
                }
            ],
            expected,
            ["Deployment/invenio-web"],
            ["good"],
        )
        self.assertTrue(good["ok"])

    def test_observer_integrity_rejects_empty_evidence(self):
        self.assertFalse(audit.observer_integrity([], {"Deployment/invenio-web"})["ok"])

    def test_observer_integrity_rejects_non_contract_and_argo_fields(self):
        contract_ids = {"Deployment/invenio-web"}
        clean = [{"type": "watch", "resource": "Deployment/invenio-web"}]
        self.assertTrue(audit.observer_integrity(clean, contract_ids)["ok"])
        dirty = [*clean, {"type": "watch", "resource": "Application/invenio-bootstrap"}]
        dirty.append({"type": "watch", "resource": "Deployment/invenio-web", "argo": {}})
        result = audit.observer_integrity(dirty, contract_ids)
        self.assertFalse(result["ok"])
        self.assertEqual(result["argo_fields"], 1)

    def test_argocd_times_fall_back_to_history(self):
        app = {
            "status": {
                "history": [
                    {
                        "deployStartedAt": "2026-12-03T00:00:00Z",
                        "deployedAt": "2026-12-03T00:00:05Z",
                    }
                ]
            }
        }
        result = audit.argocd_times(app, "2026-12-02T23:00:00Z")
        self.assertEqual(result["t_s"]["utc"], "2026-12-03T00:00:00Z")
        self.assertEqual(result["t_a"]["source"], "argocd-operation")

    def test_batch_ok_rejects_zero_rows_and_incomplete_counts(self):
        self.assertFalse(audit.batch_ok({"planned": 1, "terminal": 0, "analyzed": 0}, {}, []))
        self.assertFalse(
            audit.batch_ok(
                {"planned": 2, "terminal": 1, "analyzed": 1},
                {"x": True},
                [{"status": "observed"}],
            )
        )
        self.assertTrue(
            audit.batch_ok(
                {"planned": 1, "terminal": 1, "analyzed": 1},
                {"x": True},
                [{"status": "observed"}],
            )
        )


class IndependenceTests(unittest.TestCase):
    def test_observer_and_checker_cli_do_not_accept_scenario(self):
        for parser in (observer.parse_args, checker.parse_args):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                parser(["--scenario", "B"])

    def test_observer_source_is_only_four_resources(self):
        source = (LIVE / "apples" / "observer.py").read_text()
        self.assertNotIn('get("Application"', source)
        self.assertNotIn("argocd_namespace", source)
        self.assertNotIn("Application", source.split('"""', 2)[-1])


if __name__ == "__main__":
    unittest.main()
