"""Optical sync analysis (la-sync-v2) on SYNTHETIC recordings and captures.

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
missing D0 pulse, a missing last pulse, a stray D0 pulse near the run and a
lone event displaced 45 us refuse the clock mapping, a lone 25 us displacement
is kept and listed, and a 120 min clock-rate drift is followed by the spline
(2026-12-06); a drain missing in one slot is
missing evidence, not a device fault; a rejected ECG event keeps its own
frames; a new PPG chain (bit 5) continues the count after an LED-off interval,
is not evaluable without one, and a new chain counted one frame off is a
mismatch; A11 refits each block (ECG and PPG read delays of opposite sign, no
load effect, a missing boundary, fits on block anchors only); a restart
needs darkness after the last drain of the chain before; a chain without a
reliable drain is not dropped; a stimulus in a restart gap gets no PPG frames;
intervals are cut at the A6 blocks; the frame end is the light-on edge plus
LED_PW, so a late light-off edge neither makes a drain ambiguous nor hides
one (2026-12-05). SYNTHETIC only: verifies code.
"""

import json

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


def capture(spec, centres=None, stim_us=None, old_boot=True, stretch_us=0.0,
            glitch_every=None):
    """Capture dict as ``la_sync.parse_vcd`` returns. ``stim_us``: physical D0
    rise times (MCU clock); default every event plus ``D_US``. ``stretch_us``
    delays every light-off edge (a slow phototransistor). ``glitch_every``: a
    1 us light pulse 1 us after the light-off edge of every n-th pulse (noise on
    the slow rising edge, seen 2026-12-06)."""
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
    on, off = phys - HALF_PW, phys + HALF_PW + stretch_us
    if glitch_every is not None:
        tail = off[::glitch_every]
        on, off = np.r_[on, tail + 1.0], np.r_[off, tail + 2.0]
    d1 = edges(to_la(on), to_la(off), 1)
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


def test_ecg_segmented_pair_gives_the_same_answers(base, clean):
    """The ECG segmented pairs of 2026-12-06 on a clean run (one ECG rate):
    the same offset as the line pair, the model recorded; any other model is
    refused."""
    spec, recording, _ = base
    result = ls.analyze(recording, capture(spec), stabilization_s=5.0,
                        timebase_model=si.ECG300_PAIR)
    assert result["status"] == "evaluable", result["reasons"]
    assert result["timebase_model"] == si.ECG300_PAIR
    assert result["a3"]["fit_models"]["0xE1:chain0"] == "segmented-300s"
    assert result["verdict"]["run_passed"] is True
    assert abs(result["offset"]["mean_us"] - clean["offset"]["mean_us"]) < 2
    with pytest.raises(ls.LaSyncError, match="timebase_model"):
        ls.analyze(recording, capture(spec), stabilization_s=5.0, timebase_model="line")


def test_ecg_60_s_axis_is_used_for_the_events_of_a_drifting_ecg(tmp_path):
    """ECG clock bending 40 ppm per minute: the line pair fails A3 (run not
    passed), the 60 s pair follows it and gives the right offset, so the
    events are timed on the segmented ECG axis, not on the line."""
    spec, recording, _ = build(tmp_path, ecg_clock_ppm_per_min=40.0)
    lap = capture(spec)
    line = ls.analyze(recording, lap, stabilization_s=5.0)
    assert line["a3"]["passed"] is False and line["verdict"]["run_passed"] is False
    seg = ls.analyze(recording, lap, stabilization_s=5.0, timebase_model=si.ECG60_PAIR)
    assert seg["a3"]["passed"] is True, seg["a3"]
    assert seg["a3"]["line_block_max_us"]["0xE1:chain0"] > si.A3_LIMIT_US
    l_ecg, l_ppg = expected(spec)
    assert abs(seg["offset"]["mean_us"] - (l_ecg - l_ppg)) < 20
    assert len(seg["offset_by_minute_us"]) >= 2


def test_a5_reads_the_verdict(clean):
    out = sa.a5([clean] * 10, ["2026-12-05"] * 5 + ["2026-12-06"] * 5)
    assert out["status"] == "evaluated" and out["range_us"] == 0


