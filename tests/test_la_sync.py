"""Optical sync analysis (la-sync-v1) on SYNTHETIC recordings and captures.

The recording comes from the synthetic session generator (known anchor latency
and jitter). The logic-analyzer capture is built here from the same truth: D0
pulses of ``W_US`` at each stimulus event (plus a GPIO delay ``D_US``, which the
clock mapping folds into its intercept) and of an earlier boot; D1 light pulses
of 411 us centred ``E_US`` after the generator time of every slot of every PPG
sample, an earlier boot's frames before an LED-off interval, and a capture clock
with its own rate and origin.

Answers on the anchor-fitted axes (generator truth):
- L_ECG = stim_ecg_delay + ECG latency + jitter / 2 (input centre from the two
  D0 edges; the pulse is ``W_US`` wide, not the nominal 50 ms);
- L_PPG green = PPG latency + jitter / 2 - E_US;
- offset = L_ECG - L_PPG green.
The light is emitted ``D_US`` later than its generator time, as the D0 edge
comes ``D_US`` after ``T_e``: both channels carry the same physical shift, the
mapping removes it from both, and the offset does not depend on it.

Cases of plan section 11.9 (and its implementation rules of 2026-12-05): answers under
10 us; a count-preserving global +-1 frame shift caught by the first drain; a
one-frame slip for 1 s inside one 10 s window caught per drain (and missed by
the window flag); an ambiguous first or later drain gives "not evaluable"; a
missing D0 pulse, a missing last pulse, a stray D0 pulse near the run and a D0
residual over 20 us refuse the clock mapping; a drain missing in one slot is
missing evidence, not a device fault; a rejected ECG event keeps its own
frames. SYNTHETIC only: verifies code.
"""

import numpy as np
import pytest

from software.device import la_sync as ls
from software.device import session_ingest as si
from software.device import sync_analysis as sa
from software.device.max30101 import SLOT_SPACING_US
from software.device.synthetic_session import SessionSpec, _sample_times
from tests.device_fixtures import make_recording
from tests.test_sync_analysis import stim_times

D_US = 37.0            # GPIO edge after the esp_timer read of T_e
E_US = 60.0            # green emission centre minus the generator sample time
W_US = 50_100.0        # D0 and ECG stimulus width (firmware nominal 50 ms)
LA_PPM, LA_ORIGIN_US = 45.0, -500_000.0
HALF_PW = 205.5
PERIOD_US = 5000.0
# ECG noise 0.0002 (6 codes on a 1 500-code step over 6 ms): about 24 us per edge,
# 2 us on the mean of 145 events, so the 10 us check tests the method, not noise.
SPEC = dict(ecg_beats=False, ppg_beats=False, declare_latency=False, ecg_noise_sd=0.0002,
            ppg_noise_sd=0.002, ecg_latency_us=2500, ppg_latency_us=3000,
            ecg_clock_ppm=3, ppg_clock_ppm=-20, duration_s=152, stim_width_s=W_US * 1e-6)


def to_la(t_mcu):
    return (np.asarray(t_mcu, float) - LA_ORIGIN_US) * (1 + LA_PPM * 1e-6)


def ppg_frames(spec):
    """Emission centres on the generator clock (MCU us), shape (frames, 3)."""
    fs = spec.ppg_fs_hz * (1 + spec.ppg_clock_ppm * 1e-6)
    t = spec.ppg_start_offset_us * 1e-6 + _sample_times(
        int((spec.duration_s - 0.01) * fs), spec.ppg_fs_hz, spec.ppg_clock_ppm,
        spec.ppg_clock_ppm_per_min)
    green = spec.start_us + t * 1e6 + E_US
    spacing = SLOT_SPACING_US[spec.led_pw_code]
    return green[:, None] + spacing * np.arange(3)[None, :]


def edges(rises, falls, initial):
    """(times, levels) from pulse edges; ``initial`` level at time 0."""
    t = np.concatenate([[0.0], rises, falls])
    v = np.concatenate([[initial], np.full(len(rises), 1 - initial),
                        np.full(len(falls), initial)])
    order = np.argsort(t, kind="stable")
    return t[order], v[order]


