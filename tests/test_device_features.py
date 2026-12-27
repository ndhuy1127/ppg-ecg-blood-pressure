"""Device-rate fiducials, PAT and SQI flags on SYNTHETIC recordings with known PAT.

ECG 512 sps, PPG 200 sps (three slots), each channel on its own clock and
timestamps; the generator's PPG upstroke is linear, so the tangent foot equals the
set onset and the PAT error left is the R-peak quantization (half an ECG period,
0.98 ms) plus the anchor fit (tens of us).
"""

import copy
import json
from dataclasses import replace

import numpy as np
import pytest

from software.device import features as fe
from software.device import session_ingest as si
from software.device.synthetic_session import SessionSpec
from tests.device_fixtures import DEVICE_CONFIG, make_recording

CONFIG = json.loads(DEVICE_CONFIG.read_text())
# The time-axis tests run without filtering, so the tangent foot on the linear
# upstroke equals the set onset; the zero-phase band-pass of the config rounds the
# corner of that upstroke (tested separately below).
NO_FILTER = copy.deepcopy(CONFIG)
NO_FILTER["signal"]["filter_mode"] = "none"
ECG_HALF_PERIOD_MS = 0.5 / 512 * 1000
FIT_MS = 0.15
# Filtered PAT on the generator's pulse, measured 2026-11-15: mean error +1.2 ms,
# largest 2.7 ms (the band-pass rounds the corner at the onset). A guard against
# regressions on SYNTHETIC data, not a validation of the filter.
FILTERED_PAT_MS = 3.0
CLEAN = dict(ppg_noise_sd=0.0, ecg_noise_sd=0.0)


def _run(tmp_path, spec, t0_s=70.0, color="green", config=CONFIG, subject=None,
         session_update=None, mutate_packets=None, mutate_series=None,
         source_type="SYNTHETIC", setup_problems=(), clock_id="SYN_ESP_TIMER_US"):
    directory, truth = make_recording(tmp_path, spec)
    recording = si.load_recording(directory)
    series, _, flags = si.session_series(recording)
    if mutate_series is not None:
        mutate_series(series)
    events = si.session_events(recording)
    cuff = {"event_id": "E01", "phase": "M0", "status": "valid", "safety_stop": False,
            "led_readjusted": False, "pilot": False, "note": "", "device_session_id": 1,
            "t0_event_ordinal": [e["event_ordinal"] for e in events if e["code"] == 1][0],
            "phase_mark_event_ordinal": None, "cuff_end_event_ordinal": None,
            "sbp_mmhg": 120.0, "dbp_mmhg": 80.0, "pulse_rate_bpm": None}
    window = si.cuff_windows([cuff], events, config["window"])[0]
    session = {**recording["decode"]["sessions"][0], **(session_update or {})}
    identity = {"subject_id": subject, "session_id": "S001" if subject else None,
                "recording": "rec", "raw_sha256": recording["manifest"]["raw"]["sha256"],
                "source_type": source_type, "clock_id": clock_id,
                "latency_setup_problems": list(setup_problems)}
    if mutate_packets is not None:
        mutate_packets(recording["packets"])
    packets = [p for p in fe.annotate_ecg_timing(recording["packets"])
               if p["chain_id"] is not None]
    result = fe.window_features(window, series, packets, session, config, identity)
    return result, result["by_color"].get(color), truth, flags


def _pat_errors(chosen, truth):
    r_true = np.array(truth["r_us"]) / 1e6
    r = np.array(chosen["fiducials"]["r_times_s"])
    pairs = chosen["pat_validity"]["pairs"]
    errors = [pat - truth["pat_ms"][int(np.argmin(np.abs(r_true - r[i])))]
              for i, _, pat in pairs]
    return np.array(errors)


@pytest.mark.parametrize("spec", [
    SessionSpec(duration_s=80, events=((1, 70.0),), **CLEAN),
    SessionSpec(duration_s=80, events=((1, 70.0),), pat_profile=((0, 170), (80, 260)),
                hr_bpm=83, **CLEAN),
    SessionSpec(duration_s=80, events=((1, 70.0),), ppg_clock_ppm=3000,
                ecg_clock_ppm=-60, pat_profile=((0, 150), (40, 150), (40.01, 210)),
                **CLEAN),
], ids=["constant", "drifting", "clock_skew_and_step"])
def test_pat_matches_the_set_value_within_quantization(tmp_path, spec):
    result, chosen, truth, flags = _run(tmp_path, spec, config=NO_FILTER)
    assert flags == [] and result["hardware_flags"] == []
    errors = _pat_errors(chosen, truth)
    assert chosen["pat_validity"]["n_pairs"] >= 30
    assert np.max(np.abs(errors)) <= ECG_HALF_PERIOD_MS + FIT_MS
    assert chosen["flags"] == []
    # Same PAT from every colour: the slot offset is added before fiducials.
    for color in ("red", "ir"):
        other = result["by_color"][color]
        assert np.max(np.abs(_pat_errors(other, truth))) <= ECG_HALF_PERIOD_MS + FIT_MS


def test_missed_ppg_beat_is_flagged(tmp_path):
    spec = SessionSpec(duration_s=80, events=((1, 70.0),), missed_ppg_beats=(60,),
                       **CLEAN)
    _, chosen, truth, _ = _run(tmp_path, spec)
    assert "pat:unmatched_beats" in chosen["flags"]
    validity = chosen["pat_validity"]
    assert validity["n_no_foot"] == 1
    missed_r = truth["r_us"][60] / 1e6
    r = np.array(chosen["fiducials"]["r_times_s"])
    index = int(np.argmin(np.abs(r - missed_r)))
    assert abs(r[index] - missed_r) < 0.002
    assert validity["r_status"][index] == "no_rise"  # rise-after-r-v1 status


def test_noisy_span_is_flagged_and_clean_window_is_not(tmp_path):
    clean = SessionSpec(duration_s=80, events=((1, 70.0),))
    _, chosen, _, _ = _run(tmp_path / "clean", clean)
    assert chosen["flags"] == []
    noisy = SessionSpec(duration_s=80, events=((1, 70.0),), noisy_spans_s=((50, 60),))
    _, chosen, _, _ = _run(tmp_path / "noisy", noisy)
    assert {"ppg:shape_inconsistent", "pat:unmatched_beats"} & set(chosen["flags"])


def test_lost_packet_in_window_is_a_stream_gap(tmp_path):
    # Window [40, 70) s; PPG packet 1375 holds samples 11000-11007, about 55 s.
    spec = SessionSpec(duration_s=80, events=((1, 70.0),), drop_packets=(("0xF1", 1375),),
                       **CLEAN)
    result, chosen, _, _ = _run(tmp_path, spec)
    assert "stream:gap" in result["hardware_flags"]
    assert "ppg:time_gap" in chosen["flags"]
    assert chosen["features"]["pat_median_ms"] is None
    # The other slots kept every packet.
    assert result["by_color"]["red"]["flags"] == []


def test_window_without_ecg_keeps_ppg_features(tmp_path):
    # SAP section 10 and endpoint 3: a cuff without ECG still gets its PPG
    # features (PPG-only on every cuff); PAT and ECG features stay empty.
    spec = SessionSpec(duration_s=80, events=((1, 70.0),), **CLEAN)
    directory, _ = make_recording(tmp_path, spec)
    recording = si.load_recording(directory)
    series, _, _ = si.session_series(recording)
    events = si.session_events(recording)
    _, with_ecg, _, _ = _run(tmp_path / "ref", spec)
    del series["0xE1"]
    cuff = {"event_id": "E01", "phase": "M0", "status": "valid", "safety_stop": False,
            "led_readjusted": False, "pilot": False, "note": "", "device_session_id": 1,
            "t0_event_ordinal": [e["event_ordinal"] for e in events if e["code"] == 1][0],
            "phase_mark_event_ordinal": None, "cuff_end_event_ordinal": None,
            "sbp_mmhg": 120.0, "dbp_mmhg": 80.0, "pulse_rate_bpm": None}
    window = si.cuff_windows([cuff], events, CONFIG["window"])[0]
    identity = {"subject_id": None, "session_id": None, "recording": "rec",
                "raw_sha256": recording["manifest"]["raw"]["sha256"],
                "source_type": "SYNTHETIC", "clock_id": "SYN_ESP_TIMER_US"}
    packets = [p for p in fe.annotate_ecg_timing(recording["packets"])
               if p["chain_id"] is not None]
    result = fe.window_features(window, series, packets,
                                recording["decode"]["sessions"][0], CONFIG, identity)
    assert result["missing"] == "ecg" and "ecg:absent" in result["hardware_flags"]
    chosen = result["by_color"]["green"]
    for name in ("ppg_rise_time_median_ms", "ppg_width50_median_ms",
                 "ppg_amplitude_median", "ppg_hr_bpm"):
        assert chosen["features"][name] == pytest.approx(with_ecg["features"][name])
    assert chosen["features"]["ecg_hr_bpm"] is None
    assert chosen["features"]["pat_median_ms"] is None and chosen["pat_validity"] is None
    row = fe.cuff_row(window, result, identity, "green")
    assert row["pat_ms"] is None and row["ppg_hr_bpm"] is not None
    assert "ecg:absent" in row["flags"].split(";")


def test_unknown_latency_blocks_pat(tmp_path):
    spec = SessionSpec(duration_s=80, events=((1, 70.0),), **CLEAN)
    directory, _ = make_recording(tmp_path, spec)
    recording = si.load_recording(directory)
    recording["metadata"]["channels"]["0xF1"]["latency_l_us"] = None
    series, _, flags = si.session_series(recording)
    assert "0xF1:latency_unknown" in flags
    assert not series["0xF1"].latency_applied


def test_ecg_codes_are_signed_18_bit():
    words = np.array([(5 << 6) | (1 << 3), ((-5) & 0x3FFFF) << 6])
    codes, etag = fe.ecg_codes(words)
    assert codes.tolist() == [5, -5] and etag.tolist() == [1, 0]