def test_a5_cli_reads_la_sync_reports(clean, tmp_path):
    """analyze_sync a5 takes the reports of analyze_la_sync (date and raw hash
    under "inputs")."""
    from scripts import analyze_sync
    paths = []
    for i in range(10):
        report = {**clean, "session_id": 1000 + i,
                  "inputs": {"raw_sha256": f"{i:064x}",
                             "pc_start_time_utc": f"2026-12-0{6 + i // 5}T08:00:00+00:00"}}
        path = tmp_path / f"run{i}.json"
        path.write_text(json.dumps(report), encoding="utf-8")
        paths.append(path)
    out = analyze_sync.run_a5(paths, tmp_path / "a5", raw_root=tmp_path / "raw")
    assert out["status"] == "evaluated" and out["range_us"] == 0
    assert out["dates"][:5] == ["2026-12-06"] * 5 and out["dates"][5:] == ["2026-12-07"] * 5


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


def _ambiguous(recording, spec, which, after_us=100):
    """Move the drain number ``which`` ``after_us`` after the end of its last
    frame (light-on edge plus 411 us)."""
    drains = sorted(ppg_drain_packets(recording).items(),
                    key=lambda kv: kv[1][0]["sample_index_ext"])
    anchor, group = drains[which]
    n = group[0]["sample_index_ext"] + group[0]["sample_count"]
    target = int(round(ppg_frames(spec)[n - 1, 2] + HALF_PW + after_us))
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
        stim[50] += 45.0
    result = analyse(recording, spec, stim_us=stim)
    assert result["status"] == "not_evaluable"
    expected_status = "unpaired_edges" if case == "stray_near" else "no_alignment"
    assert result["clock"]["status"] == expected_status
    assert "frame_mapping" not in result
    assert result["verdict"]["run_passed"] is False


def test_lone_late_edge_under_the_gap_limit_is_kept_and_listed(base, clean):
    spec, recording, _ = base
    stim = np.array(spec.stim_s) * 1e6 + spec.start_us + D_US
    stim[50] += 25.0
    result = analyse(recording, spec, stim_us=stim)
    clock = result["clock"]
    assert clock["status"] == "ok" and clock["n_paired"] == len(stim)
    assert len(clock["excursions"]) in (1, 2)
    assert {round(e["t_event_us"]) for e in clock["excursions"]} >= {
        round(clock["residuals"][50][0])}
    assert result["frame_mapping"] == clean["frame_mapping"]


def _drifting_pairs(n=7500, warm_ppm=0.2, tau_s=600.0, late=()):
    """Events 1 s apart over n s; the LA runs at -58.4 ppm against the MCU and
    the rate settles by warm_ppm with time constant tau_s (the board warming up,
    2026-12-06). ``late``: (index, us) events stamped late."""
    te = 2e6 + 1_000_000.0 * np.arange(n) + np.linspace(0, 900, n)
    s = (te - te[0]) * 1e-6
    rate = -58.4e-6 - warm_ppm * 1e-6 * (1 - np.exp(-s / tau_s))
    dt = np.diff(te)
    t_la = 5e6 + np.r_[0.0, np.cumsum(dt * (1 - rate[1:]))]
    te = te.copy()
    for i, us in late:
        te[i] += us
    return t_la, te


def test_spline_follows_a_slow_rate_drift_that_one_line_cannot(monkeypatch):
    t_la, te = _drifting_pairs()
    clock = ls.map_clock(t_la, te)
    assert clock["status"] == "ok" and clock["n_segments"] == 25
    assert clock["residual_max_us"] < 5 and "a" not in clock
    assert np.allclose(ls.clock_eval(clock, t_la), te, atol=5)
    monkeypatch.setitem(ls.LIMITS, "clock_knot_s", 1e9)  # one line
    assert ls.map_clock(t_la, te)["status"] == "no_alignment"