def capture(spec, centres=None, stim_us=None, old_boot=True):
    """Capture dict as ``la_sync.parse_vcd`` returns. ``stim_us``: physical D0
    rise times (MCU clock); default every event plus ``D_US``."""
    if stim_us is None:
        stim_us = np.array(spec.stim_s) * 1e6 + spec.start_us + D_US
    old_d0 = np.arange(LA_ORIGIN_US + 100_000, spec.start_us - 300_000, 1_000_123.0)
    rises = np.concatenate([old_d0 if old_boot else old_d0[:0], stim_us])
    d0 = edges(to_la(rises), to_la(rises + W_US), 0)
    centres = ppg_frames(spec) if centres is None else centres
    spacing = SLOT_SPACING_US[spec.led_pw_code]
    # Frames of an earlier boot, then the LED-off interval before the reset.
    old = np.arange(LA_ORIGIN_US + 50_000, spec.start_us - 300_000, 5004.0)
    old = (old if old_boot else old[:0])[:, None] + spacing * np.arange(3)[None, :]
    phys = np.concatenate([old, centres]).ravel() + D_US
    d1 = edges(to_la(phys - HALF_PW), to_la(phys + HALF_PW), 1)
    return {"channels": {"D0": d0, "D1": d1}, "end_us": float(to_la(phys[-1] + 10_000))}


def build(tmp_path, name="rec", **extra):
    spec = SessionSpec(stim_s=stim_times(150), **{**SPEC, **extra})
    directory, truth = make_recording(tmp_path, spec, name)
    return spec, si.load_recording(directory), truth


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    return build(tmp_path_factory.mktemp("la"))


@pytest.fixture(scope="module")
def clean(base):
    spec, recording, _ = base
    return ls.analyze(recording, capture(spec), stabilization_s=5.0)


def expected(spec):
    l_ecg = spec.stim_ecg_delay_us + spec.ecg_latency_us + spec.anchor_jitter_us / 2
    l_ppg = spec.ppg_latency_us + spec.anchor_jitter_us / 2 - E_US
    return l_ecg, l_ppg


def analyse(recording, spec, **kw):
    return ls.analyze(recording, capture(spec, **kw), stabilization_s=5.0)


def ppg_drain_packets(recording):
    """{anchor: [packets of the three slots]} of the PPG drains."""
    out = {}
    for p in recording["packets"]:
        if p["channel_id"] in ls.PPG_SLOTS:
            out.setdefault(p["t_anchor_us"], []).append(p)
    return out


def test_clean_run_matches_the_answers_within_10_us(base, clean):
    spec, _, _ = base
    result = clean
    assert result["status"] == "evaluable", result["reasons"]
    assert result["clock"]["status"] == "ok"
    assert result["clock"]["la_rate_vs_mcu_ppm"] == pytest.approx(LA_PPM, abs=0.5)
    assert float(result["clock"]["b_exact"]) == result["clock"]["b"]
    fm = result["frame_mapping"]
    assert fm["passed"] is True and fm["mismatch"] == fm["ambiguous"] == 0
    assert fm["first_drain"]["verdict"] == "match" and fm["first_drain_packets_ok"]
    l_ecg, l_ppg = expected(spec)
    for key in ls.PPG_SLOTS:  # red and IR share the frame axis
        assert abs(result["l_ppg_us"][key]["mean_us"] - l_ppg) < 10
    assert abs(result["l_ecg_us"]["mean_us"] - l_ecg) < 10
    assert abs(result["offset"]["mean_us"] - (l_ecg - l_ppg)) < 10
    assert result["offset_scope"] == "confirmatory"
    assert result["events_used"] == result["events_total"] > 130
    assert result["jump_flags"] == [] and result["pe_check"]["passed"] is True
    assert result["d1"]["width_us"]["0xF1"]["mean_us"] == pytest.approx(411, abs=1)
    assert result["d0"]["width_us"]["mean_us"] == pytest.approx(W_US, abs=1)
    gates = result["verdict"]["gates"]
    assert all(gates[k] is True for k in ("a1", "a2", "a3", "a9", "a10",
                                          "frame_mapping", "a4"))
    assert result["verdict"]["run_passed"] is True


def test_a5_reads_the_verdict(clean):
    out = sa.a5([clean] * 10, ["2026-12-05"] * 5 + ["2026-12-06"] * 5)
    assert out["status"] == "evaluated" and out["range_us"] == 0