def test_quantization_bound_is_what_the_docs_state():
    assert ECG_HALF_PERIOD_MS == pytest.approx(0.977, abs=1e-3)
    assert 0.5 / 200 * 1000 == 2.5


def test_baseline_wander_needs_the_configured_filter(tmp_path):
    # Wander of about 3 R heights (ECG) and 4 pulse heights (PPG) peak to peak: the
    # prominence threshold (0.2 x the window's range) then hides most beats unless
    # the 0.5 Hz high-pass of the config removes the wander (added 2026-11-15).
    # The generator's R peak is 30 000 codes (about 11 mV), so this wander reaches
    # about 46 mV, beyond the physical range the lead-off rule targets: the rule is
    # set to full scale here (a code never reaches it) and tested below.
    spec = SessionSpec(duration_s=80, events=((1, 70.0),), ecg_wander=1.5,
                       ppg_wander=2.0, **CLEAN)
    no_filter, config = (copy.deepcopy(c) for c in (NO_FILTER, CONFIG))
    for c in (no_filter, config):
        c["sqi_hardware"]["ecg_lead_off_abs_mv"] = c["sqi_hardware"]["ecg_full_scale_mv"]
    _, raw, _, _ = _run(tmp_path / "none", spec, config=no_filter)
    assert CONFIG["signal"]["filter_mode"] == "zero_phase"
    _, filtered, truth, _ = _run(tmp_path / "filtered", spec, config=config)
    assert len(raw["fiducials"]["r_times_s"]) < len(filtered["fiducials"]["r_times_s"]) / 2
    assert filtered["flags"] == [] and filtered["pat_validity"]["n_valid"] >= 30
    assert np.max(np.abs(_pat_errors(filtered, truth))) <= FILTERED_PAT_MS


def test_ppg_that_stops_early_in_the_window_does_not_stop_the_session(tmp_path):
    # Every PPG packet from 1008 on (about 40.3 s) is lost: the window [40, 70) s
    # keeps 0.32 s of PPG, under 2 x edge_s + foot_lookback_s = 0.7 s. Before
    # 2026-11-15 this raised and stopped the whole session.
    drop = tuple((key, seq) for key in ("0xF1", "0xF2", "0xF3")
                 for seq in range(1008, 2000))
    spec = SessionSpec(duration_s=80, events=((1, 70.0),), drop_packets=drop, **CLEAN)
    result, chosen, _, _ = _run(tmp_path, spec)
    assert len(chosen["fiducials"]["r_times_s"]) > 20
    assert chosen["pat_validity"] is None and "pat:no_foot_span" in chosen["flags"]
    row = fe.cuff_row({"event_id": "E01", "phase": "M0", "status": "valid",
                       "safety_stop": False, "led_readjusted": False, "pilot": False,
                       "sbp_mmhg": 120.0, "dbp_mmhg": 80.0}, result,
                      {"subject_id": None, "session_id": None, "recording": "rec",
                       "source_type": "SYNTHETIC"}, "green")
    assert row["pat_ms"] is None and "pat:no_foot_span" in row["flags"].split(";")


def _state(seq, t_us, codes, generation, source="chip", configured=True):
    red, ir, green = codes
    return {"first_seq": seq, "t_anchor_us": t_us, "source": source,
            "configured": configured, "generation": generation,
            "registers": {"0x0C": f"0x{red:02X}", "0x0D": f"0x{ir:02X}",
                          "0x0E": f"0x{green:02X}", "0x0F": f"0x{green:02X}"}}


def test_led_lock_status_covers_every_case():
    locked, other = (40, 44, 18), (48, 44, 18)
    states = [_state(5, 1_000_000, (36, 36, 18), 1),  # boot defaults
              _state(9, 2_000_000, locked, 2),  # the lock takes effect
              _state(20, 50_000_000, other, 3),  # codes changed after the lock
              _state(30, 80_000_000, locked, 4)]  # locked codes sent again
    session = {"afe_config": {"MAX30101": states},
               "ppg_led_lock": {"applied": {"seq": 9, "t_anchor_us": 2_000_000,
                                            "generation": 2}}}
    status = fe.led_lock_status
    assert status(session, 10e6, 40e6, True) == "locked"
    assert status(session, 20e6, 50e6, True) == "locked"  # [start, t0) excludes t0
    assert status(session, 40e6, 60e6, True) == "codes_differ"  # change inside
    assert status(session, 55e6, 70e6, True) == "codes_differ"  # change before start
    assert status(session, 85e6, 95e6, True) == "locked"
    assert status(session, 1.5e6, 30e6, True) == "applied_after_window_start"
    assert status({**session, "ppg_led_lock": {"applied": None}},
                  10e6, 40e6, False) == "not_applied"
    assert status({**session, "ppg_led_lock": None}, 10e6, 40e6, True) == "no_lock_metadata"
    assert status({**session, "ppg_led_lock": None}, 10e6, 40e6, False) == "not_checked"
    down = states[:2] + [_state(15, 30_000_000, locked, 2, configured=False)]
    assert status({**session, "afe_config": {"MAX30101": down}},
                  31e6, 40e6, True) == "state_unverified"
    wrong_generation = {**session, "ppg_led_lock": {"applied": {
        "seq": 9, "t_anchor_us": 2_000_000, "generation": 3}}}
    assert status(wrong_generation, 10e6, 40e6, True) == "state_unverified"
    for name in ("no_lock_metadata", "not_applied", "applied_after_window_start",
                 "state_unverified", "codes_differ"):
        assert name in fe.LOCK_NOT_HELD
    assert not {"locked", "not_checked"} & set(fe.LOCK_NOT_HELD)


def test_led_not_locked_reaches_the_cuff_row(tmp_path):
    spec = SessionSpec(duration_s=80, events=((1, 70.0),), **CLEAN)
    # SYNTHETIC recordings have no lock: no subject, nothing to check.
    result, _, _, _ = _run(tmp_path / "plain", spec)
    assert result["led_lock_status"] == "not_checked"
    assert "ppg:led_not_locked" not in result["hardware_flags"]
    # A subject's recording whose lock never took effect (an MCU restart, say).
    result, _, _, _ = _run(tmp_path / "study", spec, subject="SYN_A",
                           session_update={"ppg_led_lock": {"applied": None}})
    assert result["led_lock_status"] == "not_applied"
    assert "ppg:led_not_locked" in result["hardware_flags"]
    row = fe.cuff_row({"event_id": "E01", "phase": "M0", "status": "valid",
                       "safety_stop": False, "led_readjusted": False, "pilot": False,
                       "sbp_mmhg": 120.0, "dbp_mmhg": 80.0}, result,
                      {"subject_id": "SYN_A", "session_id": "S001", "recording": "rec",
                       "source_type": "SYNTHETIC"}, "green")
    assert "ppg:led_not_locked" in row["flags"].split(";")


def test_slot_spacing_is_the_datasheet_table():
    # MAX30101 p. 22 Table 11, as copied in Packet Schema V0.1 section 7; the
    # ingest no longer takes it from the SYNTHETIC generator (2026-11-15), and A4
    # checks it on the bench (sync_10min_test_plan.md section 9).
    from software.device.max30101 import SLOT_SPACING_US
    assert SLOT_SPACING_US == {0: 427, 1: 525, 2: 720, 3: 1107}
    assert si.SLOT_SPACING_US is SLOT_SPACING_US


# ECG timing rule of sync_10min_test_plan.md section 11.4 (device-features-v2): a
# window whose ECG packets A10 flagged or could not check yet, or that carry
# STATUS bit 3, gets no PAT; PPG features stay (the cuff can still enter PPG-only).

def _ecg_in(packets, start_s, end_s, start_us=1_000_000):
    return [p for p in packets if p["channel_id"] == "0xE1"
            and start_us + start_s * 1e6 <= p["t_anchor_us"] < start_us + end_s * 1e6]


def _no_pat_but_ppg(result, chosen, flag):
    assert flag in result["hardware_flags"]
    assert chosen["pat_validity"] is None and chosen["features"]["pat_median_ms"] is None
    assert chosen["features"]["ppg_hr_bpm"] is not None
    row = fe.cuff_row({"event_id": "E01", "phase": "M0", "status": "valid",
                       "safety_stop": False, "led_readjusted": False, "pilot": False,
                       "sbp_mmhg": 120.0, "dbp_mmhg": 80.0}, result,
                      {"subject_id": None, "session_id": None, "recording": "rec",
                       "source_type": "SYNTHETIC"}, "green")
    assert row["pat_ms"] is None and flag in row["flags"]


def test_clean_window_after_10_s_keeps_pat(tmp_path):
    result, chosen, _, _ = _run(tmp_path, SessionSpec(duration_s=80, events=((1, 70.0),),
                                                      **CLEAN))
    assert not set(fe.ECG_TIMING_FLAGS) & set(result["hardware_flags"])
    assert chosen["pat_validity"]["n_valid"] > 0


def test_window_in_the_first_10_s_of_the_chain_has_no_pat(tmp_path):
    # Window [5 s, 35 s): its first packets have under 10 s of history.
    spec = SessionSpec(duration_s=40, events=((1, 35.0),), **CLEAN)
    result, chosen, _, _ = _run(tmp_path, spec)
    _no_pat_but_ppg(result, chosen, "ecg:timing_unverified")


def test_anchor_step_flagged_by_a10_stops_pat(tmp_path):
    def step(packets):
        for p in _ecg_in(packets, 50.0, 80.0):
            p["t_anchor_us"] += 1953  # one ECG sample late from 50 s on
    result, chosen, _, _ = _run(tmp_path, SessionSpec(duration_s=80, events=((1, 70.0),),
                                                      **CLEAN), mutate_packets=step)
    _no_pat_but_ppg(result, chosen, "ecg:timing_unverified")


def test_ecg_afe_error_bit_stops_pat(tmp_path):
    def bit3(packets):
        _ecg_in(packets, 55.0, 56.0)[0]["status"] |= 1 << 3
    result, chosen, _, _ = _run(tmp_path, SessionSpec(duration_s=80, events=((1, 70.0),),
                                                      **CLEAN), mutate_packets=bit3)
    _no_pat_but_ppg(result, chosen, "ecg:afe_error")


