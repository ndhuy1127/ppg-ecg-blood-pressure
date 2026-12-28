"""Known-answer SYNTHETIC tests for software/feature_extraction/paper1_aurora.py
(SAP paper 1 sections 4.3 and 5, parameters P1-P13, candidate configs C0-C5, the
signal configuration file, updated 2026-12-23).

Uses only synthetic waveforms; no real data or BP labels are read.
"""

from __future__ import annotations

import copy
import dataclasses
import math

import numpy as np
import pytest

from software.feature_extraction.paper1_aurora import (
    PAPER1_CONFIGS,
    TECHNICAL_ACCEPTANCE,
    Paper1SignalConfig,
    PpgPolarityResult,
    SignalConfigError,
    _beat_width_at_level,
    analyze_pat_diagnostics_p6_p8,
    check_accel_posture_p10,
    check_recording,
    check_timebase_p12,
    compute_delta_features,
    decide_dataset_ppg_polarity_p11,
    detect_ecg_polarity_and_r_peaks,
    detect_ppg_polarity_ppg_only_p11,
    detect_window_beats,
    extract_aurora_window_features,
    extract_ppg_only_features,
    filter_window_zero_phase,
    match_r_peaks_one_to_one,
    match_times_one_to_one,
    parse_signal_config,
    resolve_dataset_ppg_polarity,
    sample_annotation_start_s,
    signal_config_parameters,
    signal_config_payload,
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


@pytest.mark.parametrize("offset", [0.0, 18.2, 1234.567])
def test_rate_and_window_do_not_depend_on_float_rounding(offset):
    t = offset + np.arange(57_500) / 500.0
    fs_hz = check_timebase_p12(t, PAPER1_CONFIGS[0]).fs_hz
    assert fs_hz == 500.0
    # The sample at 110 s is outside, so a missing value there changes nothing.
    values = np.sin(2 * np.pi * 1.2 * np.arange(t.size) / 500.0)
    values[55_000:] = np.nan
    times, filtered = filter_window_zero_phase(
        t,
        values,
        band_hz=(0.5, 8.0),
        order=2,
        fs_hz=fs_hz,
        window_start_s=50.0,
        window_end_s=110.0,
        prepad_s=5.0,
    )
    assert filtered.size == 30_000
    assert (times[0], times[-1]) == (50.0, 109.998)


@pytest.mark.parametrize("level", [0.0, 0.7, 1.0, -3.3, 100.0, 1000.1, 32767.0])
def test_a_constant_channel_gives_no_beats_whatever_its_level(level):
    """A band-pass of a constant leaves rounding noise only, and the peak search scales
    itself to the window: that noise must not be read as beats (2026-12-27)."""
    rec = _make_synthetic_recording()
    flat = np.full_like(rec["optical"], level)

    no_ppg = extract_aurora_window_features(
        **{**rec, "optical": flat}, fixed_ppg_polarity=1
    )
    assert no_ppg.ecg_polarity.status == "ok"
    assert set(no_ppg.ppg.counts.values()) == {0}
    assert no_ppg.pat.n_ok_foot == 0
    # Without a locked sign there is no slope to read the sign from either.
    unsigned = extract_aurora_window_features(**{**rec, "optical": flat})
    assert unsigned.window_status == "bad_ppg_polarity"

    no_ecg = extract_aurora_window_features(**{**rec, "ekg": flat}, fixed_ppg_polarity=1)
    assert no_ecg.ecg_polarity.status == "too_few_candidates"
    assert no_ecg.pat is None and no_ecg.ppg.has_core_four


def test_a_small_signal_on_a_large_offset_is_not_taken_for_a_constant():
    t = np.arange(57_500) / 500.0
    wave = 1e-6 * np.sin(2 * np.pi * 1.2 * t)
    _, alone, _, on_offset = (
        part
        for values in (wave, 1000.0 + wave)
        for part in filter_window_zero_phase(
            t,
            values,
            band_hz=(0.5, 8.0),
            order=2,
            fs_hz=500.0,
            window_start_s=50.0,
            window_end_s=110.0,
            prepad_s=5.0,
        )
    )
    assert np.ptp(on_offset) == pytest.approx(np.ptp(alone), rel=1e-3) and np.ptp(alone) > 1e-6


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


def _qrs(t, centre, rise_s, fall_s):
    """A half cosine up to 1 at ``centre`` and down again, each side with its length."""
    u = t - centre
    up = (u >= -rise_s) & (u <= 0)
    down = (u > 0) & (u <= fall_s)
    out = np.zeros_like(t)
    out[up] = 0.5 * (1 + np.cos(np.pi * u[up] / rise_s))
    out[down] = 0.5 * (1 + np.cos(np.pi * u[down] / fall_s))
    return out


def test_beats_exactly_the_refractory_time_apart_are_all_kept():
    t = np.arange(57_500) / 500.0  # its median step is a float below 0.002
    centres = np.arange(1.0, 114.0, 0.4)  # 150 beats a minute, 200 samples apart
    # Wider than the energy window, whose envelope then has one highest sample.
    ecg = sum(_qrs(t, centre, 0.06, 0.06) for centre in centres)
    fs_hz = check_timebase_p12(t, PAPER1_CONFIGS[0]).fs_hz
    found = detect_ecg_polarity_and_r_peaks(t, ecg, fs_hz, PAPER1_CONFIGS[0])
    assert found.r_times == pytest.approx(centres)


def test_the_refractory_time_holds_again_after_the_r_are_refined():
    t = np.arange(30_000) / 500.0
    ecg = sum(_qrs(t, centre, 0.02, 0.02) for centre in np.arange(10.0, 59.0, 1.0))
    # Slow up and steep down, then steep up and slow down: the energy windows that
    # hold these beats lie more than 0.4 s apart, their R only 0.38 s.
    first, second = 5.0, 5.38
    ecg += _qrs(t, first, 0.09, 0.006) + 1.2 * _qrs(t, second, 0.006, 0.09)
    config = PAPER1_CONFIGS[0]
    found = detect_ecg_polarity_and_r_peaks(t, ecg, 500.0, config)
    early = found.r_times[found.r_times < 9.0]
    assert early == pytest.approx([second])  # the larger one stays
    shorter = dataclasses.replace(config, r_refractory_s=0.35)
    found = detect_ecg_polarity_and_r_peaks(t, ecg, 500.0, shorter)
    assert found.r_times[found.r_times < 9.0] == pytest.approx([first, second])


def _two_waves(first, second, *, beats=50, swapped=0):
    """``beats`` QRS of two waves 40 ms apart with these signed heights; in the first
    ``swapped`` beats the second wave comes first. Also returns where the waves are."""
    t = np.arange(int((beats + 2) * 500)) / 500.0
    centres = np.arange(1.0, beats + 1.0)
    ecg = np.zeros_like(t)
    for k, centre in enumerate(centres):
        early, late = (second, first) if k < swapped else (first, second)
        ecg += early * _qrs(t, centre, 0.02, 0.02)
        ecg += late * _qrs(t, centre + 0.04, 0.02, 0.02)
    return t, ecg, centres


@pytest.mark.parametrize(
    "first, second, polarity, by_order",
    [
        (1.0, -0.5, 1, False),  # R with a small S: the larger wave, as before
        (0.55, -1.0, -1, False),  # a deep S with a small R before it: still the S
        (1.0, -0.65, 1, True),
        (1.0, -0.98, 1, True),
        (1.0, -1.0, 1, True),  # equal waves have an order too
        (0.98, -1.0, 1, True),  # the S is a little larger: the R all the same
        (0.65, -1.0, 1, True),
        (-0.98, 1.0, -1, True),  # RS upside down
        (-1.0, 0.98, -1, True),
        (-0.65, 1.0, -1, True),  # a Q this deep before R looks the same (SAP)
    ],
)
def test_like_waves_take_the_direction_of_the_first(first, second, polarity, by_order):
    t, ecg, centres = _two_waves(first, second)
    found = detect_ecg_polarity_and_r_peaks(t, ecg, 500.0, PAPER1_CONFIGS[0])
    assert (found.status, found.polarity) == ("ok", polarity)
    assert found.by_wave_order is by_order
    assert found.order_share == (1.0 if by_order else None)
    heights = (first, second)
    assert found.ratio == pytest.approx(
        min(map(abs, heights)) / max(map(abs, heights)), abs=1e-6
    )
    wave = centres if np.sign(first) == polarity else centres + 0.04
    assert found.r_times == pytest.approx(wave, abs=1e-9)


@pytest.mark.parametrize(
    "swapped, polarity", [(0, 1), (10, 1), (11, 0), (39, 0), (40, -1), (50, -1)]
)
def test_the_order_counts_when_four_beats_in_five_have_it(swapped, polarity):
    t, ecg, _ = _two_waves(1.0, -0.9, swapped=swapped)
    found = detect_ecg_polarity_and_r_peaks(t, ecg, 500.0, PAPER1_CONFIGS[0])
    assert found.order_share == pytest.approx(max(swapped, 50 - swapped) / 50)
    assert found.polarity == polarity
    assert found.status == ("ok" if polarity else "ambiguous_polarity")
    assert found.by_wave_order is bool(polarity)
    assert (found.r_times.size > 0) is bool(polarity)


def test_the_order_is_looked_at_only_above_the_ratio_limit():
    t, ecg, _ = _two_waves(0.6, -1.0)
    ratio = detect_ecg_polarity_and_r_peaks(t, ecg, 500.0, PAPER1_CONFIGS[0]).ratio
    for limit, polarity in ((ratio, -1), (ratio * (1 - 1e-9), 1)):
        config = dataclasses.replace(PAPER1_CONFIGS[0], ecg_polarity_ratio_max=limit)
        found = detect_ecg_polarity_and_r_peaks(t, ecg, 500.0, config)
        assert (found.polarity, found.by_wave_order) == (polarity, polarity == 1)


def test_beats_that_cancel_out_give_no_direction():
    # One shape, copied upright and upside down, so that the median beat is exactly zero.
    # A cosine taken anew for each beat leaves its last bit, which differs between CPUs.
    # Wider than the energy window, so that every beat is found at the same sample.
    shape = _qrs(np.arange(-30, 31) / 500.0, 0.0, 0.06, 0.06)
    ecg = np.zeros(26_000)
    for k in range(50):
        ecg[500 * (k + 1) - 30 : 500 * (k + 1) + 31] = (-1) ** k * shape
    t = np.arange(ecg.size) / 500.0
    found = detect_ecg_polarity_and_r_peaks(t, ecg, 500.0, PAPER1_CONFIGS[0])
    assert (found.status, found.n_candidates) == ("ambiguous_polarity", 50)
    assert found.r_times.size == 0 and found.order_share is None


def test_noise_gets_no_direction_from_the_order():
    t = np.arange(30_000) / 500.0
    by_order, looked = 0, 0
    for seed in range(60):
        noise = np.random.default_rng(seed).normal(size=t.size)
        ecg = filter_window_zero_phase(
            t,
            noise,
            band_hz=(0.5, 40.0),
            order=2,
            fs_hz=500.0,
            window_start_s=5.0,
            window_end_s=55.0,
            prepad_s=5.0,
        )
        found = detect_ecg_polarity_and_r_peaks(*ecg, 500.0, PAPER1_CONFIGS[0])
        looked += found.order_share is not None
        by_order += found.by_wave_order
    assert looked >= 20 and by_order == 0


def test_delta_pat_keeps_one_wave_when_the_larger_one_changes():
    """The two visits differ only in which wave is a little larger. The marker stays on
    the R, so the change in PAT is the true one; the old rule had no PAT here. A visit
    whose S dominates is marked on the S and is not paired with one marked on the R."""

    def visit(r, s, pat_ms):
        rec = _make_synthetic_recording(pat_ms=pat_ms)
        t, beats = rec["t"], np.arange(0.5, 119.5, 0.8)
        ecg = np.zeros_like(t)
        for beat in beats:
            ecg += r * _qrs(t, beat, 0.02, 0.02) + s * _qrs(t, beat + 0.04, 0.02, 0.02)
        return extract_aurora_window_features(
            **{**rec, "ekg": ecg}, fixed_ppg_polarity=1
        )

    base, back = visit(1.0, -0.97, 200.0), visit(0.97, -1.0, 180.0)
    assert base.ecg_polarity.by_wave_order and back.ecg_polarity.by_wave_order
    delta = compute_delta_features(base, back)
    assert not delta.ecg_polarity_mismatch
    assert delta.delta_pat_ms == pytest.approx(-20.0, abs=1.0)

    deep_s = visit(0.3, -1.0, 180.0)
    assert (deep_s.ecg_polarity.polarity, deep_s.ecg_polarity.by_wave_order) == (-1, False)
    delta = compute_delta_features(base, deep_s)
    assert delta.ecg_polarity_mismatch and delta.delta_pat_ms is None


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


def _p8_of(pats):
    r = 50.5 + 0.8 * np.arange(len(pats))
    feet = [float(t + p / 1000.0) for t, p in zip(r, pats)]
    return analyze_pat_diagnostics_p6_p8(r, feet, ["ok"] * len(pats), PAPER1_CONFIGS[0])


STILL = 240 + 3 * np.sin(np.arange(75))


@pytest.mark.parametrize("side", [1, -1])
@pytest.mark.parametrize("beats_before", [10, 14, 25, 37, 60, 65])
def test_p8_sees_a_jump_wherever_it_is_in_the_window(beats_before, side):
    """MAD takes away the side with fewer beats: after it no jump is left to see."""
    pats = STILL + side * 60 * (np.arange(75) >= beats_before)
    found = _p8_of(pats)
    assert found.jump_status == "pat_jump" and found.pat_median_ms is None
    assert found.max_block_jump_ms == pytest.approx(60, abs=6)


def test_p8_leaves_a_few_wrong_feet_to_mad():
    """Scattered over the window, or a run after which PAT is back at its level; not a
    run so long that most beats on one side of its end are of another level."""
    rng = np.random.default_rng(8)
    scattered = STILL.copy()
    scattered[rng.permutation(75)[:15]] = rng.uniform(80, 400, 15)
    found = _p8_of(scattered)
    assert found.jump_status == "ok"
    assert found.pat_median_ms == pytest.approx(240, abs=2)

    for start, length, status in ((30, 6, "ok"), (30, 12, "ok"), (10, 25, "pat_jump")):
        run = STILL.copy()
        run[start : start + length] += 60
        assert _p8_of(run).jump_status == status


def test_p8_still_stops_a_recording_whose_feet_are_all_wrong():
    """No block of it is steady, so only the look after MAD can."""
    for seed in range(20):
        pats = np.random.default_rng(seed).uniform(80, 400, 75)
        assert _p8_of(pats).jump_status == "pat_jump"


def test_p8_counts_the_beats_of_a_steady_block():
    """Seven of ten beats within 20 ms of the median of their block."""
    for spread_out, status in ((3, "pat_jump"), (4, "ok")):
        block = np.full(10, 180.0)
        block[:spread_out] += np.array([-70.0, 120.0, -80.0, 130.0])[:spread_out]
        assert np.median(block) == 180.0
        assert _p8_of(np.r_[block, STILL[:50]]).jump_status == status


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


# ---------------------------------------------------------------------------
# Signal configuration file
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name",
    [f.name for f in dataclasses.fields(Paper1SignalConfig) if f.name != "config_id"],
)
def test_no_parameter_can_change_without_changing_the_file(name):
    base = PAPER1_CONFIGS[0]
    value = getattr(base, name)
    if isinstance(value, tuple):
        other = tuple(1.01 * v for v in value)
    else:
        other = value + 1 if isinstance(value, int) else 1.01 * value
    changed = dataclasses.replace(base, **{name: other})
    assert signal_config_parameters(changed) != signal_config_parameters(base)


