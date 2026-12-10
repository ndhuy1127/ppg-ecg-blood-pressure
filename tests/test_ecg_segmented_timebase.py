"""ECG time axis in segments (sync test plan section 9, "Sửa đổi 2026-12-06").

The ECG line failed A3 over a 72 min cold start (bring-up report 12.13): the ECG
rate against the MCU clock moved about 0.85 ppm while the board warmed. The ECG
axis is chosen on a separate cold-start run in a fixed order: 300 s knots, else
60 s knots, both with the cut-and-merge rules of the 10 s model and A3 on 10 s
blocks. SYNTHETIC only: verifies code.
"""

import numpy as np
import pytest

from scripts import select_ecg_timebase as sel
from software.device import session_ingest as si
from software.device import sync_analysis as sa

FS = 512.0
N = 16  # samples per ECG packet


def _ecg_packets(duration_s, warm_ppm=0.85, tau_s=480.0, jitter_us=100.0, seed=5,
                 chain_id=0, gap=None, start_s=0.0, wobble=None):
    """ECG FIFO packets whose anchor drifts like a warming crystal: the rate
    moves ``warm_ppm`` with time constant ``tau_s`` (anchor shift
    warm_ppm * tau * (1 - exp(-t / tau))), plus a read delay uniform in
    [0, jitter_us]. ``gap`` = (from_s, to_s) drops the packets in between;
    ``wobble`` = (amplitude_us, period_s) adds a sine."""
    rng = np.random.default_rng(seed)
    out = []
    for n in range(int(duration_s * FS / N)):
        k = N * n + N - 1
        t = start_s * 1e6 + k * 1e6 / FS
        if gap and gap[0] * 1e6 <= t < gap[1] * 1e6:
            continue
        shift = warm_ppm * tau_s * (1 - np.exp(-t / (tau_s * 1e6)))
        if wobble:
            shift += wobble[0] * np.sin(2 * np.pi * t / (wobble[1] * 1e6))
        out.append({"disposition": "accepted", "channel_id": "0xE1", "status": 0,
                    "session_id": 7, "version": 2, "chain_id": chain_id,
                    "sample_index_ext": N * n, "sample_count": N,
                    "t_anchor_us": 1e6 + t + 400 + shift + rng.uniform(0, jitter_us)})
    return out


def _recording(packets):
    return {"decode": {"sessions": [{"session_id": 7, "packet_schema": "packet-schema-v0.2"}]},
            "metadata": {"channels": {"0xE1": {"fs_nominal_mhz": 512_000}}},
            "packets": packets}


def test_pairs_give_their_ecg_model_and_keep_the_ppg_10_s_axis():
    assert si.chain_model(si.ECG300_PAIR, "0xE1") == "segmented-300s"
    assert si.chain_model(si.ECG60_PAIR, "0xE1") == "segmented-60s-cut"
    for pair in si.PAIR_MODELS:
        assert {si.chain_model(pair, k) for k in si.PPG_KEYS} == {"segmented-10s"}
        assert si.chain_model(pair, "0xA1") == "line"
    assert si.chain_model(si.PAIR_MODEL, "0xE1") == "line"
    assert si.A3_BLOCK_US_BY_MODEL["segmented-300s"] == si.A3_BLOCK_US
    assert si.A3_BLOCK_US_BY_MODEL["segmented-60s-cut"] == si.A3_BLOCK_US


def test_300_s_knots_follow_the_warm_up_that_one_line_cannot():
    packets = _ecg_packets(4320)
    line = si.fit_timebase(packets, FS, "line")
    seg = si.fit_timebase(packets, FS, "segmented-300s")
    assert line["residual_block_max_us"] > si.A3_LIMIT_US
    assert seg["segment_problem"] is None
    assert seg["residual_block_max_us"] < 60
    assert seg["line_residual_block_max_us"] == line["residual_block_max_us"]
    steps = np.diff(seg["knots_k"])
    assert steps[:-1].tolist() == [300 * FS] * (len(steps) - 1)
    assert seg["b_us"] == line["b_us"]  # A2 keeps the line


