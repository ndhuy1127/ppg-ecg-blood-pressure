"""Choose the ECG time axis on the selection run (sync test plan section 9,
"Sửa đổi 2026-12-06").

Looks at the ECG FIFO anchors only: no stimulus response, no offset, no logic
analyzer. Fits the line (reported only), then the candidates in their fixed
order, segmented-300s and segmented-60s-cut, and picks the first whose ECG
chain is valid (no segment problem) with A3 (largest |median residual| over
10 s blocks) <= 0.2 ms. The run is usable for the choice only when the
recording holds one device session (a cold start recorded from the plug) with
one ECG chain, a nominal ECG rate of 512 Hz, accepted anchors spanning at least
``MIN_SPAN_S`` and no gap between consecutive accepted anchors over
``MAX_GAP_S`` (so the warm-up is observed). Writes one NEW JSON (refuses to
overwrite).

    python scripts/select_ecg_timebase.py --recording runs/sync_fifo/<dir> \
        --output runs/sync_fifo/<logs>/select_ecg_timebase_<name>.json
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from software.device import session_ingest as si  # noqa: E402

ECG = "0xE1"
CANDIDATES = (si.ECG300_PAIR, si.ECG60_PAIR)
MIN_SPAN_S = 2400.0
MAX_GAP_S = 10.0
FS_HZ = 512.0
CODE = ("scripts/select_ecg_timebase.py", "software/device/session_ingest.py")


def select(recording):
    """Fits and choice for the one decoded session; see the module docstring."""
    sessions = recording["decode"]["sessions"]
    if len(sessions) != 1:
        return {"usable": False, "reason": f"{len(sessions)} device sessions, need 1",
                "chosen": None, "fits": {}}
    session = sessions[0]
    sid = session["session_id"]
    version = int(session["packet_schema"].rsplit("v0.", 1)[1])
    spec = recording["metadata"]["channels"].get(ECG) or {}
    fs = (spec.get("fs_nominal_mhz") or 0) / 1000
    if fs != FS_HZ:
        raise si.IngestError(f"Nominal ECG rate {fs:g} Hz, the candidates need {FS_HZ:g}")
    chains = {}
    for p in recording["packets"]:
        if ((p["session_id"], p["version"]) == (sid, version) and p["channel_id"] == ECG
                and p["chain_id"] is not None):
            chains.setdefault(p["chain_id"], []).append(p)
    out = {"session_id": sid, "ecg_chains": len(chains), "candidates": CANDIDATES,
           "fits": {}, "chosen": None}
    anchors = sorted(p["t_anchor_us"] for ps in chains.values() for p in ps
                     if p["disposition"] == "accepted")
    out["anchor_span_s"] = (anchors[-1] - anchors[0]) / 1e6 if anchors else 0.0
    out["max_anchor_gap_s"] = (float(max(b - a for a, b in zip(anchors, anchors[1:]))) / 1e6
                               if len(anchors) > 1 else None)
    if len(chains) != 1:
        out["usable"], out["reason"] = False, f"{len(chains)} ECG chains, need 1"
        return out
    if out["anchor_span_s"] < MIN_SPAN_S:
        out["usable"], out["reason"] = False, f"anchors span under {MIN_SPAN_S:g} s"
        return out
    if out["max_anchor_gap_s"] > MAX_GAP_S:
        out["usable"], out["reason"] = False, f"anchor gap over {MAX_GAP_S:g} s"
        return out
    out["usable"], out["reason"] = True, None
    packets = next(iter(chains.values()))
    for model in ("line", *[si.ECG_FIT_BY_PAIR[c] for c in CANDIDATES]):
        fit = si.fit_timebase(packets, fs, model)
        if fit is None:
            out["fits"][model] = {"passed": False, "problem": "no_reliable_anchor"}
            continue
        if fit["anchor_source"] != "fifo_read":
            raise si.IngestError("ECG anchors are not FIFO reads")
        value = fit["residual_block_max_us"]
        problem = fit.get("segment_problem") or ("nominal_rate" if fit["nominal_rate"]
                                                 else None)
        out["fits"][model] = {
            "a3_block_max_us": value, "problem": problem,
            "n_segments": len(fit["knots_k"]) - 1 if fit.get("knots_k") else 1,
            "merged_knots_k": fit.get("merged_knots_k"),
            "split_gaps_k": fit.get("split_gaps_k"),
            "passed": problem is None and value is not None and value <= si.A3_LIMIT_US}
    for pair in CANDIDATES:
        if out["fits"][si.ECG_FIT_BY_PAIR[pair]]["passed"]:
            out["chosen"] = pair
            break
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--recording", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    if args.output.exists():
        parser.error(f"{args.output} exists; choose a new name")
    recording = si.load_recording(args.recording)
    result = select(recording)
    result["inputs"] = {
        "recording": str(args.recording),
        "raw_sha256": recording["manifest"]["raw"]["sha256"]
        if "manifest" in recording else None}
    result["code_sha256"] = {name: si.sha256_file(REPO / name) for name in CODE}
    result["created_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with open(args.output, "x", encoding="utf-8", newline="\n") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=1)
        handle.write("\n")
    print(json.dumps({k: result[k] for k in ("usable", "reason", "chosen", "fits")},
                     ensure_ascii=False, indent=1))
    return 0 if result["usable"] else 1


if __name__ == "__main__":
    sys.exit(main())
