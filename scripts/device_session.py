"""Ingest one logger recording and compute per-cuff features (device-session-v2).

Reads a ``packet-logger-v3`` recording directory (verified against its manifest),
the cuff log of the study session, and ``configs/data/device_session_v2.json``
(default from 2026-11-27: ECG line, PPG segmented-10s time axis; the v1 config
still runs and keeps the line on every channel).
Writes, to a NEW directory outside ``data/raw/``:

- ``session_summary.json``: duration, real rate per channel, packet loss, cuffs,
  markers, hardware flags (docs/data_convention.md 4.5);
- ``timebase.csv``, ``events.csv``, ``cuffs.json``: sample-time fit per chain,
  device events, cuff windows (4.2-4.4);
- ``window_samples.csv``: samples of every stored cuff window with their time;
- ``cuff_features.csv`` / ``cuff_features.json``: one row per cuff for RQ1 (4.6)
  and the full fiducial/PAT/SQI output;
- ``provenance.json``.

``run_interrupted`` (added 2026-12-23) writes a label-only ``cuff_features.csv`` with
the same provenance for a recording without a manifest (the logger was killed or the
computer went down): the labels keep their slots, every feature stays empty.

Raw data are never changed. Results on SYNTHETIC recordings only verify code.
"""

import argparse
import csv
import json
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from software._provenance import text_file_sha256  # noqa: E402
from software.device import features as fe  # noqa: E402
from software.data_io.output_files import read_manifest  # noqa: E402
from software.data_io.packet_receiver import is_participant  # noqa: E402
from software.device import motion as mo  # noqa: E402
from software.device import session_ingest as si  # noqa: E402

FEATURE_COLUMNS = (
    "subject_id", "session_id", "session_start_utc", "recording", "event_id", "phase",
    "status",
    "safety_stop", "led_readjusted", "pilot", "repeat_of_event_id", "repeat_reason",
    "sbp_mmhg", "dbp_mmhg", "window_pre_s", "ppg_color",
    "ppg_rise_time_ms", "ppg_width50_ms", "ppg_amplitude", "ppg_hr_bpm", "ecg_hr_bpm",
    "ecg_rmssd_ms", "pat_ms", "pat_sqi_v2_median_ms", "pat_n_valid", "flags",
    "source_type",
)
# Every local module the feature step imports, with the parent package __init__ files
# Python runs on import (tests/test_rq1_analysis.py checks the list against the import
# graph); their hashes go to provenance.json.
CODE = ("scripts/device_session.py", "software/__init__.py",
        "software/device/__init__.py", "software/feature_extraction/__init__.py",
        "software/signal_processing/__init__.py", "software/data_io/__init__.py",
        "software/device/session_ingest.py", "software/device/features.py",
        "software/device/ecg_anchor_residual.py", "software/device/motion.py",
        "software/device/max30101.py", "software/feature_extraction/week04.py",
        "software/feature_extraction/motion_sqi.py",
        "software/signal_processing/fiducials.py",
        "software/signal_processing/pat_validity.py", "software/data_io/live_monitor.py",
        "software/data_io/packet_receiver.py", "software/data_io/packet_wire.py",
        "software/data_io/command_wire.py", "software/data_io/output_files.py",
        "software/_provenance.py")
CONFIG = "configs/data/device_session_v2.json"
# Flag of every cuff of a recording without a manifest (sqi_specification_v1.md 3.3).
INTERRUPTED_FLAG = "recording:interrupted"


def _git(*args):
    import subprocess

    try:
        return subprocess.check_output(["git", *args], cwd=REPO, text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def _csv(path, columns, rows):
    with open(path, "x", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n",
                                extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: "" if row.get(k) is None else row.get(k) for k in columns})


def _json(path, value):
    with open(path, "x", encoding="utf-8") as handle:
        json.dump(value, handle, indent=2, sort_keys=True, default=float)
        handle.write("\n")


def check_output(output, raw_root=None):
    output = Path(output).resolve()
    raw_root = Path(raw_root or REPO / "data" / "raw").resolve()
    if output == raw_root or raw_root in output.parents:
        raise ValueError("Derived output never goes inside data/raw/")
    if output.exists():
        raise ValueError(f"Output {output} exists; choose a new directory")
    return output


def _log_version(cuff_log, metadata):
    """Participant data need the repeat links of cuff-log-v2 (SAP section 2, decided
    2026-11-27): without them a repeat would count as a slot of its own."""
    version = si.cuff_log_version(cuff_log)
    if version != "cuff-log-v2" and is_participant(metadata):
        raise ValueError(f"{cuff_log}: participant data need cuff-log-v2, got {version}")
    return version


