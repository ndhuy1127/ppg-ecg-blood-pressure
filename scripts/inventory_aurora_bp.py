"""Blinded SHA-256 inventory and optional aggregate integrity check for Aurora-BP.

Reads only allowlisted metadata and archive headers (never BP columns,
``pressure_quality``, ``duration``, waveform ``pressure``, ``features.tsv``
rows, or ``participants.tsv`` values; SAP paper 1 section 2). Refuses to
overwrite an existing ``--output`` file.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from software._provenance import strict_json  # noqa: E402
from software.data_io.aurora_bp import (  # noqa: E402
    PROTOCOLS,
    AuroraBPReader,
    inventory_aurora_bp,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Blinded SHA-256 inventory (and optional aggregate waveform integrity "
            "check) for an Aurora-BP dataset directory (SAP paper 1 section 2)."
        )
    )
    parser.add_argument(
        "--dataset-dir",
        required=True,
        help="Path to the encrypted Aurora-BP dataset directory (outside Git).",
    )
    parser.add_argument(
        "--expected-sha256",
        default=None,
        help="Optional JSON file mapping filename -> expected lowercase SHA-256.",
    )
    parser.add_argument(
        "--require-all-zenodo-files",
        action="store_true",
        help="Fail if any of the 8 expected Zenodo files is missing.",
    )
    parser.add_argument(
        "--check-integrity",
        choices=PROTOCOLS,
        default=None,
        help=(
            "Optional protocol for aggregate-only waveform integrity check "
            "(requires --dev-list)."
        ),
    )
    parser.add_argument(
        "--dev-list",
        default=None,
        help="Path to dev-set PID list (used with --check-integrity).",
    )
    parser.add_argument(
        "--expected-dev-list-sha256",
        default=None,
        help="Optional expected SHA-256 of --dev-list.",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="New JSON path to write the blinded report (refuses to overwrite).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.check_integrity and not args.dev_list:
        raise SystemExit("--check-integrity requires --dev-list")

    expected_map = None
    if args.expected_sha256 is not None:
        expected_map = json.loads(
            Path(args.expected_sha256).read_text(encoding="utf-8")
        )
        if not isinstance(expected_map, dict):
            raise SystemExit("--expected-sha256 must point to a JSON object")

    output_path = Path(args.output) if args.output is not None else None
    if output_path is not None and output_path.exists():
        raise SystemExit(f"Refusing to overwrite existing output: {output_path}")

    inventory = inventory_aurora_bp(
        args.dataset_dir,
        expected_sha256=expected_map,
        require_all_zenodo_files=args.require_all_zenodo_files,
    )
    report: dict[str, object] = {
        "schema_version": "aurora-bp-inventory-v1",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "inventory": inventory.to_dict(),
    }

    if args.check_integrity is not None:
        reader = AuroraBPReader(
            args.dataset_dir,
            args.check_integrity,
            dev_list_path=args.dev_list,
            expected_dev_list_sha256=args.expected_dev_list_sha256,
        )
        integrity = reader.check_waveform_integrity()
        report["waveform_integrity"] = integrity.to_dict()

    payload = json.dumps(strict_json(report), indent=2, allow_nan=False) + "\n"
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(payload, encoding="utf-8", newline="\n")
    else:
        sys.stdout.write(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
