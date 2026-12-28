"""Motion status of a cuff window from the wrist IMU (part of device-features-v6).

Joins the six BMI270 channels of a recording into frames on the MCU clock, converts
them to g and deg/s (Packet Schema V0.2 section 2) and applies ``motion-sqi-v0``
(protocol 7.3 item 5; SQI v1 section 3.2). Every window gets exactly one status:
``motion``, ``no_motion_detected`` or ``not_evaluable``. A sample is never
interpolated, and no sample from after its t0 enters the status of a window: the
latency of the IMU is not measured, and its read time is later than its sample time, so
a frame dated before t0 was taken before it.

Gyro bias: protocol 7.3 takes it from 30 s of rest at M0 that the operator confirmed.
Here that is, for one MCU session, the 30 s right before the t0 of its first M0 cuff
without an operator mark (event code 4) in the 60 s before that t0 (the marks SAP v1
section 2 uses for a repeat); the choice looks at the marks and never at the IMU. If that
rest holds a gap, clipping or motion, by the accelerometer too, there is no bias, and no
other rest is tried: a window can then be ``motion`` by the accelerometer but never
``no_motion_detected``. A window that ends before that rest does has no bias either.
"""

from dataclasses import dataclass, fields, replace

import numpy as np

from software.device.session_ingest import IMU_KEYS, session_series
from software.feature_extraction.motion_sqi import (
    MotionConfig,
    gyro_bias,
    motion_window,
)

FULL_SCALE_COUNTS = 32768
# ACC_RANGE +/- 4 g and GYR_RANGE +/- 500 deg/s (Packet Schema V0.2 section 3).
RANGE_REGISTERS = {"0x41": 0x01, "0x43": 0x02}
RANGE_PROBLEMS = (None, "imu_range_unverified", "imu_range_differs")
OPERATOR_MARK = 4
CONTEXT_S = 5.0  # signal before the window for the filters, as the ECG and PPG
MARK_FREE_S = 60.0
FLAGS = {"motion": "motion", "not_evaluable": "motion:not_evaluable"}


@dataclass(frozen=True)
class Frames:
    """One row per moment with a sample of all six axes, ordered by time."""

    t_us: np.ndarray
    run: np.ndarray  # changes where any axis starts a new chain
    acc_g: np.ndarray
    gyro_dps: np.ndarray
    range_code: np.ndarray  # index in RANGE_PROBLEMS


def load_motion_config(config):
    """``MotionConfig`` of the ingest config; every value must be written there."""
    block = config.get("motion_sqi", {})
    names = {f.name for f in fields(MotionConfig)}
    if set(block) != names:
        raise ValueError(
            f"motion_sqi needs exactly {sorted(names)} (device-features-v6, "
            "2026-12-23)"
        )
    return MotionConfig(**block)


def range_codes(session, source_type, t_us):
    """Whether counts of the moments ``t_us`` can be converted, as an index in
    ``RANGE_PROBLEMS``: in a DEVICE recording the BMI270 state in effect at that moment
    (0xD2) must be a configured chip with the two range registers of the schema. A
    later state says nothing about earlier samples."""
    if source_type == "SYNTHETIC":
        return np.zeros(len(t_us), dtype=int)
    states = sorted(
        (session.get("afe_config") or {}).get("BMI270") or [],
        key=lambda s: (s["t_anchor_us"], s["first_seq"]),
    )
    codes = [1]  # before any state
    for s in states:
        differs = any(
            int((s.get("registers") or {}).get(address) or "-1", 16) != value
            for address, value in RANGE_REGISTERS.items()
        )
        running = s["source"] == "chip" and s["configured"]
        codes.append((2 if differs else 0) if running else 1)
    anchors = np.array([s["t_anchor_us"] for s in states], dtype=float)
    return np.array(codes)[np.searchsorted(anchors, t_us, side="right")]


def read_frames(recording, session_index, timebase_model, config):
    """``(Frames or None, reason or None)`` of one MCU session of a loaded recording.
    An IMU without a nominal rate in the metadata costs the motion status alone: the
    ECG and PPG of the recording go on."""
    session = recording["decode"]["sessions"][session_index]
    version = int(session["packet_schema"].rsplit("v0.", 1)[1])
    for key in IMU_KEYS:
        spec = recording["metadata"]["channels"].get(key) or {}
        found = (session["session_id"], version, key) in recording["samples"]
        if found and not spec.get("fs_nominal_mhz"):
            return None, "imu_rate_unknown"
    series, _, _ = session_series(recording, session_index, timebase_model, IMU_KEYS)
    source = recording["manifest"]["source_type"]
    frames = imu_frames(series, config, session, source)
    return frames, "no_imu" if frames is None else None


