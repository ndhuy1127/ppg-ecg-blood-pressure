"""Unblinding and analysis of paper 1 on Aurora-BP (SAP paper 1 section 2): the
commands after Gate C, and a trial that needs no data.

``count`` opens the labels and writes only how many rows of each person can be scored;
``analyze`` runs once the decision level is on OSF, counts again and stops when that
differs. ``trial`` makes every table and figure from SYNTHETIC people. ``render`` draws
them again from a saved report. Every SHA-256 given is typed from OSF, not copied from
the file; the SHA-256 of every file written is printed.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from software._provenance import inside_git_tree, text_file_sha256  # noqa: E402
from software.data_io.aurora_bp import run_aurora_unblinded_count  # noqa: E402
from software.evaluation.paper1_analysis_runs import (  # noqa: E402
    redraw,
    run_aurora_analysis,
    run_trial,
)

CONFIG = REPO / "configs/analysis/paper1_analysis_v1.json"


def outside_git(text: str) -> Path:
    path = Path(os.path.abspath(text))
    if inside_git_tree(path):
        raise argparse.ArgumentTypeError(
            f"{path} is inside a Git repository; it belongs outside"
        )
    return path


def _progress(line: str) -> None:
    print(line, flush=True)


def _locks(args: argparse.Namespace) -> dict:
    """The arguments that both unblinded phases take."""
    return {
        "dev_list_auscultatory": args.dev_list_auscultatory,
        "dev_list_oscillometric": args.dev_list_oscillometric,
        "gate_c_manifest_path": args.gate_c_manifest,
        "expected_gate_c_manifest_sha256": args.gate_c_sha256,
        "expected_gate_b_manifest_sha256": args.gate_b_sha256,
        "release_record_path": args.release,
        "expected_release_sha256": args.release_sha256,
    }


def run_count(args: argparse.Namespace) -> dict[str, str]:
    counted = run_aurora_unblinded_count(
        args.dataset_dir,
        **_locks(args),
        counts_output_path=args.output,
        audit_log_output_path=args.log,
    )
    return {str(args.output): counted.counts_file_sha256}


def run_analyze(args: argparse.Namespace) -> dict[str, str]:
    return run_aurora_analysis(
        args.dataset_dir,
        **_locks(args),
        counts_file_path=args.counts,
        decision_level_path=args.decision_level,
        expected_decision_level_sha256=args.decision_level_sha256,
        decision_osf_check={
            "checked_by": args.osf_checked_by,
            "checked_on": args.osf_checked_on,
            "osf_sha256": args.osf_sha256,
        },
        audit_log_path=args.log,
        output_dir=args.output_dir,
        rows_output_path=args.rows_output,
        deviations_path=args.deviations,
        log=_progress,
    )


def run_synthetic_trial(args: argparse.Namespace) -> dict[str, str]:
    def git(*command: str) -> str:
        return subprocess.run(
            ["git", *command], cwd=REPO, capture_output=True, text=True, check=True
        ).stdout.strip()

    changed = " with uncommitted changes" if git("status", "--porcelain") else ""
    return run_trial(
        args.output_dir,
        json.loads(CONFIG.read_text("utf-8")),
        people=args.people,
        seed=args.seed,
        git_commit=git("rev-parse", "HEAD") + changed,
        config_sha256=text_file_sha256(CONFIG),
        processes=args.processes,
        log=_progress,
    )


def run_render(args: argparse.Namespace) -> dict[str, str]:
    return redraw(args.report, args.output_dir)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)

    def command(name, run, text, *required):
        sub = commands.add_parser(name, help=text, description=text)
        sub.set_defaults(run=run)
        for flag in required:
            sub.add_argument(flag, required=True)
        return sub

    locks = (
        "--dataset-dir",
        "--dev-list-oscillometric",
        "--dev-list-auscultatory",
        "--gate-c-manifest",
        "--gate-c-sha256",
        "--gate-b-sha256",
        "--release",
        "--release-sha256",
    )
    count = command(
        "count",
        run_count,
        "Phase 1: open the labels and write only the number of scored rows by person",
        *locks,
    )
    count.add_argument("--output", required=True, type=outside_git, help="counts file")
    analyze = command(
        "analyze",
        run_analyze,
        "Phase 2: count again, compare, then the analysis with its tables and figures",
        *locks,
        "--counts",
        "--decision-level",
        "--decision-level-sha256",
        "--osf-checked-by",
        "--osf-checked-on",
        "--osf-sha256",
    )
    analyze.add_argument(
        "--output-dir", required=True, type=outside_git, help="new folder, totals only"
    )
    analyze.add_argument(
        "--rows-output",
        required=True,
        type=outside_git,
        help="new .csv: predictions of single rows with ids; keep it with the data",
    )
    analyze.add_argument(
        "--deviations", help="JSON with the deviations from the SAP written by hand"
    )
    for sub in (count, analyze):
        sub.add_argument(
            "--log", required=True, type=outside_git, help="unblinding log; only grows"
        )
    trial = command(
        "trial", run_synthetic_trial, "The whole analysis on SYNTHETIC people"
    )
    trial.add_argument("--people", type=int, default=520, help="of each protocol")
    trial.add_argument("--seed", type=int, default=0)
    trial.add_argument(
        "--processes", type=int, default=max(1, (os.cpu_count() or 2) // 2)
    )
    render = command(
        "render", run_render, "Draw the tables and figures of a saved report again"
    )
    render.add_argument("--report", required=True, help="a report.json")
    for sub in (trial, render):
        sub.add_argument("--output-dir", required=True, help="new folder")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    for name, sha256 in args.run(args).items():
        print(f"{name}\n  SHA-256 {sha256}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
