"""Fiducials, PAT and SQI flags of device windows (ECG 512 sps, PPG 200 sps).

Input is the output of ``session_ingest``: each channel keeps its own sample
times on the MCU clock (latency removed, PPG slot offset added). The two time
axes are joined by passing those times to ``fiducials.Channel(timestamps=...)``:
R and foot times come out on the one MCU clock and PAT = foot - R, with no
resampling and no shift of one channel onto the other.

Expected quantization (no interpolation): an R peak is a sample maximum, so its
time error is within half an ECG period (0.98 ms at 512 sps); a PPG foot picked
on a sample (valley_min) within half a PPG period (2.5 ms at 200 sps). The
tangent foot of features-sqi-v1 is sub-sample. PAT error from sampling is thus
within 0.98 + 2.5 = 3.5 ms in the worst case, before anchor jitter and the error
of the latency L.

The features and flags are those of ``features-sqi-v2`` (week04.py) and
``pat-validity-v1``, plus the hardware flags of SQI v1 section 3.3. Thresholds are
not locked (SQI v1: locked on G2). BP is never read here.
"""

from dataclasses import replace

import numpy as np
from scipy.signal import filtfilt, find_peaks, iirnotch

from software.data_io.live_monitor import adc_ceiling, led_codes
from software.device import ecg_anchor_residual as a10
from software.device import session_ingest as si
from software.feature_extraction.week04 import VERSION_V2, SignalWindow, extract_window
from software.signal_processing import fiducials as fd
from software.signal_processing.fiducials import Channel, SignalConfig
from software.signal_processing.pat_validity import (
    PatRules, classify_pat, detectable_foot_span,
)

# v2 (2026-11-21): ECG timing flags of sync_10min_test_plan.md section 11.4 (A10
# per-packet state, ECG STATUS bit 3) and no PAT for a window that has them.
# v3 (2026-11-24): ecg:lead_off from the ECG signal instead of STATUS bit 2 (on the
# breakout v2 the chip's DC lead-off flag is set with good contact too; bring-up
# report 9.10), and no PAT for a window that has it.
# v4 (2026-11-25): PAT feet anchored on R (fiducials.feet_after_r, rise-after-r-v1,
# draft device-foot-v1: docs/protocol/device_ppg_foot_definition_v1.md); the PPG-only
# features keep the feet of features-sqi-v2.
# v5 (2026-12-10): ECG samples tagged fast recovery (ETAG 001/011) keep their time
# step but not their voltage (linear interpolation between valid samples before
# filtering) and set ecg:fast_recovery, which stops PAT; a channel that leaves the
# start or the end of the window uncovered sets stream:gap; each PPG sample is
# compared with the ADC ceiling of the MAX30101 state in effect at its time, and a
# sample at 0 counts as saturated whether or not that ceiling is known; each
# channel, on its own, is filtered with up to FILTER_PAD_S of gap-free signal
# before the window and then cut back (never a sample after t0); the PAT feet
# follow the changes of fiducials.feet_after_r of the same date (bridge in
# seconds, a rise reaching its size only after the next R is ambiguous).
# v6 (2026-12-23): the direction of the QRS is checked in every window
# (ecg_orientation, the rule P4 of the paper 1 SAP): ecg:inverted and
# ecg:orientation_unclear stop PAT, nothing is turned over by software; and a
# latency L is used only on the setup it was measured on, judged for the recording
# (latency_setup_problems) and for each window (window_setup_problems):
# pat:latency_setup_differs stops PAT too, and such a window is cut on the axis
# without L. PAT also needs the clock_id of the metadata. The 50 % width needs
# min_beats beats that have one, as the other PPG features need min_beats feet; before,
# the median of a single beat passed (ppg:too_few_half_height_pulses). Two flags stop
# nothing: the motion status of the window from the wrist IMU (motion.py, added by
# scripts/device_session.py) and time:outside_checked_span, for a window that is not
# wholly inside the time since MCU start over which the ECG-PPG offset was checked
# (SAP v1 endpoint 15).
# v7 (2026-12-27): ecg:low_amplitude. An ECG without a QRS can stay far under the
# lead-off level (bring-up report 12.23; a clip or the plug without contact is suspected),
# and the peak finder then takes noise for R and can give a PAT (SYNTHETIC check of that
# date). When the median beat of the window is under ecg_amplitude.min_mv
# (ecg_amplitude_mv), its ECG counts as missing: no R, so no PAT, HR or RMSSD, and no
# direction. With too few beats to measure, the direction is unclear, so no PAT either.
# The PPG features are computed as on every cuff.
# v8 (2026-12-27): a QRS with an R and an S about as tall (RS) has a direction too.
# Above ecg_orientation.max_ratio every such window was unclear, so the person had no PAT
# at all; now the wave that comes first gives the direction when order_min_share of the
# beats agree on the order (ecg_orientation), as in P4 of the paper 1 SAP of that date.
VERSION = "device-features-v8"
# Seconds of gap-free signal before the window that the zero-phase filter may use
# (2026-12-10): its start transient then falls before the window. SYNTHETIC check
# of that date (200 sps, 0.5-8 Hz order 2): filtering the cut window alone moved
# feet by up to 1.2 ms within 0.5 s of an edge, 0.16 ms at 1-2 s, < 0.02 ms from
# 2 s on. The end of the window (t0) keeps that transient: nothing after t0 is used.
FILTER_PAD_S = 5.0
PPG_KEYS = ("0xF1", "0xF2", "0xF3", "0xF4")
# LED lock states of a window (led_lock_status) that set ppg:led_not_locked.
LOCK_NOT_HELD = ("no_lock_metadata", "not_applied", "applied_after_window_start",
                 "state_unverified", "codes_differ")
