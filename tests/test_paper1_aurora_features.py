"""Known-answer SYNTHETIC tests for software/feature_extraction/paper1_aurora.py
(SAP paper 1 sections 4.3 and 5, parameters P1-P12, candidate configs C0-C5).

Uses only synthetic waveforms; no real data or BP labels are read.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from software.feature_extraction.paper1_aurora import (
    PAPER1_CONFIGS,
    Paper1SignalConfig,
    PpgPolarityResult,
    analyze_pat_diagnostics_p6_p8,
    check_accel_posture_p10,
    check_timebase_p12,
    compute_delta_features,
    detect_ecg_polarity_and_r_peaks,
    extract_aurora_window_features,
    resolve_dataset_ppg_polarity,
)


def _make_synthetic_recording(
    *,
    duration_s: float = 120.0,
    fs_hz: float = 500.0,
    hr_bpm: float = 75.0,
    pat_ms: float = 200.0,
    ecg_sign: int = 1,
    ppg_sign: int = 1,
    ppg_scale: float = 1.0,
    step_jump_ms: float = 0.0,
    pat_jitter_ms: float = 0.0,
    posture_tilt_deg: float = 0.0,
    missing_accel: bool = False,
    spike_after_window: bool = False,
) -> dict[str, np.ndarray]:
    """Generate a synthetic 500 Hz ECG + PPG + accel recording with known PAT & HR."""
    n = int(round(duration_s * fs_hz))
    t = np.arange(n, dtype=np.float64) / fs_hz
    rr_s = 60.0 / hr_bpm
    r_times = np.arange(0.5, duration_s - 0.5, rr_s)

    ecg = np.zeros(n, dtype=np.float64)
    ppg = np.zeros(n, dtype=np.float64)
    rise_s = 0.120
    fall_s = 0.420

    rng = np.random.default_rng(20261219)
    for r_t in r_times:
        # Sharp asymmetric QRS (positive R peak of 1.2 mV, small S of -0.2 mV).
        dt = t - r_t
        mask_qrs = np.abs(dt) < 0.08
        d_sub = dt[mask_qrs]
        ecg[mask_qrs] += ecg_sign * (
            1.2 * np.exp(-0.5 * (d_sub / 0.008) ** 2)
            - 0.2 * np.exp(-0.5 * ((d_sub - 0.022) / 0.010) ** 2)
        )

        # Asymmetric PPG pulse: fast systolic rise (120 ms), slower diastolic fall (420 ms).
        jitter = float(rng.normal(0.0, pat_jitter_ms)) if pat_jitter_ms > 0.0 else 0.0
        beat_pat_s = (pat_ms + jitter + (step_jump_ms if r_t >= 80.0 else 0.0)) / 1000.0
        foot_t = r_t + beat_pat_s
        u = t - foot_t
        up_mask = (u >= 0.0) & (u <= rise_s)
        dn_mask = (u > rise_s) & (u <= rise_s + fall_s)
        ppg[up_mask] += ppg_sign * ppg_scale * 0.5 * (
            1.0 - np.cos(np.pi * u[up_mask] / rise_s)
        )
        ppg[dn_mask] += ppg_sign * ppg_scale * 0.5 * (
            1.0 + np.cos(np.pi * (u[dn_mask] - rise_s) / fall_s)
        )

    if spike_after_window:
        ppg[t >= 110.0] = 1e9
        ecg[t >= 110.0] = 1e9

    if missing_accel:
        ax = np.full(n, np.nan)
        ay = np.full(n, np.nan)
        az = np.full(n, np.nan)
    else:
        ax = np.zeros(n, dtype=np.float64)
        ay = np.zeros(n, dtype=np.float64)
        az = np.ones(n, dtype=np.float64)
        if posture_tilt_deg > 0.0:
            tilt_mask = (t >= 75.0) & (t < 90.0)
            rad = math.radians(posture_tilt_deg)
            ax[tilt_mask] = math.sin(rad)
            az[tilt_mask] = math.cos(rad)

    return {
        "t": t,
        "ekg": ecg,
        "optical": ppg,
        "accel_x": ax,
        "accel_y": ay,
        "accel_z": az,
    }


def test_candidate_configs_match_sap_grid_order():
    ids = [c.config_id for c in PAPER1_CONFIGS]
    assert ids == ["C0", "C1", "C2", "C3", "C4", "C5"]
    assert [(c.r_energy_window_s, c.foot_rise_min_fraction, c.foot_ambiguous_fraction) for c in PAPER1_CONFIGS] == [
        (0.100, 0.30, 0.15),
        (0.060, 0.30, 0.15),
        (0.100, 0.25, 0.125),
        (0.100, 0.35, 0.175),
        (0.060, 0.25, 0.125),
        (0.060, 0.35, 0.175),
    ]


def test_timebase_p12_accepts_float64_limits_and_rejects_bad_steps():
    cfg = PAPER1_CONFIGS[0]
    t_ok = np.arange(1000, dtype=np.float64) * 0.002
    res = check_timebase_p12(t_ok, cfg)
    assert res.ok and res.fs_hz == pytest.approx(500.0)

    # Boundary step 0.00202 s starting at 100.0 s (float64 diff is 0.002020000000000005).
    t_bound = np.array([100.0, 100.00202, 100.00400], dtype=np.float64)
    assert check_timebase_p12(t_bound, cfg).ok

    # Out-of-bounds step (2.5 ms > 2.02 ms) -> rejected.
    t_bad = np.array([0.0, 0.002, 0.0045, 0.0065], dtype=np.float64)
    bad_res = check_timebase_p12(t_bad, cfg)
    assert not bad_res.ok and bad_res.reason == "t_step_out_of_bounds"

    # Non-monotonic -> rejected.
    t_nonmono = np.array([0.0, 0.002, 0.002, 0.004], dtype=np.float64)
    assert not check_timebase_p12(t_nonmono, cfg).ok


def test_accel_posture_p10_detects_tilt_and_keeps_missing_accel():
    rec_still = _make_synthetic_recording(posture_tilt_deg=5.0)
    r_still = check_accel_posture_p10(
        rec_still["t"], rec_still["accel_x"], rec_still["accel_y"], rec_still["accel_z"]
    )
    assert r_still.usable and not r_still.posture_changed and not r_still.accel_missing

    rec_tilt = _make_synthetic_recording(posture_tilt_deg=35.0)
    r_tilt = check_accel_posture_p10(
        rec_tilt["t"], rec_tilt["accel_x"], rec_tilt["accel_y"], rec_tilt["accel_z"]
    )
    assert not r_tilt.usable and r_tilt.posture_changed and r_tilt.p95_angle_deg > 20.0

    rec_missing = _make_synthetic_recording(missing_accel=True)
    r_miss = check_accel_posture_p10(
        rec_missing["t"], rec_missing["accel_x"], rec_missing["accel_y"], rec_missing["accel_z"]
    )
    assert r_miss.usable and r_miss.accel_missing and not r_miss.posture_changed


def test_end_to_end_known_delta_pat_hr_and_log_amplitude_ratio():
    base_rec = _make_synthetic_recording(hr_bpm=75.0, pat_ms=210.0, ecg_sign=-1, ppg_sign=-1, ppg_scale=1.0)
    ret_rec = _make_synthetic_recording(hr_bpm=80.0, pat_ms=185.0, ecg_sign=-1, ppg_sign=-1, ppg_scale=2.0)

    base = extract_aurora_window_features(**base_rec)
    ret = extract_aurora_window_features(**ret_rec)

    assert base.window_status == "ok" and ret.window_status == "ok"
    assert base.ecg_polarity is not None and base.ecg_polarity.polarity == -1
    assert ret.ecg_polarity is not None and ret.ecg_polarity.polarity == -1
    assert base.ppg_polarity_used == -1 and ret.ppg_polarity_used == -1
    assert base.ppg is not None and base.ppg.has_extended_eight
    assert ret.ppg is not None and ret.ppg.has_extended_eight

    assert base.ppg.ppg_hr_bpm == pytest.approx(75.0, abs=0.5)
    assert ret.ppg.ppg_hr_bpm == pytest.approx(80.0, abs=0.5)
    assert base.pat is not None and base.pat.jump_status == "ok"
    assert ret.pat is not None and ret.pat.jump_status == "ok"

    delta = compute_delta_features(base, ret)
    assert not delta.ecg_polarity_mismatch
    # True ΔPAT = 185 - 210 = -25 ms (tangent foot offset cancels out in ΔPAT!).
    assert delta.delta_pat_ms == pytest.approx(-25.0, abs=2.5)
    assert delta.delta_ppg_hr_bpm == pytest.approx(5.0, abs=0.8)
    # 2x amplitude -> ln(2) ~= 0.6931.
    assert delta.log_amplitude_ratio == pytest.approx(math.log(2.0), abs=0.05)
    assert delta.delta_pat_inv_sq is not None and delta.delta_pat_inv_sq > 0.0


def test_filter_prepadding_never_uses_samples_at_or_after_window_end():
    clean = _make_synthetic_recording(pat_ms=200.0, spike_after_window=False)
    spiked = _make_synthetic_recording(pat_ms=200.0, spike_after_window=True)
    res_clean = extract_aurora_window_features(**clean, fixed_ppg_polarity=1)
    res_spiked = extract_aurora_window_features(**spiked, fixed_ppg_polarity=1)
    assert res_clean.pat is not None and res_spiked.pat is not None
    assert res_clean.pat.pat_median_ms == res_spiked.pat.pat_median_ms
    assert res_clean.ppg is not None and res_spiked.ppg is not None
    assert res_clean.ppg.rise_time_ms == res_spiked.ppg.rise_time_ms


def test_pat_jump_p8_and_too_few_beats_block_pat():
    rec_jump = _make_synthetic_recording(pat_ms=180.0, step_jump_ms=30.0, pat_jitter_ms=3.0)
    res = extract_aurora_window_features(**rec_jump, fixed_ppg_polarity=1)
    assert res.pat is not None
    assert res.pat.jump_status == "pat_jump"
    assert res.pat.pat_median_ms is None
    assert res.pat.max_block_jump_ms is not None and res.pat.max_block_jump_ms > 20.0

    # 15 valid beats (>= N_min=10, but < 2k=20) -> jump_status == "too_few_for_jump".
    cfg = Paper1SignalConfig(n_min=10, jump_block_beats=10)
    r_t = np.arange(15, dtype=float)
    feet = [float(r + 0.200) for r in r_t]
    diag = analyze_pat_diagnostics_p6_p8(r_t, feet, ["ok"] * 15, cfg)
    assert diag.jump_status == "too_few_for_jump"
    assert diag.pat_median_ms is None


def test_ecg_polarity_mismatch_blocks_delta_pat_but_keeps_ppg_deltas():
    base_rec = _make_synthetic_recording(pat_ms=200.0, ecg_sign=1, ppg_sign=1)
    ret_rec = _make_synthetic_recording(pat_ms=180.0, ecg_sign=-1, ppg_sign=1)
    base = extract_aurora_window_features(**base_rec, fixed_ppg_polarity=1)
    ret = extract_aurora_window_features(**ret_rec, fixed_ppg_polarity=1)
    delta = compute_delta_features(base, ret)
    assert delta.ecg_polarity_mismatch
    assert delta.delta_pat_ms is None
    assert delta.delta_pat_inv_sq is None
    # PPG-only deltas remain intact.
    assert delta.delta_rise_time_ms is not None
    assert delta.delta_width_50_ms is not None
    assert delta.log_amplitude_ratio is not None
    assert delta.delta_ppg_hr_bpm is not None


def test_ppg_only_features_work_when_ecg_is_flat_with_locked_ppg_polarity():
    rec = _make_synthetic_recording(hr_bpm=72.0, pat_ms=200.0, ppg_sign=1)
    rec["ekg"] = np.zeros_like(rec["ekg"])
    res = extract_aurora_window_features(**rec, fixed_ppg_polarity=1)
    assert res.window_status == "ok"
    assert res.ecg_polarity is not None and res.ecg_polarity.status == "too_few_candidates"
    assert res.pat is None
    assert res.ppg is not None and res.ppg.has_extended_eight
    assert res.ppg.ppg_hr_bpm == pytest.approx(72.0, abs=0.5)


def test_ambiguous_ecg_polarity_and_dataset_ppg_consensus_p11():
    # Symmetric biphasic ECG (pos == neg) -> ambiguous polarity.
    fs = 500.0
    t = np.arange(int(60 * fs), dtype=float) / fs
    ecg = np.zeros_like(t)
    for r_t in np.arange(1.0, 59.0, 0.8):
        dt = t - r_t
        m = np.abs(dt) < 0.06
        ecg[m] += np.exp(-0.5 * ((dt[m] + 0.01) / 0.008) ** 2) - np.exp(
            -0.5 * ((dt[m] - 0.01) / 0.008) ** 2
        )
    pol = detect_ecg_polarity_and_r_peaks(t, ecg, fs, PAPER1_CONFIGS[0])
    assert pol.polarity == 0 and pol.status == "ambiguous_polarity"

    # P11 >= 90% dataset consensus rule.
    nine_neg_one_pos = [PpgPolarityResult(-1, 0.2, 30, "ok")] * 9 + [
        PpgPolarityResult(1, 0.2, 30, "ok")
    ]
    assert resolve_dataset_ppg_polarity(nine_neg_one_pos) == -1

    eight_neg_two_pos = [PpgPolarityResult(-1, 0.2, 30, "ok")] * 8 + [
        PpgPolarityResult(1, 0.2, 30, "ok")
    ] * 2
    assert resolve_dataset_ppg_polarity(eight_neg_two_pos) is None