def _payload(index=0, *, polarity=1, acceptance="passed") -> dict:
    return signal_config_payload(
        PAPER1_CONFIGS[index],
        dataset="aurora_bp",
        fixed_ppg_polarity=polarity,
        technical_acceptance=acceptance,
    )


@pytest.mark.parametrize("polarity", [1, -1, None])
@pytest.mark.parametrize("index", range(6))
def test_signal_config_file_gives_back_what_was_locked(index, polarity):
    for acceptance in TECHNICAL_ACCEPTANCE:
        if acceptance == "no_tuning_candidate_passed" and index:
            continue  # only C0 is reported when no candidate passes
        locked = parse_signal_config(
            _payload(index, polarity=polarity, acceptance=acceptance),
            dataset="aurora_bp",
        )
        assert locked.config is PAPER1_CONFIGS[index]
        assert locked.fixed_ppg_polarity == polarity
        assert locked.technical_acceptance == acceptance


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda p: p.pop("seed_tune"), "exactly the keys"),
        (lambda p: p.update(comment="x"), "exactly the keys"),
        (lambda p: p.update(schema_version="v0"), "schema_version"),
        (lambda p: p.update(dataset="cas_bp"), "belongs to dataset"),
        (lambda p: p.update(config_id="C6"), "is not one of"),
        (lambda p: p.update(config_id="C1"), "differ from the locked values of C1"),
        (lambda p: p["parameters"]["P7"].update(mad_k=3.5), "differ from the locked"),
        (lambda p: p["parameters"].pop("P13"), "differ from the locked"),
        (lambda p: p.update(technical_acceptance="yes"), "technical_acceptance"),
        (lambda p: p.update(ppg_polarity={"mode": "dataset", "value": 0}), "sign"),
        (lambda p: p.update(ppg_polarity={"mode": "dataset", "value": True}), "sign"),
        (lambda p: p.update(ppg_polarity=1), "sign"),
        (lambda p: p.update(seed_tune=1), "seed_tune"),
    ],
)
def test_an_edited_signal_config_file_is_refused(change, message):
    payload = copy.deepcopy(_payload())
    change(payload)
    with pytest.raises(SignalConfigError, match=message):
        parse_signal_config(payload, dataset="aurora_bp")


