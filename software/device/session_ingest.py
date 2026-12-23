"""Ingest of one ``packet-logger-v3`` recording (``device-session-v2``).

Reads the logger output directory, checks it against its own manifest, and
builds per-channel sample times on the MCU clock. Raw data are never changed:
``raw.bin`` and the logger outputs are only read and hashed. The output format is
defined in docs/data_convention.md section 4 (proposal 2026-11-13, pending
review).

Sample time (Packet Schema V0.1 section 5.3), per (device session, version,
channel, chain): a least-squares line ``T_ANCHOR_US = a + b k`` over the packets
whose anchor the logger accepted (``disposition == "accepted"``), with k the
index of the last sample of the packet; then ``t_us(k) = a + b k - L`` with L the
effective latency of the channel from the session metadata. PPG slot j adds
(j - 1) x the LED spacing of ``LED_PW`` in the MAX30101 ``0xD2`` state (schema
section 7). ECG and PPG keep their own sample times on the same MCU clock; nothing
is resampled or shifted to align the channels.

v2 (2026-11-27): the line above is the default model; ``session_series`` can also
fit the models of sync_10min_test_plan.md section 9, and the device-session-v2
config names the pair decided on 2026-11-26 (ECG line, PPG piecewise-linear with
knots every 10 s). A v1 config still gives the line on every channel, so outputs
made with it do not change.
"""

import csv
import hashlib
import json
import re
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np

from software.data_io.live_monitor import slot_colors
from software.data_io.output_files import content_sha256, open_text, stored_name
from software.device.max30101 import SLOT_SPACING_US

VERSION = "device-session-v2"
LOGGER_VERSION = "packet-logger-v3"
TIME_UNIT = "us"
DATA_CHANNELS = ("0xE1", "0xF1", "0xF2", "0xF3", "0xF4")
PPG_KEYS = ("0xF1", "0xF2", "0xF3", "0xF4")
# BMI270: acceleration X, Y, Z, angular rate X, Y, Z (Packet Schema V0.2 section 2). Read
# apart from the channels above, for the motion flag only (software/device/motion.py).
IMU_KEYS = ("0xA1", "0xA2", "0xA3", "0xA4", "0xA5", "0xA6")
EVENT_NAMES = {1: "cuff_t0", 2: "cuff_end", 3: "sync_pulse", 4: "operator_mark"}
STATUS_FLAGS = {0: "afe_fifo_overflow", 1: "mcu_buffer_overflow", 2: "ecg_lead_off",
                3: "afe_error", 6: "ppg_alc_overflow"}
CUFF_COLUMNS = ("recording", "event_id", "phase", "device_session_id",
                "t0_event_ordinal", "phase_mark_event_ordinal",
                "cuff_end_event_ordinal", "sbp_mmhg", "dbp_mmhg", "pulse_rate_bpm",
                "status", "safety_stop", "led_readjusted", "pilot", "note")
# cuff-log-v2 (docs/data_convention.md 4.4, decided 2026-11-27; SAP section 2): the v1
# columns plus the link of a repeat to the attempt it repeats. Repeats only at M0,
# at most 2 per log, for no_result or a motion the operator saw and logged before t0.
CUFF_COLUMNS_V2 = CUFF_COLUMNS + ("repeat_of_event_id", "repeat_reason")
CUFF_LOG_VERSIONS = {CUFF_COLUMNS: "cuff-log-v1", CUFF_COLUMNS_V2: "cuff-log-v2"}
REPEAT_REASONS = ("no_result", "observed_motion")
MAX_REPEATS = 2
SLOTS_PER_PHASE = {"M0": 2, "M1": 1, "M2": 1}
# Session- and subject-level 0/1 columns of the cuff log: one cuff log is one study
# session of one subject, so they must be the same on every row (data_convention 4.4).
LOG_CONSTANT_COLUMNS = ("led_readjusted", "pilot")
CUFF_STATUS = ("valid", "no_result", "device_error")
# Acceptance criterion A3 (hardware/test_reports/sync_10min_test_plan.md section 9):
# the median anchor residual of every 10 s block stays within +/- 0.2 ms. Checked on
# every recording and only flagged; sample times are not changed (added 2026-11-15).
A3_BLOCK_US = 10_000_000
A3_LIMIT_US = 200.0
# Time-axis models (sync_10min_test_plan.md section 9, "Mô hình theo đoạn", decided
# 2026-11-21): one line per chain, or a continuous piecewise-linear function of the
# sample index with knots every 60 s of nominal samples from the first anchor.
# Amended 2026-11-26 (plan section 9, "Sửa đổi 2026-11-26"): the fixed pair "ECG line,
# PPG segmented-10s" for the whole validation series and for study data; the PPG A3
# statistic uses 30 s blocks (the primary analysis window), ECG keeps 10 s blocks.
PAIR_MODEL = "ecg-line-ppg-segmented-10s"
# Amended 2026-12-06 (plan section 9, "Sửa đổi 2026-12-06"): the ECG line fails A3
# over a long cold start, so the ECG axis becomes segmented, chosen in a fixed
# order on a separate cold-start run: 300 s knots, else 60 s knots; both with the
# cut-and-merge rules of the 10 s model and A3 on 10 s blocks. The PPG keeps
# segmented-10s. PAIR_MODEL stays for the reports made before.
ECG300_PAIR = "ecg-segmented-300s-ppg-segmented-10s"
ECG60_PAIR = "ecg-segmented-60s-ppg-segmented-10s"
PAIR_MODELS = (PAIR_MODEL, ECG300_PAIR, ECG60_PAIR)
ECG_FIT_BY_PAIR = {PAIR_MODEL: "line", ECG300_PAIR: "segmented-300s",
                   ECG60_PAIR: "segmented-60s-cut"}
TIMEBASE_MODELS = ("line", "segmented-60s", *PAIR_MODELS)
FIT_MODELS = ("line", "segmented-60s", "segmented-10s", "segmented-300s",
              "segmented-60s-cut")
SEGMENT_S = 60.0
SEGMENT_S_BY_MODEL = {"segmented-60s": 60.0, "segmented-10s": 10.0,
                      "segmented-300s": 300.0, "segmented-60s-cut": 60.0}
