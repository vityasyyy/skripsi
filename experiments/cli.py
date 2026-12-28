"""Single CLI entrypoint for the watch-only drift experiment apparatus and analysis."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

EXPERIMENTS_ROOT = Path(__file__).resolve().parent
LIVE_ROOT = EXPERIMENTS_ROOT / "live"
ANALYSIS_ROOT = EXPERIMENTS_ROOT / "analysis"

COMMANDS: dict[str, tuple[str, Path | None, list[str]]] = {
    "matrix": (
        (
            "Run the paired watch-only drift experiment matrix "
            "(dry, edge 20-cell H/I, default 100-cell, or --core-reps 15 for 140-cell)"
        ),
        LIVE_ROOT,
        ["-m", "apples.matrix"],
    ),
    "webhook": (
        "Run GitOps webhook rollback verification (Scenario H with POST /api/webhook)",
        LIVE_ROOT,
        ["-m", "apples.run_webhook_rollback"],
    ),
    "analyze": (
        "Summarize a single apples-to-apples batch JSONL",
        None,
        [str(ANALYSIS_ROOT / "analyze_apples.py")],
    ),
    "analyze-paired": (
        "Run paired nonparametric statistics (Wilcoxon, Holm, Cliff's delta) and cost tables",
        None,
        [str(ANALYSIS_ROOT / "analyze_apples_paired.py")],
    ),
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 -m experiments",
        description=(
            "Controlled Kubernetes configuration-drift experiment CLI "
            "(watch-only imperative vs. ArgoCD GitOps on InvenioRDM)."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)
    for name, (help_text, _, _) in COMMANDS.items():
        sub.add_parser(name, help=help_text, add_help=False)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help"):
        build_parser().print_help()
        return 0
    command = args[0]
    if command not in COMMANDS:
        build_parser().error(f"unknown command {command!r} (choose from {', '.join(COMMANDS)})")
    _, cwd, prefix = COMMANDS[command]
    completed = subprocess.run(
        [sys.executable, *prefix, *args[1:]],
        cwd=str(cwd) if cwd is not None else None,
        check=False,
    )
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