# A10 states of an ECG packet that leave its anchor unchecked or failed.
A10_NOT_OK = ("flagged", "not_yet_scored")
# Flags that stop PAT for a window (sync_10min_test_plan.md section 11.4; direction and
# setup from v6, amplitude from v7).
ECG_TIMING_FLAGS = ("ecg:timing_unverified", "ecg:afe_error")
ORIENTATION_FLAGS = {"inverted": "ecg:inverted", "unclear": "ecg:orientation_unclear"}
SETUP_FLAG = "pat:latency_setup_differs"
LOW_AMPLITUDE = "low_amplitude"   # issue of the ECG channel, so its flag is "ecg:" + it
LOW_AMPLITUDE_FLAG = f"ecg:{LOW_AMPLITUDE}"
TIME_SPAN_FLAG = "time:outside_checked_span"
PAT_BLOCKING_FLAGS = (*ECG_TIMING_FLAGS, "ecg:lead_off", "ecg:fast_recovery",
                      *ORIENTATION_FLAGS.values(), SETUP_FLAG, LOW_AMPLITUDE_FLAG)
# MAX30001 CNFG_ECG (0x15) ECG_GAIN, D17:D16 (p. 53): the full scale of
# sqi_hardware.ecg_full_scale_mv (50 mV = VREF 1 V / 20 V/V) holds for code 00 only.
ECG_GAIN_SHIFT, ECG_GAIN_20 = 16, 0
# ETAG of a valid ECG sample (000, 010 EOF; p. 65 Table 48): a fast-recovery word
# (001, 011) carries no valid voltage and stays out of the lead-off level and, from
# v5, out of the filtered ECG (ecg_values). The firmware keeps no other tag as a
# sample (firmware/drivers/max30001.c: FIFO empty ends the read, overflow and
# reserved tags are dropped).
ECG_VALID_ETAGS = (0, 2)
LEAD_OFF_KEYS = ("ecg_lead_off_abs_mv", "ecg_lead_off_hold_s", "ecg_full_scale_mv")
PAT_FOOT_KEYS = ("method", "rise_min_fraction", "ambiguous_fraction", "search_s")
ORIENTATION_KEYS = ("method", "min_beats", "max_ratio", "order_min_share",
                    "beat_half_window_s", "baseline_window_s")
ORIENTATION_METHOD = "median-beat-order-v2"
AMPLITUDE_KEYS = ("method", "min_mv", "min_beats", "notch_hz", "notch_q", "trim_s",
                  "beat_half_window_s", "baseline_window_s")
AMPLITUDE_METHOD = "median-beat-notch-v1"
FOOT_STATUSES = ("ok", "out_of_range", "no_rise", "ambiguous", "edge")
# features-sqi-v2 flags of its own R-foot pairing: kept apart as legacy diagnostics,
# since the cuff's PAT comes from the R-anchored feet (v4).
LEGACY_PAT_FLAGS = ("pat:unmatched_beats", "pat:too_few_pairs")


def pat_from_feet(r_times, feet, status, per_r, rules):
    """PAT validity of one window from ``fiducials.feet_after_r``: one record per R
    keeps its detector status; the PAT of "ok" beats goes through ``classify_pat``
    (range and MAD outlier rule). Counts: n_pairs ("ok" beats) = n_valid + n_outlier
    + ok beats outside the pat_validity range; n_out_of_range adds the detector's
    out_of_range; n_no_foot ("no_rise"), n_ambiguous, n_edge; n_unpaired_r =
    n_no_foot + n_ambiguous; R = ok + detector out_of_range + n_unpaired_r + n_edge."""
    ok = [i for i, st in enumerate(status) if st == "ok"]
    pats = [(feet[k] - r_times[i]) * 1000 for k, i in enumerate(ok)]
    result = classify_pat(pats, rules)
    result["pairs"] = [(int(i), k, float(p)) for k, (i, p) in enumerate(zip(ok, pats))]
    result["r_status"] = list(status)
    # Detector out_of_range plus any ok beat that classify_pat put out of range
    # (if pat_validity were narrower than signal.pat_*), so the counts add up.
    result["n_out_of_range"] += status.count("out_of_range")
    result["n_no_foot"] = status.count("no_rise")
    result["n_ambiguous"] = status.count("ambiguous")
    result["n_edge"] = status.count("edge")
    result["n_unpaired_r"] = result["n_no_foot"] + result["n_ambiguous"]
    result["foot_status"] = {k: status.count(k) for k in FOOT_STATUSES}
    result["pat_feet_s"] = [float(f) for f in feet]
    result["foot_per_r_s"] = [None if f is None else float(f) for f in per_r]
    if result["n_unpaired_r"]:
        result["flags"] = sorted({*result["flags"], "pat:unmatched_beats"})
    result["detector"] = fd.RISE_AFTER_R_V1
    return result


def annotate_ecg_timing(packets):
    """Add ``a10_state`` (ecg_anchor_residual.classify) to every ECG packet row,
    in place; ``hardware_flags`` refuses ECG packets without it, so the 11.4 rule
    cannot be skipped by mistake. Call once per recording, on all its packets."""
    for p, state in zip(packets, a10.classify(packets)):
        if p["channel_id"] == a10.ECG_KEY:
            p["a10_state"] = state
    return packets


def ecg_codes(words):
    """Signed 18-bit ECG samples and ETAG of MAX30001 FIFO words (schema 8)."""
    words = np.asarray(words, dtype=np.int64)
    codes = (words >> 6) & 0x3FFFF
    codes = np.where(codes >= 1 << 17, codes - (1 << 18), codes)
    return codes, (words >> 3) & 7


def _valid_codes(series, rows):
    codes, etag = ecg_codes(series.value[rows])
    return codes[np.isin(etag, ECG_VALID_ETAGS)]


def ecg_values(series, rows):
    """(ECG values, number of fast-recovery samples) of ``rows`` (v5): every sample
    keeps its time step; a sample whose ETAG is not valid gets the value
    interpolated linearly in time between the nearest valid samples (held at the
    ends), so its voltage bits never reach the filter or the R detector. NaN for
    every sample when none is valid (the channel is then flagged nonfinite)."""
    codes, etag = ecg_codes(series.value[rows])
    invalid = ~np.isin(etag, ECG_VALID_ETAGS)
    values = codes.astype(float)
    if invalid.all():
        return np.full(len(values), np.nan), int(invalid.sum())
    if invalid.any():
        t = series.t_us[rows]
        values[invalid] = np.interp(t[invalid], t[~invalid], values[~invalid])
    return values, int(invalid.sum())