@pytest.mark.parametrize("shift", [+1, -1])
def test_count_preserving_global_shift_is_caught_by_the_first_drain(base, shift):
    spec, recording, _ = base
    centres = ppg_frames(spec) + shift * PERIOD_US  # same frames, one period off
    result = analyse(recording, spec, centres=centres)
    fm = result["frame_mapping"]
    assert not [r for r in result["reasons"] if r.startswith("D1")]
    assert fm["first_drain"]["verdict"] == "mismatch"
    assert fm["match"] == 0 and fm["passed"] is False
    assert result["verdict"]["gates"]["a4"] is None


def test_one_frame_slip_for_one_second_is_caught_per_drain(tmp_path):
    spec, recording, _ = build(tmp_path)
    lo, hi = spec.start_us + 34e6, spec.start_us + 35e6
    t0 = spec.start_us + spec.ppg_start_offset_us + E_US
    window = 10e6
    assert (lo - t0) // window == (hi - t0) // window  # one 10 s window
    for anchor, group in ppg_drain_packets(recording).items():
        if lo <= anchor < hi:
            for p in group:
                p["t_anchor_us"] += int(PERIOD_US)  # read one frame later
    result = ls.analyze(recording, capture(spec), stabilization_s=5.0)
    fm = result["frame_mapping"]
    assert fm["first_drain"]["verdict"] == "match"
    assert fm["mismatch"] > 10 and fm["passed"] is False
    assert all(lo <= m["t_anchor_us"] < hi + PERIOD_US for m in fm["mismatches"])
    assert fm["match"] + fm["mismatch"] == fm["drains"]  # drains match again after
    assert result["jump_flags"] == []                    # the window flag misses it


def _ambiguous(recording, spec, which):
    """Move the drain number ``which`` 100 us after the end of its last frame."""
    drains = sorted(ppg_drain_packets(recording).items(),
                    key=lambda kv: kv[1][0]["sample_index_ext"])
    anchor, group = drains[which]
    n = group[0]["sample_index_ext"] + group[0]["sample_count"]
    target = int(round(ppg_frames(spec)[n - 1, 2] + HALF_PW + 100))
    for p in group:
        p["t_anchor_us"] = target


def test_ambiguous_first_drain_is_not_evaluable(tmp_path):
    spec, recording, _ = build(tmp_path)
    _ambiguous(recording, spec, 0)
    result = ls.analyze(recording, capture(spec), stabilization_s=5.0)
    fm = result["frame_mapping"]
    assert fm["first_drain"]["verdict"] == "ambiguous"
    assert fm["first_drain_packets_ok"] and fm["slots_disagree"] == 0
    assert fm["ambiguous"] == 1 and fm["mismatch"] == 0
    assert result["status"] == "not_evaluable" and fm["passed"] is None
    assert result["verdict"]["run_passed"] is False


def test_ambiguous_later_drain_is_not_evaluable(tmp_path):
    spec, recording, _ = build(tmp_path)
    _ambiguous(recording, spec, 600)
    result = ls.analyze(recording, capture(spec), stabilization_s=5.0)
    fm = result["frame_mapping"]
    assert fm["first_drain"]["verdict"] == "match"
    assert fm["ambiguous"] == 1 and fm["mismatch"] == 0 and fm["slots_disagree"] == 0
    assert fm["passed"] is None and result["status"] == "not_evaluable"
    assert result["offset_scope"] == "diagnostic"


@pytest.mark.parametrize("case", ["missing_middle", "missing_last", "stray_near",
                                  "residual"])
def test_clock_mapping_refusals(base, case):
    spec, recording, _ = base
    stim = np.array(spec.stim_s) * 1e6 + spec.start_us + D_US
    if case == "missing_middle":
        stim = np.delete(stim, 40)
    elif case == "missing_last":
        stim = stim[:-1]
    elif case == "stray_near":
        stim = np.sort(np.append(stim, stim[0] - 600_000))
    else:
        stim = stim.copy()
        stim[50] += 25.0
    result = analyse(recording, spec, stim_us=stim)
    assert result["status"] == "not_evaluable"
    expected_status = "unpaired_edges" if case == "stray_near" else "no_alignment"
    assert result["clock"]["status"] == expected_status
    assert "frame_mapping" not in result
    assert result["verdict"]["run_passed"] is False