# Fit models with the cut-and-merge rules of 2026-11-27 (segmented-60s stays as
# decided on 2026-11-21, without them).
MERGE_MODELS = ("segmented-10s", "segmented-300s", "segmented-60s-cut")
A3_BLOCK_US_BY_MODEL = {"line": A3_BLOCK_US, "segmented-60s": A3_BLOCK_US,
                        "segmented-10s": 30_000_000, "segmented-300s": A3_BLOCK_US,
                        "segmented-60s-cut": A3_BLOCK_US}
# device-session-v2 (2026-11-27): the config names the time-axis model; a v1 config
# has none and keeps the line of every earlier output.
CONFIG_VERSIONS = {"device-session-v1": "line", "device-session-v2": None}
PHASES = ("M0", "M1", "M2")
REQUIRED_FILES = ("raw.bin", "decode.json", "packets.csv", "samples.csv",
                  "session_metadata.json", "logger_config.json")


class IngestError(ValueError):
    """The recording is incomplete, altered or inconsistent; nothing is repaired."""


@dataclass(frozen=True)
class ChannelSeries:
    """Samples of one channel in one device session, ordered by time."""

    key: str
    name: str
    chain: np.ndarray
    index: np.ndarray
    value: np.ndarray
    t_us: np.ndarray  # MCU clock, latency removed when known; NaN without timebase
    fs_nominal_hz: float
    latency_applied: bool
    slot_offset_us: float | None
    # Timebase row of each chain: its L, the source of its anchors, a fit that failed.
    fits: dict = field(default_factory=dict)