@pytest.mark.parametrize("channel, bit, flags", [
    ("0xE1", 0, ["afe:fifo_overflow"]), ("0xF1", 0, ["afe:fifo_overflow"]),
    ("0xF1", 6, ["ppg:alc_overflow"]),
    ("0xE1", 6, []),  # bit 6 has a meaning for the PPG only
])
@pytest.mark.parametrize("at_s, inside", [(55.0, True), (35.0, False)])
def test_overflow_bits_are_flagged_in_their_window_only(tmp_path, channel, bit, flags,
                                                        at_s, inside):
    def overflow(packets):
        one = [p for p in packets if p["channel_id"] == channel
               and p["t_anchor_us"] >= 1_000_000 + at_s * 1e6][0]
        one["status"] |= 1 << bit
    result, chosen, _, _ = _run(tmp_path, SessionSpec(duration_s=80, events=((1, 70.0),),
                                                      **CLEAN), mutate_packets=overflow)
    assert result["hardware_flags"] == (flags if inside else [])
    assert chosen["pat_validity"]["median_valid_ms"] is not None  # they stop nothing


def test_hardware_flags_refuse_unannotated_ecg_packets(tmp_path):
    directory, _ = make_recording(tmp_path, SessionSpec(duration_s=40,
                                                        events=((1, 35.0),), **CLEAN))
    recording = si.load_recording(directory)
    series, _, _ = si.session_series(recording)
    rows = {key: np.arange(len(s.t_us)) for key, s in series.items()}
    packets = [p for p in recording["packets"] if p["chain_id"] is not None]
    with pytest.raises(ValueError, match="a10_state"):
        fe.hardware_flags(series, rows, packets, recording["decode"]["sessions"][0], {},
                          CONFIG["sqi_hardware"], "not_applicable", (0.0, 41e6),
                          CONFIG["signal"]["gap_factor"])


# ECG lead-off from the signal (device-features-v3, decided 2026-11-24; bring-up
# report 9.10, sync_10min_test_plan.md 11.4, SQI v1 3.3): STATUS bit 2 is not used;
# a window is flagged, and gets no PAT, when an ECG sample of [start - 30 s, t0)
# reaches |35 mV| = 35 / 50 x 2^17 = 91 750.4 codes. Window [40 s, 70 s) here.
LEAD_OFF_CODES = 91_751


def _ecg_codes_at(start_s, end_s, code, start_us=1_000_000, etag=0):
    def mutate(series):
        s = series["0xE1"]
        rows = np.flatnonzero((s.t_us >= start_us + start_s * 1e6)
                              & (s.t_us < start_us + end_s * 1e6))
        assert len(rows)
        s.value[rows] = ((code & 0x3FFFF) << 6) | (etag << 3)
    return mutate


def test_lead_off_level_matches_the_rule():
    sqi = CONFIG["sqi_hardware"]
    assert (sqi["ecg_lead_off_abs_mv"], sqi["ecg_lead_off_hold_s"],
            sqi["ecg_full_scale_mv"]) == (35.0, 30.0, 50.0)
    assert sqi["ecg_lead_off_abs_mv"] / sqi["ecg_full_scale_mv"] * 2**17 == pytest.approx(
        LEAD_OFF_CODES - 0.6, abs=0.01)


@pytest.mark.parametrize("code", [LEAD_OFF_CODES, -LEAD_OFF_CODES, 131071, -131072])
def test_saturated_ecg_in_the_window_is_lead_off_and_stops_pat(tmp_path, code):
    spec = SessionSpec(duration_s=80, events=((1, 70.0),), **CLEAN)
    result, chosen, _, _ = _run(tmp_path, spec, mutate_series=_ecg_codes_at(55.0, 56.0, code))
    _no_pat_but_ppg(result, chosen, "ecg:lead_off")
    assert result["hardware_quality"]["ecg_max_abs_mv"] >= 35.0


def test_ecg_just_under_the_level_keeps_pat(tmp_path):
    spec = SessionSpec(duration_s=80, events=((1, 70.0),), **CLEAN)
    result, chosen, _, _ = _run(tmp_path, spec,
                                mutate_series=_ecg_codes_at(55.0, 55.01, LEAD_OFF_CODES - 1))
    assert "ecg:lead_off" not in result["hardware_flags"]
    assert chosen["pat_validity"]["n_valid"] > 0
    assert 34.9 < result["hardware_quality"]["ecg_max_abs_mv"] < 35.0


@pytest.mark.parametrize("span, flagged", [((15.0, 16.0), True),   # 24-25 s before start
                                           ((9.0, 9.9), False)])   # over 30 s before
def test_lead_off_holds_30_s_after_the_last_saturated_sample(tmp_path, span, flagged):
    spec = SessionSpec(duration_s=80, events=((1, 70.0),), **CLEAN)
    result, chosen, _, _ = _run(tmp_path, spec, mutate_series=_ecg_codes_at(*span, 120000))
    assert ("ecg:lead_off" in result["hardware_flags"]) == flagged
    assert (chosen["pat_validity"] is None) == flagged
    # The quality index is that of the window itself: the samples before stay out.
    assert result["hardware_quality"]["ecg_max_abs_mv"] < 35.0
    assert result["hardware_quality"]["ecg_lead_off_lookback_s"] == pytest.approx(30, abs=0.01)


def test_status_bit_2_alone_is_not_lead_off(tmp_path):
    def bit2(packets):
        for p in packets:
            if p["channel_id"] == "0xE1":
                p["status"] |= 1 << 2
    result, chosen, _, _ = _run(tmp_path, SessionSpec(duration_s=80, events=((1, 70.0),),
                                                      **CLEAN), mutate_packets=bit2)
    assert "ecg:lead_off" not in result["hardware_flags"]
    assert chosen["pat_validity"]["n_valid"] > 0


def _chip(cnfg_ecg, configured=True):
    return {"source": "chip", "configured": configured, "registers": {"0x15": cnfg_ecg}}


@pytest.mark.parametrize("states, source_type, error", [
    ([_chip("0x001000")], "DEVICE", None),
    ([_chip("0x011000")], "DEVICE", "ECG_GAIN"),
    ([_chip("0x031000")], "SYNTHETIC", "ECG_GAIN"),
    ([_chip("0x001000"), _chip("0x011000")], "DEVICE", "ECG_GAIN"),  # later change
    ([], "DEVICE", "unverified"),  # no readback on a device recording
    ([_chip("0x001000", configured=False)], "DEVICE", "unverified"),
    ([{"source": "fake", "configured": True, "registers": {}}], "DEVICE", "unverified"),
    ([], "SYNTHETIC", None),
])
def test_lead_off_level_needs_the_20_v_per_v_gain(tmp_path, states, source_type, error):
    spec = SessionSpec(duration_s=80, events=((1, 70.0),), **CLEAN)
    def run():
        return _run(tmp_path, spec, source_type=source_type,
                    session_update={"afe_config": {"MAX30001": states}})
    if error is None:
        assert run()[1]["pat_validity"]["n_valid"] > 0
    else:
        with pytest.raises(ValueError, match=error):
            run()


def test_fast_recovery_is_not_a_lead_off_level_but_stops_pat(tmp_path):
    # ETAG 001 (fast recovery) carries no valid voltage (p. 65 Table 48): it is not a
    # lead-off level; from device-features-v5 it sets ecg:fast_recovery, which stops
    # PAT for the window (PPG features stay).
    spec = SessionSpec(duration_s=80, events=((1, 70.0),), **CLEAN)
    result, chosen, _, _ = _run(tmp_path, spec,
                                mutate_series=_ecg_codes_at(55.0, 55.01, 120000, etag=1))
    assert "ecg:lead_off" not in result["hardware_flags"]
    assert result["hardware_quality"]["ecg_max_abs_mv"] < 35.0
    assert result["hardware_quality"]["ecg_fast_recovery_samples"] > 0
    _no_pat_but_ppg(result, chosen, "ecg:fast_recovery")


@pytest.mark.parametrize("etag", [1, 3])
def test_fast_recovery_voltage_never_reaches_the_r_peaks(tmp_path, etag):
    # Half a second tagged fast recovery (001, or 011 = EOF): whatever its voltage
    # bits, R is found on the same samples, since the voltage of those samples is
    # interpolated from the valid neighbours (v5). Before v5 a code of 120 000
    # became a giant R peak.
    spec = SessionSpec(duration_s=80, events=((1, 70.0),), **CLEAN)
    r = {}
    for code in (120000, -120000, 0):
        _, chosen, _, _ = _run(tmp_path / f"{etag}_{code}", spec,
                               mutate_series=_ecg_codes_at(55.0, 55.5, code, etag=etag))
        r[code] = chosen["fiducials"]["r_times_s"]
    assert r[120000] == r[-120000] == r[0]
    _, clean, _, _ = _run(tmp_path / "clean", spec)
    assert len(r[0]) >= len(clean["fiducials"]["r_times_s"]) - 1


def _series(t_us, codes):
    from types import SimpleNamespace
    return SimpleNamespace(t_us=np.asarray(t_us, float), fs_nominal_hz=512.0,
                           value=(np.asarray(codes, np.int64) & 0x3FFFF) << 6)


@pytest.mark.parametrize("at_us, flagged", [
    (10_000_000, True),    # exactly start - 30 s: inside the hold
    (9_999_999, False),    # just before it
    (69_999_999, True),    # last instant of the window
    (70_000_000, False),   # t0 itself: outside [start, t0)
])
def test_lead_off_hold_and_window_boundaries(at_us, flagged):
    # Window [40 s, 70 s); one saturated sample among quiet ones every 1 ms.
    t = np.arange(0, 80_000_000, 1000.0)
    t = np.sort(np.append(t[t != at_us], at_us))
    codes = np.where(t == at_us, 120000, 10)
    flag, quality = fe.ecg_lead_off(_series(t, codes), 40e6, 70e6, CONFIG["sqi_hardware"])
    assert flag == flagged