def test_spline_still_refuses_a_step_and_lists_lone_late_events():
    t_la, te = _drifting_pairs(late=((3000, 25.0),))
    clock = ls.map_clock(t_la, te)
    assert clock["status"] == "ok"
    assert [round(e["t_event_us"]) for e in clock["excursions"]][:1] == [round(te[3000])]
    # A 40 us timestamp step from event 4000 on: the gap rule refuses it.
    t_la, te = _drifting_pairs()
    te[4000:] += 40.0
    assert ls.map_clock(t_la, te)["status"] == "no_alignment"


def test_short_final_segment_is_merged_and_a_late_last_event_is_seen():
    """301 pairs 1 s apart, only the last event 25 us late: without the merge
    a knot just before it would absorb the delay and bend the extrapolation."""
    t_la = 1_000_000.0 * np.arange(301)
    te = t_la * (1 + 50e-6) + 7.0
    te[-1] += 25.0
    clock = ls.map_clock(t_la, te)
    assert clock["status"] == "ok" and clock["n_segments"] == 1
    assert any(abs(e["t_event_us"] - te[-1]) < 1 for e in clock["excursions"])
    ten_ms = ls.clock_eval(clock, t_la[-1] + 10_000) - ls.clock_eval(clock, t_la[-1])
    assert abs(ten_ms - 10_000 * (1 + 50e-6)) < 0.01


def test_clock_eval_is_continuous_and_extrapolates_the_end_segments():
    model = {"knots_la_us": [0.0, 10.0, 30.0], "knots_mcu_us": [100.0, 120.0, 130.0]}
    got = ls.clock_eval(model, [-5.0, 0.0, 5.0, 10.0, 20.0, 30.0, 40.0])
    assert got.tolist() == [90.0, 100.0, 110.0, 120.0, 125.0, 130.0, 135.0]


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


# ---------------------------------------------------------------- new PPG chain

def reconfigure(recording, at_us, gap_drains=3, unreliable=False):
    """A MAX30101 reconfiguration in the recording: the PPG drains from the first
    one after ``at_us`` on lose ``gap_drains`` drains (no sample while the LEDs
    are off), the rest start chain 1 (status bit 5 on its first packets, index
    continuing with a jump). Returns (k1, k2): the first missing and the first
    new-chain sample index."""
    drains = sorted({(p["sample_index_ext"], p["sample_count"], p["t_anchor_us"])
                     for p in recording["packets"] if p["channel_id"] in ls.PPG_SLOTS})
    i = next(n for n, d in enumerate(drains) if d[2] > at_us)
    k1, k2 = drains[i][0], drains[i + gap_drains][0]
    kept = []
    for p in recording["packets"]:
        if p["channel_id"] in ls.PPG_SLOTS and p["sample_index_ext"] >= k1:
            if p["sample_index_ext"] < k2:
                continue
            p["chain_id"] = 1
            if unreliable:
                p["disposition"] = "accepted_anchor_unreliable"
            if p["sample_index_ext"] == k2:
                p["status"] |= 1 << 5
        kept.append(p)
    recording["packets"] = kept
    for key, (chain, index, value) in list(recording["samples"].items()):
        if key[2] in ls.PPG_SLOTS:
            chain, index, value = map(np.asarray, (chain, index, value))
            keep = (index < k1) | (index >= k2)
            chain = np.where(index >= k2, 1, chain)[keep]
            recording["samples"][key] = (chain, index[keep], value[keep])
    return k1, k2


@pytest.fixture
def chained(tmp_path):
    spec, recording, _ = build(tmp_path)
    k1, k2 = reconfigure(recording, spec.start_us + 70e6)
    return spec, recording, k1, k2


def test_new_chain_after_an_led_off_interval_continues_the_count(chained):
    spec, recording, k1, k2 = chained
    centres = np.delete(ppg_frames(spec), np.s_[k1:k2], axis=0)  # LEDs off 120 ms
    result = analyse(recording, spec, centres=centres)
    fm = result["frame_mapping"]
    assert result["status"] == "evaluable", result["reasons"]
    assert [c["chain"] for c in fm["chains"]] == [0, 1]
    assert fm["chains"][1]["base_index"] == k2 and fm["chains"][1]["mismatch"] == 0
    assert fm["passed"] is True and fm["mismatch"] == fm["ambiguous"] == 0
    l_ecg, l_ppg = expected(spec)
    assert abs(result["l_ppg_us"]["0xF1"]["mean_us"] - l_ppg) < 10
    assert abs(result["offset"]["mean_us"] - (l_ecg - l_ppg)) < 10
    chains = [r["ppg_chain"] for r in result["events"]]
    assert {0, 1} <= set(chains) and chains.count(None) <= 1  # one may fall in the gap


