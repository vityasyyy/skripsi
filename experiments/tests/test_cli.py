"""Tests for the unified experiments CLI entrypoint."""

from __future__ import annotations

import io
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments import cli  # noqa: E402


class CliTests(unittest.TestCase):
    def test_help_lists_all_subcommands(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli.main(["--help"])
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        for name in ("matrix", "webhook", "analyze", "analyze-paired"):
            self.assertIn(name, out)

    def test_empty_args_prints_help(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli.main([])
        self.assertEqual(rc, 0)
        self.assertIn("python3 -m experiments", buf.getvalue())

    def test_unknown_command_exits_with_error(self) -> None:
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as ctx:
            cli.main(["does-not-exist"])
        self.assertEqual(ctx.exception.code, 2)

    def test_dispatches_matrix_command_with_passthrough_args(self) -> None:
        fake = subprocess.CompletedProcess(args=[], returncode=0)
        with mock.patch("experiments.cli.subprocess.run", return_value=fake) as run_mock:
            rc = cli.main(["matrix", "--plan", "dry", "--seed", "20261203"])
        self.assertEqual(rc, 0)
        run_mock.assert_called_once_with(
            [sys.executable, "-m", "apples.matrix", "--plan", "dry", "--seed", "20261203"],
            cwd=str(cli.LIVE_ROOT),
            check=False,
        )

    def test_dispatches_analyze_inheriting_caller_cwd(self) -> None:
        fake = subprocess.CompletedProcess(args=[], returncode=0)
        with mock.patch("experiments.cli.subprocess.run", return_value=fake) as run_mock:
            rc = cli.main(["analyze", "--in", "experiments/live/runs/demo.jsonl"])
        self.assertEqual(rc, 0)
        run_mock.assert_called_once_with(
            [
                sys.executable,
                str(cli.ANALYSIS_ROOT / "analyze_apples.py"),
                "--in",
                "experiments/live/runs/demo.jsonl",
            ],
            cwd=None,
            check=False,
        )

    def test_webhook_help_prints_usage_without_live_execution(self) -> None:
        live_root = str(cli.LIVE_ROOT)
        if live_root not in sys.path:
            sys.path.insert(0, live_root)
        from apples import process as process_module
        from apples import run_webhook_rollback

        for attr in ("launch", "wait_ready", "point", "wait_for", "events"):
            self.assertTrue(hasattr(process_module, attr), f"missing process.{attr}")
        with (
            mock.patch.object(subprocess, "Popen") as popen_mock,
            redirect_stdout(io.StringIO()) as buf,
            self.assertRaises(SystemExit) as ctx,
        ):
            run_webhook_rollback.main(["--help"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn("--confirm-live", buf.getvalue())
        popen_mock.assert_not_called()


if __name__ == "__main__":
    unittest.main()