def test_lookback_reports_a_gap_before_the_window():
    t = np.arange(0, 80_000_000, 1e6 / 512)
    t = t[(t < 20e6) | (t >= 30e6)]  # 10 s of ECG lost in the hold
    flag, quality = fe.ecg_lead_off(_series(t, np.full(t.size, 10)), 40e6, 70e6,
                                    CONFIG["sqi_hardware"])
    assert not flag and quality["ecg_lead_off_lookback_s"] == pytest.approx(20, abs=0.01)


def test_config_without_the_lead_off_keys_is_refused():
    old = copy.deepcopy(CONFIG)
    del old["sqi_hardware"]["ecg_lead_off_hold_s"]
    with pytest.raises(ValueError, match="ecg_lead_off_hold_s"):
        fe.load_config(old)


# device-features-v6 (2026-12-23): the direction of the QRS, and the setup on which a
# latency L holds.

SIGNAL, _ = fe.load_config(CONFIG)
DIRECTION = CONFIG["ecg_orientation"]
# P, Q, R, S and T of one beat: (delay from R in s, width sd in s, height).
WAVES = ((-0.160, 0.025, 0.10), (-0.025, 0.007, -0.10), (0.0, 0.009, 1.0),
         (0.028, 0.009, -0.30), (0.26, 0.045, 0.25))


def _beats(t, r_times, sign=1, s_height=-0.30, turned=()):
    """Beats at ``r_times``; those numbered in ``turned`` are upside down."""
    v = np.zeros_like(t)
    for k, r in enumerate(r_times):
        for delay, sd, height in WAVES:
            height = s_height if delay == 0.028 else height
            height = -height if k in turned else height
            v += height * np.exp(-0.5 * ((t - r - delay) / sd) ** 2)
    return sign * v


def _full_beats(monkeypatch, sign, s_height=-0.30, turned=()):
    from software.device import synthetic_session as syn

    def ecg(t, beats, rng, spec):
        codes = np.round(_beats(t, beats, sign, s_height, turned) * syn.ECG_SCALE).astype(int)
        return (codes & 0x3FFFF) << 6
    monkeypatch.setattr(syn, "_ecg", ecg)


def test_swapped_arm_leads_stop_pat_and_are_not_turned_over(tmp_path, monkeypatch):
    spec = SessionSpec(duration_s=80, events=((1, 70.0),), **CLEAN)
    _full_beats(monkeypatch, 1)
    right, chosen, truth, _ = _run(tmp_path / "right", spec)
    assert right["hardware_flags"] == []
    assert right["hardware_quality"]["ecg_orientation"] == "upright"
    assert np.max(np.abs(_pat_errors(chosen, truth))) <= FILTERED_PAT_MS + 1
    ppg = {k: v for k, v in chosen["features"].items() if k.startswith("ppg_")}
    _full_beats(monkeypatch, -1)
    swapped, turned, truth, _ = _run(tmp_path / "swapped", spec)
    assert swapped["hardware_quality"]["ecg_orientation"] == "inverted"
    _no_pat_but_ppg(swapped, turned, "ecg:inverted")
    assert {k: v for k, v in turned["features"].items() if k.startswith("ppg_")} == ppg
    # What the flag keeps out: the "R" found there is another wave, tens of ms away.
    r_true = np.array(truth["r_us"]) / 1e6
    r = np.array(turned["fiducials"]["r_times_s"])
    away = np.array([np.min(np.abs(r_true - x)) for x in r])
    assert np.median(away) > 0.015


def test_unclear_direction_stops_pat(tmp_path, monkeypatch):
    # R and S about as tall, and every third beat the other way up: no order holds.
    _full_beats(monkeypatch, 1, s_height=-0.8, turned=range(0, 200, 3))
    result, chosen, _, _ = _run(tmp_path, SessionSpec(duration_s=80, events=((1, 70.0),),
                                                      **CLEAN))
    quality = result["hardware_quality"]
    assert quality["ecg_orientation"] == "unclear"
    assert 0.6 < quality["ecg_orientation_order_share"] < DIRECTION["order_min_share"]
    _no_pat_but_ppg(result, chosen, "ecg:orientation_unclear")


@pytest.mark.parametrize("s_height", [-0.8, -1.0, -1.2])
def test_an_rs_complex_gives_pat_from_its_r(tmp_path, monkeypatch, s_height):
    spec = SessionSpec(duration_s=80, events=((1, 70.0),), **CLEAN)
    _full_beats(monkeypatch, 1, s_height=s_height)
    result, chosen, truth, _ = _run(tmp_path / "right", spec)
    quality = result["hardware_quality"]
    assert result["hardware_flags"] == [] and quality["ecg_orientation"] == "upright"
    assert quality["ecg_orientation_ratio"] > DIRECTION["max_ratio"]
    assert quality["ecg_orientation_order_share"] == 1.0
    assert np.max(np.abs(_pat_errors(chosen, truth))) <= FILTERED_PAT_MS + 1
    # With the arm leads swapped the order is the other way round, and there is no PAT.
    _full_beats(monkeypatch, -1, s_height=s_height)
    swapped, turned, _, _ = _run(tmp_path / "swapped", spec)
    assert swapped["hardware_quality"]["ecg_orientation"] == "inverted"
    _no_pat_but_ppg(swapped, turned, "ecg:inverted")


def _direction(n_beats=20, sign=1, s_height=-0.30, fs=512.0, seconds=None, turned=()):
    r_times = 0.5 + 0.8 * np.arange(n_beats)
    t = np.arange(0, seconds or r_times[-1] + 0.5, 1 / fs)
    return fe.ecg_orientation(_beats(t, r_times, sign, s_height, turned), fs, SIGNAL,
                              DIRECTION)


def test_direction_needs_ten_beats_and_a_larger_or_an_earlier_wave():
    assert _direction()[0] == "upright" and _direction(sign=-1)[0] == "inverted"
    state, ratio, share, beats = _direction(n_beats=10)
    assert (state, share, beats) == ("upright", None, 10) and 0 < ratio < 0.6
    assert _direction(n_beats=9) == ("unclear", None, None, 9)
    # A deep S: the level before the QRS holds part of P, so the ratio is about 0.1
    # above that of the two heights.
    for sign, clear in ((1, "upright"), (-1, "inverted")):
        state, ratio, share, _ = _direction(sign=sign, s_height=-0.45)
        assert (state, share) == (clear, None) and 0.5 < ratio < 0.6
        for s_height in (-0.55, -0.9, -1.1, -1.4):
            state, ratio, share, _ = _direction(sign=sign, s_height=s_height)
            assert (state, share) == (clear, 1.0) and ratio > 0.6
    assert _direction(s_height=-2.0)[0] == "inverted"  # leads right, axis far right
    # Four beats in five must have the order.
    for turned, state in ((4, "upright"), (5, "unclear"), (15, "unclear"), (16, "inverted")):
        found = _direction(s_height=-1.0, turned=range(turned))
        assert (found[0], found[2]) == (state, max(turned, 20 - turned) / 20)
    # Beats that cancel out leave a flat median beat, so nothing to take a side.
    t = np.arange(0, 17, 1 / 512.0)
    spikes = sum((-1) ** k * np.exp(-0.5 * ((t - 0.5 - 0.75 * k) / 0.009) ** 2)
                 for k in range(20))
    assert fe.ecg_orientation(spikes, 512.0, SIGNAL, DIRECTION) == ("unclear", 1.0, None, 20)
    # The limit itself still belongs to the larger wave.
    ratio = _direction(s_height=-1.4)[1]
    for limit, state in ((ratio, "inverted"), (ratio * (1 - 1e-9), "upright")):
        rules = {**DIRECTION, "max_ratio": limit}
        x = _beats(np.arange(0, 16.2, 1 / 512.0), 0.5 + 0.8 * np.arange(20), 1, -1.4)
        assert fe.ecg_orientation(x, 512.0, SIGNAL, rules)[0] == state
    nothing = ("unclear", None, None, 0)
    assert fe.ecg_orientation(np.zeros(5000), 512.0, SIGNAL, DIRECTION) == nothing
    assert fe.ecg_orientation(np.ones(20), 512.0, SIGNAL, DIRECTION) == nothing


def test_direction_is_the_rule_of_paper_1():
    # Written apart (a change in paper 1 must not change a device table); the two
    # must say the same as long as both keep the values of P4.
    from software.feature_extraction.paper1_aurora import (
        Paper1SignalConfig, detect_ecg_polarity_and_r_peaks,
    )
    rng = np.random.default_rng(20261223)
    names = {1: "upright", -1: "inverted", 0: "unclear"}
    seen = set()
    for _ in range(60):
        fs = float(rng.choice([500.0, 512.0]))
        r_times = np.cumsum(rng.uniform(0.6, 1.1, rng.integers(8, 30)))
        t = np.arange(0, r_times[-1] + 0.5, 1 / fs)
        turned = np.flatnonzero(rng.random(r_times.size) < rng.choice([0.0, 0.2, 0.35]))
        x = _beats(t, r_times, int(rng.choice([-1, 1])), -rng.uniform(0.1, 1.4), turned)
        x += rng.normal(0, rng.uniform(0, 0.05), t.size)
        paper1 = detect_ecg_polarity_and_r_peaks(t, x, fs, Paper1SignalConfig())
        state, ratio, share, _ = fe.ecg_orientation(x, fs, SIGNAL, DIRECTION)
        assert state == names[paper1.polarity]
        assert ratio == (None if paper1.ratio is None else pytest.approx(paper1.ratio))
        assert share == paper1.order_share
        seen.add((state, share is not None))
    assert seen == {("upright", False), ("inverted", False), ("unclear", False),
                    ("upright", True), ("inverted", True), ("unclear", True)}


def test_config_without_the_direction_rule_in_use_is_refused():
    for change in (lambda c: c.pop("ecg_orientation"),
                   lambda c: c["ecg_orientation"].pop("order_min_share"),
                   lambda c: c["ecg_orientation"].update(method="median-beat-v1")):
        old = copy.deepcopy(CONFIG)
        change(old)
        with pytest.raises(ValueError, match="ecg_orientation needs.*device-features-v8"):
            fe.load_config(old)