def test_new_chain_without_led_off_is_not_evaluable(chained):
    spec, recording, _, _ = chained
    result = analyse(recording, spec)  # light never stops: no evidence of a reconfiguration
    assert result["status"] == "not_evaluable"
    assert any("chain 1" in r and "LED-off" in r for r in result["reasons"])
    assert result["frame_mapping"]["passed"] is None


def test_new_chain_counted_one_frame_off_is_a_mismatch(chained):
    spec, recording, k1, k2 = chained
    # The light restarts one frame before the first sample of the new chain: the
    # chain's count is one off (the LED-off interval is still 115 ms).
    centres = np.delete(ppg_frames(spec), np.s_[k1:k2 - 1], axis=0)
    result = analyse(recording, spec, centres=centres)
    fm = result["frame_mapping"]
    assert fm["chains"][0]["mismatch"] == 0
    assert fm["chains"][1]["first_drain"]["verdict"] == "mismatch"
    assert fm["passed"] is False


def test_restart_darkness_must_follow_the_last_drain(chained):
    spec, recording, k1, k2 = chained
    # Dark for about 60 ms, but light again 12 ms after the last drain of chain 0.
    centres = np.delete(ppg_frames(spec), np.s_[k1 - 10:k1 + 2], axis=0)
    result = analyse(recording, spec, centres=centres)
    assert any("chain 1" in r and "LED-off" in r for r in result["reasons"])
    assert result["frame_mapping"]["passed"] is None


def test_chain_without_a_reliable_drain_is_not_dropped(tmp_path):
    spec, recording, _ = build(tmp_path)
    k1, k2 = reconfigure(recording, spec.start_us + 70e6, unreliable=True)
    centres = np.delete(ppg_frames(spec), np.s_[k1:k2], axis=0)
    result = analyse(recording, spec, centres=centres)
    assert any("chain 1" in r and "reliable anchor" in r for r in result["reasons"])
    assert result["status"] == "not_evaluable"
    assert result["frame_mapping"]["passed"] is None


def test_stimulus_in_a_restart_gap_gets_no_ppg(tmp_path):
    spec, recording, _ = build(tmp_path)
    k1, k2 = reconfigure(recording, spec.start_us + 70e6, gap_drains=40)  # 1.6 s off
    centres = np.delete(ppg_frames(spec), np.s_[k1:k2], axis=0)
    result = analyse(recording, spec, centres=centres)
    assert result["status"] == "evaluable", result["reasons"]
    gap = [r for r in result["events"] if r["ppg_chain"] is None]
    assert gap and all(r["offset_us"] is None and r["n_frames"] == 0 for r in gap)
    l_ecg, l_ppg = expected(spec)
    assert abs(result["offset"]["mean_us"] - (l_ecg - l_ppg)) < 10


def test_intervals_are_cut_at_a6_blocks(base, monkeypatch):
    spec, recording, _ = base
    monkeypatch.setattr(sa, "A6_BLOCK_S", 30.0)
    rows = analyse(recording, spec)["events"][1:-1]
    short = [r for r in rows if r["n_frames"] < 190]  # about 200 frames per event
    assert 3 <= len(short) <= 5                       # boundaries at 30, 60, 90, 120 s


# ---------------------------------------------------------------- A11

A11_BLOCK_S = 30.0  # 13 boundaries, same rules, shorter blocks (test speed)


@pytest.fixture
def short_blocks(monkeypatch):
    monkeypatch.setitem(sa.A11, "block_s", A11_BLOCK_S)