def test_signal_config_rules_between_fields():
    with pytest.raises(SignalConfigError, match="C0 is the reported"):
        _payload(1, acceptance="no_tuning_candidate_passed")
    # The window of CAS-BP is not registered yet, so nothing can run on it.
    with pytest.raises(SignalConfigError, match="No signal parameters"):
        parse_signal_config({**_payload(), "dataset": "cas_bp"}, dataset="cas_bp")


# ---------------------------------------------------------------------------
# One-to-one matching
# ---------------------------------------------------------------------------


def _every_matching(a, b, limit):
    """All one-to-one pairings of ``a`` with ``b``, crossing ones included."""
    if not a:
        yield ()
        return
    yield from _every_matching(a[1:], b, limit)
    for k, other in enumerate(b):
        if abs(a[0] - other) <= limit:
            for rest in _every_matching(a[1:], b[:k] + b[k + 1 :], limit):
                yield ((a[0], other), *rest)


def test_matching_is_the_best_of_every_possible_pairing():
    """Most pairs, then the smallest total deviation, then the earliest pairs (SAP
    section 5), against an exhaustive search on a grid that makes many ties."""
    rng = np.random.default_rng(20261223)
    n_ties = 0
    for _ in range(400):
        a, b = (
            tuple(sorted(rng.choice(12, size=rng.integers(1, 6), replace=False) * 5))
            for _ in range(2)
        )
        found = {}
        for pairs in _every_matching(a, b, 15):
            total = sum(abs(x - y) for x, y in pairs)
            found.setdefault((-len(pairs), total), []).append(pairs)
        best = found[min(found)]
        n_ties += len(best) > 1
        matched = match_times_one_to_one(
            [1.0 + x / 1000 for x in a], [1.0 + y / 1000 for y in b]
        )
        assert tuple((a[i], b[j]) for i, j in matched) == min(best)
    assert n_ties > 50