# device-features-v7 (2026-12-27): an ECG without a visible QRS counts as missing.
AMPLITUDE = CONFIG["ecg_amplitude"]
CODES_PER_MV = 2**17 / 50.0


def _ecg_in_mv(monkeypatch, r_mv, noise_mv=0.04, dc_mv=6.3):
    """ECG of the generator in mV; the defaults are the flat ECG of bring-up report
    12.23 (6.3 mV of DC; white noise that leaves an SD of about 0.015 mV after the
    filter)."""
    from software.device import synthetic_session as syn

    def ecg(t, beats, rng, spec):
        mv = dc_mv + r_mv * _beats(t, beats) + rng.normal(0, noise_mv, t.size)
        return (np.round(mv * CODES_PER_MV).astype(int) & 0x3FFFF) << 6
    monkeypatch.setattr(syn, "_ecg", ecg)


def test_ecg_without_a_qrs_counts_as_missing(tmp_path, monkeypatch):
    spec = SessionSpec(duration_s=80, events=((1, 70.0),))
    _ecg_in_mv(monkeypatch, 0.6)
    good, chosen, _, _ = _run(tmp_path / "good", spec)
    assert good["hardware_flags"] == [] and chosen["pat_validity"]["n_valid"] >= 30
    # Of the filtered ECG: the 40 Hz low-pass takes about 15 % off this narrow QRS.
    assert 0.45 < good["hardware_quality"]["ecg_amplitude_mv"] < 0.6
    ppg = {k: v for k, v in chosen["features"].items() if k.startswith("ppg_")}

    _ecg_in_mv(monkeypatch, 0.0)
    flat, chosen, _, _ = _run(tmp_path / "flat", spec)
    # Far under the lead-off level: nothing else says that there is no ECG.
    assert flat["hardware_flags"] == ["ecg:low_amplitude"]
    assert flat["hardware_quality"]["ecg_max_abs_mv"] < 7
    assert flat["hardware_quality"]["ecg_amplitude_mv"] < AMPLITUDE["min_mv"] / 5
    assert flat["hardware_quality"]["ecg_orientation"] is None
    _no_pat_but_ppg(flat, chosen, "ecg:low_amplitude")
    assert {k: v for k, v in chosen["features"].items() if k.startswith("ppg_")} == ppg
    assert "ecg:low_amplitude" in chosen["flags"]
    cuff = {"event_id": "E01", "phase": "M0", "status": "valid", "safety_stop": False,
            "led_readjusted": False, "pilot": False, "sbp_mmhg": 120.0, "dbp_mmhg": 80.0}
    identity = {"subject_id": None, "session_id": None, "recording": "rec",
                "source_type": "SYNTHETIC"}
    row = fe.cuff_row(cuff, flat, identity, "green")
    assert [row[k] for k in ("pat_ms", "ecg_hr_bpm", "ecg_rmssd_ms")] == [None] * 3
    assert row["ppg_hr_bpm"] is not None
    assert row["flags"].split(";").count("ecg:low_amplitude") == 1

    # What the rule keeps out: without it the noise has "R peaks" and a heart rate.
    loose = copy.deepcopy(CONFIG)
    loose["ecg_amplitude"]["min_mv"] = 0.0
    _, chosen, _, _ = _run(tmp_path / "loose", spec, config=loose)
    assert len(chosen["fiducials"]["r_times_s"]) > 20
    assert chosen["features"]["ecg_hr_bpm"] is not None


@pytest.mark.parametrize(("r_mv", "kept"), [(0.10, False), (0.25, True)])
def test_small_qrs_is_kept_down_to_the_limit(tmp_path, monkeypatch, r_mv, kept):
    _ecg_in_mv(monkeypatch, r_mv, noise_mv=0.015)
    result, chosen, truth, _ = _run(tmp_path, SessionSpec(duration_s=80,
                                                          events=((1, 70.0),)))
    assert ("ecg:low_amplitude" in result["hardware_flags"]) is not kept
    if kept:
        assert result["hardware_flags"] == []
        assert np.median(np.abs(_pat_errors(chosen, truth))) <= FILTERED_PAT_MS + 1
    else:
        assert chosen["features"]["ecg_hr_bpm"] is None


@pytest.mark.parametrize(("size", "flags", "direction"), [
    (0.1499, ["ecg:low_amplitude"], None), (0.0, ["ecg:low_amplitude"], None),
    (0.15, [], "upright"), (None, ["ecg:orientation_unclear"], "unclear")])
def test_only_a_size_under_the_limit_flags(tmp_path, monkeypatch, size, flags, direction):
    monkeypatch.setattr(fe, "ecg_amplitude_mv", lambda *a: (size, 3))
    result, chosen, _, _ = _run(tmp_path, SessionSpec(duration_s=80, events=((1, 70.0),)))
    assert result["hardware_flags"] == flags
    quality = result["hardware_quality"]
    assert (quality["ecg_amplitude_mv"], quality["ecg_amplitude_beats"]) == (size, 3)
    assert quality["ecg_orientation"] == direction
    # The beats of the direction are counted only where the rule was asked.
    assert (quality["ecg_orientation_beats"] is None) == (direction != "upright")
    # A good ECG otherwise: without a size of at least the limit there is no PAT.
    if flags:
        _no_pat_but_ppg(result, chosen, flags[0])
    else:
        assert chosen["pat_validity"]["n_valid"] >= 30
    assert (chosen["features"]["ecg_hr_bpm"] is None) == (flags == ["ecg:low_amplitude"])


def _size(r_mv, noise_mv=0.0, hum_mv=0.0, hum_hz=50.0, seconds=30.0, rr=0.8, sign=1,
          seed=20261227):
    t = np.arange(0, seconds, 1 / 512.0)
    x = r_mv * _beats(t, np.arange(0.5, seconds, rr), sign) + 6.3
    x += hum_mv * np.sin(2 * np.pi * hum_hz * t + 0.7)
    x += np.random.default_rng(seed).normal(0, noise_mv, t.size)
    values, _, issues, _ = fe.fd.prepare(fe.Channel(x, 512.0, "mV", None), SIGNAL, "ecg")
    assert issues == []
    return fe.ecg_amplitude_mv(values, 512.0, SIGNAL, AMPLITUDE)


def test_size_of_the_qrs():
    clean, beats = _size(0.5)
    assert 0.8 < clean / 0.5 < 1.0 and beats >= 30  # the size of the filtered QRS
    assert _size(0.5, sign=-1)[0] == pytest.approx(clean, abs=0.01)
    assert _size(0.25)[0] == pytest.approx(clean / 2, rel=0.01)
    # Noise alone stays under the limit, also where single peaks are far above it.
    for noise in (0.015, 0.05, 0.1):
        assert _size(0.0, noise_mv=noise)[0] < AMPLITUDE["min_mv"] / 2
    # Mains hum many times the QRS neither passes for one nor hides one, also when the
    # mains is off 50 Hz.
    for hz in (49.8, 50.0, 50.2):
        assert _size(0.0, 0.015, hum_mv=10.0, hum_hz=hz)[0] < AMPLITUDE["min_mv"]
        assert _size(0.3, 0.015, hum_mv=10.0, hum_hz=hz)[0] == pytest.approx(
            _size(0.3, 0.015)[0], abs=0.02)


def test_size_needs_enough_beats():
    # The first and the last second are left out: beats at 1.5, 2.5, ... of 7 s.
    assert _size(0.5, seconds=7.0, rr=1.0)[1] == AMPLITUDE["min_beats"] == 5
    assert _size(0.5, seconds=6.0, rr=1.0) == (None, 4)
    assert _size(0.5, seconds=2.0) == (None, 0)
    assert fe.ecg_amplitude_mv(np.zeros(5000), 512.0, SIGNAL, AMPLITUDE) == (None, 0)


def test_config_without_the_amplitude_block_is_refused():
    for change in (lambda c: c.pop("ecg_amplitude"),
                   lambda c: c["ecg_amplitude"].pop("trim_s"),
                   lambda c: c["ecg_amplitude"].update(method="other")):
        old = copy.deepcopy(CONFIG)
        change(old)
        with pytest.raises(ValueError, match="ecg_amplitude needs.*device-features-v7"):
            fe.load_config(old)


STUDY = json.loads((DEVICE_CONFIG.parent / "device_session_v2.json").read_text("utf-8"))


def _study_setup(boards=("B1",), latency=(32_900, 2_800)):
    config = copy.deepcopy(STUDY)
    setup = config["latency_setup"]
    setup["boards"] = list(boards)
    setup["latency_l_us"].update({"0xE1": latency[0], "0xF1": latency[1]})
    leds = {"0x0C": "0x24", "0x0D": "0x24", "0x0E": "0x12", "0x0F": "0x12"}
    session = {
        "device_info": {"identities": [{"elf_sha256": setup["elf_sha256"]["research"]}]},
        "afe_config": {afe: [{"t_anchor_us": 0, "first_seq": 0, "source": "chip",
                              "configured": True,
                              "registers": {**registers, **(leds if afe == "MAX30101"
                                                            else {})}}]
                       for afe, registers in setup["registers"].items()}}
    metadata = {"device_id": "B1", "channels": {
        "0xE1": {"latency_l_us": latency[0]}, "0xF1": {"latency_l_us": latency[1]},
        "0xF2": {"latency_l_us": None}}}
    return session, metadata, config


@pytest.mark.parametrize("change, problems", [
    (lambda s, m, c: None, []),
    (lambda s, m, c: m.update(device_id="B2"), ["board"]),
    (lambda s, m, c: m.update(device_id=None), ["board"]),
    (lambda s, m, c: c["latency_setup"].update(boards=[]), ["board"]),
    (lambda s, m, c: s["device_info"]["identities"].append({"elf_sha256": "0" * 64}),
     ["firmware"]),
    (lambda s, m, c: s.update(device_info=None), ["firmware"]),
    (lambda s, m, c: c.update(timebase_model="line"), ["timebase_model"]),
    (lambda s, m, c: m["channels"]["0xE1"].update(latency_l_us=32_901),
     ["latency_l_us:0xE1"]),
    # No L in the recording: nothing to compare (pat:upstream_delay_unknown then).
    (lambda s, m, c: m["channels"]["0xE1"].update(latency_l_us=None), []),
    (lambda s, m, c: c.pop("latency_setup"), ["latency_setup"]),
])
def test_latency_holds_on_the_measured_setup_only(change, problems):
    session, metadata, config = _study_setup()
    change(session, metadata, config)
    assert fe.latency_setup_problems(session, metadata, config) == problems


