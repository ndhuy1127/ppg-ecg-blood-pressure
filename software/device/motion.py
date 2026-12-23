"""Motion status of a cuff window from the wrist IMU (part of device-features-v6).

Joins the six BMI270 channels of a recording into frames on the MCU clock, converts
them to g and deg/s (Packet Schema V0.2 section 2) and applies ``motion-sqi-v0``
(protocol 7.3 item 5; SQI v1 section 3.2). Every window gets exactly one status:
``motion``, ``no_motion_detected`` or ``not_evaluable``. A sample is never
interpolated and nothing after t0 is read: the latency of the IMU is not measured, and
its read time is later than its sample time, so a frame dated before t0 was taken
before it.

Gyro bias: protocol 7.3 takes it from 30 s of rest at M0 that the operator confirmed.
Here that is, for one MCU session, the frames right before the t0 of its first M0 cuff
without an operator mark (event code 4) in the 60 s before that t0 (the marks SAP v1
section 2 uses for a repeat); the choice looks at the marks and never at the IMU. If that
rest holds a gap, clipping or motion there is no bias, and no other rest is tried: a
window can then be ``motion`` by the accelerometer but never ``no_motion_detected``.
"""

from dataclasses import dataclass, fields

import numpy as np

from software.device.session_ingest import IMU_KEYS
from software.feature_extraction.motion_sqi import (
    MotionConfig,
    gyro_bias,
    motion_window,
)

FULL_SCALE_COUNTS = 32768
# ACC_RANGE +/- 4 g and GYR_RANGE +/- 500 deg/s (Packet Schema V0.2 section 3).
RANGE_REGISTERS = {"0x41": 0x01, "0x43": 0x02}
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


def range_problem(session, source_type):
    """Why the counts cannot be converted, or None: a DEVICE recording must show the
    two range registers of every configured BMI270 state at the values of the schema."""
    if source_type == "SYNTHETIC":
        return None
    states = [
        s
        for s in (session.get("afe_config") or {}).get("BMI270") or []
        if s.get("source") == "chip" and s.get("configured")
    ]
    if not states:
        return "imu_range_unverified"
    for address, value in RANGE_REGISTERS.items():
        if any(
            int((s.get("registers") or {}).get(address) or "-1", 16) != value
            for s in states
        ):
            return "imu_range_differs"
    return None


def imu_frames(series, config):
    """``Frames`` of one MCU session from ``session_ingest.session_series`` with
    ``IMU_KEYS``, or None when an axis has no sample. The six axes share their sample
    index; an index missing on one axis, or found twice on it, makes no frame."""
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
    t_us = axes[0].t_us[rows[0]]
    order = np.argsort(t_us, kind="stable")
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


def rest_bias(frames, cuffs, events, config, gap_factor):
    """Gyro bias of one MCU session (module docstring) with the ``event_id`` of the M0
    cuff it comes from. ``cuffs`` and ``events`` are those of that session."""
    marks = [e["t_us"] for e in events if e["code"] == OPERATOR_MARK]
    rest = [
        c
        for c in sorted(cuffs, key=lambda c: c["t0_us"])
        if c["phase"] == "M0"
        and not any(c["t0_us"] - MARK_FREE_S * 1e6 <= m < c["t0_us"] for m in marks)
    ]
    if not rest:
        return {"event_id": None, "bias_dps": None, "reasons": ["no_confirmed_rest"]}
    t0, where = rest[0]["t0_us"], {"event_id": rest[0]["event_id"]}
    if frames is None:
        return {**where, "bias_dps": None, "reasons": ["no_imu"]}
    # The last calibration_min_s of frames at the nominal rate, so that a chip slightly
    # slower than 100 Hz does not come out too short.
    n = int(np.ceil(config.calibration_min_s * config.fs_hz))
    end = int(np.searchsorted(frames.t_us, t0))
    if end < n or _whole(frames, frames.t_us[end - n], t0, config, gap_factor) is None:
        return {**where, "bias_dps": None, "reasons": ["gap"]}
    return {**where, **gyro_bias(frames.gyro_dps[end - n : end], config)}


def window_motion(frames, start_us, t0_us, bias, config, gap_factor, problem=None):
    """Status of [start_us, t0_us) with the filters running on up to ``CONTEXT_S``
    before it, or on the window alone when that part has a gap. ``problem`` is
    ``range_problem``."""
    out = {
        "status": "not_evaluable",
        "bias_event_id": bias["event_id"],
        "bias_reasons": bias["reasons"],
    }
    if frames is None or problem:
        return {**out, "reasons": [problem or "no_imu"]}
    if _whole(frames, start_us, t0_us, config, gap_factor) is None:
        return {**out, "reasons": ["gap"]}
    padded = _whole(frames, start_us - CONTEXT_S * 1e6, t0_us, config, gap_factor)
    rows = (
        padded
        if padded is not None
        else _whole(frames, start_us, t0_us, config, gap_factor)
    )
    window = (int(np.searchsorted(frames.t_us[rows], start_us)), len(rows))
    result = motion_window(
        frames.acc_g[rows], frames.gyro_dps[rows], window, bias["bias_dps"], config
    )
    result.pop("config")
    return {
        **out,
        "reasons": [],
        "context_s": CONTEXT_S if padded is not None else 0.0,
        **result,
    }