def ecg_lead_off(series, start_us, end_us, sqi):
    """(flag, quality) of the window [start_us, end_us), sync test plan 11.4 and
    SQI v1 section 3.3 (decided 2026-11-24): set when a valid ECG sample of
    [start_us - hold, end_us) reaches sqi.ecg_lead_off_abs_mv, so the hold after
    the last such sample (an electrode put back) is covered. Quality:
    ``ecg_max_abs_mv``, the largest valid |ECG| of the window itself (None without
    samples; it can stay under the level while the hold flags the window), and
    ``ecg_lead_off_lookback_s``, the seconds of ECG samples seen in the hold before
    the window (under the hold after a gap or near the recording start, where an
    earlier lead-off cannot be seen)."""
    hold_us = sqi["ecg_lead_off_hold_s"] * 1e6
    scale = sqi["ecg_full_scale_mv"] / (1 << 17)
    limit = sqi["ecg_lead_off_abs_mv"] / scale
    codes = _valid_codes(series, _slice(series, start_us - hold_us, end_us))
    flag = bool(len(codes)) and bool(np.max(np.abs(codes)) >= limit)
    window = _valid_codes(series, _slice(series, start_us, end_us))
    lookback = len(_slice(series, start_us - hold_us, start_us)) / series.fs_nominal_hz
    return flag, {"ecg_max_abs_mv": float(np.max(np.abs(window)) * scale) if len(window)
                  else None, "ecg_lead_off_lookback_s": float(lookback)}


def check_ecg_gain(session, source_type):
    """Refuse a recording whose MAX30001 ran with another ECG gain than 20 V/V at
    any time of the session: the lead-off level in mV assumes it. A DEVICE
    recording must show at least one configured chip state with CNFG_ECG (0x15);
    SYNTHETIC recordings carry none and are not checked."""
    states = [s for s in (session.get("afe_config") or {}).get("MAX30001") or []
              if s.get("source") == "chip" and s.get("configured")
              and (s.get("registers") or {}).get("0x15") is not None]
    if source_type != "SYNTHETIC" and not states:
        raise ValueError("no configured MAX30001 chip state with CNFG_ECG (0x15) in the "
                         "session: the ECG gain behind the lead-off level is unverified")
    for state in states:
        value = state["registers"]["0x15"]
        gain = int(value, 16) >> ECG_GAIN_SHIFT & 3
        if gain != ECG_GAIN_20:
            raise ValueError(f"MAX30001 ECG_GAIN {gain} (CNFG_ECG {value}): the "
                             "lead-off level assumes 20 V/V (code 00)")


def load_config(config):
    """(SignalConfig, PatRules) from a device session config (the current one is
    ``configs/data/device_session_v2.json``; v1 has the same signal keys); refuses a
    config without the lead-off keys of device-features-v3, the ``pat_foot`` block
    of device-features-v4, the ``checked_time_span`` block of device-features-v6, the
    ``ecg_amplitude`` block of device-features-v7 or the ``ecg_orientation`` block of
    device-features-v8."""
    missing = [k for k in LEAD_OFF_KEYS if k not in config.get("sqi_hardware", {})]
    if missing:
        raise ValueError(f"sqi_hardware lacks {missing} (device-features-v3, "
                         "configs/data/device_session_v1.json since 2026-11-24)")
    foot = config.get("pat_foot", {})
    missing = [k for k in PAT_FOOT_KEYS if k not in foot]
    if missing or foot.get("method") != fd.RISE_AFTER_R_V1:
        raise ValueError(f"pat_foot needs {list(PAT_FOOT_KEYS)} with method "
                         f"{fd.RISE_AFTER_R_V1} (device-features-v4, 2026-11-25)")
    direction = config.get("ecg_orientation", {})
    missing = [k for k in ORIENTATION_KEYS if k not in direction]
    if missing or direction.get("method") != ORIENTATION_METHOD:
        raise ValueError(f"ecg_orientation needs {list(ORIENTATION_KEYS)} with method "
                         f"{ORIENTATION_METHOD} (device-features-v8, 2026-12-27)")
    if not {"start_us", "end_us"} <= set(config.get("checked_time_span", {})):
        raise ValueError("checked_time_span needs start_us and end_us "
                         "(device-features-v6, 2026-12-23)")
    amplitude = config.get("ecg_amplitude", {})
    missing = [k for k in AMPLITUDE_KEYS if k not in amplitude]
    if missing or amplitude.get("method") != AMPLITUDE_METHOD:
        raise ValueError(f"ecg_amplitude needs {list(AMPLITUDE_KEYS)} with method "
                         f"{AMPLITUDE_METHOD} (device-features-v7, 2026-12-27)")
    return SignalConfig(**config["signal"]), PatRules(**config["pat_validity"])


def _whole_beats(x, fs_hz, signal, rules):
    """The whole beats of a prepared ECG ``x``. QRS candidates are peaks of the energy of
    the derivative, which does not see the sign; each beat runs ``beat_half_window_s`` to
    both sides of its candidate, measured from the median level of ``baseline_window_s``
    before it."""
    width = max(1, int(round(signal.r_energy_window_s * fs_hz)))
    if len(x) <= width:
        return []
    energy = np.convolve((np.diff(x, prepend=x[0]) * fs_hz) ** 2,
                         np.ones(width) / width, mode="same")
    scale = np.quantile(energy, 0.95) - np.quantile(energy, 0.05)
    if scale <= 0:
        return []
    found, _ = find_peaks(energy, prominence=signal.prominence_fraction * scale,
                          distance=max(1, int(np.ceil(signal.refractory_s * fs_hz))))
    low, high = (int(round(s * fs_hz)) for s in rules["baseline_window_s"])
    half = int(round(rules["beat_half_window_s"] * fs_hz))
    return [x[i - half:i + half + 1] - np.median(x[i + low:i + high + 1])
            for i in found if i + low >= 0 and i + half < len(x)]


