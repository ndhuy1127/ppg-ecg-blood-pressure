"""Analyse a sync run with the optical reference (la-sync-v2, plan section 11.9).

Inputs: one logger recording (verified against its manifest) and the sigrok VCD
of the logic analyzer (D0 = GPIO6, D1 = phototransistor at the MAX30101
window). Writes one NEW JSON (refuses to overwrite) with the clock mapping, the
D1 pulse statistics, the frame-to-sample check of every FIFO drain, L per PPG
slot, L_ECG, the per-event offsets and A4. Results on SYNTHETIC data only
verify code.

    python scripts/analyze_la_sync.py --recording runs/sync_fifo/<dir> \
        --vcd <capture.vcd> --output runs/sync_fifo/analysis/<name>.json
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from software.device import la_sync as ls  # noqa: E402
from software.device import session_ingest as si  # noqa: E402
from software.device import sync_analysis as sa  # noqa: E402

CODE = ("scripts/analyze_la_sync.py", "software/device/la_sync.py",
        "software/device/sync_analysis.py", "software/device/session_ingest.py")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--recording", required=True, type=Path)
    parser.add_argument("--vcd", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--session-index", type=int, default=0)
    parser.add_argument("--stabilization-s", type=float, default=sa.STABILIZATION_S)
    parser.add_argument("--d0", default="D0")
    parser.add_argument("--d1", default="D1")
    parser.add_argument("--timebase-model", choices=si.PAIR_MODELS, default=si.ECG300_PAIR,
                        help="time-axis pair of the series (plan section 9; ECG 300 s "
                             "segments chosen 2026-12-07; the line pair for reports "
                             "made before)")
    args = parser.parse_args(argv)
    if args.output.exists():
        parser.error(f"{args.output} exists; choose a new name")
    recording = si.load_recording(args.recording)
    result = ls.analyze(recording, ls.read_vcd(args.vcd), args.session_index,
                        args.stabilization_s, args.d0, args.d1, args.timebase_model)
    result["inputs"] = {
        "recording": str(args.recording),
        "raw_sha256": recording["manifest"]["raw"]["sha256"]
        if "manifest" in recording else None,
        "pc_start_time_utc": recording["manifest"].get("pc_start_time_utc")
        if "manifest" in recording else None,
        "vcd": str(args.vcd), "vcd_sha256": si.sha256_file(args.vcd),
        "session_index": args.session_index, "stabilization_s": args.stabilization_s,
        "timebase_model": args.timebase_model}
    result["code_sha256"] = {name: si.sha256_file(REPO / name) for name in CODE}
    result["created_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with open(args.output, "x", encoding="utf-8", newline="\n") as handle:
        json.dump(sa.round_floats(result, 1), handle, ensure_ascii=False, indent=1)
        handle.write("\n")
    print(json.dumps({"status": result["status"], "reasons": result["reasons"],
                      "verdict": result["verdict"], "output": str(args.output)},
                     ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
