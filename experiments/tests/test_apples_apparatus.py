"""Offline regressions for the apples-to-apples observer/checker apparatus."""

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
from apples import (  # noqa: E402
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
                "metadata": {"name": "invenio-web", "namespace": namespace},
                "spec": {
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
                    }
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
        self.assertIsNone(result["recovery"]["confirmed_mono"])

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

    def run(self, argv, **kwargs):
        now = self.clock.now()
        return model.CommandResult(
            argv=list(argv), returncode=0, stdout="", stderr="", started=now, finished=now
        )


def frozen_mod_id(obj):
    return f"{obj['kind']}/{obj['metadata']['name']}"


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
        return value, fake, frozen_value, control, out

    def test_checker_has_no_scenario_argument(self):
        with self.assertRaises(SystemExit):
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
        value._last_apply.clear()
        value.cycle()
        expected = frozen_value.manifest("Deployment/invenio-web")
        self.assertEqual(fake.applied[-1], expected)

    def test_frozen_secret_is_present_in_memory_but_not_sanitized(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        value = load_frozen(temp.name)
        self.assertIn("encryptedData", value.manifest("SealedSecret/invenio-app-secrets")["spec"])
        clean = frozen.sanitized_evidence(render_bundle()["objects"][3])
        self.assertNotIn("encryptedData", json.dumps(clean))


def frozen_module_hash(manifest):
    return frozen.manifest_sha256(manifest)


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
    def test_dry_run_plan_is_eight_cells_and_seeded(self):
        first = matrix.build_dry_run(7)
        second = matrix.build_dry_run(7)
        self.assertEqual(matrix.plan_digest(first), matrix.plan_digest(second))
        self.assertEqual(len(first["cells"]), 8)
        self.assertEqual(
            [cell.scenario for cell in first["cells"]],
            ["B", "B", "C", "C", "D", "D", "H", "H"],
        )
        self.assertEqual({cell.arm for cell in first["cells"]}, {"gitops", "imperative"})
        self.assertNotEqual(matrix.plan_digest(first), matrix.plan_digest(matrix.build_dry_run(8)))

    def test_full_plan_has_140_fast_and_40_slow_cells(self):
        plan = matrix.build_matrix(11)
        self.assertEqual(len(plan["cells"]), 180)
        self.assertEqual(plan["counts"], {"fast": 140, "slow": 40, "total": 180})
        self.assertTrue(all(cell.scenario in "BCDEFGH" for cell in plan["cells"]))
        self.assertTrue(all(cell.interval == 1.0 for cell in plan["cells"] if cell.phase == "fast"))
        self.assertTrue(all(cell.interval == 5.0 for cell in plan["cells"] if cell.phase == "slow"))
        self.assertTrue(
            all(cell.scenario in "BCDE" for cell in plan["cells"] if cell.phase == "slow")
        )
        self.assertTrue(all(cell.scenario == "H" for cell in plan["cells"] if cell.scenario == "H"))
        self.assertEqual(sum(1 for cell in plan["cells"] if cell.scenario == "H"), 20)


class CellIdentityTests(unittest.TestCase):
    def test_full_matrix_run_ids_are_unique_across_intervals(self):
        plan = matrix.build_matrix(20261203)
        run_ids = [runner.run_id_for_cell("batch", cell) for cell in plan["cells"]]
        self.assertEqual(len(run_ids), 180)
        self.assertEqual(len(set(run_ids)), 180)

    def test_h_gitops_branches_are_unique_per_rep(self):
        plan = matrix.build_matrix(20261203)
        branches = [
            runner.branch_for_cell("exp/rollback-", "batch", cell)
            for cell in plan["cells"]
            if cell.scenario == "H" and cell.arm == "gitops"
        ]
        self.assertEqual(len(branches), 10)
        self.assertEqual(len(set(branches)), 10)
        self.assertTrue(all(branch.startswith("exp/rollback-batch-H-") for branch in branches))


class GitOpsTests(unittest.TestCase):
    def test_bad_image_commit_is_on_branch_not_main(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        repo_path = Path(temp.name)
        subprocess.run(["git", "init", "-q", str(repo_path)], check=True)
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


class AnalysisTests(unittest.TestCase):
    def _rows(self):
        base = {
            "scenario": "B",
            "rep": 1,
            "interval_seconds": 1.0,
            "status": "observed",
            "detection_source": "observer",
            "detection_seconds": 0.5,
            "recovery_seconds": 2.0,
            "rollback_seconds": None,
            "apply_manifest_sha256": {"Deployment/invenio-web": "hash"},
            "secret_scan": {"ok": True},
            "fairness": {
                "separate_processes": True,
                "no_targeted_patch": True,
            },
        }
        gitops_row = dict(base, arm="gitops", run_id="g")
        imperative_row = dict(base, arm="imperative", run_id="i")
        failed = dict(
            base,
            arm="gitops",
            run_id="f",
            status="invalid_injection",
            detection_source=None,
        )
        return [gitops_row, imperative_row, failed]

    def test_counts_and_fairness_checks(self):
        result = analyze_apples.analyze(self._rows())
        self.assertEqual(
            result["counts"],
            {"planned": 3, "terminal": 3, "analyzed": 2, "excluded": 1, "censored": 0},
        )
        self.assertTrue(result["checks"]["detection_observer_only"])
        self.assertTrue(result["checks"]["same_manifest_both_arms"])
        self.assertTrue(result["checks"]["imperative_full_manifest_only"])
        self.assertEqual(result["groups"]["B-imperative-1.0"]["n"], 1)


class IndependenceTests(unittest.TestCase):
    def test_observer_and_checker_cli_do_not_accept_scenario(self):
        for parser in (observer.parse_args, checker.parse_args):
            with self.assertRaises(SystemExit):
                parser(["--scenario", "B"])

    def test_observer_source_is_only_four_resources(self):
        source = (LIVE / "apples" / "observer.py").read_text()
        self.assertNotIn('get("Application"', source)
        self.assertNotIn("argocd_namespace", source)
        self.assertNotIn("Application", source.split('"""', 2)[-1])


if __name__ == "__main__":
    unittest.main()