def _later(session, afe, t_s, **changes):
    """Another state of the chip from ``t_s`` on: the first one with ``changes``."""
    states = session["afe_config"][afe]
    states.append({**copy.deepcopy(states[0]), "t_anchor_us": t_s * 1e6,
                   "first_seq": len(states)})
    states[-1]["registers"].update(changes.pop("registers", {}))
    states[-1].update(changes)


@pytest.mark.parametrize("change, problems", [
    (lambda s: None, []),
    # LED currents are set per person (decided 2026-12-23): not part of the setup.
    (lambda s: _later(s, "MAX30101", 20, registers={"0x0C": "0x7F", "0x0E": "0x30"}), []),
    # Another pulse width and ADC range before, inside and after the window [10, 40) s.
    (lambda s: _later(s, "MAX30101", 5, registers={"0x0A": "0x6A"}), ["MAX30101:0x0A"]),
    (lambda s: (_later(s, "MAX30101", 5, registers={"0x0A": "0x6A"}),
                _later(s, "MAX30101", 9)), []),
    (lambda s: _later(s, "MAX30101", 39.9, registers={"0x0A": "0x6A"}), ["MAX30101:0x0A"]),
    (lambda s: _later(s, "MAX30101", 40, registers={"0x0A": "0x6A"}), []),
    (lambda s: _later(s, "MAX30001", 20, registers={"0x03": "0x000201"}),
     ["MAX30001:0x03"]),
    (lambda s: s["afe_config"]["MAX30001"][0]["registers"].pop("0x15"),
     ["MAX30001:0x15"]),
    # No chip state, or none yet: a state that begins later confirms nothing.
    (lambda s: s["afe_config"].update(MAX30001=[]), ["MAX30001:state_unverified"]),
    (lambda s: s["afe_config"]["MAX30001"][0].update(t_anchor_us=40.1e6),
     ["MAX30001:state_unverified"]),
    (lambda s: s["afe_config"]["MAX30001"][0].update(t_anchor_us=10.1e6),
     ["MAX30001:state_unverified"]),
    # A chip that is down, or the fake source, at any time of the window.
    (lambda s: _later(s, "MAX30101", 20, configured=False), ["MAX30101:state_unverified"]),
    (lambda s: _later(s, "MAX30001", 5, source="fake"), ["MAX30001:state_unverified"]),
    (lambda s: _later(s, "MAX30101", 41, configured=False), []),
])
def test_each_window_is_judged_by_the_chip_states_in_effect_in_it(change, problems):
    session, _, config = _study_setup()
    change(session)
    assert fe.window_setup_problems({}, {}, session, config, 10e6, 40e6) == problems
    # Without the block, latency_setup_problems says so for the whole recording.
    del config["latency_setup"]
    assert fe.window_setup_problems({}, {}, session, config, 10e6, 40e6) == []


@pytest.mark.parametrize("key, field, value, problems", [
    # Anchors of the SAMP edge have an L of their own; a segmented fit that failed was
    # replaced by one line.
    ("0xE1", "anchor_source", "samp", ["0xE1:anchor_source"]),
    ("0xE1", "segment_problem", "segment 1 sparse", ["0xE1:time_axis"]),
    ("0xF1", "segment_problem", "too_few_anchors", ["0xF1:time_axis"]),
    ("0xF1", "segment_problem", None, []),
])
def test_the_chains_of_a_window_need_the_time_axis_of_l(tmp_path, key, field, value,
                                                        problems):
    session, _, config = _study_setup()

    def change(series):
        for k, s in series.items():
            series[k] = replace(s, fits={c: {**f, **({field: value} if k == key else {})}
                                         for c, f in s.fits.items()})
    result, chosen, _, _ = _run(
        tmp_path, SessionSpec(duration_s=80, events=((1, 70.0),), **CLEAN), config=config,
        source_type="DEVICE", mutate_series=change,
        session_update={"afe_config": session["afe_config"]})
    assert result["hardware_quality"]["latency_setup_problems"] == problems
    if problems:
        _no_pat_but_ppg(result, chosen, "pat:latency_setup_differs")
    else:
        assert chosen["pat_validity"]["n_valid"] > 0


def test_pat_is_withheld_on_another_setup(tmp_path):
    spec = SessionSpec(duration_s=80, events=((1, 70.0),), **CLEAN)
    device = dict(source_type="DEVICE",
                  session_update={"afe_config": {"MAX30001": [_chip("0x001000")]}})
    result, chosen, _, _ = _run(tmp_path / "same", spec, **device)
    # 70 s after the start of the MCU: before the span checked for endpoint 15.
    assert result["hardware_flags"] == ["time:outside_checked_span"]
    assert chosen["pat_validity"]["n_valid"] > 0
    result, chosen, _, _ = _run(tmp_path / "other", spec, setup_problems=["board"], **device)
    _no_pat_but_ppg(result, chosen, "pat:latency_setup_differs")
    assert result["hardware_quality"]["latency_setup_problems"] == ["board"]

    def no_latency(series):
        for key in series:
            series[key] = si.without_latency(series[key])
    # Without L there is no PAT to withhold: the flag of the missing L says it.
    plain, chosen, _, _ = _run(tmp_path / "null", spec, setup_problems=["board"],
                               mutate_series=no_latency, **device)
    assert "pat:latency_setup_differs" not in plain["hardware_flags"]
    assert "pat:upstream_delay_unknown" in chosen["flags"]
    # The features of the withheld window are those of the axis without L.
    assert result["by_color"]["green"]["features"] == chosen["features"]


def test_a_wrong_l_lets_no_sample_after_t0_into_the_window(tmp_path):
    # The metadata say 102.8 ms for the PPG where 1.5 ms is right: on that axis the
    # window reaches 100 ms past t0 (71 s of the MCU clock), into the cuff inflation.
    def wrong(series, after_t0=None):
        s = series["0xF1"]
        value = s.value.copy()
        if after_t0 is not None:
            value[si.without_latency(s).t_us >= 71e6] = after_t0
        fits = {c: {**f, "latency_l_us": 102_800} for c, f in s.fits.items()}
        series["0xF1"] = replace(s, value=value, fits=fits, t_us=s.t_us + 1500 - 102_800)
    device = dict(source_type="DEVICE", setup_problems=["latency_l_us:0xF1"],
                  session_update={"afe_config": {"MAX30001": [_chip("0x001000")]}})
    spec = SessionSpec(duration_s=80, events=((1, 70.0),), **CLEAN)
    result, chosen, _, _ = _run(tmp_path / "a", spec, mutate_series=wrong, **device)
    other, _, _, _ = _run(tmp_path / "b", spec, **device,
                          mutate_series=lambda series: wrong(series, after_t0=0))
    _no_pat_but_ppg(result, chosen, "pat:latency_setup_differs")
    assert other == result


def test_no_pat_without_the_clock_of_the_metadata(tmp_path):
    spec = SessionSpec(duration_s=80, events=((1, 70.0),), **CLEAN)
    result, chosen, _, _ = _run(tmp_path, spec, clock_id=None)
    assert {"pat:clock_unverified", "pat:alignment_unverified"} <= set(chosen["flags"])
    assert chosen["pat_validity"] is None and chosen["features"]["pat_median_ms"] is None
    assert chosen["features"]["ppg_hr_bpm"] is not None


@pytest.mark.parametrize("window_s, outside", [
    # The two examples of SAP v1 endpoint 15, then the end of the span.
    ((602.04, 632.04), False), ((602.00, 632.00), True),
    ((4172.04, 4202.04), False), ((4172.05, 4202.05), True),
])
def test_window_outside_the_checked_time_span_is_flagged(tmp_path, window_s, outside):
    device = dict(source_type="DEVICE",
                  session_update={"afe_config": {"MAX30001": [_chip("0x001000")]}})
    spec = SessionSpec(duration_s=42, events=((1, 40.0),),
                       start_us=round((window_s[1] - 40) * 1e6), **CLEAN)
    result, chosen, _, _ = _run(tmp_path, spec, **device)
    assert ("time:outside_checked_span" in result["hardware_flags"]) is outside
    assert chosen["pat_validity"]["n_valid"] > 0            # it stops nothing


@pytest.mark.parametrize("whole", [0, 2, 3])
def test_width_needs_three_beats_that_have_one(tmp_path, monkeypatch, whole):
    # A beat that does not fall below half height before the next foot has no width;
    # the other features of the window do not depend on it (v6).
    from software.feature_extraction import week04

    found = week04.ppg_fiducials
    monkeypatch.setattr(week04, "ppg_fiducials", lambda *args: [
        b if n < whole else (*b[:4], None) for n, b in enumerate(found(*args))])
    spec = SessionSpec(duration_s=80, events=((1, 70.0),), **CLEAN)
    _, chosen, _, _ = _run(tmp_path, spec)
    assert chosen["quality"]["ppg_width50_beat_count"] == whole
    assert (chosen["features"]["ppg_width50_median_ms"] is None) is (whole < 3)
    assert chosen["features"]["ppg_rise_time_median_ms"] is not None
    assert chosen["flags"] == {0: ["ppg:no_complete_half_height_pulse"],
                               2: ["ppg:too_few_half_height_pulses"], 3: []}[whole]
    # Two feet in all, both with a width: too few of either.
    monkeypatch.setattr(week04, "ppg_fiducials", lambda *args: found(*args)[:2])
    _, chosen, _, _ = _run(tmp_path / "two", spec)
    assert chosen["quality"]["ppg_width50_beat_count"] == chosen["quality"]["ppg_foot_count"]
    assert chosen["features"]["ppg_width50_median_ms"] is None
    assert {"ppg:too_few_feet", "ppg:too_few_half_height_pulses"} <= set(chosen["flags"])


