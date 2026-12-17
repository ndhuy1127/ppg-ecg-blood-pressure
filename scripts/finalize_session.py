"""Finalize one study session without the window (software/session_app/after.py).

    python scripts/finalize_session.py --visit data/raw/SUB001/S001 verify
    python scripts/finalize_session.py --visit data/raw/SUB001/S001 lock
    python scripts/finalize_session.py --visit data/raw/SUB001/S001 ingest
    python scripts/finalize_session.py --visit data/raw/SUB001/S001 backup --to E:/backup
    python scripts/finalize_session.py --visit data/raw/SUB001/S001 status

``ingest`` runs device_session for every recording and MCU session, writes
session_index.json and the report; each step writes new files only.
"""

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from software.session_app import after  # noqa: E402

DEVICE_CONFIG = REPO / "configs/data/device_session_v2.json"


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--visit", required=True, type=Path)
    parser.add_argument("--interim-root", type=Path, default=REPO / "data/interim")
    parser.add_argument("step", choices=("verify", "lock", "ingest", "backup", "status"))
    parser.add_argument("--to", type=Path, help="Backup destination folder (backup)")
    args = parser.parse_args()
    if args.step == "verify":
        out = {"recordings": after.verify(args.visit),
               "cuff_log": after.reconcile(args.visit, after.read_rows(
                   args.visit / after.CUFF_LOG))}
    elif args.step == "lock":
        out = {"cuff_log_sha256": after.lock_cuff_log(args.visit)}
    elif args.step == "ingest":
        outs = after.ingest(args.visit, args.interim_root, DEVICE_CONFIG)
        index = after.index(args.visit, outs)
        folder = after.report(args.visit, args.interim_root, outs)
        out = {"ingest": [str(o) for o in outs], "cuffs": len(index["event_ids"]),
               "report": str(folder)}
    elif args.step == "backup":
        if args.to is None:
            parser.error("backup needs --to")
        receipt = after.backup(args.visit, args.interim_root, args.to)
        out = {"destination": receipt["destination"], "files": len(receipt["files"]),
               "verified": receipt["verified"]}
    else:
        out = after.status(args.visit, args.interim_root)
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