def ecg_amplitude_mv(values_mv, fs_hz, signal, rules):
    """``(size of the QRS in mV, beats)`` of a prepared ECG window in mV (v7): the
    largest excursion, up or down, of its median beat. None with fewer than ``min_beats``
    beats (an artefact larger than the beats can hide them): nothing is said about
    their size, and ``window_features`` then calls the direction unclear.

    First a zero-phase notch at ``notch_hz``: the 40 Hz low-pass leaves about 0.3 of the
    mains hum, which can be larger than a QRS. Then ``trim_s`` is cut at both ends, where
    the filters ring. Random noise has little common shape under its peaks, so its median
    beat is small even where single peaks are not; motion or strong muscle noise can
    still pass. The light of the session app uses this function on its last 10 s
    (session_app/live.py)."""
    x = np.asarray(values_mv, dtype=float)
    trim = int(round(rules["trim_s"] * fs_hz))
    if len(x) <= 2 * trim + fs_hz * signal.r_energy_window_s:
        return None, 0
    x = filtfilt(*iirnotch(rules["notch_hz"], rules["notch_q"], fs=fs_hz), x)
    beats = _whole_beats(x[trim:len(x) - trim], fs_hz, signal, rules)
    if len(beats) < rules["min_beats"]:
        return None, len(beats)
    return float(np.max(np.abs(np.median(beats, axis=0)))), len(beats)


def ecg_orientation(values, fs_hz, signal, rules):
    """``(state, ratio, order_share, beats)`` of the QRS in a prepared ECG window: state
    ``upright``, ``inverted`` or ``unclear``.

    The rule is P4 of docs/protocol/sap_paper1_v0.md, written apart so that a change
    in paper 1 never changes a device table (tests compare the two). The median beat
    points where its larger excursion goes, when the smaller one is at most ``max_ratio``
    of it. Above that (an RS complex, v8) either could be a little larger, but R comes
    before S in every beat: the direction is that of the excursion that comes first, if
    ``order_min_share`` of the beats agree on the order. ``order_share`` is the share of
    beats with the more common order, None when the order is not looked at.
    ``unclear``: no such agreement, as in noise, or fewer than ``min_beats`` whole beats.

    Swapped arm leads turn the ECG over, and the search for a maximum then takes S or Q
    for R (about 30 ms late on SYNTHETIC beats) without any other sign. The signal is
    never turned here: with the leads on the right arms a QRS that points down is an ECG
    where the largest upward peak need not be R. A Q nearly as deep as the R after it
    has the order of an RS turned over, and reads ``inverted``."""
    beats = _whole_beats(np.asarray(values, dtype=float), fs_hz, signal, rules)
    count = len(beats)
    if count < rules["min_beats"]:
        return "unclear", None, None, count
    beat = np.median(beats, axis=0)
    up, down = max(0.0, float(beat.max())), max(0.0, float(-beat.min()))
    if up == down == 0:
        return "unclear", 1.0, None, count
    ratio = min(up, down) / max(up, down)
    if ratio <= rules["max_ratio"]:
        return ("upright" if up > down else "inverted"), ratio, None, count
    lead = np.argmin(beats, axis=1) - np.argmax(beats, axis=1)
    up_first, down_first = float(np.mean(lead > 0)), float(np.mean(lead < 0))
    share = max(up_first, down_first)
    if share < rules["order_min_share"]:
        return "unclear", ratio, share, count
    return ("upright" if up_first > down_first else "inverted"), ratio, share, count


def latency_setup_problems(session, metadata, config):
    """Where a DEVICE recording as a whole differs from the setup its latencies L were
    measured on (config ``latency_setup``; Packet Schema V0.2 section 7, decided
    2026-12-06 and 2026-12-23); empty when it is the same setup.

    Compared: the board code (metadata ``device_id``), every firmware identity of the
    session (0xD1 ELF SHA-256), the time-axis model, and the L values themselves, so
    that two visits never use two different L. What can change during a recording is
    judged for each window by ``window_setup_problems``."""
    setup = config.get("latency_setup")
    if setup is None:
        return ["latency_setup"]
    problems = []
    if metadata.get("device_id") not in setup["boards"]:
        problems.append("board")
    identities = (session.get("device_info") or {}).get("identities") or []
    if not identities or any(i["elf_sha256"] not in setup["elf_sha256"].values()
                             for i in identities):
        problems.append("firmware")
    if config.get("timebase_model") != setup["timebase_model"]:
        problems.append("timebase_model")
    for key, value in setup["latency_l_us"].items():
        used = (metadata["channels"].get(key) or {}).get("latency_l_us")
        if used is not None and used != value:
            problems.append(f"latency_l_us:{key}")
    return problems


def window_setup_problems(series, rows_by_key, session, config, start_us, end_us):
    """The rest of that comparison, for the samples ``rows_by_key`` of one window
    [start_us, end_us) of a DEVICE recording (2026-12-23):

    - both AFEs ran as configured chips with the registers of the setup, from the state
      in effect at the start to the end (0xD2); a state that began after the window
      confirms nothing. The LED currents are left out: they are set per person and
      change the light, not the moment of sampling, which the chip takes from the pulse
      width and the order of the slots;
    - the chains of the window have the anchors L was measured with (``anchor_source``:
      read with the FIFO, not the SAMP edge, which has an L of its own) and a valid fit
      of the time-axis model: a chain whose segmented fit fails falls back to one line.

    Empty without the ``latency_setup`` block, which ``latency_setup_problems`` reports.
    """
    setup = config.get("latency_setup")
    if setup is None:
        return []
    problems = []
    for afe, expected in setup["registers"].items():
        states = si.states_in_effect(session, afe, start_us, end_us)
        running = [s for s in states
                   if s is not None and s["source"] == "chip" and s["configured"]]
        if len(running) < len(states):
            problems.append(f"{afe}:state_unverified")
        for address, value in expected.items():
            if any(int(s["registers"].get(address) or "-1", 16) != int(value, 16)
                   for s in running):
                problems.append(f"{afe}:{address}")
    for key, rows in rows_by_key.items():
        s = series[key]
        fits = [s.fits.get(int(c), {}) for c in np.unique(s.chain[rows])]
        if any(f.get("anchor_source") != setup["anchor_source"] for f in fits):
            problems.append(f"{key}:anchor_source")
        if any(f.get("segment_problem") for f in fits):
            problems.append(f"{key}:time_axis")
    return problems


def _slice(series, start_us, end_us):
    t = series.t_us
    keep = np.isfinite(t) & (t >= start_us) & (t < end_us)
    return np.flatnonzero(keep)


