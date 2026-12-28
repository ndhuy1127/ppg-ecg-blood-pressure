"""Finalize one study session without the window (software/session_app/after.py).

    python scripts/finalize_session.py --visit data/raw/SUB001/S001 verify
    python scripts/finalize_session.py --visit data/raw/SUB001/S001 lock
    python scripts/finalize_session.py --visit data/raw/SUB001/S001 ingest
    python scripts/finalize_session.py --visit data/raw/SUB001/S001 backup --to E:/backup
    python scripts/finalize_session.py --visit data/raw/SUB001/S001 status

``ingest`` runs device_session for every recording and MCU session, writes the
session index and the report; each step writes new files only.

When something went wrong or a value was typed wrongly (spec 10.3; NV1 is the code of
who records it, NV2 that of a second person who compared the correction with the paper
form); ``lock``, ``ingest`` and ``backup`` then run again:

    ... interrupted --recording meas1 --reason "mất điện" --by NV1
    ... rebuild [--paper "120/80 66" | --paper no_result | --no-paper-result
                 --inflated yes|no] [--by NV1]
    ... correct --event E03 --set sbp_mmhg=121 --reason "gõ nhầm, phiếu ghi 121"
                 --by NV1 --checked-by NV2
    ... correct --event visit --set pilot=0 --reason "..." --by NV1 --checked-by NV2
    ... correct --hand-edit --reason "..." --by NV1 --checked-by NV2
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
APP_CONFIG = REPO / "configs/session_app/session_app_v2.json"


def correct(args, parser, config):
    if args.hand_edit == (args.event is not None) or args.hand_edit == bool(args.values):
        parser.error("correct needs --event with --set, or --hand-edit alone")
    changes = None
    if not args.hand_edit:
        pairs = [value.partition("=") for value in args.values]
        if not all(sep for _, sep, _ in pairs):
            parser.error("--set takes column=value")
        event = "*" if args.event == "visit" else args.event
        changes = [{"event_id": event, "column": c, "new": v} for c, _, v in pairs]
    return {"cuff_log_sha256": after.correct_cuff_log(
        args.visit, args.reason, args.by, args.checked_by, changes, config)}


def rebuild(args, parser, config):
    paper = after.paper_answer(args.paper) if args.paper else None
    if args.no_paper_result:
        if args.paper or args.inflated is None:
            parser.error("--no-paper-result needs --inflated yes|no and no --paper")
        paper = {"abort": "the app stopped during the attempt; no result on the paper form",
                 "inflated": args.inflated == "yes"}
    return {"cuff_rows": after.rebuild(args.visit, config, paper, args.by)["cuff_rows"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--visit", required=True, type=Path)
    parser.add_argument("--interim-root", type=Path, default=REPO / "data/interim")
    parser.add_argument("step", choices=("verify", "interrupted", "rebuild", "lock", "correct",
                                         "ingest", "backup", "status"))
    parser.add_argument("--to", type=Path, help="Backup destination folder (backup)")
    parser.add_argument("--recording", help="Recording without a manifest (interrupted)")
    parser.add_argument("--event", help="E01, E02... or visit for a value of the whole visit "
                                        "(correct)")
    parser.add_argument("--set", nargs="+", dest="values", metavar="COLUMN=VALUE",
                        help="New values (correct)")
    parser.add_argument("--hand-edit", action="store_true",
                        help="cuff_log.csv was edited by hand: record the differences "
                             "(correct)")
    parser.add_argument("--paper", help='Result on the paper form of the attempt left open: '
                                        '"120/80 66", no_result or device_error (rebuild)')
    parser.add_argument("--no-paper-result", action="store_true",
                        help="The paper form has no result for it (rebuild)")
    parser.add_argument("--inflated", choices=("yes", "no"),
                        help="Whether its cuff inflated (rebuild --no-paper-result)")
    parser.add_argument("--reason", help="Why (interrupted, correct)")
    parser.add_argument("--by", help="Code of who records it")
    parser.add_argument("--checked-by", help="Code of the second person who compared the "
                                             "change with the paper form (correct)")
    args = parser.parse_args()
    config = json.loads(APP_CONFIG.read_text(encoding="utf-8"))
    if args.step == "verify":
        out = {"recordings": after.verify(args.visit),
               "cuff_log": after.reconcile(args.visit, after.read_rows(
                   args.visit / after.CUFF_LOG))}
    elif args.step == "interrupted":
        out = after.declare_interrupted(args.visit, args.recording, args.reason, args.by)
    elif args.step == "rebuild":
        out = rebuild(args, parser, config)
    elif args.step == "correct":
        out = correct(args, parser, config)
    elif args.step == "lock":
        out = {"cuff_log_sha256": after.lock_cuff_log(args.visit)}
    elif args.step == "ingest":
        outs = after.ingest(args.visit, args.interim_root, DEVICE_CONFIG)
        index = after.index(args.visit, outs)
        folder = after.report(args.visit, args.interim_root, outs)
        out = {"ingest": [str(o) for o in outs], "cuffs": len(index["event_ids"]),
               "index_revision": index["revision"], "report": str(folder)}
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