def imu_frames(series, config, session, source_type):
    """``Frames`` of one MCU session from ``session_ingest.session_series`` with
    ``IMU_KEYS``, or None when there is none. The six axes share their sample index; an
    index missing on one axis, or found twice on it, makes no frame.

    The axes of one FIFO read share its time too, but each has a fit of its own, which
    a lost packet moves by some microseconds. The latest of the six times dates the
    frame, so that none of its samples lies after t0; an index whose times are half a
    sample apart or more is not one moment and makes no frame."""
    if any(key not in series for key in IMU_KEYS):
        return None
    axes, common = [series[key] for key in IMU_KEYS], None
    for s in axes:
        index, times = np.unique(s.index[np.isfinite(s.t_us)], return_counts=True)
        once = index[times == 1]
        common = once if common is None else np.intersect1d(common, once)
    if not len(common):
        return None
    rows = []
    for s in axes:
        known = np.flatnonzero(np.isfinite(s.t_us))
        order = known[np.argsort(s.index[known], kind="stable")]
        rows.append(order[np.searchsorted(s.index[order], common)])
    times = np.column_stack([s.t_us[r] for s, r in zip(axes, rows)])
    moment = np.flatnonzero(np.ptp(times, axis=1) < 0.5e6 / config.fs_hz)
    if not len(moment):
        return None
    t_us = times.max(axis=1)
    order = moment[np.argsort(t_us[moment], kind="stable")]
    share = (
        np.column_stack([s.value[r] for s, r in zip(axes, rows)])[order]
        / FULL_SCALE_COUNTS
    )
    chains = np.column_stack([s.chain[r] for s, r in zip(axes, rows)])[order]
    new = (np.diff(chains, axis=0) != 0).any(axis=1)
    return Frames(
        t_us[order],
        np.concatenate([[0], np.cumsum(new)]),
        share[:, :3] * config.acc_range_g,
        share[:, 3:] * config.gyro_range_dps,
        range_codes(session, source_type, t_us[order]),
    )


def _whole(frames, start_us, end_us, config, gap_factor):
    """Rows of [start_us, end_us) when they are one unbroken run that reaches both
    edges within ``gap_factor`` sample periods, else None."""
    rows = np.flatnonzero((frames.t_us >= start_us) & (frames.t_us < end_us))
    if not len(rows):
        return None
    limit, t = gap_factor * 1e6 / config.fs_hz, frames.t_us[rows]
    steps = np.diff(np.concatenate([[start_us], t, [end_us]]))
    return rows if (steps <= limit).all() and np.ptp(frames.run[rows]) == 0 else None


def _segment(frames, start_us, t0_us, config, gap_factor):
    """What the filters run on to judge [start_us, t0_us): ``(rows, position of its
    first row in them, seconds of context, None)``, with ``CONTEXT_S`` before it unless
    that part has a gap or counts that cannot be converted; ``(None, None, None,
    reason)`` when the segment itself has one of the two."""
    for context_s in (CONTEXT_S, 0.0):
        start = start_us - context_s * 1e6
        rows = _whole(frames, start, t0_us, config, gap_factor)
        codes = np.array([]) if rows is None else frames.range_code[rows]
        if rows is not None and not codes.any():
            first = int(np.searchsorted(frames.t_us[rows], start_us))
            return rows, first, context_s, None
    reason = "gap" if rows is None else RANGE_PROBLEMS[codes[codes > 0][0]]
    return None, None, None, reason


def rest_bias(frames, cuffs, events, config, gap_factor, problem=None):
    """Gyro bias of one MCU session (module docstring) with the ``event_id`` and the
    ``t0_us`` of the M0 cuff it comes from. ``cuffs`` and ``events`` are those of that
    session; ``problem`` is the reason of ``read_frames`` for having no frames."""
    marks = [e["t_us"] for e in events if e["code"] == OPERATOR_MARK]
    rest = [
        c
        for c in sorted(cuffs, key=lambda c: c["t0_us"])
        if c["phase"] == "M0"
        and not any(c["t0_us"] - MARK_FREE_S * 1e6 <= m < c["t0_us"] for m in marks)
    ]
    where = {"event_id": None, "t0_us": None, "bias_dps": None}
    if not rest:
        return {**where, "reasons": ["no_confirmed_rest"]}
    t0 = rest[0]["t0_us"]
    where.update(event_id=rest[0]["event_id"], t0_us=t0)
    if frames is None:
        return {**where, "reasons": [problem or "no_imu"]}
    start = t0 - config.calibration_min_s * 1e6
    rows, first, _, reason = _segment(frames, start, t0, config, gap_factor)
    if reason:
        return {**where, "reasons": [reason]}
    # The accelerometer judges the rest exactly as it judges a window.
    acc = motion_window(
        frames.acc_g[rows], frames.gyro_dps[rows], (first, len(rows)), None, config
    )["acc"]
    reasons = [f"acc_{r}" for r in acc["reasons"]]
    if acc.get("above"):
        reasons.append("acc_motion")
    # The time covered is checked above: a chip slightly under 100 Hz has fewer samples
    # in the same 30 s and is not too short for that.
    n = len(rows) - first
    covered = replace(config, calibration_min_s=(n - 0.5) / config.fs_hz)
    found = gyro_bias(frames.gyro_dps[rows[first:]], covered)
    reasons = [*found["reasons"], *reasons]
    bias_dps = None if reasons else found["bias_dps"]
    return {**where, **found, "bias_dps": bias_dps, "reasons": reasons}


def window_motion(frames, start_us, t0_us, bias, config, gap_factor, problem=None):
    """Status of [start_us, t0_us), with the filters running on up to ``CONTEXT_S``
    before it (``_segment``). ``bias`` is that of ``rest_bias``, used only when its rest
    ended by this t0; ``problem`` is the reason of ``read_frames``."""
    if bias["t0_us"] is not None and bias["t0_us"] > t0_us:
        bias = {"event_id": None, "bias_dps": None, "reasons": ["rest_after_window"]}
    out = {
        "status": "not_evaluable",
        "bias_event_id": bias["event_id"],
        "bias_reasons": bias["reasons"],
    }
    if frames is None:
        return {**out, "reasons": [problem or "no_imu"]}
    rows, first, context_s, reason = _segment(
        frames, start_us, t0_us, config, gap_factor
    )
    if reason:
        return {**out, "reasons": [reason]}
    window = (first, len(rows))
    result = motion_window(
        frames.acc_g[rows], frames.gyro_dps[rows], window, bias["bias_dps"], config
    )
    result.pop("config")
    return {**out, "reasons": [], "context_s": context_s, **result}