def _channel(series, rows, values, clock_id):
    return Channel(values=values, fs_hz=series.fs_nominal_hz, unit="adc_code",
                   clock_id=clock_id, timestamps=series.t_us[rows] / 1e6,
                   timestamp_unit="s",
                   processing_delay_s=0.0 if series.latency_applied else None)


def _packets_in(packets, key, chain, low, high):
    """Packets of ``key`` whose samples overlap index [low, high] of ``chain``."""
    return [p for p in packets if p["channel_id"] == key and p["chain_id"] == chain
            and p["sample_index_ext"] <= high
            and p["sample_index_ext"] + p["sample_count"] - 1 >= low]


def led_lock_status(session, start_us, end_us, study):
    """State of the locked LED codes (protocol 6.1) in the window [start_us, end_us),
    from the decoded session (SQI v1 section 3.3; fixed 2026-11-15). ``study``: the
    recording belongs to a subject (``subject_id`` set).

    - ``not_checked``: no ``ppg_led_lock`` and no subject (bring-up, SYNTHETIC);
    - ``no_lock_metadata``: a subject's recording without a lock (the LED
      calibration recording of the first session, or a metadata error);
    - ``not_applied``: no MAX30101 state of this device session carried the locked
      codes (logger issue ``ppg_led_lock_not_applied``: an MCU restart with the
      codes not sent again, say);
    - ``applied_after_window_start``: the locked codes took effect after the start;
    - ``state_unverified``: the state where the lock took effect is not found by
      sequence and generation, or the MAX30101 state in effect at the start, or one
      that began inside the window, is not a configured chip state (a fake source
      or a chip that is down); an earlier state is never carried across it;
    - ``codes_differ``: such a state has other LED codes than the state where the
      lock took effect (logger issue ``ppg_led_lock_mismatch``);
    - ``locked`` otherwise.

    Every state in ``LOCK_NOT_HELD`` sets ``ppg:led_not_locked``. The lock is the one
    of this recording's metadata; that a subject keeps the same codes in every
    session is not checked here (open, docs/protocol/device_session_pipeline.md)."""
    lock = session.get("ppg_led_lock")
    if lock is None:
        return "no_lock_metadata" if study else "not_checked"
    applied = lock.get("applied")
    if applied is None:
        return "not_applied"
    if applied["t_anchor_us"] > start_us:
        return "applied_after_window_start"
    states = sorted(((session.get("afe_config") or {}).get("MAX30101") or []),
                    key=lambda s: (s["t_anchor_us"], s["first_seq"]))
    locked = [led_codes(s["registers"]) for s in states
              if s["first_seq"] == applied["seq"]
              and s["generation"] == applied["generation"]
              and s["source"] == "chip" and s["configured"]]
    if not locked:
        return "state_unverified"
    before = [s for s in states if s["t_anchor_us"] <= start_us]
    during = [s for s in states if start_us < s["t_anchor_us"] < end_us]
    for state in before[-1:] + during:
        if not (state["source"] == "chip" and state["configured"]):
            return "state_unverified"
        if led_codes(state["registers"]) != locked[0]:
            return "codes_differ"
    return "locked"


def ppg_adc_ceilings(session, t_us):
    """ADC ceiling (``adc_ceiling``) in effect at each time of ``t_us``: that of the
    last MAX30101 state at or before it (v5; before, the last configured state of
    the whole session for every sample). NaN where no state is known yet or the
    state in effect is not a configured chip state."""
    states = sorted(((session.get("afe_config") or {}).get("MAX30101") or []),
                    key=lambda s: (s["t_anchor_us"], s["first_seq"]))
    ceilings = np.full(len(t_us), np.nan)
    if not states:
        return ceilings
    anchors = np.array([s["t_anchor_us"] for s in states], dtype=float)
    levels = np.array([adc_ceiling(s["registers"])
                       if s["source"] == "chip" and s["configured"] else np.nan
                       for s in states])
    index = np.searchsorted(anchors, np.asarray(t_us, dtype=float), side="right") - 1
    known = index >= 0
    ceilings[known] = levels[index[known]]
    return ceilings


def uncovered(series, rows, start_us, end_us, gap_factor):
    """True when the samples ``rows`` leave more than ``gap_factor`` sample periods
    of [start_us, end_us) uncovered at its start or its end (v5): a gap at an edge
    of the window, which the check between the first and the last sample misses."""
    if not len(rows):
        return True
    t = series.t_us[rows]
    limit = gap_factor * 1e6 / series.fs_nominal_hz
    return bool(t[0] - start_us > limit or end_us - t[-1] > limit)


def hardware_flags(series, rows_by_key, packets, session, colors, sqi, lock_status,
                   window_us, gap_factor):
    """SQI v1 section 3.3 flags and continuous indices for one window
    ``window_us`` = (start_us, end_us); ``lock_status`` comes from
    ``led_lock_status``; ``gap_factor`` is that of the signal config."""
    flags, quality = [], {}
    # STATUS bit 2 (ECG lead-off) is no longer a flag (device-features-v3):
    # ecg:lead_off comes from the signal, see ecg_lead_off.
    bits = {0: "afe:fifo_overflow", 6: "ppg:alc_overflow"}
    for key, rows in rows_by_key.items():
        s = series[key]
        if not len(rows):
            flags.append("stream:gap")
            continue
        if uncovered(s, rows, *window_us, gap_factor):
            flags.append("stream:gap")
        for chain in np.unique(s.chain[rows]):
            idx = s.index[rows][s.chain[rows] == chain]
            for p in _packets_in(packets, key, int(chain), idx.min(), idx.max()):
                if key == a10.ECG_KEY:
                    # Section 11.4 of the sync test plan: an ECG anchor that A10
                    # flagged or could not check yet, or an AFE error (bit 3, which
                    # includes the FIFO-mode rate check), stops PAT for the window.
                    if "a10_state" not in p:
                        raise ValueError("ECG packets lack a10_state: call "
                                         "annotate_ecg_timing on the recording first")
                    if p["a10_state"] in A10_NOT_OK:
                        flags.append("ecg:timing_unverified")
                    if p["status"] >> 3 & 1:
                        flags.append("ecg:afe_error")
                for bit, name in bits.items():
                    if p["status"] >> bit & 1 and (bit != 6 or key in PPG_KEYS):
                        flags.append(name)
            if len(np.setdiff1d(np.arange(idx.min(), idx.max() + 1), idx)):
                flags.append("stream:gap")
        if len(np.unique(s.chain[rows])) > 1:
            flags.append("stream:gap")
        if key in PPG_KEYS:
            # A sample at the ceiling of the state in effect at its time, or at 0
            # (the floor: no light left, or ambient cancellation taking all of it),
            # which needs no state (v5). The share of samples whose ceiling is not
            # known is reported apart; the fraction then counts only their floor.
            name = colors.get(key, key)
            value = s.value[rows]
            ceilings = ppg_adc_ceilings(session, s.t_us[rows])
            known = np.isfinite(ceilings)
            high = np.zeros(len(value), dtype=bool)
            high[known] = value[known] >= ceilings[known]
            fraction = float(np.mean(high | (value <= 0)))
            quality[f"{name}_saturation_fraction"] = fraction
            quality[f"{name}_ceiling_unknown_fraction"] = float(np.mean(~known))
            if fraction > sqi["adc_saturation_max_fraction"]:
                flags.append("ppg:adc_saturation")
    if lock_status in LOCK_NOT_HELD:
        flags.append("ppg:led_not_locked")
    return sorted(set(flags)), quality


