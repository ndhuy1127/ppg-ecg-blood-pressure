"""Blinded signal processing and feature extraction for Paper 1 Aurora-BP
(SAP paper 1 sections 4.3 and 5, parameters P1-P13, candidate configs C0-C5,
updated 2026-12-20).

Pure signal/array code: NEVER reads BP labels or files. Uses ``fiducials`` and
``pat_validity`` where shared with Paper 2, and implements Paper 1 rules:
- P1/P2: zero-phase Butterworth bandpass filters (ECG 0.5-40 Hz, PPG 0.5-8 Hz),
  filtered on ``[45, 110) s`` (or from file start) then sliced to ``[50, 110) s``
  so no sample at or after 110 s enters the filter.
- P3/P4/P13: sign-independent derivative-energy QRS candidates, per-recording
  ECG polarity from median beat vs pre-QRS baseline ``[-200, -120] ms``, R
  refined in ``+-W`` around candidates, refractory period (400 ms) enforced
  AFTER refinement, and edge trimming ``edge_s = 0.1 s`` matching
  ``fiducials.r_peaks``.
- P5: Foot v1 (``fiducials.feet_after_r``, ``rise-after-r-v1``) with ordered
  candidate configs C0-C5.
- P6: PAT range ``[80, 400] ms`` plus descriptive sensitivity re-evaluating
  beat statuses under ``[100, 450] ms`` across ALL beats (not only ``ok`` beats).
- P7/P8/P9: MAD outlier filter (``m_MAD = 5``, ``k = 3``, floor ``10 ms``),
  two-block PAT jump check (``k = 10``, ``s = 20 ms``, jump when
  ``> 20 + 1e-6 ms``), explicit split of ``< 20`` losses into ``below_n_min``
  (``< 10``) and ``between_n_min_and_2k`` (``10..19``), Theil-Sen drift, and
  per-quantity ``N_min = 10``.
- P10: ``[50, 110) s`` window from file start + 1-s accelerometer posture-change
  check (p95 angle > 20 deg excludes row; missing accel keeps row with flag).
- P11: dataset-level PPG polarity decided ONCE on tuning set with C0 (needs
  ``>= 10`` clear recordings and ``>= 90%`` consensus); PPG-only fallback using
  p99 and p1 of central-difference PPG derivative (never uses ECG R-peaks).
- P12: monotonic ``t`` in seconds with every step in ``[1.98, 2.02] ms``
  (absolute float tolerance ``1e-9 s``) checked on the entire file; failure
  excludes both PAT and PPG features.
- PPG-only core 4 + extended 4 features (endpoint 14): strictly ECG-free,
  up-crossings searched starting from the foot (not ``valley_idx``), PPG HR =
  ``60 / median(diff(foot_times))`` over ALL inter-foot intervals without range
  filtering (needs ``>= N_min`` intervals, i.e. ``>= 11`` feet).
- Annotation sampling & one-to-one R matching (SAP section 5, 2026-12-20):
  ``t_start`` drawn uniformly in ``[50, 95) s``, one-to-one matching within
  ``15 ms``, and ``>= ceil(0.8 * m)`` criterion when truncated ``1 <= m < 10``.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
import hashlib
import math

import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.signal import butter, find_peaks, sosfiltfilt
from scipy.stats import theilslopes

from software.signal_processing.fiducials import (
    SignalConfig,
    feet_after_r,
    peaks as detect_ppg_peaks,
    ppg_fiducials,
)
from software.signal_processing.pat_validity import PatRules, classify_pat

VERSION = "paper1-aurora-features-v2"
SIGNAL_CONFIG_SCHEMA = "paper1-signal-config-v1"
P8_JUMP_TOL_MS = 1e-6


@dataclass(frozen=True)
class Paper1SignalConfig:
    """Parameters P1-P13 of SAP paper 1 section 5 (2026-12-20)."""

    config_id: str = "C0"
    # P1, P2: zero-phase Butterworth bandpass filters (order 2).
    ecg_band_hz: tuple[float, float] = (0.5, 40.0)
    ppg_band_hz: tuple[float, float] = (0.5, 8.0)
    filter_order: int = 2
    # P3: derivative-energy QRS envelope + refinement half-width W.
    r_energy_window_s: float = 0.100
    r_refractory_s: float = 0.400
    r_prominence_fraction: float = 0.20
    # P4: ECG polarity per recording.
    ecg_baseline_window_s: tuple[float, float] = (-0.200, -0.120)
    ecg_beat_half_window_s: float = 0.060
    ecg_polarity_min_beats: int = 10
    ecg_polarity_ratio_max: float = 0.60
    # P5: Foot v1 (rise-after-r-v1) tunable thresholds + fixed search.
    foot_rise_min_fraction: float = 0.30
    foot_ambiguous_fraction: float = 0.15
    foot_search_s: float = 0.90
    # P13: window edge margin.
    edge_s: float = 0.10
    # P6: PAT physiological bounds + descriptive sensitivity bounds.
    pat_min_ms: float = 80.0
    pat_max_ms: float = 400.0
    pat_sensitivity_bounds_ms: tuple[float, float] = (100.0, 450.0)
    # P7: MAD rule.
    mad_k: float = 3.0
    mad_floor_ms: float = 10.0
    m_mad: int = 5
    # P8: PAT step-jump check.
    jump_block_beats: int = 10
    jump_threshold_ms: float = 20.0
    # P9: per-quantity minimum valid beats.
    n_min: int = 10
    # P10: Aurora-BP window and accelerometer posture check.
    window_start_s: float = 50.0
    window_end_s: float = 110.0
    filter_prepad_s: float = 5.0
    accel_posture_max_deg: float = 20.0
    accel_min_valid_seconds: int = 50
    # P11: PPG polarity rule.
    ppg_polarity_ratio_max: float = 0.80
    ppg_dataset_consensus_min: float = 0.90
    ppg_dataset_min_clear: int = 10
    # P12: Aurora-BP 500 Hz timebase step check (seconds).
    t_step_min_s: float = 0.00198
    t_step_max_s: float = 0.00202
    t_step_tol_s: float = 1e-9

    def to_signal_config(
        self,
        *,
        ecg_polarity: int = 1,
        ppg_polarity: int = 1,
        pat_min_ms: float | None = None,
        pat_max_ms: float | None = None,
    ) -> SignalConfig:
        p_min = self.pat_min_ms if pat_min_ms is None else pat_min_ms
        p_max = self.pat_max_ms if pat_max_ms is None else pat_max_ms
        return SignalConfig(
            min_beats=min(3, self.n_min),
            refractory_s=self.r_refractory_s,
            prominence_fraction=self.r_prominence_fraction,
            pat_min_s=p_min / 1000.0,
            pat_max_s=p_max / 1000.0,
            edge_s=self.edge_s,
            ecg_polarity=ecg_polarity,
            ppg_polarity=ppg_polarity,
            filter_mode="zero_phase",
            ecg_band_hz=self.ecg_band_hz,
            ppg_band_hz=self.ppg_band_hz,
            filter_order=self.filter_order,
            r_method="derivative_energy",
            foot_method="tangent",
            r_energy_window_s=self.r_energy_window_s,
            r_energy_threshold="quantile",
        )


# Ordered candidate grid C0..C5 (SAP paper 1 section 5, finalized 2026-12-13).
PAPER1_CONFIGS: tuple[Paper1SignalConfig, ...] = (
    Paper1SignalConfig(
        config_id="C0",
        r_energy_window_s=0.100,
        foot_rise_min_fraction=0.30,
        foot_ambiguous_fraction=0.15,
    ),
    Paper1SignalConfig(
        config_id="C1",
        r_energy_window_s=0.060,
        foot_rise_min_fraction=0.30,
        foot_ambiguous_fraction=0.15,
    ),
    Paper1SignalConfig(
        config_id="C2",
        r_energy_window_s=0.100,
        foot_rise_min_fraction=0.25,
        foot_ambiguous_fraction=0.125,
    ),
    Paper1SignalConfig(
        config_id="C3",
        r_energy_window_s=0.100,
        foot_rise_min_fraction=0.35,
        foot_ambiguous_fraction=0.175,
    ),
    Paper1SignalConfig(
        config_id="C4",
        r_energy_window_s=0.060,
        foot_rise_min_fraction=0.25,
        foot_ambiguous_fraction=0.125,
    ),
    Paper1SignalConfig(
        config_id="C5",
        r_energy_window_s=0.060,
        foot_rise_min_fraction=0.35,
        foot_ambiguous_fraction=0.175,
    ),
)


# ---------------------------------------------------------------------------
# P12: Timebase check & P10: Windowing + accelerometer posture check
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TimebaseCheckResult:
    ok: bool
    fs_hz: float | None
    duration_s: float
    reason: str | None


def check_timebase_p12(
    t: np.ndarray, config: Paper1SignalConfig
) -> TimebaseCheckResult:
    """Verify monotonic ``t`` (seconds) on the ENTIRE file with every step in
    ``[t_step_min_s, t_step_max_s]`` (float tolerance ``t_step_tol_s = 1e-9 s``)."""
    arr = np.asarray(t, dtype=np.float64)
    if arr.ndim != 1 or arr.size < 2:
        return TimebaseCheckResult(False, None, 0.0, "insufficient_samples")
    if not np.isfinite(arr).all():
        return TimebaseCheckResult(False, None, 0.0, "non_finite_timebase")
    diffs = np.diff(arr)
    duration_s = float(arr[-1] - arr[0])
    if np.any(diffs <= 0.0):
        return TimebaseCheckResult(False, None, duration_s, "non_monotonic_timebase")
    lo = config.t_step_min_s - config.t_step_tol_s
    hi = config.t_step_max_s + config.t_step_tol_s
    if np.any((diffs < lo) | (diffs > hi)):
        return TimebaseCheckResult(False, None, duration_s, "t_step_out_of_bounds")
    med_dt = float(np.median(diffs))
    return TimebaseCheckResult(True, 1.0 / med_dt, duration_s, None)


@dataclass(frozen=True)
class AccelPostureResult:
    usable: bool
    posture_changed: bool
    accel_missing: bool
    valid_seconds: int
    p95_angle_deg: float | None


def check_accel_posture_p10(
    t: np.ndarray,
    accel_x: np.ndarray,
    accel_y: np.ndarray,
    accel_z: np.ndarray,
    *,
    window_start_s: float = 50.0,
    window_end_s: float = 110.0,
    max_deg: float = 20.0,
    min_valid_seconds: int = 50,
) -> AccelPostureResult:
    """P10 posture-change check: 1-second mean accel vectors vs window component-wise
    median vector; p95 angle > ``max_deg`` marks posture change (row excluded).
    Missing accel (< ``min_valid_seconds`` valid seconds) keeps row with flag."""
    t_arr = np.asarray(t, dtype=np.float64)
    ax = np.asarray(accel_x, dtype=np.float64)
    ay = np.asarray(accel_y, dtype=np.float64)
    az = np.asarray(accel_z, dtype=np.float64)
    t0 = float(t_arr[0]) if t_arr.size else 0.0
    rel_t = t_arr - t0

    n_bins = int(math.floor(window_end_s - window_start_s))
    sec_vecs: list[np.ndarray] = []
    for k in range(max(0, n_bins)):
        lo = window_start_s + k
        hi = lo + 1.0
        mask = (rel_t >= lo) & (rel_t < hi)
        if not np.any(mask):
            continue
        valid = mask & np.isfinite(ax) & np.isfinite(ay) & np.isfinite(az)
        if not np.any(valid):
            continue
        vec = np.array(
            [ax[valid].mean(), ay[valid].mean(), az[valid].mean()], dtype=float
        )
        if np.linalg.norm(vec) > 0.0:
            sec_vecs.append(vec)

    if len(sec_vecs) < min_valid_seconds:
        return AccelPostureResult(
            usable=True,
            posture_changed=False,
            accel_missing=True,
            valid_seconds=len(sec_vecs),
            p95_angle_deg=None,
        )

    mat = np.vstack(sec_vecs)
    med = np.median(mat, axis=0)
    med_norm = float(np.linalg.norm(med))
    if med_norm <= 0.0:
        return AccelPostureResult(
            usable=True,
            posture_changed=False,
            accel_missing=True,
            valid_seconds=len(sec_vecs),
            p95_angle_deg=None,
        )
    norms = np.linalg.norm(mat, axis=1)
    cos_vals = np.clip((mat @ med) / (norms * med_norm), -1.0, 1.0)
    angles_deg = np.degrees(np.arccos(cos_vals))
    p95 = float(np.percentile(angles_deg, 95))
    changed = p95 > max_deg
    return AccelPostureResult(
        usable=not changed,
        posture_changed=changed,
        accel_missing=False,
        valid_seconds=len(sec_vecs),
        p95_angle_deg=p95,
    )


def filter_window_zero_phase(
    t: np.ndarray,
    values: np.ndarray,
    *,
    band_hz: tuple[float, float],
    order: int,
    fs_hz: float,
    window_start_s: float,
    window_end_s: float,
    prepad_s: float,
) -> tuple[np.ndarray, np.ndarray] | None:
    """Zero-phase Butterworth bandpass on ``[window_start_s - prepad_s, window_end_s)``
    relative to ``t[0]``, then sliced to ``[window_start_s, window_end_s)``.

    Never uses any sample at or after ``window_end_s``.
    """
    t_arr = np.asarray(t, dtype=np.float64)
    v_arr = np.asarray(values, dtype=np.float64)
    rel_t = t_arr - t_arr[0]
    if rel_t[-1] < window_end_s - 1.0 / fs_hz:
        return None
    pad_lo = max(0.0, window_start_s - prepad_s)
    pad_mask = (rel_t >= pad_lo) & (rel_t < window_end_s)
    if np.count_nonzero(pad_mask) < 3 * (2 * order + 1):
        return None
    pad_t = rel_t[pad_mask]
    pad_v = v_arr[pad_mask]
    if not np.isfinite(pad_v).all():
        return None
    sos = butter(
        order, [band_hz[0], band_hz[1]], btype="bandpass", fs=fs_hz, output="sos"
    )
    filtered = sosfiltfilt(sos, pad_v)
    win_mask = (pad_t >= window_start_s) & (pad_t < window_end_s)
    if not np.any(win_mask):
        return None
    return pad_t[win_mask], filtered[win_mask]


# ---------------------------------------------------------------------------
# P3, P4 & P13: ECG polarity per recording and R-peak detection
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class EcgPolarityResult:
    polarity: int  # +1, -1, or 0 (ambiguous)
    r_times: np.ndarray
    n_candidates: int
    ratio: float | None
    status: str  # "ok", "too_few_candidates", "ambiguous_polarity"


def detect_ecg_polarity_and_r_peaks(
    t_win: np.ndarray,
    ecg_filt: np.ndarray,
    fs_hz: float,
    config: Paper1SignalConfig,
) -> EcgPolarityResult:
    """P3 + P4 + P13: sign-independent QRS candidates via derivative-energy
    envelope, per-recording polarity from median beat vs pre-QRS baseline, R
    refinement within ``+-W``, refractory enforcement AFTER refinement, and edge
    trimming ``edge_s = 0.1 s`` matching ``fiducials.r_peaks``."""
    t_arr = np.asarray(t_win, dtype=np.float64)
    x = np.asarray(ecg_filt, dtype=np.float64)
    n = x.size
    if n < 10 or float(np.std(x)) <= 1e-12:
        return EcgPolarityResult(
            0, np.array([], dtype=float), 0, None, "too_few_candidates"
        )

    distance = max(1, int(np.ceil(config.r_refractory_s * fs_hz)))
    width = max(1, int(round(config.r_energy_window_s * fs_hz)))
    energy = np.convolve(
        (np.diff(x, prepend=x[0]) * fs_hz) ** 2,
        np.ones(width, dtype=float) / width,
        mode="same",
    )
    scale = float(np.quantile(energy, 0.95) - np.quantile(energy, 0.05))
    if scale <= 0.0:
        return EcgPolarityResult(
            0, np.array([], dtype=float), 0, None, "too_few_candidates"
        )
    cand_idx, _ = find_peaks(
        energy,
        distance=distance,
        prominence=config.r_prominence_fraction * scale,
    )

    # Extract baseline [-200, -120] ms and +-60 ms beats around candidates.
    base_lo = int(round(config.ecg_baseline_window_s[0] * fs_hz))
    base_hi = int(round(config.ecg_baseline_window_s[1] * fs_hz))
    half_b = int(round(config.ecg_beat_half_window_s * fs_hz))
    beats: list[np.ndarray] = []
    for idx in cand_idx:
        if idx + base_lo < 0 or idx + half_b >= n:
            continue
        baseline = float(np.median(x[idx + base_lo : idx + base_hi + 1]))
        beats.append(x[idx - half_b : idx + half_b + 1] - baseline)

    if len(beats) < config.ecg_polarity_min_beats:
        return EcgPolarityResult(
            0,
            np.array([], dtype=float),
            int(cand_idx.size),
            None,
            "too_few_candidates",
        )

    med_beat = np.median(np.vstack(beats), axis=0)
    pos_exc = float(max(0.0, np.max(med_beat)))
    neg_exc = float(max(0.0, np.max(-med_beat)))
    big = max(pos_exc, neg_exc)
    small = min(pos_exc, neg_exc)
    if big <= 0.0 or pos_exc == neg_exc:
        return EcgPolarityResult(
            0, np.array([], dtype=float), int(cand_idx.size), 1.0, "ambiguous_polarity"
        )
    ratio = small / big
    if ratio > config.ecg_polarity_ratio_max:
        return EcgPolarityResult(
            0,
            np.array([], dtype=float),
            int(cand_idx.size),
            ratio,
            "ambiguous_polarity",
        )

    polarity = 1 if pos_exc > neg_exc else -1
    oriented = polarity * x

    # Refine each candidate within +-W and enforce refractory period AFTER
    # refinement (matching fiducials.r_peaks exactly).
    refined: list[int] = []
    for idx in cand_idx:
        lo = max(0, int(idx) - width)
        hi = min(n, int(idx) + width + 1)
        candidate = lo + int(np.argmax(oriented[lo:hi]))
        if refined and candidate - refined[-1] < distance:
            if oriented[candidate] > oriented[refined[-1]]:
                refined[-1] = candidate
            continue
        refined.append(candidate)

    # P13: trim edges within edge_s = 0.1 s of window start and end.
    ref_arr = np.asarray(refined, dtype=int)
    if ref_arr.size:
        edge_mask = (t_arr[ref_arr] >= t_arr[0] + config.edge_s) & (
            t_arr[ref_arr] <= t_arr[-1] - config.edge_s
        )
        ref_arr = ref_arr[edge_mask]

    return EcgPolarityResult(
        polarity=polarity,
        r_times=t_arr[ref_arr],
        n_candidates=int(cand_idx.size),
        ratio=ratio,
        status="ok",
    )


# ---------------------------------------------------------------------------
# P11: PPG polarity (R-aligned C0 dataset rule + PPG-only fallback)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PpgPolarityResult:
    polarity: int  # +1, -1, or 0 (ambiguous)
    ratio: float | None
    n_beats_used: int
    method: str  # "r_aligned" or "ppg_only"
    status: str  # "ok", "too_few_r", "too_few_samples", "ambiguous_polarity"


@dataclass(frozen=True)
class DatasetPpgPolarityDecision:
    """Result of deciding PPG polarity once per dataset/channel using C0 (P11)."""

    locked_polarity: int | None  # +1, -1, or None (use PPG-only per-recording fallback)
    n_total_recordings: int
    n_clear_r_aligned: int
    n_positive: int
    n_negative: int
    n_disagree_r_vs_ppg_only: int


def detect_ppg_polarity_r_aligned_p11(
    t_win: np.ndarray,
    ppg_filt: np.ndarray,
    r_times: np.ndarray,
    fs_hz: float,
    config: Paper1SignalConfig,
) -> PpgPolarityResult:
    """P11 primary step (tuning set, C0): median beat on ``[R - 100, R + 700] ms``;
    compare max positive vs max negative central-difference slope in
    ``[R + 80, R + 500] ms``."""
    t_arr = np.asarray(t_win, dtype=np.float64)
    y = np.asarray(ppg_filt, dtype=np.float64)
    r_arr = np.asarray(r_times, dtype=np.float64)
    if r_arr.size < config.n_min or t_arr.size < 10:
        return PpgPolarityResult(0, None, 0, "r_aligned", "too_few_r")

    pre_n = int(round(0.100 * fs_hz))
    post_n = int(round(0.700 * fs_hz))
    r_indices = np.searchsorted(t_arr, r_arr)
    beats: list[np.ndarray] = []
    for idx in r_indices:
        if idx - pre_n < 0 or idx + post_n >= y.size:
            continue
        beats.append(y[idx - pre_n : idx + post_n + 1])
    if len(beats) < config.n_min:
        return PpgPolarityResult(0, None, len(beats), "r_aligned", "too_few_r")

    med_beat = np.median(np.vstack(beats), axis=0)
    deriv = np.gradient(med_beat, 1.0 / fs_hz)
    s_lo = pre_n + int(round(0.080 * fs_hz))
    s_hi = pre_n + int(round(0.500 * fs_hz)) + 1
    seg = deriv[s_lo:s_hi]
    up = float(max(0.0, np.max(seg)))
    down = float(max(0.0, np.max(-seg)))
    big = max(up, down)
    small = min(up, down)
    if big <= 0.0 or up == down:
        return PpgPolarityResult(0, 1.0, len(beats), "r_aligned", "ambiguous_polarity")
    ratio = small / big
    if ratio > config.ppg_polarity_ratio_max:
        return PpgPolarityResult(
            0, ratio, len(beats), "r_aligned", "ambiguous_polarity"
        )
    polarity = 1 if up > down else -1
    return PpgPolarityResult(polarity, ratio, len(beats), "r_aligned", "ok")


# Backwards-compatible alias.
detect_ppg_polarity_p11 = detect_ppg_polarity_r_aligned_p11


def detect_ppg_polarity_ppg_only_p11(
    ppg_filt: np.ndarray,
    fs_hz: float,
    config: Paper1SignalConfig,
) -> PpgPolarityResult:
    """P11 PPG-only fallback (SAP section 5, 2026-12-20; never uses ECG R-peaks).

    Computes the central-difference derivative on interior samples (dropping
    first and last samples) of the P2-filtered P10 PPG window:
    ``U = max(0, percentile(d, 99))``, ``D = max(0, -percentile(d, 1))`` (linear
    interpolation). Picks ``+1`` if ``U > D`` else ``-1``; ``0`` (ambiguous) if
    ``max(U, D) == 0`` or ``min(U, D) / max(U, D) > 0.8``.
    """
    y = np.asarray(ppg_filt, dtype=np.float64)
    if y.ndim != 1 or y.size < 3 or not np.isfinite(y).all():
        return PpgPolarityResult(0, None, 0, "ppg_only", "too_few_samples")
    dt = 1.0 / fs_hz
    deriv_inner = (y[2:] - y[:-2]) / (2.0 * dt)
    p99 = float(np.percentile(deriv_inner, 99))
    p01 = float(np.percentile(deriv_inner, 1))
    up = max(0.0, p99)
    down = max(0.0, -p01)
    big = max(up, down)
    small = min(up, down)
    if big <= 0.0 or up == down:
        return PpgPolarityResult(0, 1.0, int(y.size), "ppg_only", "ambiguous_polarity")
    ratio = small / big
    if ratio > config.ppg_polarity_ratio_max:
        return PpgPolarityResult(
            0, ratio, int(y.size), "ppg_only", "ambiguous_polarity"
        )
    polarity = 1 if up > down else -1
    return PpgPolarityResult(polarity, ratio, int(y.size), "ppg_only", "ok")


def resolve_dataset_ppg_polarity(
    results: Iterable[PpgPolarityResult],
    *,
    consensus_min: float = 0.90,
    min_clear_recordings: int = 10,
) -> int | None:
    """P11 dataset-level rule (SAP section 5, 2026-12-20): needs at least
    ``min_clear_recordings`` (10) clear recordings AND ``>= 90%`` consensus to
    lock one sign ``s`` for the dataset; otherwise returns ``None`` (fallback to
    per-recording PPG-only polarity)."""
    clear = [r.polarity for r in results if r.polarity in (-1, 1)]
    if len(clear) < min_clear_recordings:
        return None
    n_pos = sum(1 for s in clear if s == 1)
    n_neg = len(clear) - n_pos
    if n_pos / len(clear) >= consensus_min:
        return 1
    if n_neg / len(clear) >= consensus_min:
        return -1
    return None


def decide_dataset_ppg_polarity_p11(
    recordings: Sequence[tuple[np.ndarray, np.ndarray, np.ndarray]],
    *,
    config_c0: Paper1SignalConfig = PAPER1_CONFIGS[0],
) -> DatasetPpgPolarityDecision:
    """Decide dataset-wide PPG polarity ONCE on the tuning set using C0 (P11).

    ``recordings`` is a sequence of ``(t, ekg, optical)`` tuples. Uses C0
    exclusively (changing P3 in C1-C5 does not re-decide PPG polarity) and
    reports descriptive agreement between R-aligned and PPG-only signs.
    """
    if config_c0.config_id != "C0":
        raise ValueError("P11 dataset polarity decision must use config C0")

    r_results: list[PpgPolarityResult] = []
    n_disagree = 0
    for t, ekg, optical in recordings:
        tb = check_timebase_p12(t, config_c0)
        if not tb.ok or tb.fs_hz is None:
            continue
        ppg_win = filter_window_zero_phase(
            t,
            optical,
            band_hz=config_c0.ppg_band_hz,
            order=config_c0.filter_order,
            fs_hz=tb.fs_hz,
            window_start_s=config_c0.window_start_s,
            window_end_s=config_c0.window_end_s,
            prepad_s=config_c0.filter_prepad_s,
        )
        ecg_win = filter_window_zero_phase(
            t,
            ekg,
            band_hz=config_c0.ecg_band_hz,
            order=config_c0.filter_order,
            fs_hz=tb.fs_hz,
            window_start_s=config_c0.window_start_s,
            window_end_s=config_c0.window_end_s,
            prepad_s=config_c0.filter_prepad_s,
        )
        if ppg_win is None or ecg_win is None:
            continue
        ecg_res = detect_ecg_polarity_and_r_peaks(
            ecg_win[0], ecg_win[1], tb.fs_hz, config_c0
        )
        r_for_pol = ecg_res.r_times if ecg_res.status == "ok" else np.array([])
        r_pol = detect_ppg_polarity_r_aligned_p11(
            ppg_win[0], ppg_win[1], r_for_pol, tb.fs_hz, config_c0
        )
        r_results.append(r_pol)
        ppg_only_pol = detect_ppg_polarity_ppg_only_p11(ppg_win[1], tb.fs_hz, config_c0)
        if (
            r_pol.polarity in (-1, 1)
            and ppg_only_pol.polarity in (-1, 1)
            and r_pol.polarity != ppg_only_pol.polarity
        ):
            n_disagree += 1

    clear = [r.polarity for r in r_results if r.polarity in (-1, 1)]
    locked = resolve_dataset_ppg_polarity(
        r_results,
        consensus_min=config_c0.ppg_dataset_consensus_min,
        min_clear_recordings=config_c0.ppg_dataset_min_clear,
    )
    return DatasetPpgPolarityDecision(
        locked_polarity=locked,
        n_total_recordings=len(recordings),
        n_clear_r_aligned=len(clear),
        n_positive=sum(1 for s in clear if s == 1),
        n_negative=sum(1 for s in clear if s == -1),
        n_disagree_r_vs_ppg_only=n_disagree,
    )


# ---------------------------------------------------------------------------
# P6, P7, P8, P9: PAT validity, MAD, jump check, and Theil-Sen drift
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PatDiagnosticsResult:
    pat_median_ms: float | None
    n_r: int
    n_ok_foot: int
    n_valid_after_mad: int
    n_out_of_range: int
    n_outlier_mad: int
    n_sensitivity_status_changed: int
    # "ok", "below_n_min", "between_n_min_and_2k", "pat_jump"
    jump_status: str
    max_block_jump_ms: float | None
    drift_ms_per_min: float | None

    @property
    def lost_below_2k(self) -> bool:
        return self.jump_status in ("below_n_min", "between_n_min_and_2k")


def analyze_pat_diagnostics_p6_p8(
    r_times: np.ndarray,
    foot_per_r: list[float | None],
    statuses: list[str],
    config: Paper1SignalConfig,
    *,
    sensitivity_statuses: list[str] | None = None,
) -> PatDiagnosticsResult:
    """Apply P6 range + sensitivity re-evaluation on ALL beats, P7 MAD
    (``m_MAD`` separate from ``N_min``), P8 two-block PAT jump test
    (``> 20 + 1e-6 ms``), and Theil-Sen drift on Foot v1 ``ok`` beats.

    Splits ``< 2k`` losses into ``below_n_min`` (``< N_min``) and
    ``between_n_min_and_2k`` (``N_min <= n < 2k``) per SAP section 5 (2026-12-20).
    """
    r_arr = np.asarray(r_times, dtype=np.float64)

    # P6 sensitivity: compare beat statuses across ALL beats (not only ok beats).
    if sensitivity_statuses is not None:
        if len(sensitivity_statuses) != len(statuses):
            raise ValueError("sensitivity_statuses must match statuses length")
        n_sens_diff = sum(
            1 for s1, s2 in zip(statuses, sensitivity_statuses) if s1 != s2
        )
    else:
        # Re-evaluate range status on every extrapolated foot (ok or out_of_range).
        s_lo, s_hi = config.pat_sensitivity_bounds_ms
        n_sens_diff = 0
        for r_t, foot_t, st in zip(r_arr, foot_per_r, statuses):
            if foot_t is None or st in ("edge", "no_rise"):
                continue
            pat_val = (float(foot_t) - float(r_t)) * 1000.0
            in_primary = config.pat_min_ms - 1e-6 <= pat_val <= config.pat_max_ms + 1e-6
            in_sens = s_lo - 1e-6 <= pat_val <= s_hi + 1e-6
            if in_primary != in_sens:
                n_sens_diff += 1

    ok_times: list[float] = []
    ok_pats_ms: list[float] = []
    for r_t, foot_t, st in zip(r_arr, foot_per_r, statuses):
        if st == "ok" and foot_t is not None:
            ok_times.append(float(r_t))
            ok_pats_ms.append((float(foot_t) - float(r_t)) * 1000.0)

    n_ok = len(ok_pats_ms)
    if n_ok == 0:
        return PatDiagnosticsResult(
            pat_median_ms=None,
            n_r=int(r_arr.size),
            n_ok_foot=0,
            n_valid_after_mad=0,
            n_out_of_range=sum(1 for s in statuses if s == "out_of_range"),
            n_outlier_mad=0,
            n_sensitivity_status_changed=n_sens_diff,
            jump_status="below_n_min",
            max_block_jump_ms=None,
            drift_ms_per_min=None,
        )

    pat_vec = np.asarray(ok_pats_ms, dtype=np.float64)
    time_vec = np.asarray(ok_times, dtype=np.float64)

    rules = PatRules(
        min_ms=config.pat_min_ms,
        max_ms=config.pat_max_ms,
        mad_k=config.mad_k,
        mad_floor_ms=config.mad_floor_ms,
        min_pairs=config.m_mad,
    )
    classified = classify_pat(pat_vec, rules)
    valid_mask = np.asarray([s == "valid" for s in classified["status"]], dtype=bool)
    valid_pats = pat_vec[valid_mask]
    valid_times = time_vec[valid_mask]
    n_valid = int(valid_pats.size)

    drift: float | None = None
    if n_valid >= 2 and float(valid_times[-1] - valid_times[0]) > 0.0:
        slope_per_s = float(theilslopes(valid_pats, valid_times)[0])
        if math.isfinite(slope_per_s):
            drift = slope_per_s * 60.0

    n_oor_total = sum(1 for s in statuses if s == "out_of_range") + int(
        classified["n_out_of_range"]
    )
    if n_valid < config.n_min:
        return PatDiagnosticsResult(
            pat_median_ms=None,
            n_r=int(r_arr.size),
            n_ok_foot=n_ok,
            n_valid_after_mad=n_valid,
            n_out_of_range=n_oor_total,
            n_outlier_mad=classified["n_outlier"],
            n_sensitivity_status_changed=n_sens_diff,
            jump_status="below_n_min",
            max_block_jump_ms=None,
            drift_ms_per_min=drift,
        )

    k = config.jump_block_beats
    if n_valid < 2 * k:
        return PatDiagnosticsResult(
            pat_median_ms=None,
            n_r=int(r_arr.size),
            n_ok_foot=n_ok,
            n_valid_after_mad=n_valid,
            n_out_of_range=n_oor_total,
            n_outlier_mad=classified["n_outlier"],
            n_sensitivity_status_changed=n_sens_diff,
            jump_status="between_n_min_and_2k",
            max_block_jump_ms=None,
            drift_ms_per_min=drift,
        )

    max_jump = 0.0
    for split in range(k, n_valid - k + 1):
        left_med = float(np.median(valid_pats[split - k : split]))
        right_med = float(np.median(valid_pats[split : split + k]))
        jump = abs(right_med - left_med)
        if jump > max_jump:
            max_jump = jump

    if max_jump > config.jump_threshold_ms + P8_JUMP_TOL_MS:
        return PatDiagnosticsResult(
            pat_median_ms=None,
            n_r=int(r_arr.size),
            n_ok_foot=n_ok,
            n_valid_after_mad=n_valid,
            n_out_of_range=n_oor_total,
            n_outlier_mad=classified["n_outlier"],
            n_sensitivity_status_changed=n_sens_diff,
            jump_status="pat_jump",
            max_block_jump_ms=max_jump,
            drift_ms_per_min=drift,
        )

    return PatDiagnosticsResult(
        pat_median_ms=float(np.median(valid_pats)),
        n_r=int(r_arr.size),
        n_ok_foot=n_ok,
        n_valid_after_mad=n_valid,
        n_out_of_range=n_oor_total,
        n_outlier_mad=classified["n_outlier"],
        n_sensitivity_status_changed=n_sens_diff,
        jump_status="ok",
        max_block_jump_ms=max_jump,
        drift_ms_per_min=drift,
    )


# ---------------------------------------------------------------------------
# PPG-only features (core 4 + extended 4 for endpoint 14; strictly ECG-free)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PpgFeatureResult:
    # Core 4 PPG features (SAP section 5).
    rise_time_ms: float | None
    width_50_ms: float | None
    amplitude: float | None
    log_amplitude: float | None
    ppg_hr_bpm: float | None
    # Extended 4 PPG features (SAP section 4.3, endpoint 14).
    width_25_ms: float | None
    width_75_ms: float | None
    norm_max_upslope_per_s: float | None
    time_to_max_upslope_ms: float | None
    # Per-feature valid beat counts (independent N_min per feature).
    counts: dict[str, int]

    @property
    def has_core_four(self) -> bool:
        return all(
            v is not None
            for v in (
                self.rise_time_ms,
                self.width_50_ms,
                self.log_amplitude,
                self.ppg_hr_bpm,
            )
        )

    @property
    def has_extended_eight(self) -> bool:
        return self.has_core_four and all(
            v is not None
            for v in (
                self.width_25_ms,
                self.width_75_ms,
                self.norm_max_upslope_per_s,
                self.time_to_max_upslope_ms,
            )
        )


def _first_crossing_time(
    t: np.ndarray,
    y: np.ndarray,
    level: float,
    *,
    rising: bool,
) -> float | None:
    """Linearly interpolated first up- or down-crossing of ``level`` in ``(t, y)``."""
    if y.size < 2:
        return None
    for i in range(y.size - 1):
        y0, y1 = float(y[i]), float(y[i + 1])
        if rising:
            crossed = (y0 <= level <= y1) and (y1 > y0)
        else:
            crossed = (y0 >= level >= y1) and (y0 > y1)
        if crossed:
            frac = (level - y0) / (y1 - y0)
            return float(t[i] + frac * (t[i + 1] - t[i]))
    return None


def _beat_width_at_level(
    t_win: np.ndarray,
    y_win: np.ndarray,
    foot_t: float,
    peak_idx: int,
    next_foot_idx: int,
    level: float,
) -> float | None:
    """Width in ms between first up-crossing AFTER ``foot_t`` (starting at the
    interpolated foot point, NOT ``valley_idx``) and first down-crossing after
    ``peak_idx`` before ``next_foot_idx`` (SAP section 4.3, endpoint 14)."""
    # Build upstroke arrays starting exactly at the sub-sample foot_t.
    first_after_foot = int(np.searchsorted(t_win, foot_t, side="right"))
    if first_after_foot > peak_idx:
        return None
    y_at_foot = float(np.interp(foot_t, t_win, y_win))
    t_up_seg = np.concatenate(([foot_t], t_win[first_after_foot : peak_idx + 1]))
    y_up_seg = np.concatenate(([y_at_foot], y_win[first_after_foot : peak_idx + 1]))
    t_up = _first_crossing_time(t_up_seg, y_up_seg, level, rising=True)
    if t_up is None:
        return None
    t_down = _first_crossing_time(
        t_win[peak_idx : next_foot_idx + 1],
        y_win[peak_idx : next_foot_idx + 1],
        level,
        rising=False,
    )
    if t_down is None or t_down <= t_up:
        return None
    return (t_down - t_up) * 1000.0


def extract_ppg_only_features(
    t_win: np.ndarray,
    ppg_oriented_filt: np.ndarray,
    fs_hz: float,
    config: Paper1SignalConfig,
) -> PpgFeatureResult:
    """Extract the 4 core PPG features + 4 extended endpoint-14 features using
    ONLY the oriented filtered PPG signal (zero ECG inputs; per-feature N_min).

    PPG HR uses ALL consecutive inter-foot intervals without range filtering
    (SAP section 5, 2026-12-20): ``60 / median(diff(foot_times))``, needing
    ``>= N_min`` intervals (``>= 11`` feet).
    """
    t_arr = np.asarray(t_win, dtype=np.float64)
    y = np.asarray(ppg_oriented_filt, dtype=np.float64)
    sig_cfg = config.to_signal_config(ppg_polarity=1)

    peak_indices = detect_ppg_peaks(y, t_arr, fs_hz, sig_cfg, sig_cfg.refractory_s)
    beats = ppg_fiducials(y, t_arr, peak_indices, sig_cfg)
    deriv = np.gradient(y, 1.0 / fs_hz)

    foot_times: list[float] = []
    rise_times: list[float] = []
    amplitudes: list[float] = []
    w25_vals: list[float] = []
    w50_vals: list[float] = []
    w75_vals: list[float] = []
    slope_norm_vals: list[float] = []
    t_steep_vals: list[float] = []

    for i, beat in enumerate(beats):
        foot_t, peak_idx, valley_idx, amp = (
            float(beat[0]),
            int(beat[1]),
            int(beat[2]),
            float(beat[3]),
        )
        peak_t = float(t_arr[peak_idx])
        foot_val = float(y[valley_idx])
        foot_times.append(foot_t)
        if peak_t > foot_t and amp > 0.0 and math.isfinite(amp):
            rise_times.append((peak_t - foot_t) * 1000.0)
            amplitudes.append(amp)

            foot_idx = int(
                np.clip(np.searchsorted(t_arr, foot_t), valley_idx, peak_idx)
            )
            if peak_idx > foot_idx:
                seg_d = deriv[foot_idx : peak_idx + 1]
                rel_steep = int(np.argmax(seg_d))
                max_d = float(seg_d[rel_steep])
                if max_d > 0.0 and math.isfinite(max_d):
                    slope_norm_vals.append(max_d / amp)
                    steep_t = float(t_arr[foot_idx + rel_steep])
                    if steep_t >= foot_t:
                        t_steep_vals.append((steep_t - foot_t) * 1000.0)

            next_foot_t = (
                float(beats[i + 1][0]) if i + 1 < len(beats) else float(t_arr[-1])
            )
            next_foot_idx = int(
                np.clip(np.searchsorted(t_arr, next_foot_t), peak_idx, t_arr.size - 1)
            )
            if next_foot_idx > peak_idx:
                for frac, bucket in (
                    (0.25, w25_vals),
                    (0.50, w50_vals),
                    (0.75, w75_vals),
                ):
                    w = _beat_width_at_level(
                        t_arr, y, foot_t, peak_idx, next_foot_idx, foot_val + frac * amp
                    )
                    if w is not None:
                        bucket.append(w)

    # All consecutive inter-foot intervals without range filtering (SAP section 5, 2026-12-20).
    foot_arr = np.asarray(foot_times, dtype=np.float64)
    if foot_arr.size >= 2:
        ibi = np.diff(foot_arr)
        valid_ibi = ibi[np.isfinite(ibi) & (ibi > 0.0)]
    else:
        valid_ibi = np.array([], dtype=np.float64)

    n_min = config.n_min

    def _med_if_enough(vals: list[float]) -> float | None:
        return float(np.median(vals)) if len(vals) >= n_min else None

    amp_med = _med_if_enough(amplitudes)
    log_amp = (
        float(math.log(amp_med)) if (amp_med is not None and amp_med > 0.0) else None
    )
    hr_bpm = (
        float(60.0 / np.median(valid_ibi))
        if valid_ibi.size >= n_min and float(np.median(valid_ibi)) > 0.0
        else None
    )

    counts = {
        "rise_time_ms": len(rise_times),
        "width_50_ms": len(w50_vals),
        "amplitude": len(amplitudes),
        "ppg_hr_bpm": int(valid_ibi.size),
        "width_25_ms": len(w25_vals),
        "width_75_ms": len(w75_vals),
        "norm_max_upslope_per_s": len(slope_norm_vals),
        "time_to_max_upslope_ms": len(t_steep_vals),
    }

    return PpgFeatureResult(
        rise_time_ms=_med_if_enough(rise_times),
        width_50_ms=_med_if_enough(w50_vals),
        amplitude=amp_med,
        log_amplitude=log_amp,
        ppg_hr_bpm=hr_bpm,
        width_25_ms=_med_if_enough(w25_vals),
        width_75_ms=_med_if_enough(w75_vals),
        norm_max_upslope_per_s=_med_if_enough(slope_norm_vals),
        time_to_max_upslope_ms=_med_if_enough(t_steep_vals),
        counts=counts,
    )


# ---------------------------------------------------------------------------
# Annotation sampling & one-to-one R-peak matching (SAP section 5, 2026-12-20)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RMatchResult:
    """One-to-one R-peak evaluation against manual annotations (SAP section 5)."""

    m_manual: int
    n_auto: int
    n_matched: int
    required_matches: int
    correct_polarity: bool
    matched_pairs: tuple[
        tuple[int, int, float], ...
    ]  # (manual_idx, auto_idx, abs_err_ms)
    median_abs_error_ms: float | None


def sample_annotation_start_s(
    seed_tune: int,
    recording_key: str,
    *,
    start_min_s: float = 50.0,
    start_max_s: float = 95.0,
) -> float:
    """Deterministically draw one annotation start time uniformly in ``[50, 95) s``
    from ``seed_tune`` and ``recording_key`` (SAP section 5, 2026-12-20)."""
    if not (start_min_s < start_max_s):
        raise ValueError("start_min_s must be < start_max_s")
    if not isinstance(recording_key, str) or not recording_key.strip():
        raise ValueError("recording_key must be a non-empty string")
    digest = hashlib.sha256(
        f"{int(seed_tune)}:{recording_key}".encode("utf-8")
    ).digest()
    sub_seed = int.from_bytes(digest[:8], "little")
    rng = np.random.Generator(np.random.PCG64(sub_seed))
    return float(rng.uniform(start_min_s, start_max_s))


def match_r_peaks_one_to_one(
    manual_r_s: Iterable[float],
    auto_r_s: Iterable[float],
    *,
    max_error_s: float = 0.015,
    target_beats: int = 10,
) -> RMatchResult:
    """One-to-one matching of manual R peaks to auto R peaks within ``15 ms``
    (SAP paper 1 section 5, 2026-12-20).

    - Maximises matched count, then minimises total absolute error among
      feasible pairs ``|auto - manual| <= max_error_s``.
    - If ``m == 0``: ``correct_polarity = False`` (reported separately).
    - If ``1 <= m < target_beats`` (truncated at 110 s): requires
      ``>= ceil(0.8 * m)`` matches; if ``m >= target_beats``: uses first
      ``target_beats`` manual R peaks and requires ``>= ceil(0.8 * target_beats)``.
    """
    manual = np.sort(np.asarray(list(manual_r_s), dtype=np.float64))
    auto = np.sort(np.asarray(list(auto_r_s), dtype=np.float64))
    if manual.size > target_beats:
        manual = manual[:target_beats]
    m = int(manual.size)
    n_auto = int(auto.size)
    if m == 0:
        return RMatchResult(
            m_manual=0,
            n_auto=n_auto,
            n_matched=0,
            required_matches=1,
            correct_polarity=False,
            matched_pairs=(),
            median_abs_error_ms=None,
        )
    req = int(math.ceil(0.8 * m))
    if n_auto == 0:
        return RMatchResult(
            m_manual=m,
            n_auto=0,
            n_matched=0,
            required_matches=req,
            correct_polarity=False,
            matched_pairs=(),
            median_abs_error_ms=None,
        )

    diff_mat = np.abs(manual[:, None] - auto[None, :])
    feasible = diff_mat <= max_error_s + 1e-12
    # Cost matrix: infeasible edges get large penalty > m * max_error_s;
    # feasible edges get abs error so assignment maximises matches then minimises error.
    big_cost = 1e6
    cost = np.where(feasible, diff_mat, big_cost)
    row_ind, col_ind = linear_sum_assignment(cost)

    pairs: list[tuple[int, int, float]] = []
    for r_i, c_i in zip(row_ind, col_ind):
        if feasible[r_i, c_i]:
            pairs.append((int(r_i), int(c_i), float(diff_mat[r_i, c_i] * 1000.0)))
    pairs.sort(key=lambda item: item[0])

    errors_ms = [p[2] for p in pairs]
    med_err = float(np.median(errors_ms)) if errors_ms else None
    return RMatchResult(
        m_manual=m,
        n_auto=n_auto,
        n_matched=len(pairs),
        required_matches=req,
        correct_polarity=(len(pairs) >= req),
        matched_pairs=tuple(pairs),
        median_abs_error_ms=med_err,
    )


# ---------------------------------------------------------------------------
# End-to-end window extraction & baseline-calibrated deltas
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class WindowFeatureResult:
    config_id: str
    timebase: TimebaseCheckResult
    posture: AccelPostureResult | None
    ecg_polarity: EcgPolarityResult | None
    ppg_polarity_used: int
    ppg_polarity_detected: PpgPolarityResult | None
    ppg: PpgFeatureResult | None
    pat: PatDiagnosticsResult | None
    window_status: (
        str  # "ok", "bad_timebase", "short_file", "posture_changed", "bad_ppg_polarity"
    )


def extract_aurora_window_features(
    t: np.ndarray,
    ekg: np.ndarray,
    optical: np.ndarray,
    accel_x: np.ndarray,
    accel_y: np.ndarray,
    accel_z: np.ndarray,
    config: Paper1SignalConfig = PAPER1_CONFIGS[0],
    *,
    fixed_ppg_polarity: int | None = None,
) -> WindowFeatureResult:
    """Run the full blinded Aurora-BP P1-P13 signal & feature pipeline on one recording.

    - If ``fixed_ppg_polarity`` is ``+1`` or ``-1`` (the dataset-level sign
      decided once on the tuning set with C0), uses it directly.
    - Otherwise uses the P11 PPG-only fallback (p99 vs p1 of PPG derivative,
      strictly independent of ECG R-peaks!).
    """
    tb = check_timebase_p12(t, config)
    if not tb.ok or tb.fs_hz is None:
        return WindowFeatureResult(
            config_id=config.config_id,
            timebase=tb,
            posture=None,
            ecg_polarity=None,
            ppg_polarity_used=0,
            ppg_polarity_detected=None,
            ppg=None,
            pat=None,
            window_status="bad_timebase",
        )

    posture = check_accel_posture_p10(
        t,
        accel_x,
        accel_y,
        accel_z,
        window_start_s=config.window_start_s,
        window_end_s=config.window_end_s,
        max_deg=config.accel_posture_max_deg,
        min_valid_seconds=config.accel_min_valid_seconds,
    )
    if not posture.usable:
        return WindowFeatureResult(
            config_id=config.config_id,
            timebase=tb,
            posture=posture,
            ecg_polarity=None,
            ppg_polarity_used=0,
            ppg_polarity_detected=None,
            ppg=None,
            pat=None,
            window_status="posture_changed",
        )

    ppg_win = filter_window_zero_phase(
        t,
        optical,
        band_hz=config.ppg_band_hz,
        order=config.filter_order,
        fs_hz=tb.fs_hz,
        window_start_s=config.window_start_s,
        window_end_s=config.window_end_s,
        prepad_s=config.filter_prepad_s,
    )
    if ppg_win is None:
        return WindowFeatureResult(
            config_id=config.config_id,
            timebase=tb,
            posture=posture,
            ecg_polarity=None,
            ppg_polarity_used=0,
            ppg_polarity_detected=None,
            ppg=None,
            pat=None,
            window_status="short_file",
        )
    t_win, ppg_filt = ppg_win

    ecg_win = filter_window_zero_phase(
        t,
        ekg,
        band_hz=config.ecg_band_hz,
        order=config.filter_order,
        fs_hz=tb.fs_hz,
        window_start_s=config.window_start_s,
        window_end_s=config.window_end_s,
        prepad_s=config.filter_prepad_s,
    )
    ecg_res: EcgPolarityResult | None = None
    if ecg_win is not None:
        ecg_res = detect_ecg_polarity_and_r_peaks(
            ecg_win[0], ecg_win[1], tb.fs_hz, config
        )

    # P11: locked dataset sign (from C0 tuning), else PPG-only fallback (never uses R).
    ppg_pol_det: PpgPolarityResult | None = None
    if fixed_ppg_polarity in (-1, 1):
        ppg_pol = int(fixed_ppg_polarity)
    else:
        ppg_pol_det = detect_ppg_polarity_ppg_only_p11(ppg_filt, tb.fs_hz, config)
        ppg_pol = ppg_pol_det.polarity

    if ppg_pol not in (-1, 1):
        return WindowFeatureResult(
            config_id=config.config_id,
            timebase=tb,
            posture=posture,
            ecg_polarity=ecg_res,
            ppg_polarity_used=0,
            ppg_polarity_detected=ppg_pol_det,
            ppg=None,
            pat=None,
            window_status="bad_ppg_polarity",
        )

    ppg_oriented = ppg_pol * ppg_filt
    # PPG-only features: strictly independent of ECG and R-peaks.
    ppg_feats = extract_ppg_only_features(t_win, ppg_oriented, tb.fs_hz, config)

    # PAT via Foot v1 (rise-after-r-v1) + P6/P7/P8/P9 diagnostics.
    pat_res: PatDiagnosticsResult | None = None
    if ecg_res is not None and ecg_res.status == "ok" and ecg_res.r_times.size > 0:
        sig_cfg = config.to_signal_config(
            ecg_polarity=ecg_res.polarity, ppg_polarity=ppg_pol
        )
        _, statuses, foot_per_r = feet_after_r(
            ppg_oriented,
            t_win,
            ecg_res.r_times,
            sig_cfg,
            rise_min_fraction=config.foot_rise_min_fraction,
            ambiguous_fraction=config.foot_ambiguous_fraction,
            search_s=config.foot_search_s,
        )
        # Re-evaluate ALL beat statuses under P6 sensitivity bounds [100, 450] ms.
        s_lo, s_hi = config.pat_sensitivity_bounds_ms
        sens_cfg = config.to_signal_config(
            ecg_polarity=ecg_res.polarity,
            ppg_polarity=ppg_pol,
            pat_min_ms=s_lo,
            pat_max_ms=s_hi,
        )
        _, sens_statuses, _ = feet_after_r(
            ppg_oriented,
            t_win,
            ecg_res.r_times,
            sens_cfg,
            rise_min_fraction=config.foot_rise_min_fraction,
            ambiguous_fraction=config.foot_ambiguous_fraction,
            search_s=config.foot_search_s,
        )
        pat_res = analyze_pat_diagnostics_p6_p8(
            ecg_res.r_times,
            foot_per_r,
            statuses,
            config,
            sensitivity_statuses=sens_statuses,
        )

    return WindowFeatureResult(
        config_id=config.config_id,
        timebase=tb,
        posture=posture,
        ecg_polarity=ecg_res,
        ppg_polarity_used=ppg_pol,
        ppg_polarity_detected=ppg_pol_det,
        ppg=ppg_feats,
        pat=pat_res,
        window_status="ok",
    )


@dataclass(frozen=True)
class DeltaFeatureResult:
    """Within-subject delta features relative to the baseline window (SAP section 5)."""

    delta_rise_time_ms: float | None
    delta_width_50_ms: float | None
    log_amplitude_ratio: float | None
    delta_ppg_hr_bpm: float | None
    delta_pat_ms: float | None
    delta_pat_inv_sq: float | None
    # Extended endpoint-14 deltas.
    delta_width_25_ms: float | None
    delta_width_75_ms: float | None
    delta_norm_max_upslope_per_s: float | None
    delta_time_to_max_upslope_ms: float | None
    ecg_polarity_mismatch: bool

    @property
    def has_primary_features(self) -> bool:
        return all(
            v is not None
            for v in (
                self.delta_rise_time_ms,
                self.delta_width_50_ms,
                self.log_amplitude_ratio,
                self.delta_ppg_hr_bpm,
                self.delta_pat_ms,
            )
        )


def _sub(a: float | None, b: float | None) -> float | None:
    return (a - b) if (a is not None and b is not None) else None


def compute_delta_features(
    baseline: WindowFeatureResult,
    target: WindowFeatureResult,
) -> DeltaFeatureResult:
    """Compute within-subject delta features (target minus baseline).

    Enforces SAP section 5 ECG polarity-matching rule: if baseline and target
    have opposite or ambiguous ECG polarity, ``delta_pat_ms`` and
    ``delta_pat_inv_sq`` are ``None`` while PPG-only deltas remain available.
    """
    b_ppg = baseline.ppg
    t_ppg = target.ppg
    d_rise = _sub(
        t_ppg.rise_time_ms if t_ppg else None, b_ppg.rise_time_ms if b_ppg else None
    )
    d_w50 = _sub(
        t_ppg.width_50_ms if t_ppg else None, b_ppg.width_50_ms if b_ppg else None
    )
    d_log_amp = _sub(
        t_ppg.log_amplitude if t_ppg else None, b_ppg.log_amplitude if b_ppg else None
    )
    d_hr = _sub(
        t_ppg.ppg_hr_bpm if t_ppg else None, b_ppg.ppg_hr_bpm if b_ppg else None
    )
    d_w25 = _sub(
        t_ppg.width_25_ms if t_ppg else None, b_ppg.width_25_ms if b_ppg else None
    )
    d_w75 = _sub(
        t_ppg.width_75_ms if t_ppg else None, b_ppg.width_75_ms if b_ppg else None
    )
    d_slope = _sub(
        t_ppg.norm_max_upslope_per_s if t_ppg else None,
        b_ppg.norm_max_upslope_per_s if b_ppg else None,
    )
    d_tsteep = _sub(
        t_ppg.time_to_max_upslope_ms if t_ppg else None,
        b_ppg.time_to_max_upslope_ms if b_ppg else None,
    )

    b_pol = baseline.ecg_polarity.polarity if baseline.ecg_polarity else 0
    t_pol = target.ecg_polarity.polarity if target.ecg_polarity else 0
    pol_mismatch = (b_pol in (-1, 1)) and (t_pol in (-1, 1)) and (b_pol != t_pol)

    d_pat: float | None = None
    d_pat_inv_sq: float | None = None
    if (
        not pol_mismatch
        and b_pol in (-1, 1)
        and t_pol == b_pol
        and baseline.pat is not None
        and target.pat is not None
        and baseline.pat.pat_median_ms is not None
        and target.pat.pat_median_ms is not None
        and baseline.pat.pat_median_ms > 0.0
        and target.pat.pat_median_ms > 0.0
    ):
        b_ms = baseline.pat.pat_median_ms
        t_ms = target.pat.pat_median_ms
        d_pat = t_ms - b_ms
        d_pat_inv_sq = (1.0 / (t_ms / 1000.0) ** 2) - (1.0 / (b_ms / 1000.0) ** 2)

    return DeltaFeatureResult(
        delta_rise_time_ms=d_rise,
        delta_width_50_ms=d_w50,
        log_amplitude_ratio=d_log_amp,
        delta_ppg_hr_bpm=d_hr,
        delta_pat_ms=d_pat,
        delta_pat_inv_sq=d_pat_inv_sq,
        delta_width_25_ms=d_w25,
        delta_width_75_ms=d_w75,
        delta_norm_max_upslope_per_s=d_slope,
        delta_time_to_max_upslope_ms=d_tsteep,
        ecg_polarity_mismatch=pol_mismatch,
    )