def _provenance(output, cuff_log, config_path, identity, **fields):
    """``provenance.json``: who, from what, with which code. ``subject_id`` and
    ``session_id`` (added 2026-12-23) name the visit of a table without a row."""
    config = json.loads(Path(config_path).read_text(encoding="utf-8"))
    _json(output / "provenance.json", {
        "version": si.VERSION, "features_version": fe.VERSION,
        "config_version": config["version"],
        "timebase_model": si.config_timebase_model(config),
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "subject_id": identity["subject_id"], "session_id": identity["session_id"],
        "raw_sha256": identity["raw_sha256"], "source_type": identity["source_type"],
        "cuff_log_sha256": si.sha256_file(cuff_log),
        "cuff_log_version": si.cuff_log_version(cuff_log),
        "config_sha256": text_file_sha256(config_path),
        "code_sha256": {c: text_file_sha256(REPO / c) for c in CODE},
        # Binds this provenance to the tables it describes (checked by run_rq1_analysis).
        "outputs_sha256": {name: si.sha256_file(output / name)
                           for name in ("cuff_features.csv", "cuff_features.json")},
        "git_commit": _git("rev-parse", "HEAD"),
        "git_dirty": bool(_git("status", "--porcelain")),
        "python": platform.python_version(), **fields})


def run_interrupted(recording_dir, cuff_log, config_path, output, started_utc,
                    raw_root=None):
    """A label-only feature table for the cuffs of a recording without a manifest, or
    with one that a power cut left unreadable (``output_files.read_manifest``; session
    app spec 10.3, decided 2026-12-23). Its signal is not used, but its
    labels keep their slots, since the label of a slot is chosen before any signal
    is looked at (SAP section 2) and a later repeat names one of them. The LED lock
    cannot be checked, so every row also has ``ppg:led_not_locked``.
    ``started_utc``: start of the recording from the session journal."""
    output, recording_dir = check_output(output, raw_root), Path(recording_dir)
    if read_manifest(recording_dir) is not None:
        raise ValueError(f"{recording_dir} has a manifest: ingest it the normal way")
    config = json.loads(Path(config_path).read_text(encoding="utf-8"))
    metadata = json.loads((recording_dir / "session_metadata.json").read_text(
        encoding="utf-8"))
    _log_version(cuff_log, metadata)
    name = recording_dir.resolve().name
    raw = recording_dir / "raw.bin"
    identity = {"subject_id": metadata.get("subject_id"),
                "session_id": metadata.get("session_id"), "recording": name,
                "session_start_utc": started_utc,
                "raw_sha256": si.sha256_file(raw) if raw.is_file() else None,
                "source_type": metadata["source_type"]}
    nothing = {"by_color": {}, "window_pre_s": None,
               "hardware_flags": [INTERRUPTED_FLAG, "ppg:led_not_locked"]}
    rows = [fe.cuff_row(cuff, nothing, identity, config["pat_ppg_color"])
            for cuff in si.read_cuff_log(cuff_log, name)]
    output.mkdir(parents=True)
    _csv(output / "cuff_features.csv", FEATURE_COLUMNS, rows)
    _json(output / "cuff_features.json", [])
    _provenance(output, cuff_log, config_path, identity, recording=str(recording_dir),
                interrupted=True, manifest_sha256=None, session_index=None)
    return rows