def _padded_rows(series, start_us, end_us, gap_factor):
    """Rows of [start_us - FILTER_PAD_S, end_us) that run without a gap (over
    ``gap_factor`` sample periods) into the window (v5); None when the window has no
    sample or a gap of its own, which ``fiducials.prepare`` then flags on the window."""
    window = _slice(series, start_us, end_us)
    if not len(window):
        return None
    rows = _slice(series, start_us - FILTER_PAD_S * 1e6, end_us)
    t = series.t_us[rows]
    breaks = np.flatnonzero(np.diff(t) > gap_factor * 1e6 / series.fs_nominal_hz)
    first = int(breaks[-1]) + 1 if len(breaks) else 0
    if t[first] > series.t_us[window[0]]:
        return None
    return rows[first:]


def _prefiltered(series, rows, values, signal, kind, clock_id, start_us):
    """(Channel of the window, seconds of padding) from the padded ``rows``:
    oriented and filtered once by ``fiducials.prepare``, then cut back to the
    samples from ``start_us`` on. None when ``prepare`` flags the padded segment,
    or the window's own unfiltered samples (flat, missing, nonfinite, timing): a
    window flat inside, such as a PPG held at the ADC ceiling, keeps the flag it
    had before v5 instead of carrying the filter's tail from the padding."""
    t = series.t_us[rows]
    keep = t >= start_us
    _, _, issues, _ = fd.prepare(_channel(series, rows[keep], values[keep], clock_id),
                                 replace(signal, filter_mode="none"), kind)
    if issues:
        return None
    filtered, _, issues, _ = fd.prepare(_channel(series, rows, values, clock_id),
                                        signal, kind)
    if issues:
        return None
    pad_s = float((t[keep][0] - t[0]) / 1e6)
    return _channel(series, rows[keep], filtered[keep], clock_id), pad_s


def _prepared(series, rows, span, values_of, signal, kind, clock_id, start_us):
    """How one channel enters ``extract_window`` under the plain config (v5; each
    channel on its own, so the PPG features never depend on the ECG): (channel,
    seconds of padding, rows the filter used). The channel is oriented and filtered
    over its padding ``span`` (``_prefiltered``) or, failing that, over the window
    alone as before v5 (padding None). A window whose own samples fail the checks
    of ``fiducials.prepare`` (missing, flat, nonfinite, timing) goes in raw: those
    checks come before the orientation and the filter, so the plain config flags
    it as the configured one would. None when only the filter fails on the window
    (too short for it): the caller passes that issue to ``extract_window`` for this
    channel alone (2026-12-10; before, the whole ECG-colour pair went the pre-v5
    way, so the PPG features depended on the ECG). Without a filter
    (``filter_mode`` "none") there is no padding: it would change no sample."""
    if span is not None and signal.filter_mode != "none":
        padded = _prefiltered(series, span, values_of(span), signal, kind, clock_id,
                              start_us)
        if padded is not None:
            return padded[0], padded[1], span
    window = _channel(series, rows, values_of(rows), clock_id)
    filtered, _, issues, _ = fd.prepare(window, signal, kind)
    if not issues:
        return _channel(series, rows, filtered, clock_id), None, rows
    if fd.prepare(window, replace(signal, filter_mode="none"), kind)[2]:
        return window, None, rows
    return None