# ---------------------------------------------------------------------------
# What drops a recording, and what does not
# ---------------------------------------------------------------------------


def _first(recording, n_samples):
    return {name: values[:n_samples] for name, values in recording.items()}


def test_a_recording_is_dropped_for_the_first_reason_only():
    tilted = _make_synthetic_recording(duration_s=112.0, posture_tilt_deg=45.0)
    broken = {**tilted, "t": tilted["t"].copy()}
    broken["t"][100:] += 0.001
    cases = (
        (_first(broken, 30_000), "bad_timebase"),
        (_first(tilted, 54_999), "short_file"),
        (tilted, "posture_changed"),
        (_make_synthetic_recording(duration_s=112.0), None),
    )
    for recording, reason in cases:
        check = check_recording(
            recording["t"],
            recording["accel_x"],
            recording["accel_y"],
            recording["accel_z"],
            PAPER1_CONFIGS[0],
        )
        assert check.exclusion == reason
        result = extract_aurora_window_features(**recording, fixed_ppg_polarity=1)
        assert result.window_status == (reason or "ok")
        assert result.has_absolute_features == (reason is None)


@pytest.mark.parametrize("t0", [0.0, 0.1, 1234.5678])
def test_a_file_of_exactly_110_seconds_is_long_enough(t0):
    recording = _first(_make_synthetic_recording(), 55_000)
    recording["t"] = np.round(recording["t"] + t0, 6)
    result = extract_aurora_window_features(**recording, fixed_ppg_polarity=1)
    assert result.window_status == "ok"


