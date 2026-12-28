"""Gate B of paper 1 (SAP paper 1 section 2): the lock manifest of the SAP and the config.

``check`` says what the working copy still lacks before the lock commit. ``build`` takes
the lock commit on origin/develop, writes the manifest outside Git and prints the values
for the OSF registration. ``verify`` reads a manifest again. No dataset is opened.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import tempfile

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from software._provenance import inside_git_tree  # noqa: E402
from software.data_io.paper1_guard import (  # noqa: E402
    LockManifestError,
    VerifiedGateB,
    build_gate_b_manifest,
    resolve_effective_rules,
    sap_lock_problems,
    verify_gate_b_manifest,
    write_canonical_json,
)
from software.evaluation.paper1_config import check_analysis_config  # noqa: E402

SAP_PATH = "docs/protocol/sap_paper1_v0.md"
CONFIG_PATH = "configs/analysis/paper1_analysis_v1.json"


def new_file_outside_git(text: str) -> Path:
    path = Path(os.path.abspath(text))
    if inside_git_tree(path):
        raise argparse.ArgumentTypeError(
            f"{path} is inside a Git repository; the manifest stays with the data"
        )
    if path.exists():
        raise argparse.ArgumentTypeError(f"{path} exists and is never overwritten")
    return path


def check_manifest(path: Path, sha256: str) -> VerifiedGateB:
    """The manifest, once its files are those of the commit and the config is what the
    code runs with."""
    gate_b = verify_gate_b_manifest(path, expected_manifest_sha256=sha256)
    check_analysis_config(resolve_effective_rules(gate_b, "aurora_bp").config)
    return gate_b


def show(gate_b: VerifiedGateB) -> None:
    print(f"Manifest         {gate_b.manifest_path}")
    print(f"Manifest SHA-256 {gate_b.manifest_sha256}")
    print(f"Lock commit      {gate_b.sap_commit}")
    print(f"SAP SHA-256      {gate_b.sap_sha256}  {gate_b.sap_path}")
    print(f"Config SHA-256   {gate_b.config_sha256}  {gate_b.config_path}")


def run_check(args: argparse.Namespace) -> int:
    problems = sap_lock_problems((REPO / SAP_PATH).read_text(encoding="utf-8"))
    try:
        check_analysis_config(
            json.loads((REPO / CONFIG_PATH).read_text(encoding="utf-8"))
        )
    except LockManifestError as exc:
        problems.append(str(exc))
    for problem in problems:
        print(f"Still open: {problem}")
    if not problems:
        print("The SAP and the config can be locked.")
    return 1 if problems else 0


def run_build(args: argparse.Namespace) -> int:
    manifest = build_gate_b_manifest(
        args.sap_commit,
        sap_path=SAP_PATH,
        config_path=CONFIG_PATH,
        branch=args.branch,
    )
    with tempfile.TemporaryDirectory() as folder:  # nothing is kept unless it passes
        trial = Path(folder) / "gate_b.json"
        check_manifest(trial, write_canonical_json(trial, manifest))
    show(check_manifest(args.output, write_canonical_json(args.output, manifest)))
    return 0


def run_verify(args: argparse.Namespace) -> int:
    show(check_manifest(args.gate_b_manifest, args.gate_b_sha256))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="What is still open before the lock")
    check.set_defaults(run=run_check)
    build = commands.add_parser("build", help="Write the manifest of the lock commit")
    build.set_defaults(run=run_build)
    build.add_argument("--sap-commit", required=True, help="full hash, after the merge")
    build.add_argument("--output", required=True, type=new_file_outside_git)
    build.add_argument("--branch", default="origin/develop")
    verify = commands.add_parser("verify", help="Read a manifest again")
    verify.set_defaults(run=run_verify)
    verify.add_argument("--gate-b-manifest", required=True, type=Path)
    verify.add_argument("--gate-b-sha256", required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    raise SystemExit(main())