def window_features(cuff, series, packets, session, config, identity):
    """Features and flags of one cuff in its primary window ``[t0 - L, t0)``.

    ``identity``: subject_id, session_id, recording, raw_sha256, source_type,
    clock_id and, for a DEVICE recording, latency_setup_problems (the output of that
    function for this device session). Every PPG colour is processed;
    ``pat_ppg_color`` names the one reported as the cuff's PAT.

    v7: an ECG whose median beat is under ``ecg_amplitude.min_mv`` counts as one without a
    QRS; it gives no fiducial (``upstream_issues``), so no PAT, HR or RMSSD, and its
    direction is not judged (``ecg_orientation`` None). Too few beats to measure: the
    direction is ``unclear``.

    v6: a DEVICE window on another setup than the one L was measured on is cut, and
    its features computed, on the axis without L (``session_ingest.without_latency``)
    and gets no PAT.

    v5: each channel, on its own, is oriented and filtered over its gap-free
    samples of [t0 - L - FILTER_PAD_S, t0) and cut back to the window before any
    fiducial (``filter_pad_s`` gives the padding used, per channel); a channel that
    cannot be padded (a gap in the window or right before it) is filtered on the
    window alone, as before v5 (padding None), and the other channels keep theirs.
    A channel whose window is too short for the filter enters raw, flagged with
    that issue (``upstream_issues``), and gives no fiducial; the other channels
    keep their own preparation (2026-12-10)."""
    signal, rules = load_config(config)
    clock_id = identity["clock_id"]
    t0 = cuff["t0_us"]
    pre = config["window"]["primary_pre_s"]
    start = t0 - pre * 1e6
    colors = {key: s.name for key, s in series.items() if key in PPG_KEYS}
    rows = {key: _slice(s, start, t0) for key, s in series.items()}
    problems = [] if identity["source_type"] == "SYNTHETIC" else [
        *identity["latency_setup_problems"],
        *window_setup_problems(series, rows, session, config, start, t0)]
    # Without any L there is no PAT to stop (pat:upstream_delay_unknown says so).
    differs = bool(problems) and any(fit["latency_l_us"] is not None
                                     for s in series.values() for fit in s.fits.values())
    if differs:
        series = {key: si.without_latency(s) for key, s in series.items()}
        rows = {key: _slice(s, start, t0) for key, s in series.items()}
    lock_status = led_lock_status(session, start, t0, bool(identity.get("subject_id")))
    hw_flags, hw_quality = hardware_flags(series, rows, packets, session, colors,
                                          config["sqi_hardware"], lock_status,
                                          (start, t0), signal.gap_factor)
    if "0xE1" in series:
        check_ecg_gain(session, identity["source_type"])
        lead_off, quality = ecg_lead_off(series["0xE1"], start, t0, config["sqi_hardware"])
        hw_quality.update(quality)
        if lead_off:
            hw_flags = sorted({*hw_flags, "ecg:lead_off"})
    # Orientation and filter are already applied to the prepared channels (v5).
    plain = replace(signal, filter_mode="none", ecg_polarity=1, ppg_polarity=1)
    has_ecg = "0xE1" in series and len(rows["0xE1"]) > 0
    pads, ecg_prepared, ecg_issues = {}, None, []
    if has_ecg:
        s = series["0xE1"]
        ecg = _channel(s, rows["0xE1"], ecg_values(s, rows["0xE1"])[0], clock_id)
        span = _padded_rows(s, start, t0, signal.gap_factor)
        ecg_prepared = _prepared(s, rows["0xE1"], span, lambda r: ecg_values(s, r)[0],
                                 signal, "ecg", clock_id, start)
        if ecg_prepared is None:
            # Raw samples pass the checks, the filter does not (too short for it).
            ecg_issues = fd.prepare(ecg, signal, "ecg")[2]
        # Fast-recovery samples (ETAG 001/011) in the ECG the filter used: the window
        # and the padding actually taken, none of what lies before a gap.
        filtered_rows = rows["0xE1"] if ecg_prepared is None else ecg_prepared[2]
        _, fast = ecg_values(s, filtered_rows)
        hw_quality["ecg_fast_recovery_samples"] = fast
        if fast:
            hw_flags = sorted({*hw_flags, "ecg:fast_recovery"})
        pads[s.name] = None if ecg_prepared is None else ecg_prepared[1]
        # An ECG with an issue of its own (gap, flat, too short) gives no R anyway.
        if ecg_prepared is not None and not fd.prepare(ecg_prepared[0], plain, "ecg")[2]:
            values, fs_hz = ecg_prepared[0].values, ecg_prepared[0].fs_hz
            size_mv, beats = ecg_amplitude_mv(
                values * config["sqi_hardware"]["ecg_full_scale_mv"] / (1 << 17), fs_hz,
                signal, config["ecg_amplitude"])
            hw_quality.update(ecg_amplitude_mv=size_mv, ecg_amplitude_beats=beats)
            if size_mv is None:
                state, ratio, share, beats = "unclear", None, None, None
            elif size_mv < config["ecg_amplitude"]["min_mv"]:
                state, ratio, share, beats = None, None, None, None
                ecg_issues = [LOW_AMPLITUDE]
                hw_flags = sorted({*hw_flags, LOW_AMPLITUDE_FLAG})
            else:
                state, ratio, share, beats = ecg_orientation(
                    values, fs_hz, signal, config["ecg_orientation"])
            hw_quality.update(ecg_orientation=state, ecg_orientation_ratio=ratio,
                              ecg_orientation_order_share=share,
                              ecg_orientation_beats=beats)
            if state in ORIENTATION_FLAGS:
                hw_flags = sorted({*hw_flags, ORIENTATION_FLAGS[state]})
    if identity["source_type"] != "SYNTHETIC":
        hw_quality["latency_setup_problems"] = problems
        if differs:
            hw_flags = sorted({*hw_flags, SETUP_FLAG})
        # The nominal window decides, not the filter padding (SAP v1 endpoint 15).
        span = config["checked_time_span"]
        if start < span["start_us"] or t0 > span["end_us"]:
            hw_flags = sorted({*hw_flags, TIME_SPAN_FLAG})
    out = {"version": VERSION, "event_id": cuff["event_id"], "phase": cuff["phase"],
           "window_pre_s": pre, "hardware_flags": hw_flags,
           "hardware_quality": hw_quality, "led_lock_status": lock_status,
           "filter_pad_s": pads, "by_color": {}}
    if not has_ecg:
        # No ECG sample in the window: PPG features are still computed, so the
        # cuff can enter PPG-only on every cuff (SAP endpoint 3, section 10); PAT
        # and ECG features stay empty (added 2026-11-14). The empty channel only
        # carries the nominal ECG rate of the config as a label.
        out["missing"] = "ecg"
        out["hardware_flags"] = sorted({*hw_flags, "ecg:absent"})
        ecg = Channel(values=np.array([], dtype=np.int64),
                      fs_hz=config["expected_rates_hz"]["0xE1"], unit="adc_code",
                      clock_id=clock_id, timestamps=np.array([], dtype=float),
                      timestamp_unit="s", processing_delay_s=None)
    for key in [k for k in PPG_KEYS if k in series]:
        s = series[key]
        span = _padded_rows(s, start, t0, signal.gap_factor)
        ppg_prepared = _prepared(s, rows[key], span, lambda r, s=s: s.value[r], signal,
                                 "ppg", clock_id, start)
        upstream = {"ecg": ecg_issues, "ppg": []}
        if ppg_prepared is None:
            # Raw samples pass the checks, the filter does not (too short for it):
            # the colour enters raw with that issue, and the ECG keeps its own
            # preparation (2026-12-10).
            ppg = _channel(s, rows[key], s.value[rows[key]], clock_id)
            upstream["ppg"] = fd.prepare(ppg, signal, "ppg")[2]
            pads[s.name] = None
        else:
            ppg, pads[s.name] = ppg_prepared[0], ppg_prepared[1]
        ecg_used = ecg if ecg_prepared is None else ecg_prepared[0]
        timing_ok = not set(PAT_BLOCKING_FLAGS) & set(out["hardware_flags"])
        # No clock_id in the metadata: extract_window sets pat:clock_unverified, and
        # the PAT of the R-anchored feet below stops with it (2026-12-23).
        verified = (has_ecg and timing_ok and bool(clock_id)
                    and all(series[k].latency_applied for k in ("0xE1", key)))
        metadata = {"sample_id": f"{identity['recording']}:{cuff['event_id']}:{key}",
                    "subject_id": identity["subject_id"] or "SYN_NONE",
                    "source": f"device:{identity['recording']}",
                    "source_sha256": identity["raw_sha256"],
                    "raw_index": int(cuff["t0_event_ordinal"]), "split": "device",
                    "event_id": cuff["event_id"],
                    "source_type": identity["source_type"]}
        if identity.get("session_id"):
            metadata["session_id"] = identity["session_id"]
        window = SignalWindow(metadata, ecg_used, ppg, alignment_verified=verified,
                              alignment_basis=("MCU esp_timer anchors, per-chain line "
                                               "fit, latency L from session metadata")
                              if verified else "")
        result = extract_window(window, plain, VERSION_V2, upstream_issues=upstream)
        if 0 < result["quality"]["ppg_width50_beat_count"] < signal.min_beats:
            result["features"]["ppg_width50_median_ms"] = None
            result["flags"].append("ppg:too_few_half_height_pulses")
        validity = None
        color_flags = [f for f in result["flags"] if f not in LEGACY_PAT_FLAGS]
        legacy_flags = [f for f in result["flags"] if f in LEGACY_PAT_FLAGS]
        r = np.asarray(result["fiducials"]["r_times_s"])
        feet = np.asarray(result["fiducials"]["foot_times_s"])
        if verified and len(rows[key]) > 1 and len(r):
            try:
                detectable_foot_span(ppg.timestamps, signal.edge_s,
                                            signal.foot_lookback_s)
            except ValueError:
                # The PPG covers too little of the window for any foot (under
                # 2 x edge_s + foot_lookback_s, 0.7 s) or its times are not
                # strictly increasing: no PAT for this colour, and the session
                # goes on (fixed 2026-11-15; before, one such window stopped the
                # whole session).
                color_flags.append("pat:no_foot_span")
            else:
                # PAT feet anchored on R (v4); the PPG-only features above keep
                # their own feet, found without R.
                values, times, issues, _ = fd.prepare(ppg, plain, "ppg")
                if issues or upstream["ppg"]:
                    color_flags.append("pat:ppg_not_usable")
                else:
                    pf = config["pat_foot"]
                    feet, foot_status, per_r = fd.feet_after_r(
                        values, times, r, plain, rise_min_fraction=pf["rise_min_fraction"],
                        ambiguous_fraction=pf["ambiguous_fraction"], search_s=pf["search_s"])
                    validity = pat_from_feet(r, feet, foot_status, per_r, rules)
                    color_flags.extend(validity["flags"])
        out["by_color"][s.name] = {
            "channel": key, "features": result["features"],
            "flags": sorted(set(color_flags)), "legacy_pat_flags": legacy_flags,
            "quality": result["quality"], "fiducials": result["fiducials"],
            "pat_validity": None if validity is None else {
                k: validity[k] for k in ("version", "n_pairs", "n_valid",
                                         "n_out_of_range", "n_outlier", "n_unpaired_r",
                                         "n_no_foot", "n_edge", "median_valid_ms",
                                         "iqr_valid_ms", "flags", "pairs",
                                         "r_status", "foot_status", "pat_feet_s",
                                         "foot_per_r_s", "n_ambiguous", "detector")}}
    return out