def run(recording_dir, cuff_log, config_path, output, session_index=0, raw_root=None):
    output = check_output(output, raw_root)
    config = json.loads(Path(config_path).read_text(encoding="utf-8"))
    timebase_model = si.config_timebase_model(config)
    recording = si.load_recording(recording_dir)
    manifest = recording["manifest"]
    _log_version(cuff_log, recording["metadata"])
    series, timebase, flags = si.session_series(recording, session_index, timebase_model)
    events = si.session_events(recording, session_index)
    name = Path(recording_dir).resolve().name
    session = recording["decode"]["sessions"][session_index]
    cuffs = [c for c in si.read_cuff_log(cuff_log, name)
             if c["device_session_id"] == session["session_id"]]
    windows = si.cuff_windows(cuffs, events, config["window"])
    summary = si.summarize(recording, series, timebase, flags, events, windows,
                           session_index)
    identity = {"subject_id": manifest.get("subject_id"),
                "session_id": manifest.get("session_id"), "recording": name,
                # PC clock at the start of the recording; RQ1 checks that session
                # numbers follow it (added 2026-11-14).
                "session_start_utc": manifest.get("pc_start_time_utc"),
                "raw_sha256": manifest["raw"]["sha256"],
                "source_type": manifest["source_type"],
                "clock_id": recording["metadata"]["clock_id"]}
    if manifest["source_type"] != "SYNTHETIC":
        # L holds only on the setup it was measured on (Packet Schema V0.2 section 7).
        identity["latency_setup_problems"] = fe.latency_setup_problems(
            session, recording["metadata"], config)
    # A10 runs on every packet of the recording (sync test plan 11.2, 11.4).
    fe.annotate_ecg_timing(recording["packets"])
    version = int(session["packet_schema"].rsplit("v0.", 1)[1])
    packets = [p for p in recording["packets"]
               if (p["session_id"], p["version"]) == (session["session_id"], version)
               and p["chain_id"] is not None]
    motion = mo.load_motion_config(config)
    gap = config["signal"]["gap_factor"]
    frames, no_frames = mo.read_frames(recording, session_index, timebase_model, motion)
    bias = mo.rest_bias(frames, windows, events, motion, gap, no_frames)
    summary["gyro_bias"] = bias
    results, rows = [], []
    for cuff in windows:
        result = fe.window_features(cuff, series, packets, session, config, identity)
        moved = mo.window_motion(frames, cuff["t0_us"] - config["window"]["primary_pre_s"] * 1e6,
                                 cuff["t0_us"], bias, motion, gap, no_frames)
        result["motion"] = moved
        if moved["status"] in mo.FLAGS:
            result["hardware_flags"] = sorted({*result["hardware_flags"],
                                               mo.FLAGS[moved["status"]]})
        results.append(result)
        rows.append(fe.cuff_row(cuff, result, identity, config["pat_ppg_color"]))
    if "latency_setup_problems" in identity:
        # Of the recording and of any of its windows.
        summary["latency_setup_problems"] = sorted({
            *identity["latency_setup_problems"],
            *(p for r in results for p in r["hardware_quality"]["latency_setup_problems"])})
    output.mkdir(parents=True)
    _json(output / "session_summary.json", summary)
    _csv(output / "timebase.csv", ("device_session_id", "channel", "chain_id", "n_anchors",
                                   "a_us", "b_us", "fs_hz", "residual_sd_us",
                                   "residual_block_max_us", "anchor_source",
                                   "nominal_rate", "latency_l_us", "model",
                                   "segment_problem", "knots_k", "knot_t_us",
                                   "merged_knots_k", "split_gaps_k"),
         # Knots and their times (JSON lists) rebuild a segmented axis exactly.
         [{**row, **{k: json.dumps(row[k])
                     for k in ("knots_k", "knot_t_us", "merged_knots_k", "split_gaps_k")
                     if row.get(k) is not None}} for row in timebase])
    _csv(output / "events.csv", ("device_session_id", "event_ordinal", "code", "name",
                                 "t_us"), events)
    _json(output / "cuffs.json", windows)
    with open(output / "window_samples.csv", "x", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(("event_id", "channel", "name", "chain_id", "sample_index",
                         "t_us", "value"))
        for cuff, result in zip(windows, results):
            start, end = cuff["stored_window_us"]
            for key, s in series.items():
                if fe.SETUP_FLAG in result["hardware_flags"]:
                    s = si.without_latency(s)   # the axis its features were computed on
                for i in si.window_samples(s, start, end):
                    writer.writerow((cuff["event_id"], key, s.name, int(s.chain[i]),
                                     int(s.index[i]), f"{s.t_us[i]:.3f}", int(s.value[i])))
    _csv(output / "cuff_features.csv", FEATURE_COLUMNS, rows)
    _json(output / "cuff_features.json", results)
    _provenance(output, cuff_log, config_path, identity, recording=str(Path(recording_dir)),
                interrupted=False, session_index=session_index,
                manifest_sha256=si.sha256_file(Path(recording_dir)
                                               / "session_manifest.json"))
    return summary, rows


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--recording", required=True, type=Path)
    parser.add_argument("--cuff-log", required=True, type=Path)
    parser.add_argument("--config", type=Path,
                        default=REPO / CONFIG)
    parser.add_argument("--output", required=True, type=Path, help="New directory")
    parser.add_argument("--session-index", type=int, default=0,
                        help="Position of the device session in decode.json")
    args = parser.parse_args()
    summary, rows = run(args.recording, args.cuff_log, args.config, args.output,
                        args.session_index)
    print(json.dumps({"output": str(args.output), "cuffs": len(rows),
                      "duration_s": summary["duration_s"],
                      "packets_missing_total": summary["packets_missing_total"]},
                     indent=2))


if __name__ == "__main__":
    main()