def test_clock_accepts_a_large_rate_error(base):
    spec, recording, _ = base
    global LA_PPM
    saved, LA_PPM = LA_PPM, 600.0
    try:
        result = analyse(recording, spec)
    finally:
        LA_PPM = saved
    assert result["clock"]["status"] == "ok"
    assert result["clock"]["la_rate_vs_mcu_ppm"] == pytest.approx(600, abs=1)


@pytest.fixture(scope="module")
def dropped(tmp_path_factory):
    # A red packet lost on USB, and an ECG packet inside the window of event 40.
    ecg_seq = int((spec_event_s(40) + 0.1) * 512 / 16)
    return build(tmp_path_factory.mktemp("drop"),
                 drop_packets=(("0xF2", 500), ("0xE1", ecg_seq)))


def spec_event_s(i):
    return stim_times(150)[i]


def test_missing_slot_packet_is_missing_evidence_not_a_fault(dropped):
    spec, recording, _ = dropped
    result = analyse(recording, spec)
    fm = result["frame_mapping"]
    assert fm["slots_disagree"] == 1 and fm["mismatch"] == 0
    assert fm["passed"] is None and result["status"] == "not_evaluable"
    assert result["verdict"]["gates"]["a1"] is False


def test_rejected_ecg_event_keeps_its_own_frames(dropped):
    spec, recording, _ = dropped
    rows = {r["event_ordinal"]: r for r in analyse(recording, spec)["events"]}
    t40 = spec.start_us + spec_event_s(40) * 1e6
    bad = [o for o, r in rows.items() if r["t_event_us"] == pytest.approx(t40, abs=2)]
    assert len(bad) == 1 and rows[bad[0]]["ecg_status"] == "gap"
    for o in (bad[0] - 1, bad[0], bad[0] + 1):
        assert 198 <= rows[o]["n_frames"] <= 202  # ~1 s of frames each, none absorbed


def test_capture_without_led_off_before_the_first_drain(base):
    spec, recording, _ = base
    centres = ppg_frames(spec)
    back = np.arange(1, int((centres[0, 0] - LA_ORIGIN_US - 2000) // 5004) + 1)
    lit = np.concatenate([centres[:1] - 5004.0 * back[::-1, None], centres])
    result = analyse(recording, spec, centres=lit, old_boot=False)
    assert result["status"] == "not_evaluable"
    assert any("LED-off" in r for r in result["reasons"])


def test_vcd_round_trip(tmp_path):
    text = "\n".join([
        "$timescale 1 us $end", "$scope module x $end",
        "$var wire 1 ! D0 $end", "$var wire 1 \" D1 $end", "$upscope $end",
        "$enddefinitions $end", "#0 0! 1\"", "#100 1!", "#150 0\"", "#561 1\"",
        "#50100 0!", "#60000"])
    cap = ls.parse_vcd(text)
    t0, v0 = cap["channels"]["D0"]
    assert t0.tolist() == [0, 100, 50100] and v0.tolist() == [0, 1, 0]
    start, end = ls.pulses(*cap["channels"]["D1"], active=0)
    assert start.tolist() == [150] and end.tolist() == [561]
    assert cap["end_us"] == 60000
    ns = ls.parse_vcd(text.replace("1 us", "100 ns"))
    assert ns["channels"]["D0"][0].tolist() == [0, 10, 5010]
    path = tmp_path / "c.vcd"
    path.write_text(text, encoding="ascii")
    assert ls.read_vcd(path)["channels"]["D0"][0].tolist() == [0, 100, 50100]
    with pytest.raises(ls.LaSyncError):
        ls.parse_vcd(text.replace("#100 1!", "#100 x!"))


def test_pulses_cut_by_the_capture_are_dropped():
    t = np.array([0.0, 10.0, 20.0, 30.0])
    start, end = ls.pulses(t, np.array([1, 0, 1, 0]), active=1)  # starts high, ends high
    assert start.tolist() == [20.0] and end.tolist() == [30.0]
    start, end = ls.pulses(t, np.array([0, 1, 0, 1]), active=1)
    assert start.tolist() == [10.0] and end.tolist() == [20.0]