def build_a11(tmp_path, step_us, channel, drop_boundary=False):
    marks = [3.0 + A11_BLOCK_S * k for k in range(13)]
    if drop_boundary:
        marks.pop(5)
    steps = []
    for k in range(1, 12, 2):  # anchors later by step_us in every high block
        steps += [(3.0 + A11_BLOCK_S * k, step_us), (3.0 + A11_BLOCK_S * (k + 1), -step_us)]
    end = 3.0 + A11_BLOCK_S * 12 + 4
    extra = {"duration_s": end + 2, "events": tuple((2, t) for t in marks),
             f"{channel}_anchor_steps": tuple(steps)}
    spec = SessionSpec(stim_s=stim_times(end, start_s=1.5), **{**SPEC, **extra})
    directory, _ = make_recording(tmp_path, spec, "a11")
    return spec, si.load_recording(directory)


@pytest.fixture
def block_fits(monkeypatch):
    """Records (lo, hi, channel, anchors) of every time-axis fit made for A11."""
    calls, inside = [], []
    original_axis, original_fit = ls._block_axis, si.fit_timebase

    def axis(pool, lo, hi, *args):
        inside.append((lo, hi))
        try:
            return original_axis(pool, lo, hi, *args)
        finally:
            inside.pop()

    def fit(packets, *args, **kw):
        if inside:
            calls.append((*inside[-1], {p["channel_id"] for p in packets},
                          [p["t_anchor_us"] for p in packets]))
        return original_fit(packets, *args, **kw)

    monkeypatch.setattr(ls, "_block_axis", axis)
    monkeypatch.setattr(si, "fit_timebase", fit)
    return calls


def _a11_gate_ok(result):
    gates = result["verdict"]["gates"]
    base = (result["status"] == "evaluable"
            and all(gates[g] is True for g in ("frame_mapping", "a3", "a9")))
    return gates["a11"] is (result["a11"]["passed"] if base else None)


@pytest.mark.parametrize("channel, step_us, sign, passed",
                         [("ecg", 400.0, 1.0, False), ("ppg", 100.0, -1.0, True)])
def test_a11_refits_each_block(tmp_path, short_blocks, block_fits, channel, step_us, sign,
                               passed):
    # A later ECG read moves the ECG samples later in a session of its own (offset
    # up); a later PPG read moves the PPG samples later (offset down).
    spec, recording = build_a11(tmp_path, step_us, channel)
    result = analyse(recording, spec)
    a11 = result["a11"]
    assert a11["status"] == "evaluated", a11
    assert len(a11["blocks"]) == 12 and len(a11["pair_diffs_us"]) == 6
    assert a11["diff_us"] == pytest.approx(sign * step_us, abs=30)
    assert a11["passed"] is passed
    assert a11["residual_corrected"]["diff_us"] is not None
    assert _a11_gate_ok(result)
    # Every block has its own ECG and PPG fits, on anchors of that block only
    # (a whole-run axis gives nearly the same PPG answer, so check the inputs).
    blocks = {(lo, hi) for lo, hi, _, _ in block_fits}
    assert len(blocks) == 12
    for lo, hi, channels, anchors in block_fits:
        assert anchors and lo <= min(anchors) and max(anchors) < hi
    for block in blocks:
        kinds = [ch for lo, hi, ch, _ in block_fits if (lo, hi) == block]
        assert {"0xE1"} in kinds and any(ch <= set(ls.PPG_SLOTS) for ch in kinds)


def test_a11_without_a_load_effect(tmp_path, short_blocks):
    spec, recording = build_a11(tmp_path, 0.0, "ecg")
    result = analyse(recording, spec)
    assert result["a11"]["status"] == "evaluated"
    assert abs(result["a11"]["diff_us"]) < 20
    assert result["verdict"]["gates"]["a11"] is True and _a11_gate_ok(result)


def test_a11_with_a_missing_boundary_is_not_evaluable(tmp_path, short_blocks):
    spec, recording = build_a11(tmp_path, 100.0, "ecg", drop_boundary=True)
    result = analyse(recording, spec)
    assert result["a11"]["status"] == "not_evaluable"
    assert result["verdict"]["gates"]["a11"] is None


