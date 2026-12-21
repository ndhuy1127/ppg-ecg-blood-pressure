"""Known-answer SYNTHETIC tests for software/feature_extraction/paper1_aurora.py
(SAP paper 1 sections 4.3 and 5, parameters P1-P13, candidate configs C0-C5,
updated 2026-12-20).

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
    _beat_width_at_level,
    analyze_pat_diagnostics_p6_p8,
    check_accel_posture_p10,
    check_timebase_p12,
    compute_delta_features,
    decide_dataset_ppg_polarity_p11,
    detect_ecg_polarity_and_r_peaks,
    detect_ppg_polarity_ppg_only_p11,
    extract_aurora_window_features,
    extract_ppg_only_features,
    match_r_peaks_one_to_one,
    resolve_dataset_ppg_polarity,
    sample_annotation_start_s,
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
        dt = t - r_t
        mask_qrs = np.abs(dt) < 0.08
        d_sub = dt[mask_qrs]
        ecg[mask_qrs] += ecg_sign * (
            1.2 * np.exp(-0.5 * (d_sub / 0.008) ** 2)
            - 0.2 * np.exp(-0.5 * ((d_sub - 0.022) / 0.010) ** 2)
        )

        jitter = float(rng.normal(0.0, pat_jitter_ms)) if pat_jitter_ms > 0.0 else 0.0
        beat_pat_s = (pat_ms + jitter + (step_jump_ms if r_t >= 80.0 else 0.0)) / 1000.0
        foot_t = r_t + beat_pat_s
        u = t - foot_t
        up_mask = (u >= 0.0) & (u <= rise_s)
        dn_mask = (u > rise_s) & (u <= rise_s + fall_s)
        ppg[up_mask] += (
            ppg_sign * ppg_scale * 0.5 * (1.0 - np.cos(np.pi * u[up_mask] / rise_s))
        )
        ppg[dn_mask] += (
            ppg_sign
            * ppg_scale
            * 0.5
            * (1.0 + np.cos(np.pi * (u[dn_mask] - rise_s) / fall_s))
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
    assert [
        (c.r_energy_window_s, c.foot_rise_min_fraction, c.foot_ambiguous_fraction)
        for c in PAPER1_CONFIGS
    ] == [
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

    t_bound = np.array([100.0, 100.00202, 100.00400], dtype=np.float64)
    assert check_timebase_p12(t_bound, cfg).ok

    t_bad = np.array([0.0, 0.002, 0.0045, 0.0065], dtype=np.float64)
    bad_res = check_timebase_p12(t_bad, cfg)
    assert not bad_res.ok and bad_res.reason == "t_step_out_of_bounds"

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
        rec_missing["t"],
        rec_missing["accel_x"],
        rec_missing["accel_y"],
        rec_missing["accel_z"],
    )
    assert r_miss.usable and r_miss.accel_missing and not r_miss.posture_changed


def test_ecg_r_peaks_enforces_post_refinement_refractory_and_edge_trim():
    fs = 500.0
    t = np.arange(int(60 * fs), dtype=float) / fs
    ecg = np.zeros_like(t)
    # Place regular R peaks INCLUDING one within 0.04 s of window start and end
    # plus a double-spike 0.35 s after one beat (inside 0.4 s refractory!).
    beats = [0.04, 1.0, 1.35, 2.5, *np.arange(3.5, 58.0, 0.8), 59.96]
    amps = [1.2, 1.0, 1.5, 1.2, *([1.2] * len(np.arange(3.5, 58.0, 0.8))), 1.2]
    for r_t, amp in zip(beats, amps):
        dt = t - r_t
        m = np.abs(dt) < 0.06
        ecg[m] += amp * np.exp(-0.5 * (dt[m] / 0.008) ** 2)

    res = detect_ecg_polarity_and_r_peaks(t, ecg, fs, PAPER1_CONFIGS[0])
    assert res.status == "ok" and res.polarity == 1
    # Edge trimming: every R lies in [t[0] + 0.1, t[-1] - 0.1].
    assert np.all(res.r_times >= t[0] + 0.1)
    assert np.all(res.r_times <= t[-1] - 0.1)
    # Post-refinement refractory: every consecutive RR >= 0.4 s!
    assert np.all(np.diff(res.r_times) >= 0.4 - 1e-6)


def test_p11_dataset_decision_with_c0_min_10_and_ppg_only_fallback():
    # Need >= 10 clear recordings for dataset consensus!
    nine_clear = [PpgPolarityResult(-1, 0.2, 30, "r_aligned", "ok")] * 9
    assert resolve_dataset_ppg_polarity(nine_clear) is None

    ten_90pct = [PpgPolarityResult(-1, 0.2, 30, "r_aligned", "ok")] * 9 + [
        PpgPolarityResult(1, 0.2, 30, "r_aligned", "ok")
    ]
    assert resolve_dataset_ppg_polarity(ten_90pct) == -1

    ten_80pct = [PpgPolarityResult(-1, 0.2, 30, "r_aligned", "ok")] * 8 + [
        PpgPolarityResult(1, 0.2, 30, "r_aligned", "ok")
    ] * 2
    assert resolve_dataset_ppg_polarity(ten_80pct) is None

    # Non-C0 rejected for dataset-level P11 decision.
    with pytest.raises(ValueError):
        decide_dataset_ppg_polarity_p11([], config_c0=PAPER1_CONFIGS[1])

    # PPG-only fallback detects +1 and -1 accurately WITHOUT ECG R-peaks!
    rec_pos = _make_synthetic_recording(ppg_sign=1)
    rec_neg = _make_synthetic_recording(ppg_sign=-1)
    rec_neg["ekg"] = np.zeros_like(rec_neg["ekg"])  # flat ECG!

    pol_pos = detect_ppg_polarity_ppg_only_p11(
        rec_pos["optical"][25000:55000], 500.0, PAPER1_CONFIGS[0]
    )
    pol_neg = detect_ppg_polarity_ppg_only_p11(
        rec_neg["optical"][25000:55000], 500.0, PAPER1_CONFIGS[0]
    )
    assert pol_pos.polarity == 1 and pol_pos.method == "ppg_only"
    assert pol_neg.polarity == -1 and pol_neg.method == "ppg_only"

    # Full extractor with fixed_ppg_polarity=None uses PPG-only fallback even with flat ECG!
    res_flat_ecg = extract_aurora_window_features(**rec_neg, fixed_ppg_polarity=None)
    assert res_flat_ecg.window_status == "ok"
    assert res_flat_ecg.ppg_polarity_used == -1
    assert res_flat_ecg.ppg is not None and res_flat_ecg.ppg.has_extended_eight


def test_p8_tolerance_and_split_below_20_groups():
    cfg = Paper1SignalConfig(n_min=10, jump_block_beats=10, jump_threshold_ms=20.0)

    # Exactly 20.0 + 0.5e-6 ms jump -> NOT a jump (within 1e-6 ms tolerance).
    r_20 = np.arange(20, dtype=float)
    pats_border_ok = [180.0] * 10 + [200.0 + 0.5e-6] * 10
    feet_ok = [float(r + p / 1000.0) for r, p in zip(r_20, pats_border_ok)]
    diag_ok = analyze_pat_diagnostics_p6_p8(r_20, feet_ok, ["ok"] * 20, cfg)
    assert diag_ok.jump_status == "ok"
    assert diag_ok.pat_median_ms is not None

    # 20.0 + 2e-6 ms jump (with slight jitter so MAD does not collapse to 0) -> pat_jump!
    jitter = np.linspace(-2.0, 2.0, 10)
    pats_jump = list(180.0 + jitter) + list(200.0 + 2e-6 + jitter)
    feet_jump = [float(r + p / 1000.0) for r, p in zip(r_20, pats_jump)]
    diag_jump = analyze_pat_diagnostics_p6_p8(r_20, feet_jump, ["ok"] * 20, cfg)
    assert diag_jump.jump_status == "pat_jump"
    assert diag_jump.pat_median_ms is None

    # Split < 20 into below_n_min (< 10) vs between_n_min_and_2k (10..19).
    r_8 = np.arange(8, dtype=float)
    d_low = analyze_pat_diagnostics_p6_p8(
        r_8, [float(r + 0.2) for r in r_8], ["ok"] * 8, cfg
    )
    assert d_low.jump_status == "below_n_min" and d_low.lost_below_2k

    r_15 = np.arange(15, dtype=float)
    d_mid = analyze_pat_diagnostics_p6_p8(
        r_15, [float(r + 0.2) for r in r_15], ["ok"] * 15, cfg
    )
    assert d_mid.jump_status == "between_n_min_and_2k" and d_mid.lost_below_2k


def test_p6_sensitivity_counts_status_changes_on_all_beats_including_out_of_range():
    # Beat at PAT = 420 ms is out_of_range under [80, 400] ms, but ok under [100, 450] ms!
    rec = _make_synthetic_recording(hr_bpm=60.0, pat_ms=420.0)
    res = extract_aurora_window_features(**rec, fixed_ppg_polarity=1)
    assert res.pat is not None
    assert res.pat.n_ok_foot == 0
    assert res.pat.n_sensitivity_status_changed >= 20


def test_ppg_hr_has_no_interval_filter_and_width_starts_at_foot():
    # Very slow 20 bpm (IBI = 3.0 s > old 2.5 s filter!) must STILL compute HR = 20 bpm!
    fs = 500.0
    t = np.arange(int(60 * fs), dtype=float) / fs
    ppg = np.zeros_like(t)
    rise_s, fall_s = 0.150, 0.500
    for foot_t in np.arange(1.0, 56.0, 3.0):  # 19 beats -> 18 intervals of 3.0 s
        u = t - foot_t
        up = (u >= 0.0) & (u <= rise_s)
        dn = (u > rise_s) & (u <= rise_s + fall_s)
        ppg[up] += 0.5 * (1.0 - np.cos(np.pi * u[up] / rise_s))
        ppg[dn] += 0.5 * (1.0 + np.cos(np.pi * (u[dn] - rise_s) / fall_s))
    feats = extract_ppg_only_features(t, ppg, fs, PAPER1_CONFIGS[0])
    assert feats.ppg_hr_bpm == pytest.approx(20.0, abs=0.5)

    # Width up-crossing MUST start from foot_t, NOT valley_idx!
    # Construct signal with a pre-foot bump at t=0.05..0.08 crossing 0.5 BEFORE foot_t=0.10,
    # and true upstroke from foot_t=0.10 to peak=0.20 (crossing 0.5 at t=0.15) then down at t=0.35.
    t_b = np.linspace(0.0, 0.5, 501)
    y_b = np.zeros_like(t_b)
    # Pre-foot bump between valley (0.0) and foot_t (0.10) reaching 0.7 at t=0.05.
    bump = (t_b >= 0.02) & (t_b <= 0.08)
    y_b[bump] = 0.7 * np.sin(np.pi * (t_b[bump] - 0.02) / 0.06)
    # True pulse from foot_t=0.10 (y=0) to peak=0.20 (y=1.0) down to 0.40 (y=0).
    up = (t_b >= 0.10) & (t_b <= 0.20)
    dn = (t_b > 0.20) & (t_b <= 0.40)
    y_b[up] = (t_b[up] - 0.10) / 0.10
    y_b[dn] = 1.0 - (t_b[dn] - 0.20) / 0.20
    # Level 0.5: up-crossing after foot_t=0.10 is at t=0.15; down-crossing is at t=0.30 -> 150 ms!
    # (If searched from valley=0.0, it would wrongly catch the bump at ~0.036 -> ~264 ms!)
    width_ms = _beat_width_at_level(t_b, y_b, 0.10, 200, 450, 0.5)
    assert width_ms == pytest.approx(150.0, abs=1.0)


def test_annotation_sampling_and_one_to_one_r_matching():
    # Start time deterministic and strictly inside [50, 95) s.
    starts = [sample_annotation_start_s(20261213, f"o00001_rec_{i}") for i in range(50)]
    assert all(50.0 <= s < 95.0 for s in starts)
    assert sample_annotation_start_s(20261213, "o00001_rec_0") == starts[0]

    # One-to-one matching: ONE auto peak at 1.005 cannot match TWO manual peaks at 1.000 & 1.010!
    m_two = [1.000, 1.010]
    res_1to1 = match_r_peaks_one_to_one(m_two, [1.005])
    assert res_1to1.n_matched == 1
    assert res_1to1.required_matches == 2  # ceil(0.8 * 2) = 2
    assert not res_1to1.correct_polarity

    # Truncated m = 7 beats requires ceil(0.8 * 7) = 6 matches.
    manual_7 = np.arange(1.0, 8.0, 1.0)
    auto_6 = manual_7[:6] + 0.002
    r_pass = match_r_peaks_one_to_one(manual_7, auto_6)
    assert r_pass.m_manual == 7
    assert r_pass.required_matches == 6
    assert r_pass.correct_polarity
    assert r_pass.median_abs_error_ms == pytest.approx(2.0, abs=1e-6)

    auto_5 = manual_7[:5] + 0.002
    r_fail = match_r_peaks_one_to_one(manual_7, auto_5)
    assert not r_fail.correct_polarity

    # m = 0 -> correct_polarity = False (reported separately, never skipped!).
    r_zero = match_r_peaks_one_to_one([], [1.0, 2.0])
    assert r_zero.m_manual == 0 and not r_zero.correct_polarity


def test_end_to_end_known_delta_pat_hr_and_log_amplitude_ratio():
    base_rec = _make_synthetic_recording(
        hr_bpm=75.0, pat_ms=210.0, ecg_sign=-1, ppg_sign=-1, ppg_scale=1.0
    )
    ret_rec = _make_synthetic_recording(
        hr_bpm=80.0, pat_ms=185.0, ecg_sign=-1, ppg_sign=-1, ppg_scale=2.0
    )

    base = extract_aurora_window_features(**base_rec)
    ret = extract_aurora_window_features(**ret_rec)
    assert base.window_status == "ok" and ret.window_status == "ok"
    assert base.ecg_polarity is not None and base.ecg_polarity.polarity == -1
    assert base.ppg_polarity_used == -1 and ret.ppg_polarity_used == -1
    assert base.ppg is not None and base.ppg.has_extended_eight

    delta = compute_delta_features(base, ret)
    assert not delta.ecg_polarity_mismatch
    assert delta.delta_pat_ms == pytest.approx(-25.0, abs=2.5)
    assert delta.delta_ppg_hr_bpm == pytest.approx(5.0, abs=0.8)
    assert delta.log_amplitude_ratio == pytest.approx(math.log(2.0), abs=0.05)


def test_filter_prepadding_never_uses_samples_at_or_after_window_end():
    clean = _make_synthetic_recording(pat_ms=200.0, spike_after_window=False)
    spiked = _make_synthetic_recording(pat_ms=200.0, spike_after_window=True)
    res_clean = extract_aurora_window_features(**clean, fixed_ppg_polarity=1)
    res_spiked = extract_aurora_window_features(**spiked, fixed_ppg_polarity=1)
    assert res_clean.pat is not None and res_spiked.pat is not None
    assert res_clean.pat.pat_median_ms == res_spiked.pat.pat_median_ms


def test_ecg_polarity_mismatch_blocks_delta_pat_but_keeps_ppg_deltas():
    base_rec = _make_synthetic_recording(pat_ms=200.0, ecg_sign=1, ppg_sign=1)
    ret_rec = _make_synthetic_recording(pat_ms=180.0, ecg_sign=-1, ppg_sign=1)
    base = extract_aurora_window_features(**base_rec, fixed_ppg_polarity=1)
    ret = extract_aurora_window_features(**ret_rec, fixed_ppg_polarity=1)
    delta = compute_delta_features(base, ret)
    assert delta.ecg_polarity_mismatch
    assert delta.delta_pat_ms is None
    assert delta.delta_rise_time_ms is not None
    assert delta.delta_ppg_hr_bpm is not None
