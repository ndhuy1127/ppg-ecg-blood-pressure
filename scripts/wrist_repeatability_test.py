"""Reproducible analysis of controlled wrist velcro-strap repeatability runs.

Bring-up tool for hardware/test_reports/2026-11-20_v1_bringup.md sections 12.22, 12.23.
Reads a packet-logger-v3 recording with operator marks (0xC1, event code 4),
checks post-Mark-1 packet continuity and MAX30101 LED states/chains, and scores
two 30 s windows (+10..40 s and +40..70 s) after each mark when sufficient span
remains before the next mark.

Signal units and bands:
- ECG (0xE1, 512 Hz): raw 18-bit signed word shifted right by 6, converted to mV
  with ``signed18 * 1000 / (20 * 2^17)``. Padded 5 s before each window,
  filtered with a zero-phase 50 Hz IIR notch (Q = 30) plus the 0.5-40 Hz
  Butterworth order-2 bandpass (zero-phase); R peaks detected via
  ``derivative_energy`` (``refractory_s = 0.35`` to match the section 12.22
  bring-up run; note ``device_session_v2.json`` uses ``0.4``). Samples whose ETAG is
  not valid are interpolated as in the session pipeline (``features.ecg_values``).
- A window is used for R, HR, feet and PAT only when the 99th percentile of its
  filtered |ECG| reaches ``ECG_MIN_P99_MV``. A lead with poor contact stays far under
  the 35 mV lead-off level, and R peaks found in its noise look like a fast heart rate
  with a wide PAT (section 12.23: 0.037-0.078 mV; 1.104 mV in the good run of 12.22).
- PPG Green (0xF1, 200 Hz): 18-bit ADC counts (full-scale ceiling 262 143).
  * ``green_amp``: median per-beat peak-to-peak on the 0.5-8 Hz zero-phase
    bandpass-filtered signal over ``[R, min(R + 0.9 s, next_R))``; null without R.
  * ``green_amp_ppg_only``: the same without the ECG, the median peak-to-peak over
    consecutive pieces one pulse period long; the period is that of the highest
    spectral peak of the filtered signal in 0.7-3 Hz (``ppg_hr_bpm``).
  * ``green_inband_rms``: RMS of the 0.5-8 Hz zero-phase bandpass-filtered
    signal inside the 30 s window (18-bit ADC counts).
  * ``green_inband_noise_floor_rms``: non-cardiac noise-floor estimate in
    0.5-8 Hz (7.5 Hz bandwidth) from the Welch PSD of the zero-mean raw green
    signal, excluding fundamental and 2nd harmonic bands (18-bit ADC counts).
  * ``green_hf_rms``: RMS of the > 10 Hz high-pass (Butterworth order 2,
    zero-phase) applied to the unfiltered raw green signal (18-bit ADC counts).
  * A green channel with a gap or no variation gets none of these numbers, only DC.
- Foot detection: ``fiducials.feet_after_r`` with draft ``device_session_v2``
  settings (``rise_min_fraction = 0.30``, ``ambiguous_fraction = 0.15``,
  ``search_s = 0.90``). Raw PAT still includes the ~30.1 ms FIFO sync offset;
  only differences within the same recording are meaningful.

No blood pressure data are read.

    python scripts/wrist_repeatability_test.py \
        --recording runs/bringup_v1/2026-12-17_w13_wrist_controlled \
        --output runs/bringup_v1/2026-12-17_logs/w13_analysis_summary.json \
        [--plot runs/bringup_v1/2026-12-17_logs/w13_summary_plot.png]
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from scipy.signal import butter, filtfilt, iirnotch, sosfiltfilt, welch

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from software.device import features as ft  # noqa: E402
from software.device import session_ingest as si  # noqa: E402
from software.signal_processing import fiducials as fd  # noqa: E402

ADC_CEILING = 262143.0
OPERATOR_CODE = 4
ALC_BIT = 6
DEFAULT_LABELS = (
    "M1: Khoa LED / muc deo chuan (dau)",
    "M2: Muc deo chuan (xac nhan)",
    "M3: Siet chat",
    "M4: Noi long",
    "M5: Thao va deo lai lan 1",
    "M6: Thao va deo lai lan 2",
)
PPG_CHANNELS = (("0xF1", "green"), ("0xF2", "red"), ("0xF3", "ir"))
PAD_S = 5.0
SKIP_S = 10.0
WINDOW_S = 30.0
ELIGIBLE_MARGIN_S = 1.0
MIN_OK_FOR_PAT = 10
ECG_NOTCH_HZ = 50.0
ECG_NOTCH_Q = 30.0
ECG_MIN_P99_MV = 0.3
ECG_MV_PER_CODE = 1000.0 / (20.0 * (1 << 17))
PPG_HF_HZ = 10.0
PPG_INBAND_HZ = (0.5, 8.0)
PPG_INBAND_BW_HZ = PPG_INBAND_HZ[1] - PPG_INBAND_HZ[0]
PPG_RATE_HZ = (0.7, 3.0)
DEFAULT_REFRACTORY_S = 0.35
FOOT_RISE_MIN = 0.30
FOOT_AMBIGUOUS = 0.15
FOOT_SEARCH_S = 0.90


def default_signal_config(refractory_s=DEFAULT_REFRACTORY_S):
    return fd.SignalConfig(
        filter_mode="zero_phase",
        ecg_band_hz=(0.5, 40.0),
        ppg_band_hz=PPG_INBAND_HZ,
        filter_order=2,
        r_method="derivative_energy",
        r_energy_threshold="quantile",
        refractory_s=refractory_s,
        prominence_fraction=0.2,
        ecg_polarity=1,
        ppg_polarity=-1,
    )


def _finite_float_or_none(value):
    if value is None:
        return None
    fval = float(value)
    return fval if np.isfinite(fval) else None


def _clean_after_start(series, t_start_us):
    valid = np.isfinite(series.t_us) & (series.t_us >= t_start_us)
    return series.t_us[valid] * 1e-6, series.value[valid]


def _pulse_rate_hz(values, fs_hz):
    """Frequency of the highest spectral peak in ``PPG_RATE_HZ``."""
    n_fft = 8 * len(values)
    power = np.abs(
        np.fft.rfft((values - np.mean(values)) * np.hanning(len(values)), n_fft)
    )
    freqs = np.fft.rfftfreq(n_fft, 1.0 / fs_hz)
    band = (freqs >= PPG_RATE_HZ[0]) & (freqs <= PPG_RATE_HZ[1])
    return float(freqs[band][np.argmax(power[band])])


def _amp_over_periods(values, fs_hz, rate_hz):
    """Median peak-to-peak over consecutive pieces one period long."""
    size = int(np.ceil(fs_hz / rate_hz))
    count = len(values) // size
    return float(np.median(np.ptp(values[: count * size].reshape(count, size), axis=1)))


def _estimate_inband_noise_floor(gv_w, fs_hz, hr_bpm):
    if len(gv_w) < 64:
        return None
    nperseg = min(1024, len(gv_w))
    freqs, pxx = welch(gv_w - float(np.mean(gv_w)), fs=fs_hz, nperseg=nperseg)
    in_band = (freqs >= PPG_INBAND_HZ[0]) & (freqs <= PPG_INBAND_HZ[1])
    f_hr = (hr_bpm / 60.0) if (hr_bpm is not None and hr_bpm > 0) else 1.4
    fund_mask = (freqs >= f_hr - 0.35) & (freqs <= f_hr + 0.35)
    harm_mask = (freqs >= 2.0 * f_hr - 0.45) & (freqs <= 2.0 * f_hr + 0.45)
    noise_bins = in_band & ~fund_mask & ~harm_mask
    if not np.any(noise_bins):
        return None
    return float(np.sqrt(float(np.median(pxx[noise_bins])) * PPG_INBAND_BW_HZ))


def analyze_window_arrays(
    ecg_t,
    ecg_mv,
    ppg_green_t,
    ppg_green_v,
    w_start_s,
    w_end_s,
    ppg_red_tv=None,
    ppg_ir_tv=None,
    ecg_fs_hz=512.0,
    ppg_fs_hz=200.0,
    cfg=None,
    pad_s=PAD_S,
):
    """Score one window from pre-extracted time/value arrays.

    Pure function suitable for direct known-answer unit testing.
    """
    if cfg is None:
        cfg = default_signal_config()
    b_notch, a_notch = iirnotch(ECG_NOTCH_HZ, ECG_NOTCH_Q, fs=ecg_fs_hz)
    sos_hf = butter(2, PPG_HF_HZ, btype="highpass", fs=ppg_fs_hz, output="sos")

    em = (ecg_t >= w_start_s - pad_s) & (ecg_t < w_end_s)
    et_pad, ev_pad = ecg_t[em], ecg_mv[em]
    if len(ev_pad) < int(ecg_fs_hz * 10):
        return None
    ev_notched = filtfilt(b_notch, a_notch, ev_pad)
    ech = fd.Channel(
        values=ev_notched,
        fs_hz=ecg_fs_hz,
        unit="mV",
        clock_id="ESP32_ESP_TIMER_US",
        timestamps=et_pad,
        timestamp_unit="s",
    )
    efilt, etimes, eflags, _ = fd.prepare(ech, cfg, "ecg")
    e_in = (etimes >= w_start_s) & (etimes < w_end_s)
    et_w, ef_w, eraw_w = etimes[e_in], efilt[e_in], ev_pad[e_in]
    ecg_p99_mv = (
        float(np.percentile(np.abs(ef_w), 99)) if len(ef_w) and not eflags else None
    )
    ecg_usable = ecg_p99_mv is not None and ecg_p99_mv >= ECG_MIN_P99_MV
    r_idx = fd.r_peaks(ef_w, et_w, ecg_fs_hz, cfg) if ecg_usable else np.array([], int)
    r_all = et_w[r_idx]
    r_in = r_all[
        (r_all >= w_start_s + ELIGIBLE_MARGIN_S)
        & (r_all <= w_end_s - ELIGIBLE_MARGIN_S)
    ]
    rr = np.diff(r_all) if len(r_all) >= 2 else np.array([])
    hr_bpm = 60.0 / float(np.median(rr)) if len(rr) else None
    rr_bad = int(np.sum((rr < 0.33) | (rr > 1.5))) if len(rr) else 0
    max_abs_ecg = float(np.max(np.abs(eraw_w))) if len(eraw_w) else None

    def _dc_pct(tv):
        if tv is None:
            return None
        pt, pv = tv
        pm = (pt >= w_start_s) & (pt < w_end_s)
        if not np.any(pm):
            return None
        return 100.0 * float(np.mean(pv[pm])) / ADC_CEILING

    gm = (ppg_green_t >= w_start_s - pad_s) & (ppg_green_t < w_end_s)
    gt_p, gv_p = ppg_green_t[gm], ppg_green_v[gm].astype(float)
    gch = fd.Channel(
        values=gv_p,
        fs_hz=ppg_fs_hz,
        unit="counts",
        clock_id="ESP32_ESP_TIMER_US",
        timestamps=gt_p,
        timestamp_unit="s",
    )
    gfilt_p, gtimes_p, gflags, _ = fd.prepare(gch, cfg, "ppg")
    g_in = (gtimes_p >= w_start_s) & (gtimes_p < w_end_s)
    gt_w, gf_w, gv_w = gtimes_p[g_in], gfilt_p[g_in], gv_p[g_in]

    # ``prepare`` gives a flagged channel back unfiltered and not turned over.
    ppg_usable = not gflags and len(gf_w) >= int(ppg_fs_hz * WINDOW_S / 2)
    green_inband_rms = green_hf_rms = green_floor_rms = None
    ppg_rate_hz = green_amp_ppg_only = None
    statuses, per_r = [], []
    if ppg_usable:
        green_inband_rms = float(np.sqrt(np.mean(gf_w**2)))
        green_hf_rms = float(np.sqrt(np.mean(sosfiltfilt(sos_hf, gv_w) ** 2)))
        ppg_rate_hz = _pulse_rate_hz(gf_w, ppg_fs_hz)
        green_amp_ppg_only = _amp_over_periods(gf_w, ppg_fs_hz, ppg_rate_hz)
        green_floor_rms = _estimate_inband_noise_floor(
            gv_w, ppg_fs_hz, hr_bpm if hr_bpm is not None else 60.0 * ppg_rate_hz
        )
        _, statuses, per_r = fd.feet_after_r(
            gf_w,
            gt_w,
            r_in,
            cfg,
            rise_min_fraction=FOOT_RISE_MIN,
            ambiguous_fraction=FOOT_AMBIGUOUS,
            search_s=FOOT_SEARCH_S,
        )
    ok_pats = [
        (foot_t - r_t) * 1000.0
        for r_t, foot_t, status in zip(r_in, per_r, statuses)
        if status == "ok" and foot_t is not None
    ]
    amps = []
    for idx, r_t in enumerate(r_in if ppg_usable else []):
        next_r = r_in[idx + 1] if idx + 1 < len(r_in) else w_end_s
        end_r = min(r_t + FOOT_SEARCH_S, next_r)
        seg = gf_w[(gt_w >= r_t) & (gt_w < end_r)]
        if len(seg) > 5:
            amps.append(float(np.ptp(seg)))
    med_amp = float(np.median(amps)) if amps else None

    pat_med = None
    pat_iqr = None
    if len(ok_pats) >= MIN_OK_FOR_PAT:
        pat_med = float(np.median(ok_pats))
        pat_iqr = float(np.percentile(ok_pats, 75) - np.percentile(ok_pats, 25))

    return {
        "n_r": int(len(r_in)),
        "n_ok": int(len(ok_pats)),
        "ok_pct": (
            100.0 * len(ok_pats) / len(r_in) if ppg_usable and len(r_in) else None
        ),
        "ecg_usable": ecg_usable,
        "ecg_p99_mv": _finite_float_or_none(ecg_p99_mv),
        "hr_bpm": _finite_float_or_none(hr_bpm),
        "ppg_hr_bpm": _finite_float_or_none(
            None if ppg_rate_hz is None else 60.0 * ppg_rate_hz
        ),
        "rr_bad": rr_bad,
        "max_abs_ecg_mv": _finite_float_or_none(max_abs_ecg),
        "dc_green": _finite_float_or_none(_dc_pct((ppg_green_t, ppg_green_v))),
        "dc_red": _finite_float_or_none(_dc_pct(ppg_red_tv)),
        "dc_ir": _finite_float_or_none(_dc_pct(ppg_ir_tv)),
        "green_amp": _finite_float_or_none(med_amp),
        "green_amp_ppg_only": _finite_float_or_none(green_amp_ppg_only),
        "green_amp_unit": "18-bit ADC counts (0xF1, 0.5-8 Hz filtered, beat p-p)",
        "green_inband_rms": _finite_float_or_none(green_inband_rms),
        "green_inband_noise_floor_rms": _finite_float_or_none(green_floor_rms),
        "green_hf_rms": _finite_float_or_none(green_hf_rms),
        "green_hf_rms_unit": "18-bit ADC counts (0xF1, unfiltered >10 Hz HP RMS)",
        "pat_med_ms": _finite_float_or_none(pat_med),
        "pat_iqr_ms": _finite_float_or_none(pat_iqr),
        "statuses": {key: statuses.count(key) for key in sorted(set(statuses))},
        "eflags": list(eflags),
        "gflags": list(gflags),
    }


def _select_session_index(loaded):
    sessions = loaded["decode"]["sessions"]
    return max(
        range(len(sessions)),
        key=lambda idx: sum(
            1 for ev in sessions[idx]["events"] if ev["data"][0] == OPERATOR_CODE
        ),
    )


def _summarize_chains(channels):
    chain_summary = {}
    for key, name in PPG_CHANNELS:
        ser = channels.get(key)
        if ser is None:
            continue
        entries = []
        for chain_id in sorted(int(cid) for cid in np.unique(ser.chain)):
            mask = ser.chain == chain_id
            vals = ser.value[mask].astype(float)
            t_valid = ser.t_us[mask]
            finite = np.isfinite(t_valid)
            dur_s = (
                float((t_valid[finite][-1] - t_valid[finite][0]) * 1e-6)
                if np.sum(finite) >= 2
                else None
            )
            entries.append(
                {
                    "chain_id": chain_id,
                    "samples": int(np.sum(mask)),
                    "duration_s": _finite_float_or_none(dur_s),
                    "dc_pct": _finite_float_or_none(
                        100.0 * float(np.mean(vals)) / ADC_CEILING
                        if len(vals)
                        else None
                    ),
                }
            )
        chain_summary[name] = entries
    return chain_summary


def _continuity_after(loaded, channels, t_m1_us):
    t_m1_s = t_m1_us * 1e-6
    out = {}
    checks = [("0xE1", "ecg", 512.0)] + [(k, n, 200.0) for k, n in PPG_CHANNELS]
    for key, name, fs_hz in checks:
        ser = channels[key]
        valid = np.isfinite(ser.t_us) & (ser.t_us >= t_m1_us)
        ts = ser.t_us[valid] * 1e-6
        vals = ser.value[valid]
        dt = np.diff(ts)
        gaps = dt[dt > 1.5 / fs_hz]
        alc = sum(
            1
            for pkt in loaded["packets"]
            if pkt["channel_id"] == key
            and pkt["t_anchor_us"] >= t_m1_us
            and (pkt["status"] >> ALC_BIT) & 1
        )
        entry = {
            "channel": key,
            "samples": int(len(ts)),
            "t_start_rel_s": float(ts[0] - t_m1_s) if len(ts) else None,
            "gaps": int(len(gaps)),
            "max_gap_ms": float(gaps.max() * 1000.0) if len(gaps) else 0.0,
            "alc_ovf_packets": int(alc),
        }
        if key == "0xE1":
            etag = ft.ecg_codes(vals)[1]
            entry["invalid_etag"] = int(np.sum(~np.isin(etag, ft.ECG_VALID_ETAGS)))
        if key.startswith("0xF"):
            entry["at_ceiling"] = int(np.sum(vals >= ADC_CEILING))
            entry["at_zero"] = int(np.sum(vals <= 0))
        out[name] = entry
    return out


def analyze_recording(recording_dir, config_path, labels=DEFAULT_LABELS):
    config = json.loads(Path(config_path).read_text(encoding="utf-8"))
    timebase_model = si.config_timebase_model(config)
    loaded = si.load_recording(recording_dir)
    session_index = _select_session_index(loaded)
    session = loaded["decode"]["sessions"][session_index]
    channels, *_ = si.session_series(
        loaded, session_index=session_index, timebase_model=timebase_model
    )
    events = si.session_events(loaded, session_index=session_index)
    op_events = [ev for ev in events if ev.get("code") == OPERATOR_CODE]
    if len(op_events) != len(labels):
        raise SystemExit(
            f"Found {len(op_events)} operator marks (code {OPERATOR_CODE}) "
            f"for {len(labels)} labels; pass --labels explicitly"
        )

    mark_times_us = [ev["t_us"] for ev in op_events]
    t_m1_s = mark_times_us[0] * 1e-6
    t_ref_us = mark_times_us[0] - int(PAD_S * 1e6)

    ecg = channels["0xE1"]
    ecg_rows = np.flatnonzero(np.isfinite(ecg.t_us) & (ecg.t_us >= t_ref_us))
    ecg_t = ecg.t_us[ecg_rows] * 1e-6
    ecg_mv = ft.ecg_values(ecg, ecg_rows)[0] * ECG_MV_PER_CODE
    ppg = {
        name: _clean_after_start(channels[key], t_ref_us) for key, name in PPG_CHANNELS
    }
    t_end_rec_s = min(ecg_t[-1], ppg["green"][0][-1])
    cfg = default_signal_config()

    conditions = []
    for idx, (m_us, label) in enumerate(zip(mark_times_us, labels)):
        m_s = m_us * 1e-6
        next_m_s = (
            mark_times_us[idx + 1] * 1e-6
            if idx + 1 < len(mark_times_us)
            else t_end_rec_s
        )
        w1_s, w1_e = m_s + SKIP_S, m_s + SKIP_S + WINDOW_S
        w2_s, w2_e = w1_e, w1_e + WINDOW_S
        res1 = (
            analyze_window_arrays(
                ecg_t,
                ecg_mv,
                ppg["green"][0],
                ppg["green"][1],
                w1_s,
                w1_e,
                ppg_red_tv=ppg["red"],
                ppg_ir_tv=ppg["ir"],
                cfg=cfg,
            )
            if w1_e <= next_m_s + 0.5
            else None
        )
        res2 = (
            analyze_window_arrays(
                ecg_t,
                ecg_mv,
                ppg["green"][0],
                ppg["green"][1],
                w2_s,
                w2_e,
                ppg_red_tv=ppg["red"],
                ppg_ir_tv=ppg["ir"],
                cfg=cfg,
            )
            if w2_e <= next_m_s + 0.5
            else None
        )
        conditions.append(
            {
                "label": label,
                "t_rel_s": float(m_s - t_m1_s),
                "span_s": float(next_m_s - m_s),
                "w1": res1,
                "w2": res2,
            }
        )

    return {
        "schema_version": "wrist-repeatability-v2",
        "recording": str(recording_dir),
        "raw_sha256": loaded["manifest"]["raw"]["sha256"],
        "session_id": session["session_id"],
        "device_session_index": session_index,
        "timebase_model": timebase_model,
        "config_path": str(config_path),
        "analysis_params": {
            "pad_s": PAD_S,
            "skip_s": SKIP_S,
            "window_s": WINDOW_S,
            "eligible_margin_s": ELIGIBLE_MARGIN_S,
            "ecg_notch_hz": ECG_NOTCH_HZ,
            "ecg_notch_q": ECG_NOTCH_Q,
            "ecg_band_hz": [0.5, 40.0],
            "ecg_min_p99_mv": ECG_MIN_P99_MV,
            "ppg_band_hz": list(PPG_INBAND_HZ),
            "ppg_rate_hz": list(PPG_RATE_HZ),
            "ppg_hf_hz": PPG_HF_HZ,
            "r_refractory_s": DEFAULT_REFRACTORY_S,
            "foot_rise_min_fraction": FOOT_RISE_MIN,
            "foot_ambiguous_fraction": FOOT_AMBIGUOUS,
            "foot_search_s": FOOT_SEARCH_S,
            "min_ok_for_pat": MIN_OK_FOR_PAT,
            "units": {
                "green_amp": "18-bit ADC counts (0xF1, 0.5-8 Hz filtered, beat p-p)",
                "green_amp_ppg_only": (
                    "18-bit ADC counts (0xF1, 0.5-8 Hz filtered, p-p per pulse period)"
                ),
                "green_inband_rms": "18-bit ADC counts (0xF1, 0.5-8 Hz filtered RMS)",
                "green_inband_noise_floor_rms": (
                    "18-bit ADC counts (0xF1, Welch non-cardiac floor in 0.5-8 Hz)"
                ),
                "green_hf_rms": "18-bit ADC counts (0xF1, unfiltered >10 Hz HP RMS)",
                "dc_pct": "percent of 18-bit ceiling (262143)",
            },
        },
        "max30101_states": session["afe_config"]["MAX30101"],
        "ppg_chains": _summarize_chains(channels),
        "continuity_after_mark1": _continuity_after(loaded, channels, mark_times_us[0]),
        "conditions": conditions,
        "plot_context": {
            "green_t_rel_s": (ppg["green"][0][::20] - t_m1_s).tolist(),
            "green_dc_pct": (100.0 * ppg["green"][1][::20] / ADC_CEILING).tolist(),
        },
    }


def _save_plot(result, out_png):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    conditions = result["conditions"]
    fig, axes = plt.subplots(3, 1, figsize=(13, 9), sharex=False)

    g_rel = result["plot_context"]["green_t_rel_s"]
    g_dc = result["plot_context"]["green_dc_pct"]
    axes[0].plot(g_rel, g_dc, lw=0.8, color="#2ca02c", label="Green DC (%)")
    y_hi = max(g_dc) * 0.92 if g_dc else 2.5
    for idx, cond in enumerate(conditions):
        axes[0].axvline(cond["t_rel_s"], color="k", ls="--", alpha=0.6)
        axes[0].text(cond["t_rel_s"] + 2, y_hi, f"M{idx + 1}", fontsize=9)
    axes[0].set_ylabel("Green DC (%)")
    axes[0].set_xlabel("Time since Mark 1 (s)")
    axes[0].set_title(
        f"Wrist Repeatability (session {result['session_id']}, "
        f"raw {result['raw_sha256'][:12]}...)"
    )
    axes[0].grid(True, alpha=0.3)

    x_pos = np.arange(len(conditions))
    short_labels = [cond["label"].split(" (")[0][:14] for cond in conditions]

    def _mean_pair(cond, key):
        vals = [
            win[key]
            for win in (cond["w1"], cond["w2"])
            if win is not None and win[key] is not None
        ]
        return float(np.mean(vals)) if vals else np.nan

    amps_m = [_mean_pair(cond, "green_amp_ppg_only") for cond in conditions]
    oks_m = [_mean_pair(cond, "ok_pct") for cond in conditions]
    pats_m = [_mean_pair(cond, "pat_med_ms") for cond in conditions]
    pat_iqrs = [_mean_pair(cond, "pat_iqr_ms") for cond in conditions]

    ax2 = axes[1]
    ax2.bar(
        x_pos - 0.18,
        amps_m,
        width=0.35,
        color="#2ca02c",
        label="Green 0.5-8 Hz p-p per pulse period (ADC counts)",
    )
    ax2_r = ax2.twinx()
    ax2_r.plot(x_pos, oks_m, "bo-", lw=2, label="Foot ok (%)")
    ax2_r.set_ylim(0, 110)
    ax2_r.set_ylabel("ok (%)")
    ax2.set_ylabel("Green amp (ADC counts)")
    ax2.set_xticks(x_pos)
    ax2.set_xticklabels(short_labels)
    ax2.grid(True, alpha=0.3)
    ax2.legend(loc="upper left")
    ax2_r.legend(loc="upper right")

    yerr = np.array([iqr / 2.0 if np.isfinite(iqr) else 0.0 for iqr in pat_iqrs])
    axes[2].errorbar(
        x_pos,
        pats_m,
        yerr=yerr,
        fmt="ro-",
        capsize=5,
        lw=2,
        label="Raw PAT median +/- IQR/2 (ms)",
    )
    axes[2].set_xticks(x_pos)
    axes[2].set_xticklabels(short_labels)
    axes[2].set_ylabel("Raw PAT (ms)")
    axes[2].grid(True, alpha=0.3)
    axes[2].legend(loc="upper right")

    fig.tight_layout()
    fig.savefig(out_png, dpi=140)
    plt.close(fig)


def unusable_ecg_windows(result):
    """Text per scored window whose ECG shows no QRS."""
    lines = []
    for idx, cond in enumerate(result["conditions"], start=1):
        for name in ("w1", "w2"):
            win = cond[name]
            if win is not None and not win["ecg_usable"]:
                level = win["ecg_p99_mv"]
                shown = "not measurable" if level is None else f"{level:.3f} mV"
                lines.append(f"M{idx} {name.upper()}: p99 |ECG| {shown}")
    return lines


def write_json_exclusive(path, payload):
    out_path = Path(path)
    if out_path.exists():
        raise FileExistsError(f"Output already exists; refusing overwrite: {out_path}")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2, allow_nan=False) + "\n"
    out_path.write_text(text, encoding="utf-8", newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--recording", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--plot", type=Path, default=None)
    parser.add_argument(
        "--labels",
        default=",".join(DEFAULT_LABELS),
        help="Comma-separated labels matching operator marks (code 4) in order",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=REPO / "configs/data/device_session_v2.json",
    )
    args = parser.parse_args()

    if args.output.exists():
        raise SystemExit(f"Output already exists; refusing overwrite: {args.output}")
    if args.plot is not None and args.plot.exists():
        raise SystemExit(f"Plot already exists; refusing overwrite: {args.plot}")

    labels = [item.strip() for item in args.labels.split(",") if item.strip()]
    result = analyze_recording(args.recording, args.config, labels=labels)
    plot_ctx = result.pop("plot_context")
    write_json_exclusive(args.output, result)
    print(f"Wrote {args.output}")
    no_qrs = unusable_ecg_windows(result)
    if no_qrs:
        print(
            f"WARNING: no HR, foot or PAT in {len(no_qrs)} windows, their ECG is under "
            f"{ECG_MIN_P99_MV} mV (check the electrodes): " + "; ".join(no_qrs)
        )

    if args.plot is not None:
        args.plot.parent.mkdir(parents=True, exist_ok=True)
        result["plot_context"] = plot_ctx
        _save_plot(result, args.plot)
        print(f"Wrote {args.plot}")


if __name__ == "__main__":
    main()