def test_config_without_the_checked_time_span_is_refused():
    config = {k: v for k, v in CONFIG.items() if k != "checked_time_span"}
    with pytest.raises(ValueError, match="checked_time_span"):
        fe.load_config(config)


# PPG orientation (2026-11-25): the MAX30101 reflectance counts fall with the
# systolic blood volume, so device_session_v1 turns the PPG up (ppg_polarity -1) and
# the generator emits falling counts (synthetic-device-session-v2). The generator
# and the config are checked apart, so a matching sign error in both cannot pass.

def _raw_green(tmp_path, spec):
    directory, truth = make_recording(tmp_path, spec)
    series, _, _ = si.session_series(si.load_recording(directory))
    s = series["0xF1"]
    return np.asarray(s.t_us, float), np.asarray(s.value, float), truth


def _level(t_us, values, at_us, half_width_us=4000):
    return float(np.mean(values[np.abs(t_us - at_us) <= half_width_us]))


def test_raw_ppg_counts_fall_with_the_pulse(tmp_path):
    from software.device.synthetic_session import VERSION
    assert VERSION == "synthetic-device-session-v2"
    assert CONFIG["signal"]["ppg_polarity"] == -1
    t, v, truth = _raw_green(tmp_path, SessionSpec(duration_s=20, **CLEAN))
    lat = 1500  # ppg_latency_us of the spec: times in series are latency-corrected
    for r_us, pat in list(zip(truth["r_us"], truth["pat_ms"]))[5:10]:
        foot = r_us + pat * 1000
        before, top = _level(t, v, foot - 30_000), _level(t, v, foot + 100_000)
        assert top < before - 1000, (before, top, lat)


def test_upright_counts_of_v1_are_still_available(tmp_path):
    t, v, truth = _raw_green(tmp_path, SessionSpec(duration_s=20, ppg_raw_inverted=False,
                                                   **CLEAN))
    foot = truth["r_us"][5] + truth["pat_ms"][5] * 1000
    assert _level(t, v, foot + 100_000) > _level(t, v, foot - 30_000) + 1000


def test_stimulus_light_still_raises_the_counts(tmp_path):
    spec = SessionSpec(duration_s=20, ppg_beats=False, stim_s=(10.0,), stim_width_s=0.05,
                       **CLEAN)
    t, v, _ = _raw_green(tmp_path, spec)
    on = 1_000_000 + 10.0e6
    assert _level(t, v, on + 25_000, 15_000) > _level(t, v, on - 40_000, 15_000) + 1000


def test_wrong_ppg_orientation_loses_the_pat(tmp_path):
    spec = SessionSpec(duration_s=80, events=((1, 70.0),), **CLEAN)
    upright = copy.deepcopy(NO_FILTER)
    upright["signal"]["ppg_polarity"] = 1
    _, chosen, truth, _ = _run(tmp_path, spec, config=upright)
    validity = chosen["pat_validity"]
    # Upside down, the "upstroke" is the falling edge of the real pulse: the feet
    # pair with R but sit far from the set onset (about 175 ms on this spec).
    assert validity is not None and validity["pairs"]
    assert np.median(np.abs(_pat_errors(chosen, truth))) > 50


# device-features-v5 (2026-12-10): edges of the window, ADC ceiling and floor, and
# the filter run over up to FILTER_PAD_S of signal before the window.

@pytest.mark.parametrize("lost", [range(1000, 1500), range(1625, 1750)],
                         ids=["first_20_s", "last_5_s"])
def test_ppg_lost_at_a_window_edge_is_a_stream_gap(tmp_path, lost):
    # Window [40, 70) s; green packets of 8 samples (40 ms): 1000-1499 hold
    # [40, 60) s, 1625-1749 hold [65, 70) s. Before v5 only a hole between the first
    # and the last sample of the window was flagged.
    spec = SessionSpec(duration_s=80, events=((1, 70.0),),
                       drop_packets=tuple(("0xF1", seq) for seq in lost), **CLEAN)
    result, _, _, _ = _run(tmp_path, spec)
    assert "stream:gap" in result["hardware_flags"]
    assert result["by_color"]["red"]["flags"] == []


def test_complete_window_is_not_a_stream_gap(tmp_path):
    result, _, _, _ = _run(tmp_path, SessionSpec(duration_s=80, events=((1, 70.0),),
                                                 **CLEAN))
    assert "stream:gap" not in result["hardware_flags"]


def _ppg_state(seq, t_us, led_pw, configured=True):
    return {"first_seq": seq, "t_anchor_us": t_us, "source": "chip",
            "configured": configured, "generation": seq,
            "registers": {"0x0A": f"0x{(3 << 5) | (2 << 2) | led_pw:02X}"}}


def test_adc_ceiling_is_that_of_the_state_of_each_sample():
    # LED_PW 3 (18 bits) from 1 s, LED_PW 0 (15 bits) from 50 s. Before v5 every
    # sample took the last state of the session (15 bits here).
    states = [_ppg_state(1, 1e6, 3), _ppg_state(2, 50e6, 0)]
    full = (1 << 18) - 1
    t = np.array([0.5e6, 1e6, 10e6, 49.999e6, 50e6, 70e6])
    ceilings = fe.ppg_adc_ceilings({"afe_config": {"MAX30101": states}}, t)
    assert np.isnan(ceilings[0])  # before any state
    assert ceilings[1:4].tolist() == [full] * 3
    assert ceilings[4:].tolist() == [full & ~7] * 2
    down = {"afe_config": {"MAX30101": states + [_ppg_state(3, 60e6, 3, False)]}}
    assert np.isnan(fe.ppg_adc_ceilings(down, np.array([65e6]))).all()
    assert np.isnan(fe.ppg_adc_ceilings({}, t)).all()


def test_each_ppg_sample_meets_the_ceiling_of_its_own_state(tmp_path):
    # 18 bits up to 56 s of the session (t_us 57e6), 15 bits after. Green at 0x3FFFE
    # is under the 18-bit ceiling (0x3FFFF) and over the 15-bit one (0x3FFF8): of
    # its 5 s before the change and 3 s after it, in the window [40, 70) s, only the
    # 3 s count (10 %). One ceiling for the whole window counted 27 %.
    def high(series):
        s = series["0xF1"]
        s.value[((s.t_us >= 46e6) & (s.t_us < 51e6))
                | ((s.t_us >= 60e6) & (s.t_us < 63e6))] = (1 << 18) - 2
    spec = SessionSpec(duration_s=80, events=((1, 70.0),), **CLEAN)
    states = [_ppg_state(1, 0.0, 3), _ppg_state(2, 57e6, 0)]
    result, _, _, _ = _run(tmp_path, spec, mutate_series=high,
                           session_update={"afe_config": {"MAX30101": states}})
    quality = result["hardware_quality"]
    assert quality["green_saturation_fraction"] == pytest.approx(0.1, abs=0.002)
    assert quality["green_ceiling_unknown_fraction"] == 0.0


def test_ppg_floor_counts_even_where_the_ceiling_is_unknown(tmp_path):
    # No MAX30101 state before 56 s of the session: the ceiling of the first 16 s of
    # the window is unknown (reported apart); its 3 s at code 0 still count.
    def floor(series):
        s = series["0xF1"]
        s.value[(s.t_us >= 51e6) & (s.t_us < 54e6)] = 0
    spec = SessionSpec(duration_s=80, events=((1, 70.0),), **CLEAN)
    result, _, _, _ = _run(tmp_path, spec, mutate_series=floor,
                           session_update={"afe_config": {"MAX30101": [
                               _ppg_state(1, 57e6, 3)]}})
    quality = result["hardware_quality"]
    assert quality["green_saturation_fraction"] == pytest.approx(0.1, abs=0.002)
    assert quality["green_ceiling_unknown_fraction"] == pytest.approx(16 / 30, abs=0.002)
    assert quality["red_saturation_fraction"] == 0.0
    assert "ppg:adc_saturation" in result["hardware_flags"]


def test_ppg_at_the_adc_floor_counts_as_saturation(tmp_path):
    # 3 s of the 30 s green window at code 0 (10 %, over the 5 % of SQI v1 3.3).
    def floor(series):
        s = series["0xF1"]
        s.value[(s.t_us >= 51e6) & (s.t_us < 54e6)] = 0
    spec = SessionSpec(duration_s=80, events=((1, 70.0),), **CLEAN)
    result, _, _, _ = _run(tmp_path, spec, mutate_series=floor)
    quality = result["hardware_quality"]
    assert quality["green_saturation_fraction"] == pytest.approx(0.1, abs=0.002)
    assert quality["red_saturation_fraction"] == 0.0
    assert "ppg:adc_saturation" in result["hardware_flags"]


def _shift_ppg(start_s, end_s, step):
    def mutate(series):
        for key in ("0xF1", "0xF2", "0xF3"):
            s = series[key]
            span = (s.t_us >= 1e6 + start_s * 1e6) & (s.t_us < 1e6 + end_s * 1e6)
            s.value[span] = s.value[span] + step
    return mutate


def test_filter_pads_before_the_window_and_never_uses_samples_after_t0(tmp_path):
    # Window [40, 70) s. A step put 2 s before the window reaches its first feet
    # through the zero-phase filter; one put 6-10 s before it (out of the 5 s pad)
    # changes nothing, and neither do samples after t0 (cuff inflation).
    spec = SessionSpec(duration_s=80, events=((1, 70.0),), **CLEAN)
    result, base, _, _ = _run(tmp_path / "base", spec)
    assert set(result["filter_pad_s"]) == {"ecg", "green", "red", "ir"}
    for pad in result["filter_pad_s"].values():
        assert pad == pytest.approx(fe.FILTER_PAD_S, abs=0.01)
    feet = base["pat_validity"]["pat_feet_s"]
    for name, mutate, same in (("pad", _shift_ppg(38.0, 40.0, 5000), False),
                               ("before_pad", _shift_ppg(30.0, 34.0, 5000), True),
                               ("after_t0", _shift_ppg(70.2, 80.0, -20000), True)):
        _, chosen, _, _ = _run(tmp_path / name, spec, mutate_series=mutate)
        assert (chosen["pat_validity"]["pat_feet_s"] == feet) is same, name
        if same:
            assert chosen["features"] == base["features"], name