# ------------------------------------------------- slow light-off edge (2026-12-05)

def test_frame_end_is_the_light_on_edge_plus_led_pw(tmp_path):
    """A drain 350 us after the end of its frame, with light-off edges 200 us
    late: the light-off edge is only 150 us from the anchor, but the frame end
    (light-on edge + LED_PW) is 350 us away, so the drain matches; the
    light-off margin is still reported."""
    spec, recording, _ = build(tmp_path)
    _ambiguous(recording, spec, 600, after_us=350)
    result = ls.analyze(recording, capture(spec, stretch_us=200.0), stabilization_s=5.0)
    fm = result["frame_mapping"]
    assert result["led_pw_us"] == 411
    assert fm["ambiguous"] == fm["mismatch"] == 0 and fm["passed"] is True
    d1 = result["d1"]
    assert d1["anchor_minus_last_frame_end_us"]["min_us"] == pytest.approx(350, abs=2)
    assert d1["anchor_minus_last_light_off_us"]["min_us"] == pytest.approx(150, abs=2)
    assert d1["width_us"]["0xF3"]["mean_us"] == pytest.approx(611, abs=1)


def test_late_light_off_does_not_hide_an_ambiguous_drain(tmp_path):
    """100 us after the frame end stays ambiguous however late the light-off
    edge is."""
    spec, recording, _ = build(tmp_path)
    _ambiguous(recording, spec, 600)
    result = ls.analyze(recording, capture(spec, stretch_us=400.0), stabilization_s=5.0)
    fm = result["frame_mapping"]
    assert fm["ambiguous"] == 1 and fm["passed"] is None
    assert result["status"] == "not_evaluable"


# ------------------------------------------------------ D1 glitch filter (2026-12-06)

def test_deglitch_closes_short_gaps_then_drops_short_pulses():
    start = np.array([0.0, 412.0, 1000.0, 5000.0])
    end = np.array([411.0, 413.0, 1411.0, 5001.0])
    s, e, counts = ls.deglitch(start, end, 20.0)
    # 1 us gap after the first pulse: merged into 0-413; the isolated 1 us
    # pulse at 5000 is dropped.
    assert s.tolist() == [0.0, 1000.0] and e.tolist() == [413.0, 1411.0]
    assert counts == {"gaps_closed": 1, "pulses_dropped": 1, "chatter_at": []}
    s, e, counts = ls.deglitch(start[:0], end[:0], 20.0)
    assert len(s) == 0 and counts == {"gaps_closed": 0, "pulses_dropped": 0,
                                      "chatter_at": []}


def test_deglitch_edge_cases():
    # Two consecutive short gaps merge into one pulse; a gap or a pulse of
    # exactly 20 us is kept.
    s, e, c = ls.deglitch([0.0, 205.0, 410.0, 431.0, 2000.0],
                          [200.0, 400.0, 411.0, 451.0, 2020.0], 20.0)
    assert s.tolist() == [0.0, 431.0, 2000.0] and e.tolist() == [411.0, 451.0, 2020.0]
    assert c == {"gaps_closed": 2, "pulses_dropped": 0, "chatter_at": []}
    # Chatter: two 9 us pulses 2 us apart make a 20 us pulse with no solid part;
    # it is dropped and listed.
    s, e, c = ls.deglitch([0.0, 11.0, 1000.0], [9.0, 20.0, 1411.0], 20.0)
    assert s.tolist() == [1000.0] and c["chatter_at"] == [0.0]
    assert c["pulses_dropped"] == 1


def _with_chatter(spec, t0_la):
    cap = capture(spec)
    t, v = cap["channels"]["D1"]
    t = np.r_[t, t0_la + np.array([0.0, 9.0, 11.0, 20.0])]
    v = np.r_[v, [0, 1, 0, 1]]
    order = np.argsort(t, kind="stable")
    cap["channels"]["D1"] = (t[order], v[order])
    return cap