def sha256_file(path, chunk=1 << 20, size=None):
    """SHA-256 of a file, or of its first ``size`` bytes."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while block := handle.read(chunk if size is None else min(chunk, size)):
            digest.update(block)
            size = None if size is None else size - len(block)
    return digest.hexdigest()


def _load_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise IngestError(f"Cannot read {Path(path).name}: {exc}") from exc


def verify_recording(directory):
    """Check a recording against its manifest; returns the manifest.

    Refuses a recording without ``session_manifest.json`` (interrupted), another
    logger version, a missing file, and any file whose SHA-256 differs from the
    manifest (raw, outputs and the input copies). The command inbox counts up to where
    the logger stopped reading it (manifests since 2026-12-24)."""
    directory = Path(directory)
    manifest_path = directory / "session_manifest.json"
    if not manifest_path.is_file():
        raise IngestError("No session_manifest.json: the recording is incomplete; "
                          "replay raw.bin first (docs/protocol/packet_logger.md)")
    manifest = _load_json(manifest_path)
    if manifest.get("logger_version") != LOGGER_VERSION:
        raise IngestError(f"Logger version {manifest.get('logger_version')!r} is not "
                          f"{LOGGER_VERSION}")
    hashes = manifest.get("outputs_sha256")
    if not isinstance(hashes, dict):
        raise IngestError("Manifest has no outputs_sha256")
    for name in REQUIRED_FILES:
        if name not in hashes:
            raise IngestError(f"Manifest does not hash {name}")
    stored = manifest.get("compressed_outputs") or {}
    commands = manifest.get("commands") or {}
    sizes = {commands.get("inbox"): commands.get("inbox_bytes")}
    for name, expected in sorted(hashes.items()):
        # A compressed output is hashed on its content (output_files.py).
        path = directory / stored_name(name, stored)
        if not path.is_file():
            raise IngestError(f"Missing file {path.name}")
        if (content_sha256(path) if name in stored
                else sha256_file(path, size=sizes.get(name))) != expected:
            raise IngestError(f"SHA-256 of {name} differs from the manifest")
    if manifest["raw"]["sha256"] != hashes["raw.bin"] or (
            directory / "raw.bin").stat().st_size != manifest["raw"]["bytes"]:
        raise IngestError("raw.bin does not match the manifest raw entry")
    if manifest["inputs_sha256"]["session_metadata"] != hashes["session_metadata.json"]:
        raise IngestError("Session metadata copy differs from the hashed input")
    return manifest


def _read_packets(directory, stored=None):
    rows = []
    with open_text(directory, "packets.csv", stored) as handle:
        for row in csv.DictReader(handle):
            for name in ("session_id", "version", "seq_ext", "t_anchor_us",
                         "fs_nominal_mhz", "sample_count", "status"):
                row[name] = int(row[name])
            for name in ("sample_index_ext", "chain_id"):
                row[name] = int(row[name]) if row[name] != "" else None
            rows.append(row)
    return rows


def _read_samples(directory, stored=None):
    """{(session, version, channel): (chain, index, value)} as int64 arrays."""
    columns = {}
    with open_text(directory, "samples.csv", stored) as handle:
        reader = csv.reader(handle)
        header = next(reader)
        if header != ["session_id", "channel_id", "chain_id", "seq_ext",
                      "sample_index_ext", "value", "version"]:
            raise IngestError("Unexpected samples.csv columns")
        for session, channel, chain, _, index, value, version in reader:
            key = (int(session), int(version), channel)
            columns.setdefault(key, ([], [], []))
            parts = columns[key]
            parts[0].append(int(chain))
            parts[1].append(int(index))
            parts[2].append(int(value))
    return {key: tuple(np.asarray(part, dtype=np.int64) for part in parts)
            for key, parts in columns.items()}


def load_recording(directory):
    """Verified recording: manifest, metadata, decode, packets and samples.

    Also checks the outputs against each other: one decoded packet per
    ``packets.csv`` row, and per channel the accepted samples of ``decode.json``
    equal the rows of ``samples.csv``."""
    directory = Path(directory)
    manifest = verify_recording(directory)
    metadata = _load_json(directory / "session_metadata.json")
    decode = _load_json(directory / "decode.json")
    stored = manifest.get("compressed_outputs") or {}
    packets = _read_packets(directory, stored)
    samples = _read_samples(directory, stored)
    if decode["decode"]["packets_decoded"] != len(packets):
        raise IngestError("packets.csv rows differ from packets_decoded")
    for session in decode["sessions"]:
        version = int(session["packet_schema"].rsplit("v0.", 1)[1])
        for key, summary in session["channels"].items():
            if "samples_accepted" not in summary:
                continue
            got = samples.get((session["session_id"], version, key))
            if (0 if got is None else len(got[0])) != summary["samples_accepted"]:
                raise IngestError(f"samples.csv rows of {key} differ from decode.json")
    return {"directory": directory, "manifest": manifest, "metadata": metadata,
            "decode": decode, "packets": packets, "samples": samples}


def _a3_block_max(anchor, residuals, block_us=A3_BLOCK_US):
    """Largest |median residual| over blocks of anchor time (A3; 10 s unless
    stated); the last block joins the one before when it spans under half a
    block."""
    start = anchor.min()
    block = np.floor((anchor - start) / block_us)
    last = block.max()
    if last > 0 and anchor.max() - (start + last * block_us) < block_us / 2:
        block[block == last] = last - 1
    return float(max(abs(np.median(residuals[block == j])) for j in np.unique(block)))


def chain_model(timebase_model, channel):
    """Fit model of one channel under a series-level ``timebase_model``: a pair
    gives segmented-10s to the PPG slots, its ECG model (``ECG_FIT_BY_PAIR``) to
    the ECG and the line to every other channel."""
    if timebase_model not in TIMEBASE_MODELS:
        raise ValueError(f"Unknown time-axis model {timebase_model!r}")
    if timebase_model in PAIR_MODELS:
        if channel in PPG_KEYS:
            return "segmented-10s"
        return ECG_FIT_BY_PAIR[timebase_model] if channel == "0xE1" else "line"
    return timebase_model


def config_timebase_model(config):
    """Time-axis model named by a device-session config (``CONFIG_VERSIONS``)."""
    version = config.get("version")
    if version not in CONFIG_VERSIONS:
        raise ValueError(f"Config version must be one of {sorted(CONFIG_VERSIONS)}")
    model = CONFIG_VERSIONS[version] or config.get("timebase_model")
    if model not in TIMEBASE_MODELS:
        raise ValueError(f"{version} needs timebase_model in {TIMEBASE_MODELS}")
    if CONFIG_VERSIONS[version] and config.get("timebase_model") not in (None, model):
        raise ValueError(f"{version} always uses the {model} time axis")
    return model


def fit_timebase(packets, fs_nominal_hz, model="line"):
    """Time axis ``T_ANCHOR_US = f(k)`` over anchor-checked packets of one chain.

    ECG packets with STATUS bit 8 (SAMP edges) and FIFO-read anchors have an
    unknown offset between them, so only one source is used: SAMP when present.
    Returns a dict with a, b (us per sample) of one line, fs_hz, n_anchors,
    residual_sd_us, residual_block_max_us (largest |median residual| over 10 s
    blocks of anchor time, the statistic of A3; a last block spanning under half a
    block joins the one before, so a few trailing anchors do not carry their own
    jitter; None with fewer than three anchors), anchor_source and model; with
    fewer than two anchors b is the nominal period and the fit is flagged; with
    none, None.

    ``model`` "segmented-60s" (plan section 9) adds knots_k and knot_t_us of a
    continuous piecewise-linear fit and puts its residuals in residual_sd_us and
    residual_block_max_us; a, b stay those of the line (the overall rate, A2) and
    the line's A3 statistic is kept as line_residual_block_max_us. When the
    segmented fit breaks a rule (segment_problem), knots and residuals are None
    and the time axis falls back to the line, flagged.

    ``model`` "segmented-10s" (plan section 9, amended 2026-11-26) is the same
    fit with knots every 10 s; its residual_block_max_us uses 30 s blocks (A3 of
    the PPG from that date), and it also reports residual_block10_max_us (10 s
    blocks), line_residual_block_max_us (line, 10 s blocks) and
    segmented60_residual_block_max_us (60 s segments, 30 s blocks).

    ``model`` "segmented-300s" and "segmented-60s-cut" (ECG, plan section 9,
    amended 2026-12-06) are the same fit with knots every 300 s or 60 s, the
    cut-and-merge rules of the 10 s model, and A3 on 10 s blocks."""
    if model not in FIT_MODELS:
        raise ValueError(f"Unknown time-axis model {model!r}")
    reliable = [p for p in packets if p["disposition"] == "accepted"]
    samp = [p for p in reliable if p["channel_id"] == "0xE1" and p["status"] >> 8 & 1]
    source = "samp" if samp else "fifo_read"
    use = samp or [p for p in reliable if not (p["status"] >> 8 & 1)]
    if not use:
        return None
    k = np.array([p["sample_index_ext"] + p["sample_count"] - 1 for p in use], float)
    anchor = np.array([p["t_anchor_us"] for p in use], float)
    if len(use) == 1 or np.ptp(k) == 0:
        b = 1e6 / fs_nominal_hz
        a = float(anchor[0] - b * k[0])
        residual, block_max, nominal = None, None, True
    else:
        b, a = np.polyfit(k - k[0], anchor, 1)
        a = float(a - b * k[0])
        residuals = anchor - (a + b * k)
        residual = float(np.std(residuals, ddof=2)) if len(use) > 2 else None
        block_max = _a3_block_max(anchor, residuals) if len(use) > 2 else None
        nominal = False
    fit = {"a_us": float(a), "b_us": float(b), "fs_hz": 1e6 / float(b),
           "n_anchors": len(use), "residual_sd_us": residual,
           "residual_block_max_us": block_max,
           "anchor_source": source, "nominal_rate": nominal, "model": model}
    if model in SEGMENT_S_BY_MODEL:
        fit["line_residual_block_max_us"] = block_max
        # Cutting and merging (rule of 2026-11-27) applies to MERGE_MODELS;
        # segmented-60s stays as decided on 2026-11-21.
        merge = model in MERGE_MODELS
        fit.update(_fit_segmented(k, anchor, fs_nominal_hz, a, b, nominal,
                                  SEGMENT_S_BY_MODEL[model], A3_BLOCK_US_BY_MODEL[model],
                                  merge))
    if model == "segmented-10s":
        fit["residual_block10_max_us"] = _fit_segmented(
            k, anchor, fs_nominal_hz, a, b, nominal, 10.0, A3_BLOCK_US,
            True)["residual_block_max_us"]
        # The 60 s comparator is the segmented-60s model as decided (no merging),
        # scored on the same 30 s blocks; None with its reason when it is invalid.
        seg60 = _fit_segmented(k, anchor, fs_nominal_hz, a, b, nominal, 60.0,
                               A3_BLOCK_US_BY_MODEL[model], False)
        fit["segmented60_residual_block_max_us"] = seg60["residual_block_max_us"]
        fit["segmented60_problem"] = seg60["segment_problem"]
    return fit


def shared_ppg_packets(by_chain, chain_id):
    """Packets of every PPG slot in one chain, one per FIFO read, for the one PPG
    time axis of the pair model (sync test plan section 9: the slots share one
    axis plus the slot spacing). The slots of a read share FIRST_SAMPLE_INDEX and
    T_ANCHOR_US, but the transport can drop a packet of one slot only, so each
    slot alone would give the slots different knots. An accepted packet wins
    over an unreliable one of the same read. Returns None when the slots' chains
    with this id do not overlap in sample index (then each slot keeps its own
    packets, flagged). Ranges may differ at their ends (a slot lost its last or
    first packets) but must overlap."""
    groups = [by_chain.get((key, chain_id), []) for key in PPG_KEYS]
    ranges = [(min(p["sample_index_ext"] for p in g), max(p["sample_index_ext"] for p in g))
              for g in groups if g]
    if ranges and max(lo for lo, _ in ranges) > min(hi for _, hi in ranges):
        return None
    reads = {}
    for g in groups:
        for p in g:
            key = (p["sample_index_ext"], p["sample_count"])
            if key not in reads or (reads[key]["disposition"] != "accepted"
                                    and p["disposition"] == "accepted"):
                reads[key] = p
    return [reads[key] for key in sorted(reads)]


def segment_knots(k_first, k_last, fs_nominal_hz, segment_s=SEGMENT_S):
    """Knots of the segmented model: k_first, then every round(segment_s x
    fs_nominal) samples while below k_last, then k_last; a last segment under half
    a segment joins the one before (its knot is dropped)."""
    step = int(round(segment_s * fs_nominal_hz))
    knots = [float(k_first)]
    while knots[-1] + step < k_last:
        knots.append(knots[-1] + step)
    knots.append(float(k_last))
    if len(knots) > 2 and knots[-1] - knots[-2] < step / 2:
        del knots[-2]
    return np.array(knots)


# Merged segments (rule decided 2026-11-27, sync test plan section 9): at most two
# nominal segments long, and no stretch without an anchor longer than one nominal
# segment plus two 8-sample packets. Limits set before any validation run; they
# bound the unsupported interval, they are not measured accuracy bounds.
MERGE_MAX_SEGMENTS = 2
MERGE_GAP_TOLERANCE = 16


def _segment_ok(inside, lo, hi, step, k_all=None):
    """Anchor rule of one segment [lo, hi]. A segment up to 1.5 nominal segments
    long (every unmerged one) needs >= 3 anchors spanning >= half of it. A longer
    one exists only after merging: it needs >= 3 anchors, a length <=
    MERGE_MAX_SEGMENTS nominal segments and no anchor gap longer than one nominal
    segment plus MERGE_GAP_TOLERANCE. The gaps run to the nearest anchors outside
    the segment (``k_all``), so one long gap split by a knot is still one gap; at
    the ends of the chain they run to the segment edge."""
    if len(inside) < 3:
        return False
    if step is None or hi - lo <= 1.5 * step:
        return np.ptp(inside) >= (hi - lo) / 2
    if hi - lo > MERGE_MAX_SEGMENTS * step:
        return False
    before = k_all[k_all < inside.min()] if k_all is not None else np.array([])
    after = k_all[k_all > inside.max()] if k_all is not None else np.array([])
    start = before.max() if len(before) else lo
    end = after.min() if len(after) else hi
    stretch = np.diff(np.concatenate(([start], np.sort(inside), [end])))
    return stretch.max() <= step + MERGE_GAP_TOLERANCE


def _first_sparse_segment(k, knots, step=None):
    """Index of the first segment that breaks the anchor rule, or None. Without
    ``step`` (segmented-60s) every segment uses the half-span rule."""
    j = np.clip(np.searchsorted(knots, k, side="right") - 1, 0, len(knots) - 2)
    for s in range(len(knots) - 1):
        if not _segment_ok(k[j == s], knots[s], knots[s + 1], step, k):
            return s
    return None


def merge_sparse_segments(k, knots, step):
    """Rule decided 2026-11-27 (sync test plan section 9). While a segment breaks
    the anchor rule, join the first such segment to a neighbour: of the joins that
    give a segment passing ``_segment_ok`` (length and anchor-free stretch
    bounded), take the shorter, the right one on a tie. Stop when every segment
    passes, or when no join qualifies (the chain then falls back to the line,
    flagged). An anchor gap usually has no samples (packets lost before the
    logger opened the port, or later); packets with an unreliable anchor keep
    their samples and get times from the merged segment. Returns (knots, dropped
    knots)."""
    knots, dropped = [float(x) for x in knots], []
    while len(knots) > 2:
        arr = np.asarray(knots)
        s = _first_sparse_segment(k, arr, step)
        if s is None:
            break
        options = []
        for drop, side in ((s + 1, 0), (s, 1)):
            if not 1 <= drop <= len(knots) - 2:
                continue
            new = np.delete(arr, drop)
            m = drop - 1  # index of the merged segment in ``new``
            inside = k[(k >= new[m]) & ((k < new[m + 1]) | (m + 2 == len(new)))]
            if _segment_ok(inside, new[m], new[m + 1], step, k):
                options.append((new[m + 1] - new[m], side, drop))
        if not options:
            break
        _, _, drop = min(options)
        dropped.append(knots.pop(drop))
    return np.asarray(knots), dropped


def _ls_piecewise(k, y, knots):
    """Least squares of a continuous piecewise-linear function of k on ``knots``
    (hat basis): (values at the knots, residuals)."""
    j = np.clip(np.searchsorted(knots, k, side="right") - 1, 0, len(knots) - 2)
    w = (k - knots[j]) / (knots[j + 1] - knots[j])
    n = len(knots)
    gram, rhs = np.zeros((n, n)), np.zeros(n)
    for col_a, wa in ((j, 1 - w), (j + 1, w)):
        np.add.at(rhs, col_a, wa * y)
        for col_b, wb in ((j, 1 - w), (j + 1, w)):
            np.add.at(gram, (col_a, col_b), wa * wb)
    coef = np.linalg.solve(gram, rhs)
    return coef, y - (coef[j] * (1 - w) + coef[j + 1] * w)


def _fit_segmented(k, anchor, fs_nominal_hz, a, b, nominal, segment_s=SEGMENT_S,
                   block_us=A3_BLOCK_US, merge_sparse=False):
    """Least squares of a continuous piecewise-linear function of k (hat basis on
    the knots), fitted to the residuals of the line for numerical range. Rules:
    every segment holds at least 3 anchors spanning at least half of it, and
    every segment slope is positive; otherwise segment_problem is set.

    With ``merge_sparse`` (segmented-10s; rules decided 2026-11-27, sync test plan
    section 9) the anchors are first cut into pieces at every anchor gap longer
    than one nominal segment plus MERGE_GAP_TOLERANCE: the gap after the backlog
    packets lasts as long as the MCU ran before the logger opened the port (2 to
    90 s on the bench). Each piece gets its own knots from its first anchor and
    its own fit, with sparse segments merged (``merge_sparse_segments``); a piece
    under 3 anchors invalidates the chain. Consecutive pieces are joined by the
    straight piece across their gap, which holds no sample, so the axis stays one
    increasing function. Dropped knots and the gaps cut are reported."""
    empty = {"knots_k": None, "knot_t_us": None, "residual_sd_us": None,
             "residual_block_max_us": None}
    if nominal or len(k) < 3:
        return {**empty, "segment_problem": "too_few_anchors"}
    order = np.argsort(k, kind="stable")
    k, anchor = k[order], anchor[order]
    y = anchor - (a + b * k)
    step = int(round(segment_s * fs_nominal_hz)) if merge_sparse else None
    cuts = (np.flatnonzero(np.diff(k) > step + MERGE_GAP_TOLERANCE) + 1
            if merge_sparse else np.array([], int))
    if merge_sparse:
        empty["merged_knots_k"] = []
        empty["split_gaps_k"] = [[float(k[c - 1]), float(k[c])] for c in cuts]
    knots_all, values, residuals, dropped = [], [], [], []
    for part in np.split(np.arange(len(k)), cuts):
        kp, yp = k[part], y[part]
        if len(kp) < 3 or np.ptp(kp) == 0:
            return {**empty, "segment_problem": "piece with under 3 anchors"}
        knots = segment_knots(kp.min(), kp.max(), fs_nominal_hz, segment_s)
        if merge_sparse:
            knots, gone = merge_sparse_segments(kp, knots, step)
            dropped += gone
        s = _first_sparse_segment(kp, knots, step)
        if s is not None:
            why = " (no admissible merge)" if merge_sparse else ""
            return {**empty, "segment_problem": f"segment {s} sparse{why}"}
        coef, res = _ls_piecewise(kp, yp, knots)
        knots_all += knots.tolist()
        values += (a + b * knots + coef).tolist()
        residuals.append(res)
    knots, knot_t = np.array(knots_all), np.array(values)
    if np.any(np.diff(knot_t) <= 0):
        return {**empty, "segment_problem": "non_positive_slope"}
    residuals = np.concatenate(residuals)
    n = len(knots)
    out = {"knots_k": knots.tolist(), "knot_t_us": knot_t.tolist(),
           "residual_sd_us": float(np.std(residuals, ddof=n)) if len(k) > n else None,
           "residual_block_max_us": _a3_block_max(anchor, residuals, block_us),
           "segment_problem": None}
    if merge_sparse:
        out["merged_knots_k"] = dropped
        out["split_gaps_k"] = empty["split_gaps_k"]
    return out


def timebase_at(fit, k):
    """Anchor time (us) of sample index ``k`` on a fit of ``fit_timebase``: the
    segmented function when it has knots (end segments extended), else the line."""
    k = np.asarray(k, float)
    if not fit.get("knots_k"):
        return fit["a_us"] + fit["b_us"] * k
    knots, values = np.asarray(fit["knots_k"]), np.asarray(fit["knot_t_us"])
    j = np.clip(np.searchsorted(knots, k, side="right") - 1, 0, len(knots) - 2)
    slope = (values[j + 1] - values[j]) / (knots[j + 1] - knots[j])
    return values[j] + slope * (k - knots[j])


def timebase_index_at(fit, t_us):
    """Inverse of ``timebase_at``: the (fractional) sample index at time ``t_us``."""
    t_us = np.asarray(t_us, float)
    if not fit.get("knots_k"):
        return (t_us - fit["a_us"]) / fit["b_us"]
    knots, values = np.asarray(fit["knots_k"]), np.asarray(fit["knot_t_us"])
    j = np.clip(np.searchsorted(values, t_us, side="right") - 1, 0, len(knots) - 2)
    slope = (knots[j + 1] - knots[j]) / (values[j + 1] - values[j])
    return knots[j] + slope * (t_us - values[j])


def states_in_effect(session, afe, start_us, end_us):
    """The ``0xD2`` states of one AFE behind the samples of [start_us, end_us): the last
    one that began at or before the start (None when none had), then every one that began
    inside. A later state says nothing about these samples."""
    states = sorted((session.get("afe_config") or {}).get(afe) or [],
                    key=lambda s: (s["t_anchor_us"], s["first_seq"]))
    before = [s for s in states if s["t_anchor_us"] <= start_us]
    return [before[-1] if before else None,
            *(s for s in states if start_us < s["t_anchor_us"] < end_us)]


def _led_state(session):
    """(LED_PW code, slot colours, problem) of the configured MAX30101 states of the
    session. The two are judged apart (2026-12-23): None for a pulse width that changed,
    {} for an order of the colours that changed, since a new pulse width leaves the
    colour of every slot as it was."""
    states = [s for s in ((session.get("afe_config") or {}).get("MAX30101") or [])
              if s["source"] == "chip" and s["configured"]]
    if not states:
        return None, {}, "no_max30101_state"
    widths = {int(s["registers"]["0x0A"], 16) & 3 for s in states}
    colors = {tuple(sorted(slot_colors(s["registers"]).items())) for s in states}
    changed = len(widths) != 1 or len(colors) != 1
    width = widths.pop() if len(widths) == 1 else None
    channels = {f"0x{c:02X}": n for c, n in colors.pop()} if len(colors) == 1 else {}
    return width, channels, "max30101_state_changed" if changed else None


def session_series(recording, session_index=0, timebase_model="line",
                   keys=DATA_CHANNELS):
    """Per channel of ``keys`` a ``ChannelSeries`` of one decoded session (by position in
    ``decode.json``), plus the timebase table and flags. ``timebase_model`` is one
    of ``TIMEBASE_MODELS`` (plan section 9): "line" by default (device-session-v1);
    ``PAIR_MODEL`` (ECG line, PPG segmented-10s) is the model decided 2026-11-26
    for the validation series and study data (device-session-v2). Each timebase
    row carries the fit model of its channel in ``model``."""
    chain_model(timebase_model, "0xE1")  # rejects an unknown model before any work
    decode, metadata = recording["decode"], recording["metadata"]
    session = decode["sessions"][session_index]
    sid = session["session_id"]
    version = int(session["packet_schema"].rsplit("v0.", 1)[1])
    width, colors, led_problem = _led_state(session)
    flags = [led_problem] if led_problem else []
    by_chain = {}
    for p in recording["packets"]:
        if (p["session_id"], p["version"]) == (sid, version) and p["chain_id"] is not None:
            by_chain.setdefault((p["channel_id"], p["chain_id"]), []).append(p)
    series, timebase = {}, []
    for key in keys:
        if (sid, version, key) not in recording["samples"]:
            continue
        chain, index, value = recording["samples"][(sid, version, key)]
        spec = metadata["channels"].get(key) or {}
        fs_nominal = spec.get("fs_nominal_mhz") / 1000 if spec.get(
            "fs_nominal_mhz") else None
        if fs_nominal is None:
            raise IngestError(f"No nominal rate for {key} in the session metadata")
        t_us = np.full(len(index), np.nan)
        known, fits = True, {}
        for chain_id in np.unique(chain):
            model = chain_model(timebase_model, key)
            packets = by_chain.get((key, int(chain_id)), [])
            if model == "segmented-10s":
                shared = shared_ppg_packets(by_chain, int(chain_id))
                if shared is None:
                    flags.append(f"{key}:chain{int(chain_id)}:ppg_axis_not_shared")
                else:
                    packets = shared
            fit = fit_timebase(packets, fs_nominal, model)
            row = {"device_session_id": sid, "channel": key, "chain_id": int(chain_id),
                   **(fit or {"n_anchors": 0})}
            # SAMP anchors have their own latency (Packet Schema V0.2 section 8).
            samp = fit is not None and fit["anchor_source"] == "samp"
            latency = spec.get("latency_samp_l_us" if samp else "latency_l_us")
            known = known and latency is not None
            row["latency_l_us"] = latency
            timebase.append(row)
            fits[int(chain_id)] = row
            if fit is None:
                flags.append(f"{key}:chain{int(chain_id)}:no_reliable_anchor")
                continue
            if fit["nominal_rate"]:
                flags.append(f"{key}:chain{int(chain_id)}:single_anchor_nominal_rate")
            if fit.get("merged_knots_k"):
                # Not an error: sparse 10 s segments joined across an anchor gap.
                flags.append(f"{key}:chain{int(chain_id)}:segments_merged")
            if fit.get("split_gaps_k"):
                # Not an error: separate fits on both sides of a long anchor gap.
                flags.append(f"{key}:chain{int(chain_id)}:timebase_split")
            if fit.get("segment_problem"):
                flags.append(f"{key}:chain{int(chain_id)}:segmented_fit_invalid")
            elif (fit["residual_block_max_us"] is not None
                  and fit["residual_block_max_us"] > A3_LIMIT_US):
                flags.append(f"{key}:chain{int(chain_id)}:timebase_residual_above_a3")
            mask = chain == chain_id
            t_us[mask] = timebase_at(fit, index[mask]) - (latency or 0)
        offset = None
        if key in PPG_KEYS:
            slot = PPG_KEYS.index(key)
            if width is not None:
                offset = slot * SLOT_SPACING_US[width]
                t_us = t_us + offset
            else:
                flags.append(f"{key}:slot_offset_unknown")
        if not known:
            flags.append(f"{key}:latency_unknown")
        order = np.argsort(t_us, kind="stable")
        name = colors.get(key, "ecg" if key == "0xE1" else key)
        series[key] = ChannelSeries(key, name, chain[order], index[order], value[order],
                                    t_us[order], fs_nominal, known, offset, fits)
    return series, timebase, sorted(set(flags))


def without_latency(series):
    """The channel with the L of each chain put back (``latency_applied`` False): the
    axis of a window whose setup is not the one L was measured on, where the L of the
    metadata, if too large, would let samples from after t0 in (2026-12-23)."""
    back = np.zeros(len(series.t_us))
    for chain, fit in series.fits.items():
        back[series.chain == chain] = fit["latency_l_us"] or 0
    t_us = series.t_us + back
    order = np.argsort(t_us, kind="stable")
    return replace(series, chain=series.chain[order], index=series.index[order],
                   value=series.value[order], t_us=t_us[order], latency_applied=False,
                   fits={c: {**fit, "latency_l_us": None}
                         for c, fit in series.fits.items()})


def session_events(recording, session_index=0):
    """Events of one session: ordinal, code, name and MCU time (us)."""
    session = recording["decode"]["sessions"][session_index]
    return [{"device_session_id": session["session_id"],
             "event_ordinal": e["event_ordinal"], "code": e["data"][0],
             "name": EVENT_NAMES.get(e["data"][0], "unknown"),
             "t_us": e["t_anchor_us"]} for e in session["events"]]


def _number(text, name, row):
    try:
        value = float(text)
    except ValueError as exc:
        raise IngestError(f"cuff_log row {row}: {name} is not a number") from exc
    if not np.isfinite(value):
        raise IngestError(f"cuff_log row {row}: {name} is not finite")
    return value


def cuff_log_version(path):
    """``cuff-log-v1`` or ``cuff-log-v2`` from the header; any other header is an
    error."""
    with open(path, newline="", encoding="utf-8") as handle:
        header = tuple(next(csv.reader(handle), ()))
    if header not in CUFF_LOG_VERSIONS:
        raise IngestError(f"cuff_log columns must be {CUFF_COLUMNS} (v1) or "
                          f"{CUFF_COLUMNS_V2} (v2)")
    return CUFF_LOG_VERSIONS[header]


def _check_repeats(rows):
    """cuff-log-v2 repeat links over the whole log, every recording (SAP section 2,
    decided 2026-11-27). Rows are in the order of the attempts. A repeat names the
    attempt just before it at the same slot: an earlier M0 row of the log that no
    other repeat names. The motion itself (logged before t0) is in the session
    journal of the session app, which this function does not see."""
    position, children, repeats = {}, {}, 0
    originals = dict.fromkeys(PHASES, 0)
    for n, row in enumerate(rows, start=2):
        parent, reason = row["repeat_of_event_id"], row["repeat_reason"]
        if not parent:
            # The schedule has M0 x2, M1, M2 (protocol 6.4): an unlinked repeat
            # would otherwise become a slot of its own.
            originals[row["phase"]] += 1
            if originals[row["phase"]] > SLOTS_PER_PHASE[row["phase"]]:
                raise IngestError(f"cuff_log row {n}: more than "
                                  f"{SLOTS_PER_PHASE[row['phase']]} scheduled "
                                  f"{row['phase']} attempts; a repeat needs "
                                  "repeat_of_event_id")
        if (parent == "") != (reason == ""):
            raise IngestError(f"cuff_log row {n}: repeat_of_event_id and repeat_reason "
                              "are both empty or both set")
        if parent:
            repeats += 1
            if reason not in REPEAT_REASONS:
                raise IngestError(f"cuff_log row {n}: repeat_reason {REPEAT_REASONS}")
            if row["phase"] != "M0":
                raise IngestError(f"cuff_log row {n}: repeats only at M0 (SAP section 2)")
            if parent not in position:
                raise IngestError(f"cuff_log row {n}: repeat_of_event_id {parent!r} is "
                                  "not an earlier row of this log")
            first = rows[position[parent]]
            if first["phase"] != "M0" or first["status"] == "device_error":
                raise IngestError(f"cuff_log row {n}: {parent} is not an M0 attempt that "
                                  "may be repeated")
            if reason == "no_result" and first["status"] != "no_result":
                raise IngestError(f"cuff_log row {n}: reason no_result but {parent} "
                                  f"has status {first['status']}")
            if parent in children:
                raise IngestError(f"cuff_log row {n}: {parent} is already repeated by "
                                  f"{children[parent]}")
            # Same recording and MCU session: the event ordinals give the real order.
            same = all(first[k] == row[k] for k in ("recording", "device_session_id"))
            if (same and first["t0_event_ordinal"].isdigit()
                    and row["t0_event_ordinal"].isdigit()
                    and int(row["t0_event_ordinal"]) <= int(first["t0_event_ordinal"])):
                raise IngestError(f"cuff_log row {n}: its t0 is not after the t0 of "
                                  f"{parent}")
            children[parent] = row["event_id"]
        position[row["event_id"]] = n - 2
    if repeats > MAX_REPEATS:
        raise IngestError(f"cuff_log: {repeats} repeats, at most {MAX_REPEATS} per "
                          "session (protocol 6.4)")


def read_cuff_log(path, recording_name):
    """Rows of ``cuff_log.csv`` (docs/data_convention.md section 4.4) for one
    recording, v1 or v2 (``cuff_log_version``). Strict: unknown columns, duplicate
    ``event_id``, unknown phase or status, labels on rows that are not ``valid``,
    and on v2 a broken repeat link are errors. v1 rows carry no repeat link
    (``repeat_of_event_id`` and ``repeat_reason`` None)."""
    v2 = cuff_log_version(path) == "cuff-log-v2"
    with open(path, newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    for n, row in enumerate(rows, start=2):
        # DictReader fills a short row with None and keeps extra fields under None.
        if None in row or any(value is None for value in row.values()):
            raise IngestError(f"cuff_log row {n}: wrong number of fields")
    for name in LOG_CONSTANT_COLUMNS:
        if len({row[name] for row in rows}) > 1:
            raise IngestError(f"cuff_log: {name} must be the same on every row")
    seen, out = set(), []
    for n, row in enumerate(rows, start=2):
        if not re.fullmatch(r"E\d{2}", row["event_id"]):
            raise IngestError(f"cuff_log row {n}: event_id must look like E01")
        if row["event_id"] in seen:
            raise IngestError(f"cuff_log row {n}: duplicate event_id")
        seen.add(row["event_id"])
        if row["phase"] not in PHASES or row["status"] not in CUFF_STATUS:
            raise IngestError(f"cuff_log row {n}: phase {PHASES}, status {CUFF_STATUS}")
        for name in ("safety_stop", *LOG_CONSTANT_COLUMNS):
            if row[name] not in ("0", "1"):
                raise IngestError(f"cuff_log row {n}: {name} must be 0 or 1")
    if v2:
        _check_repeats(rows)
    for n, row in enumerate(rows, start=2):
        if row["recording"] != recording_name:
            continue
        cuff = {"event_id": row["event_id"], "phase": row["phase"],
                "status": row["status"], "safety_stop": row["safety_stop"] == "1",
                "led_readjusted": row["led_readjusted"] == "1",
                "pilot": row["pilot"] == "1", "note": row["note"],
                "repeat_of_event_id": (row["repeat_of_event_id"] or None) if v2 else None,
                "repeat_reason": (row["repeat_reason"] or None) if v2 else None}
        for name in ("device_session_id", "t0_event_ordinal",
                     "phase_mark_event_ordinal", "cuff_end_event_ordinal"):
            text = row[name]
            if text == "":
                cuff[name] = None
            elif not text.isdigit():
                raise IngestError(f"cuff_log row {n}: {name} must be an integer")
            else:
                cuff[name] = int(text)
        labels = [row[k] for k in ("sbp_mmhg", "dbp_mmhg")]
        if row["status"] == "valid":
            sbp, dbp = (_number(v, k, n) for v, k in zip(labels, ("sbp", "dbp")))
            if not dbp < sbp:
                raise IngestError(f"cuff_log row {n}: DBP must be below SBP")
            cuff.update(sbp_mmhg=sbp, dbp_mmhg=dbp)
        elif any(labels):
            raise IngestError(f"cuff_log row {n}: only valid rows carry SBP/DBP")
        else:
            cuff.update(sbp_mmhg=None, dbp_mmhg=None)
        rate = row["pulse_rate_bpm"]
        cuff["pulse_rate_bpm"] = _number(rate, "pulse_rate_bpm", n) if rate else None
        if cuff["t0_event_ordinal"] is None or cuff["device_session_id"] is None:
            raise IngestError(f"cuff_log row {n}: t0_event_ordinal and "
                              "device_session_id are required")
        out.append(cuff)
    return out


def _event(events, session_id, ordinal, code, what):
    if ordinal is None:
        return None
    hits = [e for e in events if e["device_session_id"] == session_id
            and e["event_ordinal"] == ordinal]
    if len(hits) != 1:
        raise IngestError(f"{what}: no event with ordinal {ordinal}")
    if hits[0]["code"] != code:
        raise IngestError(f"{what}: event {ordinal} has code {hits[0]['code']}, "
                          f"not {code}")
    return hits[0]["t_us"]


def cuff_windows(cuffs, events, window_config):
    """Signal window of every cuff (protocol 6.2): ``[t0 - stored_pre_s, t0)``.

    Also the analysis windows ``[t0 - L, t0)`` for each L of the config, the
    inflation span ``[t0, cuff_end]`` (``cuff_inflating``), and for M1/M2 the
    delay from the phase mark (event code 4) to t0, flagged when the stored window
    starts before the mark (protocol 6.4: the window must lie inside the
    maneuver)."""
    stored = float(window_config["stored_pre_s"])
    out = []
    for cuff in cuffs:
        sid, what = cuff["device_session_id"], f"cuff {cuff['event_id']}"
        t0 = _event(events, sid, cuff["t0_event_ordinal"], 1, what)
        end = _event(events, sid, cuff["cuff_end_event_ordinal"], 2, what)
        mark = _event(events, sid, cuff["phase_mark_event_ordinal"], 4, what)
        flags = []
        if end is None:
            flags.append("cuff_end_missing")
        elif end <= t0:
            raise IngestError(f"{what}: cuff_end is not after t0")
        mark_to_t0 = None
        if cuff["phase"] in ("M1", "M2"):
            if mark is None:
                flags.append("phase_mark_missing")
            else:
                mark_to_t0 = (t0 - mark) / 1e6
                if mark_to_t0 < stored:
                    flags.append("window_starts_before_phase_mark")
        windows = {f"pre_{int(s)}s": [t0 - s * 1e6, t0]
                   for s in window_config["analysis_pre_s"]}
        out.append({**cuff, "t0_us": t0, "cuff_end_us": end,
                    "stored_window_us": [t0 - stored * 1e6, t0],
                    "analysis_windows_us": windows,
                    "cuff_inflating_us": None if end is None else [t0, end],
                    "inflation_s": None if end is None else (end - t0) / 1e6,
                    "phase_mark_to_t0_s": mark_to_t0, "flags": flags})
    return out


def window_samples(series, start_us, end_us):
    """Index range of ``series`` with start <= t < end (NaN times excluded)."""
    t = series.t_us
    keep = np.isfinite(t) & (t >= start_us) & (t < end_us)
    return np.flatnonzero(keep)


def summarize(recording, series, timebase, flags, events, cuffs, session_index=0):
    """Session summary (task F4): duration, rate, loss, cuffs, markers, flags."""
    decode, manifest = recording["decode"], recording["manifest"]
    session = decode["sessions"][session_index]
    channels = {}
    starts, ends = [], []
    for key, s in series.items():
        summary = session["channels"][key]
        finite = s.t_us[np.isfinite(s.t_us)]
        if len(finite):
            starts.append(finite[0])
            ends.append(finite[-1])
        fits = [row for row in timebase if row["channel"] == key and "fs_hz" in row]
        weights = [row["n_anchors"] for row in fits]
        received = summary["packets_received"]
        missing = summary["missing_packets"]
        bits = summary.get("status_bit_counts", {})
        channels[key] = {
            "name": s.name, "fs_nominal_hz": s.fs_nominal_hz,
            "fs_estimated_hz": (float(np.average([r["fs_hz"] for r in fits],
                                                 weights=weights)) if fits else None),
            "fs_deviation_ppm": (float((np.average([r["fs_hz"] for r in fits],
                                                   weights=weights) / s.fs_nominal_hz
                                        - 1) * 1e6) if fits else None),
            "chains": summary["chains"], "packets_received": received,
            "packets_missing": missing,
            "packet_loss_fraction": missing / (received + missing)
            if received + missing else None,
            "samples_accepted": summary["samples_accepted"],
            "samples_lost_counted": sum(g["lost_samples"] or 0 for g in summary["gaps"]),
            "gaps": len(summary["gaps"]),
            "packets_quarantined": summary["packets_quarantined"],
            "status_flags": {STATUS_FLAGS[b]: bits.get(STATUS_FLAGS[b], 0)
                             for b in STATUS_FLAGS if STATUS_FLAGS[b] in bits},
            "latency_applied": s.latency_applied, "slot_offset_us": s.slot_offset_us,
        }
    codes = [e["code"] for e in events]
    return {
        "version": VERSION, "source_type": manifest["source_type"],
        "subject_id": manifest.get("subject_id"), "session_id": manifest.get("session_id"),
        "recording": Path(recording["directory"]).name,
        "raw_sha256": manifest["raw"]["sha256"],
        "device_session_id": session["session_id"],
        "device_sessions_in_recording": len(decode["sessions"]),
        "duration_s": (max(ends) - min(starts)) / 1e6 if starts else None,
        "channels": channels,
        "packets_missing_total": sum(c["packets_missing"] for c in channels.values()),
        "events": {name: codes.count(code) for code, name in EVENT_NAMES.items()},
        "markers": codes.count(4),
        "cuffs": {status: sum(c["status"] == status for c in cuffs)
                  for status in CUFF_STATUS},
        "cuffs_with_flags": sum(bool(c.get("flags")) for c in cuffs),
        "issue_counts": decode["issue_counts"], "flags": flags,
        "ppg_led_lock": session.get("ppg_led_lock"),
    }