def test_window_with_a_gap_is_filtered_alone_as_before(tmp_path):
    spec = SessionSpec(duration_s=80, events=((1, 70.0),), drop_packets=(("0xF1", 1375),),
                       **CLEAN)
    result, _, _, _ = _run(tmp_path, spec)
    assert result["filter_pad_s"]["green"] is None
    assert result["filter_pad_s"]["red"] == pytest.approx(fe.FILTER_PAD_S, abs=0.01)


PPG_ONLY = ("ppg_rise_time_median_ms", "ppg_width50_median_ms", "ppg_amplitude_median",
            "ppg_hr_bpm", "ppg_std")


@pytest.mark.parametrize("ecg_state", ["flat", "gap"])
def test_ppg_features_do_not_depend_on_the_ecg(tmp_path, ecg_state):
    # Each channel is padded on its own (v5): an ECG flat over the window [40, 70) s
    # or with a lost packet in it is processed on the window alone and flagged,
    # while the PPG keeps its padding and the same features (an ECG without any
    # sample in the window: test_window_without_ecg_keeps_ppg_features).
    spec = SessionSpec(duration_s=80, events=((1, 70.0),), **CLEAN)
    _, base, _, _ = _run(tmp_path / "base", spec)
    def flat(series):
        s = series["0xE1"]
        s.value[(s.t_us >= 41e6) & (s.t_us < 71e6)] = 0
    if ecg_state == "flat":
        result, chosen, _, _ = _run(tmp_path / "flat", spec, mutate_series=flat)
    else:
        # ECG packets of 16 samples at 512 sps: seq 1760 starts at 55 s.
        gapped = SessionSpec(duration_s=80, events=((1, 70.0),),
                             drop_packets=(("0xE1", 1760),), **CLEAN)
        result, chosen, _, _ = _run(tmp_path / "gap", gapped)
    assert result["filter_pad_s"]["ecg"] is None
    assert result["filter_pad_s"]["green"] == pytest.approx(fe.FILTER_PAD_S, abs=0.01)
    assert f"ecg:{'flat' if ecg_state == 'flat' else 'time_gap'}" in chosen["flags"]
    assert chosen["features"]["pat_median_ms"] is None
    for name in PPG_ONLY:
        assert chosen["features"][name] == base["features"][name], name


def _from(key, start_s):
    # Keeps the samples of one channel from ``start_s`` (session time) on.
    def mutate(series):
        s = series[key]
        keep = s.t_us >= 1e6 + start_s * 1e6
        series[key] = replace(s, chain=s.chain[keep], index=s.index[keep],
                              value=s.value[keep], t_us=s.t_us[keep])
    return mutate


def _ramp_from(key, start_s):
    # One channel from ``start_s`` on, its samples before t0 = 70 s set to a ramp so
    # that they are not flat (CLEAN signals can repeat a value over a few samples).
    def mutate(series):
        _from(key, start_s)(series)
        s = series[key]
        rows = np.flatnonzero(s.t_us < 1e6 + 70.0 * 1e6)
        assert 0 < len(rows) < 10
        ramp = 1000 * np.arange(1, len(rows) + 1)
        s.value[rows] = (ramp & 0x3FFFF) << 6 if key == "0xE1" else 100000 + ramp
    return mutate


def test_ecg_too_short_for_the_filter_leaves_the_ppg_padded(tmp_path):
    # The ECG starts 10 ms before t0 = 70 s: its few samples in the window [40, 70) s
    # pass the raw checks but not the filter. The ECG is flagged with that issue and
    # gives no R; the PPG keeps its padding and the same features (before 2026-12-10
    # the pair went the pre-v5 way and the PPG was filtered on the window alone).
    spec = SessionSpec(duration_s=80, events=((1, 70.0),), **CLEAN)
    _, base, _, _ = _run(tmp_path / "base", spec)
    result, chosen, _, _ = _run(tmp_path / "short", spec,
                                mutate_series=_ramp_from("0xE1", 69.99))
    assert result["filter_pad_s"]["ecg"] is None
    assert result["filter_pad_s"]["green"] == pytest.approx(fe.FILTER_PAD_S, abs=0.01)
    assert "ecg:too_short_for_filter" in chosen["flags"]
    assert chosen["fiducials"]["r_times_s"] == []
    assert chosen["features"]["ecg_hr_bpm"] is None
    assert chosen["features"]["pat_median_ms"] is None and chosen["pat_validity"] is None
    for name in PPG_ONLY:
        assert chosen["features"][name] == base["features"][name], name


def test_ppg_too_short_for_the_filter_leaves_the_ecg_padded(tmp_path):
    # Green starts 10 ms before t0: flagged, no foot, no PAT. The ECG of that colour
    # is the padded one of the other colours (before 2026-12-10 it was filtered on
    # the window alone for this colour, so its ecg_std differed).
    spec = SessionSpec(duration_s=80, events=((1, 70.0),), **CLEAN)
    result, chosen, _, _ = _run(tmp_path, spec, mutate_series=_ramp_from("0xF1", 69.99))
    red = result["by_color"]["red"]
    assert result["filter_pad_s"]["green"] is None
    assert result["filter_pad_s"]["ecg"] == pytest.approx(fe.FILTER_PAD_S, abs=0.01)
    assert "ppg:too_short_for_filter" in chosen["flags"]
    assert chosen["features"]["pat_median_ms"] is None and chosen["pat_validity"] is None
    assert chosen["features"]["ppg_std"] is None
    assert chosen["fiducials"]["foot_times_s"] == []
    assert chosen["quality"]["ecg_std"] == red["quality"]["ecg_std"]
    assert chosen["fiducials"]["r_times_s"] == red["fiducials"]["r_times_s"]
    assert chosen["features"]["ecg_hr_bpm"] == red["features"]["ecg_hr_bpm"]


def test_without_a_filter_nothing_is_padded(tmp_path):
    # filter_mode "none": padding would change no sample, so none is taken, and fast
    # recovery 2 s before the window [40, 70) s is not counted (2026-12-10).
    spec = SessionSpec(duration_s=80, events=((1, 70.0),), **CLEAN)
    result, chosen, _, _ = _run(tmp_path, spec, config=NO_FILTER,
                                mutate_series=_ecg_codes_at(38.0, 38.01, 120000, etag=1))
    assert set(result["filter_pad_s"].values()) == {None}
    assert result["hardware_quality"]["ecg_fast_recovery_samples"] == 0
    assert "ecg:fast_recovery" not in result["hardware_flags"]
    assert chosen["features"]["pat_median_ms"] is not None


def test_ppg_with_a_filter_issue_gives_no_pat_even_over_a_full_window(tmp_path,
                                                                       monkeypatch):
    # The guard on the PAT feet, apart from the span check that stops a colour too
    # short for the filter first: every PPG is made to fail the filter over a full
    # window [40, 70) s, padded or not, so each colour enters raw with that issue.
    # No feature, fiducial or PAT may come from its raw samples; the ECG keeps its
    # padding and its R peaks.
    real = fe.fd.prepare
    def prepare(channel, signal, kind):
        values, times, issues, fraction = real(channel, signal, kind)
        if kind == "ppg" and signal.filter_mode != "none":
            issues = [*issues, "too_short_for_filter"]
        return values, times, issues, fraction
    monkeypatch.setattr(fe.fd, "prepare", prepare)
    spec = SessionSpec(duration_s=80, events=((1, 70.0),), **CLEAN)
    result, chosen, _, _ = _run(tmp_path, spec)
    assert result["filter_pad_s"]["ecg"] == pytest.approx(fe.FILTER_PAD_S, abs=0.01)
    for name, colour in result["by_color"].items():
        assert result["filter_pad_s"][name] is None, name
        assert {"ppg:too_short_for_filter", "pat:ppg_not_usable"} <= set(
            colour["flags"]), name
        assert colour["pat_validity"] is None, name
        assert colour["features"]["ppg_std"] is None, name
        assert colour["fiducials"]["foot_times_s"] == [], name
        assert colour["fiducials"]["r_times_s"], name
    assert chosen["features"]["pat_median_ms"] is None


@pytest.mark.parametrize("at_s, counted", [(36.0, False), (38.0, True)])
def test_fast_recovery_counts_only_in_the_ecg_the_filter_used(tmp_path, at_s, counted):
    # A lost ECG packet at 37 s cuts the padding of the window [40, 70) s to the
    # 3 s after it: fast recovery before the gap reaches no filtered sample.
    spec = SessionSpec(duration_s=80, events=((1, 70.0),),
                       drop_packets=(("0xE1", 1184),), **CLEAN)
    result, _, _, _ = _run(tmp_path, spec,
                           mutate_series=_ecg_codes_at(at_s, at_s + 0.01, 120000, etag=1))
    assert result["filter_pad_s"]["ecg"] == pytest.approx(40.0 - 37.03125, abs=0.01)
    assert (result["hardware_quality"]["ecg_fast_recovery_samples"] > 0) is counted
    assert ("ecg:fast_recovery" in result["hardware_flags"]) is counted


def test_window_flat_inside_keeps_its_flag_despite_the_padding(tmp_path):
    # Green held at one code over the whole window [40, 70) s, moving in the 5 s
    # before it: the window is processed alone, as before v5, and stays flat
    # instead of carrying the filter's tail from the padding.
    def hold(series):
        s = series["0xF1"]
        s.value[(s.t_us >= 41e6) & (s.t_us < 71e6)] = 100000
    spec = SessionSpec(duration_s=80, events=((1, 70.0),), **CLEAN)
    result, _, _, _ = _run(tmp_path, spec, mutate_series=hold)
    assert result["filter_pad_s"]["green"] is None
    assert "ppg:flat" in result["by_color"]["green"]["flags"]
    assert result["filter_pad_s"]["red"] == pytest.approx(fe.FILTER_PAD_S, abs=0.01)