def test_chatter_among_the_frames_is_not_evaluable(base):
    spec, recording, _ = base
    # 1200 us after the IR centre of frame 2000: dark, before the next frame.
    t0 = float(to_la(ppg_frames(spec)[2000, 2] + D_US + 1200.0))
    result = ls.analyze(recording, _with_chatter(spec, t0), stabilization_s=5.0)
    g = result["d1"]["glitches"]
    assert len(g["chatter_us"]) == 1 and g["chatter_near_frames"] == 1
    assert result["status"] == "not_evaluable"
    assert any("chatter" in r for r in result["reasons"])


def test_chatter_long_before_the_first_frame_is_only_reported(base, clean):
    """Chatter more than 20 ms before the first frame (an unpowered board,
    2026-12-06) is dropped and listed; the run stays evaluable."""
    spec, recording, _ = base
    result = ls.analyze(recording, _with_chatter(spec, 1000.0), stabilization_s=5.0)
    g = result["d1"]["glitches"]
    assert len(g["chatter_us"]) == 1 and g["chatter_near_frames"] == 0
    assert result["status"] == "evaluable"
    assert result["frame_mapping"] == clean["frame_mapping"]


def test_chatter_among_earlier_boot_frames_is_only_reported(base, clean):
    """Chatter between the frames of an earlier boot (pulse groups long before
    the run's first frame) is not near the run (fixed 2026-12-06: the window
    began at the first pulse group of the capture)."""
    spec, recording, _ = base
    t0 = float(to_la(LA_ORIGIN_US + 50_000 + 5004.0 * 10 + 3000.0))
    result = ls.analyze(recording, _with_chatter(spec, t0), stabilization_s=5.0)
    g = result["d1"]["glitches"]
    assert len(g["chatter_us"]) == 1 and g["chatter_near_frames"] == 0
    assert result["status"] == "evaluable"
    assert result["frame_mapping"] == clean["frame_mapping"]


def test_chatter_just_before_the_first_frame_of_the_run_is_not_evaluable(base):
    spec, recording, _ = base
    first = ppg_frames(spec)[0, 0] + D_US - HALF_PW
    t0 = float(to_la(first - 10_000.0))   # 10 ms before: inside the 20 ms window
    result = ls.analyze(recording, _with_chatter(spec, t0), stabilization_s=5.0)
    assert result["d1"]["glitches"]["chatter_near_frames"] == 1
    assert result["status"] == "not_evaluable"


def test_chatter_between_the_last_frame_and_the_last_anchor_is_not_evaluable(base):
    """The drain check sees frames up to the last anchor, so chatter there
    counts even after the last frame the sample count needs."""
    spec, recording, _ = base
    last_anchor = max(ppg_drain_packets(recording))
    t0 = float(to_la(last_anchor - 100.0 + D_US))
    result = ls.analyze(recording, _with_chatter(spec, t0), stabilization_s=5.0)
    assert result["d1"]["glitches"]["chatter_near_frames"] == 1
    assert result["status"] == "not_evaluable"


def test_glitches_on_the_light_off_edge_are_filtered(tmp_path, base, clean):
    """A 1 us pulse after every 500th light-off edge: filtered, the run is as
    clean as without glitches and the count is reported."""
    spec, recording, _ = base
    result = ls.analyze(recording, capture(spec, glitch_every=500), stabilization_s=5.0)
    assert result["status"] == "evaluable"
    assert result["frame_mapping"] == clean["frame_mapping"]
    g = result["d1"]["glitches"]
    assert g["gaps_closed"] > 0 and g["raw_pulses"] == result["d1"]["pulses"] + g["gaps_closed"]


def test_without_the_filter_glitches_break_the_frames(base, monkeypatch):
    """Discriminates the filter: with ``glitch_us`` 0 the same capture has frames
    without 3 pulses and is not evaluable."""
    spec, recording, _ = base
    monkeypatch.setitem(ls.LIMITS, "glitch_us", 0.0)
    result = ls.analyze(recording, capture(spec, glitch_every=500), stabilization_s=5.0)
    assert result["status"] == "not_evaluable"
    assert any("without 3 pulses" in r for r in result["reasons"])