def ecg_rmssd_ms(r_times_s, min_beats):
    """RMSSD of RR intervals (ms), the ablation's HRV (approved 2026-11-14): a rough
    estimate from as few as three R peaks, with no ectopic-beat correction."""
    rr = np.diff(np.asarray(r_times_s, dtype=float)) * 1000
    if len(rr) < max(2, min_beats - 1):
        return None
    return float(np.sqrt(np.mean(np.diff(rr) ** 2)))


def cuff_row(cuff, result, identity, color):
    """One row of the per-cuff feature table (docs/data_convention.md 4.6)."""
    chosen = result["by_color"].get(color) or {}
    features = chosen.get("features") or {}
    validity = chosen.get("pat_validity") or {}
    flags = sorted(set(result["hardware_flags"]) | set(chosen.get("flags") or []))
    r_times = (chosen.get("fiducials") or {}).get("r_times_s") or []
    return {
        "subject_id": identity["subject_id"], "session_id": identity["session_id"],
        "session_start_utc": identity.get("session_start_utc"),
        "recording": identity["recording"], "event_id": cuff["event_id"],
        "phase": cuff["phase"], "status": cuff["status"],
        "safety_stop": int(cuff["safety_stop"]),
        "led_readjusted": int(cuff["led_readjusted"]), "pilot": int(cuff["pilot"]),
        "repeat_of_event_id": cuff.get("repeat_of_event_id") or "",
        "repeat_reason": cuff.get("repeat_reason") or "",
        "sbp_mmhg": cuff["sbp_mmhg"],
        "dbp_mmhg": cuff["dbp_mmhg"], "window_pre_s": result["window_pre_s"],
        "ppg_color": color,
        "ppg_rise_time_ms": features.get("ppg_rise_time_median_ms"),
        "ppg_width50_ms": features.get("ppg_width50_median_ms"),
        "ppg_amplitude": features.get("ppg_amplitude_median"),
        "ppg_hr_bpm": features.get("ppg_hr_bpm"),
        "ecg_hr_bpm": features.get("ecg_hr_bpm"),
        "ecg_rmssd_ms": ecg_rmssd_ms(r_times, 3) if r_times else None,
        "pat_ms": validity.get("median_valid_ms"),
        "pat_sqi_v2_median_ms": features.get("pat_median_ms"),
        "pat_n_valid": validity.get("n_valid"),
        "flags": ";".join(flags + list(cuff.get("flags") or [])),
        "source_type": identity["source_type"],
    }