def test_a_step_in_read_delay_is_not_absorbed_by_300_s_knots():
    # A 0.5 ms step in the FIFO read delay for 40 s: 300 s knots cannot follow it,
    # so A3 on 10 s blocks still sees it.
    packets = _ecg_packets(1800, warm_ppm=0.0)
    for p in packets:
        if 900e6 <= p["t_anchor_us"] - 1e6 < 940e6:
            p["t_anchor_us"] += 500.0
    assert si.fit_timebase(packets, FS, "segmented-300s")["residual_block_max_us"] > 300


def test_backlog_gap_at_the_start_is_cut_not_invalid():
    # Backlog packets, then 90 s without anchors (MCU ran before the port opened).
    packets = _ecg_packets(2700, gap=(2.0, 92.0))
    assert si.fit_timebase(packets, FS, "segmented-300s")["segment_problem"] is None
    cut = si.fit_timebase(packets, FS, "segmented-60s-cut")
    assert cut["segment_problem"] is None and cut["split_gaps_k"]
    # The 60 s model as decided on 2026-11-21 (no cut, no merge) is invalid here.
    assert si.fit_timebase(packets, FS, "segmented-60s")["segment_problem"]


def test_sparse_300_s_segment_is_merged():
    # Anchors only in the first 100 s of the third 300 s segment, then 250 s
    # without (under one segment, so no cut): that segment joins a neighbour.
    packets = _ecg_packets(2700, gap=(700.0, 950.0))
    seg = si.fit_timebase(packets, FS, "segmented-300s")
    assert seg["segment_problem"] is None and seg["merged_knots_k"]
    assert not seg["split_gaps_k"]


def test_selection_takes_300_s_first():
    out = sel.select(_recording(_ecg_packets(4320)))
    assert out["usable"] is True and out["chosen"] == si.ECG300_PAIR
    assert out["fits"]["line"]["passed"] is False
    assert out["fits"]["segmented-300s"]["passed"] is True


def test_selection_falls_back_to_60_s_then_to_none():
    # A 0.3 ms swing with a 10 min period: knots every 300 s sit on its zeros,
    # knots every 60 s follow it.
    fast = _ecg_packets(2700, warm_ppm=0.0, wobble=(300.0, 600.0))
    out = sel.select(_recording(fast))
    assert out["fits"]["segmented-300s"]["passed"] is False
    assert out["chosen"] == si.ECG60_PAIR
    # Read-delay bursts of 0.5 ms every 5 min: neither candidate passes.
    bursts = _ecg_packets(2700, warm_ppm=0.0)
    for p in bursts:
        if (p["t_anchor_us"] - 1e6) % 300e6 < 20e6:
            p["t_anchor_us"] += 500.0
    out = sel.select(_recording(bursts))
    assert out["usable"] is True and out["chosen"] is None


def test_selection_run_needs_one_chain_40_min_and_the_warm_up():
    assert sel.select(_recording(_ecg_packets(1800)))["usable"] is False
    two = _ecg_packets(1300) + _ecg_packets(1300, chain_id=1, start_s=1400)
    out = sel.select(_recording(two))
    assert out["usable"] is False and "chains" in out["reason"]
    # A few packets at each end of a long recording do not show the warm-up.
    hollow = _ecg_packets(2700, gap=(1.0, 2690.0))
    out = sel.select(_recording(hollow))
    assert out["usable"] is False and "gap" in out["reason"]
    rec = _recording(_ecg_packets(2700))
    rec["decode"]["sessions"].append(dict(rec["decode"]["sessions"][0], session_id=8))
    assert "sessions" in sel.select(rec)["reason"]


def test_selection_refuses_another_nominal_rate():
    rec = _recording(_ecg_packets(2700))
    rec["metadata"]["channels"]["0xE1"]["fs_nominal_mhz"] = 256_000
    with pytest.raises(si.IngestError, match="512"):
        sel.select(rec)


def test_a3_reports_the_ecg_line_alongside():
    rows = [{"channel": "0xE1", "chain_id": 0, "model": "segmented-300s",
             "residual_block_max_us": 40.0, "line_residual_block_max_us": 469.0}]
    a3 = sa._a3(rows, si.ECG300_PAIR)
    assert a3["passed"] is True and a3["block_s"]["0xE1:chain0"] == 10.0
    assert a3["line_block_max_us"]["0xE1:chain0"] == 469.0
    with pytest.raises(ValueError):
        si.chain_model("segmented-300s", "0xE1")  # a fit model, not a series model
