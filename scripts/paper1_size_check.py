"""Type I error check of paper 1 (SAP paper 1 section 7): the commands of Gate C and
of the decision run, in the order they are used.

``dry-run`` and ``source-pool`` open Aurora-BP signals with the locked signal
configuration, never a blood pressure. ``gate-c`` and ``decision`` simulate from the
files. ``timing`` runs on made-up signals and writes nothing. Every file is new, goes
outside the repository, and its SHA-256 is printed.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import time

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from software._provenance import inside_git_tree  # noqa: E402
from software.data_io.aurora_bp import PROTOCOLS, AuroraBPReader  # noqa: E402
from software.data_io.paper1_guard import (  # noqa: E402
    DATASETS,
    DECISION_PROTOCOL,
    AccessStage,
    clean_head_commit,
    load_external_json,
    load_signal_config,
    resolve_effective_rules,
    verify_gate_b_manifest,
    verify_gate_c_manifest,
    write_canonical_json,
)
from software.evaluation.paper1_simulation import (  # noqa: E402
    Simulation,
    Workers,
    synthetic_sources,
)
from software.evaluation.paper1_size_runs import (  # noqa: E402
    aurora_dry_run,
    build_aurora_source_pool,
    gate_c_report,
    load_source_pool,
    write_decision_level,
)

CONFIG = REPO / "configs/analysis/paper1_analysis_v1.json"


def new_file_outside_git(text: str) -> Path:
    path = Path(os.path.abspath(text))
    if inside_git_tree(path):
        raise argparse.ArgumentTypeError(
            f"{path} is inside a Git repository; these files stay with the data"
        )
    if path.exists():
        raise argparse.ArgumentTypeError(f"{path} exists and is never overwritten")
    return path


def _reader(args: argparse.Namespace, protocol: str) -> AuroraBPReader:
    return AuroraBPReader(
        args.dataset_dir,
        protocol,
        dev_list_path=args.dev_list,
        stage=AccessStage.GATE_B_TO_GATE_C,
        gate_b_manifest_path=args.gate_b_manifest,
        expected_gate_b_manifest_sha256=args.gate_b_sha256,
        signal_config_path=args.signal_config,
        expected_signal_config_sha256=args.signal_config_sha256,
    )


def run_dry_run(args: argparse.Namespace) -> dict:
    return aurora_dry_run(_reader(args, args.protocol), seed=args.seed)


def run_source_pool(args: argparse.Namespace) -> dict:
    return build_aurora_source_pool(_reader(args, DECISION_PROTOCOL["aurora_bp"]))


def run_gate_c(args: argparse.Namespace) -> dict:
    commit = clean_head_commit()
    gate_b = verify_gate_b_manifest(
        args.gate_b_manifest, expected_manifest_sha256=args.gate_b_sha256
    )
    rules = resolve_effective_rules(gate_b, args.dataset)
    _, signal_config = load_signal_config(
        args.signal_config,
        expected_sha256=args.signal_config_sha256,
        dataset=args.dataset,
    )
    pool = load_source_pool(
        args.source_pool,
        rules.config,
        dataset=args.dataset,
        signal_config_sha256=args.signal_config_sha256,
        git_commit=commit,
    )
    dry_run, _ = load_external_json(args.dry_run, "dry run")
    with Workers(args.processes) as workers:
        return gate_c_report(
            rules,
            pool,
            dry_run,
            technical_acceptance=signal_config.technical_acceptance,
            workers=workers,
        )


def run_decision(args: argparse.Namespace) -> None:
    gate_c = verify_gate_c_manifest(
        args.gate_c_manifest,
        expected_manifest_sha256=args.gate_c_sha256,
        expected_gate_b_manifest_sha256=args.gate_b_sha256,
        dataset=args.dataset,
    )
    with Workers(args.processes) as workers:
        level = write_decision_level(
            args.output,
            gate_c=gate_c,
            counts_file_path=args.counts,
            source_pool_path=args.source_pool,
            workers=workers,
        )
    print(f"status {level.status}, reason {level.reason_code}")
    print(f"{args.output}\nSHA-256 {level.sha256}")


def run_timing(args: argparse.Namespace) -> None:
    config = json.loads(CONFIG.read_text("utf-8"))
    size = config["type_one_error"]
    people = Simulation.of_size(
        config, args.dataset, synthetic_sources(args.dataset, 28), args.people
    )
    grid = [[(c, 1.0) for c in (0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0)]] * 2
    boundary = [[(0.5, 1.0), (0.5, 0.5)]] * 2
    with Workers(args.processes) as workers:
        workers.run(people, 0, 0.0, 25 * max(args.processes, 1), boundary, True)
        for name, runs, points, p_values in (
            ("coarse grid of c", size["runs_per_grid_point"], grid, False),
            ("check at the boundaries", size["runs_per_check"], boundary, True),
        ):
            started = time.perf_counter()
            workers.run(people, 1, 0.0, runs, points, p_values)
            seconds = time.perf_counter() - started
            print(
                f"SYNTHETIC {args.dataset}, {args.people} people, one rho, {name}: "
                f"{runs} runs in {seconds:.0f} s on {args.processes} processes"
            )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)

    def command(name, run, text, *paths, output=True):
        sub = commands.add_parser(name, help=text, description=text)
        sub.set_defaults(run=run)
        for flag in paths:
            sub.add_argument(flag, required=True)
        if output:
            sub.add_argument("--output", required=True, type=new_file_outside_git)
        return sub

    locks = ("--gate-b-manifest", "--gate-b-sha256")
    signal = ("--signal-config", "--signal-config-sha256")
    data = ("--dataset-dir", "--dev-list", *locks, *signal)
    dry_run = command(
        "dry-run",
        run_dry_run,
        "Locked pipeline over the people outside the development group; totals only",
        *data,
    )
    dry_run.add_argument("--protocol", choices=PROTOCOLS, required=True)
    dry_run.add_argument("--seed", type=int, default=0, help="synthetic labels")
    command(
        "source-pool",
        run_source_pool,
        "Signal features of the development people (values of single people)",
        *data,
    )
    gate_c = command(
        "gate-c",
        run_gate_c,
        "Check at n_C and 0.6 n_C, power table; posted on OSF at Gate C",
        *locks,
        *signal,
        "--dry-run",
        "--source-pool",
    )
    decision = command(
        "decision",
        run_decision,
        "Check at the real numbers of rows; writes the decision level file",
        "--gate-c-manifest",
        "--gate-c-sha256",
        "--gate-b-sha256",
        "--counts",
        "--source-pool",
    )
    timing = command(
        "timing",
        run_timing,
        "Time one grid point and one check on made-up signals",
        output=False,
    )
    timing.add_argument("--people", type=int, default=501)
    for sub in (gate_c, decision, timing):
        sub.add_argument("--dataset", choices=DATASETS, default="aurora_bp")
        sub.add_argument(
            "--processes", type=int, default=max(1, (os.cpu_count() or 2) // 2)
        )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    payload = args.run(args)
    if payload is not None:
        print(f"{args.output}\nSHA-256 {write_canonical_json(args.output, payload)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
