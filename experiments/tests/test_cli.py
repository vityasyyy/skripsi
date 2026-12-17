"""Tests for the unified experiments CLI entrypoint."""

from __future__ import annotations

import io
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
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
        with self.assertRaises(SystemExit) as ctx:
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


if __name__ == "__main__":
    unittest.main()