def test_a_gap_in_one_signal_leaves_the_other():
    clean = _make_synthetic_recording(duration_s=112.0)

    def with_gap(name, at_s):
        values = clean[name].copy()
        values[int(at_s * 500)] = np.nan
        return extract_aurora_window_features(
            **{**clean, name: values}, fixed_ppg_polarity=1
        )

    no_ppg = with_gap("optical", 60.0)
    assert no_ppg.window_status == "bad_ppg_signal"
    assert no_ppg.ecg_polarity.status == "ok" and no_ppg.ppg is None
    no_ecg = with_gap("ekg", 60.0)
    assert no_ecg.window_status == "ok" and no_ecg.ecg_polarity is None
    assert no_ecg.ppg.has_core_four and no_ecg.pat is None
    # The filter reads from 45 s on and nothing from 110 s on.
    assert with_gap("optical", 45.0).window_status == "bad_ppg_signal"
    for at_s in (44.9, 110.0):
        assert with_gap("optical", at_s).window_status == "ok"


def test_steepest_point_lies_on_the_rise_of_its_own_beat():
    recording = _make_synthetic_recording(duration_s=112.0, pat_ms=200.0)
    beats = detect_window_beats(**recording, fixed_ppg_polarity=1)
    r_times = beats.ecg_polarity.r_times
    assert len(beats.steepest_per_r) == len(beats.foot_per_r) == len(r_times) > 60
    n_ok = 0
    for r, status, foot, steepest in zip(
        r_times, beats.foot_status, beats.foot_per_r, beats.steepest_per_r
    ):
        assert (foot is None) == (steepest is None)
        if status == "ok":
            n_ok += 1
            # The rise is half a cosine of 120 ms that starts 200 ms after R.
            assert foot < steepest
            assert steepest - r == pytest.approx(0.260, abs=0.004)
    assert n_ok > 60
