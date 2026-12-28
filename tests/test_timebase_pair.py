"""Time-axis pair of 2026-11-26: ECG line, PPG segmented-10s (device-session-v2).

hardware/test_reports/sync_10min_test_plan.md section 9, "Sửa đổi 2026-11-26": the
PPG time axis is a continuous piecewise-linear function of the sample index with
knots every round(10 s x 200) = 2000 samples, A3 of the PPG on 30 s blocks; the ECG
keeps one line and A3 on 10 s blocks. SYNTHETIC only: verifies code.
"""

import csv
import json
from pathlib import Path

import numpy as np
import pytest

from scripts import device_session
from software.device import session_ingest as si
from software.device import sync_analysis as sa
from software.device.synthetic_session import SessionSpec
from tests.device_fixtures import cuff_row, make_recording, write_cuff_log

ROOT = Path(__file__).resolve().parents[1]
V1 = ROOT / "configs/data/device_session_v1.json"
V2 = ROOT / "configs/data/device_session_v2.json"


def _ppg_packets(duration_s, wobble_us, period_s, jitter_us=100, seed=3):
    """8-sample PPG packets at 200 sps whose anchors swing ``wobble_us`` around one
    line with period ``period_s`` (a rate swinging by about
    2 pi wobble / period, as the MAX30101 clock on the wrist), plus read jitter."""
    rng = np.random.default_rng(seed)
    out = []
    for n in range(int(duration_s * 200 / 8)):
        k = 8 * n + 7
        t = k * 1e6 / 200
        swing = wobble_us * np.sin(2 * np.pi * t / (period_s * 1e6))
        out.append({"disposition": "accepted", "channel_id": "0xF1", "status": 0,
                    "sample_index_ext": 8 * n, "sample_count": 8,
                    "t_anchor_us": 1e6 + t + 450 + swing + rng.uniform(0, jitter_us)})
    return out


def test_pair_gives_the_line_to_ecg_and_10_s_segments_to_ppg():
    assert si.chain_model(si.PAIR_MODEL, "0xE1") == "line"
    assert {si.chain_model(si.PAIR_MODEL, k) for k in si.PPG_KEYS} == {"segmented-10s"}
    assert si.chain_model("line", "0xF1") == "line"
    assert si.chain_model("segmented-60s", "0xE1") == "segmented-60s"
    with pytest.raises(ValueError, match="Unknown"):
        si.chain_model("segmented-10s", "0xF1")  # a fit model, not a series model
    with pytest.raises(ValueError, match="Unknown"):
        si.fit_timebase(_ppg_packets(20, 0, 60), 200.0, si.PAIR_MODEL)


def test_config_versions_name_the_model():
    assert si.config_timebase_model({"version": "device-session-v1"}) == "line"
    assert si.config_timebase_model({"version": "device-session-v2",
                                     "timebase_model": si.PAIR_MODEL}) == si.PAIR_MODEL
    with pytest.raises(ValueError, match="needs timebase_model"):
        si.config_timebase_model({"version": "device-session-v2"})
    with pytest.raises(ValueError, match="always uses"):
        si.config_timebase_model({"version": "device-session-v1",
                                  "timebase_model": si.PAIR_MODEL})
    with pytest.raises(ValueError, match="Config version"):
        si.config_timebase_model({"version": "device-session-v3"})


def test_shipped_v2_config_is_v1_plus_the_model():
    v1, v2 = (json.loads(p.read_text(encoding="utf-8")) for p in (V1, V2))
    assert si.config_timebase_model(v1) == "line"
    assert si.config_timebase_model(v2) == si.ECG300_PAIR  # chosen 2026-12-07
    changed = {k for k in set(v1) | set(v2) if v1.get(k) != v2.get(k)}
    # latency_setup (2026-12-23): the setup of the latency L, study config only.
    own = {"timebase_model", "latency_setup"}
    assert changed == {"version", "sources", *own}
    assert {k: v for k, v in v2["sources"].items() if k not in own} == v1["sources"]


def test_segmented_10s_follows_a_rate_swing_that_60_s_cannot():
    # A 1 ms swing with a 60 s period is a rate swing of about +/- 105 ppm, the
    # size seen on the wrist (bring-up report 12.4). One line and 60 s segments
    # stay about 1 ms off; 10 s knots follow it.
    packets = _ppg_packets(300, 1000.0, 60.0)
    fit = si.fit_timebase(packets, 200.0, "segmented-10s")
    assert fit["model"] == "segmented-10s" and fit["segment_problem"] is None
    assert np.diff(fit["knots_k"])[:-1].tolist() == [2000.0] * (len(fit["knots_k"]) - 2)
    assert fit["residual_block_max_us"] <= si.A3_LIMIT_US          # 30 s blocks
    assert fit["residual_block10_max_us"] is not None
    assert fit["line_residual_block_max_us"] > si.A3_LIMIT_US
    assert fit["segmented60_residual_block_max_us"] > si.A3_LIMIT_US
    k = np.array([p["sample_index_ext"] + 7 for p in packets], float)
    t = np.array([p["t_anchor_us"] for p in packets])
    assert np.max(np.abs(si.timebase_at(fit, k) - t)) < 400


def test_a3_of_segmented_10s_uses_30_s_blocks():
    # A 10 s block whose anchors sit 0.3 ms late (a burst of read delay) pushes
    # its own 10 s median over 0.2 ms, but not the median of its 30 s block.
    packets = _ppg_packets(120, 0.0, 60.0, jitter_us=20)
    for p in packets:
        if 40e6 <= p["t_anchor_us"] - 1e6 < 50e6:
            p["t_anchor_us"] += 300.0
    fit = si.fit_timebase(packets, 200.0, "segmented-10s")
    line = si.fit_timebase(packets, 200.0, "line")
    assert fit["residual_block_max_us"] < si.A3_LIMIT_US < line["residual_block_max_us"] + 100
    assert si.A3_BLOCK_US_BY_MODEL["segmented-10s"] == 30_000_000


@pytest.fixture(scope="module")
def recording(tmp_path_factory):
    spec = SessionSpec(duration_s=75, events=((1, 30.0),), ppg_clock_ppm=-900,
                       ppg_clock_ppm_per_min=-300)
    directory, _ = make_recording(tmp_path_factory.mktemp("pair"), spec)
    return directory


def test_session_series_fits_each_channel_with_its_model(recording):
    rec = si.load_recording(recording)
    _, timebase, flags = si.session_series(rec, 0, si.PAIR_MODEL)
    models = {row["channel"]: row["model"] for row in timebase}
    assert models["0xE1"] == "line"
    assert {models[k] for k in ("0xF1", "0xF2", "0xF3")} == {"segmented-10s"}
    for row in timebase:
        if row["channel"] in si.PPG_KEYS:
            assert row["segment_problem"] is None and len(row["knots_k"]) >= 7
    assert not [f for f in flags if "segmented_fit_invalid" in f]
    # The default stays the line, so device-session-v1 outputs do not change.
    _, line_rows, _ = si.session_series(rec, 0)
    assert {row["model"] for row in line_rows} == {"line"}


def test_device_session_records_config_and_model(recording, tmp_path):
    log = write_cuff_log(tmp_path / "log.csv", [cuff_row("E01", "M0", 0)])
    device_session.run(recording, log, V2, tmp_path / "v2")
    provenance = json.loads((tmp_path / "v2" / "provenance.json").read_text("utf-8"))
    assert provenance["version"] == "device-session-v2"
    assert provenance["config_version"] == "device-session-v2"
    assert provenance["timebase_model"] == si.ECG300_PAIR
    with open(tmp_path / "v2" / "timebase.csv", newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    by_channel = {r["channel"]: r for r in rows}
    assert by_channel["0xF2"]["model"] == "segmented-10s"
    assert by_channel["0xE1"]["model"] == "segmented-300s" and by_channel["0xE1"]["knots_k"]
    # The knots written to the table rebuild the axis used for the samples.
    fit = {"knots_k": json.loads(by_channel["0xF2"]["knots_k"]),
           "knot_t_us": json.loads(by_channel["0xF2"]["knot_t_us"])}
    assert np.diff(fit["knots_k"])[0] == 2000
    assert si.timebase_at(fit, [fit["knots_k"][1]])[0] == pytest.approx(fit["knot_t_us"][1])
    device_session.run(recording, log, V1, tmp_path / "v1")
    provenance = json.loads((tmp_path / "v1" / "provenance.json").read_text("utf-8"))
    assert (provenance["config_version"], provenance["timebase_model"]) == (
        "device-session-v1", "line")
    assert Path(device_session.CONFIG).name == "device_session_v2.json"


def _with_gap(packets, start_k, end_k):
    """Drop the packets whose samples fall in [start_k, end_k): no anchors and no
    samples there, as when packets are lost before the logger opens the port."""
    return [p for p in packets
            if not start_k <= p["sample_index_ext"] < end_k]


def test_leading_backlog_gap_merges_the_first_segment():
    # Real recordings start with a few backlog packets (k 0..127), then ~2000
    # samples with no packet, then a continuous stream (bring-up report 12.8).
    packets = _with_gap(_ppg_packets(120, 1000.0, 60.0), 128, 2128)
    k = np.array([p["sample_index_ext"] + 7 for p in packets], float)
    t = np.array([p["t_anchor_us"] for p in packets])
    plain = si._fit_segmented(k, t, 200.0, 0.0, 5000.0, False, 10.0)
    assert plain["segment_problem"] == "segment 0 sparse"   # the rule before merging
    fit = si.fit_timebase(packets, 200.0, "segmented-10s")
    assert fit["segment_problem"] is None
    assert fit["merged_knots_k"] == [k[0] + 2000]
    assert fit["knots_k"][1] == k[0] + 4000                  # first segment now 20 s
    assert fit["residual_block_max_us"] <= si.A3_LIMIT_US
    # The 60 s model keeps its rule of 2026-11-21: no merging, no new key.
    assert "merged_knots_k" not in si.fit_timebase(packets, 200.0, "segmented-60s")


def _truth(k):
    """Anchor time without read jitter for the 1 ms, 60 s swing of _ppg_packets."""
    t = k * 1e6 / 200
    return 1e6 + t + 450 + 1000.0 * np.sin(2 * np.pi * t / 60e6)


def test_sample_times_on_both_edges_of_a_merged_gap():
    # Known truth, no jitter: the resumed edge is held by the stream after the gap;
    # the backlog edge rests on 16 anchors only and is less accurate (a limit
    # written in the plan, not a pass mark).
    packets = _with_gap(_ppg_packets(120, 1000.0, 60.0, jitter_us=0), 128, 2128)
    fit = si.fit_timebase(packets, 200.0, "segmented-10s")
    resumed = 2128 + 7
    assert abs(si.timebase_at(fit, [resumed])[0] - _truth(resumed)) < 300
    assert abs(si.timebase_at(fit, [7])[0] - _truth(7)) < 1000


def test_aligned_one_segment_hole_merges_once():
    # A hole that empties exactly one 10 s segment: the merged segment is 20 s and
    # passes; before the length and stretch bounds it kept swallowing neighbours.
    packets = _with_gap(_ppg_packets(120, 1000.0, 60.0), 8008, 10000)
    fit = si.fit_timebase(packets, 200.0, "segmented-10s")
    assert fit["segment_problem"] is None and len(fit["merged_knots_k"]) == 1
    assert np.diff(fit["knots_k"]).max() == 4000
    knot = fit["knots_k"][2]
    left, right = si.timebase_at(fit, [knot - 1e-6, knot + 1e-6])
    assert right - left < 0.01
    assert fit["residual_block_max_us"] <= si.A3_LIMIT_US
    # Same input, same knots: the rule is deterministic.
    assert si.fit_timebase(packets, 200.0, "segmented-10s")["knots_k"] == fit["knots_k"]


def test_hole_longer_than_one_segment_splits_the_axis():
    # 15 s without packets: longer than one segment plus two packets, so the two
    # sides get their own fits (own knots from their first anchor), joined only by
    # the straight piece across the gap, which holds no sample.
    packets = _with_gap(_ppg_packets(120, 1000.0, 60.0, jitter_us=0), 9000, 12000)
    fit = si.fit_timebase(packets, 200.0, "segmented-10s")
    assert fit["segment_problem"] is None
    assert fit["split_gaps_k"] == [[8999.0, 12007.0]]
    assert 8999.0 in fit["knots_k"] and 12007.0 in fit["knots_k"]
    assert fit["knots_k"][fit["knots_k"].index(12007.0) + 1] == 14007.0
    assert fit["residual_block_max_us"] <= si.A3_LIMIT_US
    for edge in (8999, 12007):
        assert abs(si.timebase_at(fit, [edge])[0] - _truth(edge)) < 300


def test_long_leading_gap_after_the_backlog_is_cut():
    # The board ran 60 s before the logger opened the port: the backlog packets
    # form their own short piece; the stream keeps its 10 s knots from its first
    # anchor. Before this rule the whole chain fell back to one line.
    packets = _with_gap(_ppg_packets(180, 1000.0, 60.0, jitter_us=0), 128, 12128)
    fit = si.fit_timebase(packets, 200.0, "segmented-10s")
    assert fit["segment_problem"] is None and fit["merged_knots_k"] == []
    assert fit["split_gaps_k"] == [[127.0, 12135.0]]
    assert fit["knots_k"][:3] == [7.0, 127.0, 12135.0]
    assert fit["knots_k"][3] == 14135.0
    assert fit["residual_block_max_us"] <= si.A3_LIMIT_US


def test_line_and_60_s_comparator_are_not_cut():
    packets = _with_gap(_ppg_packets(120, 1000.0, 60.0), 9000, 12000)
    assert "split_gaps_k" not in si.fit_timebase(packets, 200.0, "segmented-60s")
    # The 60 s comparator is the segmented-60s model without merging: invalid here
    # too, reported as None with its reason, never a merged stand-in.
    long_hole = _with_gap(_ppg_packets(180, 1000.0, 60.0), 12000, 20000)
    seg = si.fit_timebase(long_hole, 200.0, "segmented-10s")
    assert seg["segmented60_residual_block_max_us"] is None
    assert seg["segmented60_problem"].endswith("sparse")


def test_merging_needs_a_qualifying_join():
    # Three anchors 15 s apart: every join leaves a stretch over one segment, so
    # nothing merges and the segment stays sparse.
    k = np.array([7.0, 3007.0, 6007.0])
    knots, dropped = si.merge_sparse_segments(k, si.segment_knots(7, 6007, 200.0, 10.0),
                                              2000)
    assert dropped == [] and si._first_sparse_segment(k, knots, 2000) == 0


def test_ppg_slots_share_one_axis_when_one_slot_loses_packets():
    # The transport drops packets of single slots (bring-up runs: 30 019, 29 995
    # and 29 992 PPG packets in one chain); the slots must keep one axis.
    base = _ppg_packets(60, 1000.0, 60.0)
    by_chain = {}
    for key, drop in (("0xF1", {10}), ("0xF2", {11, 12}), ("0xF3", {200})):
        by_chain[(key, 0)] = [{**p, "channel_id": key} for i, p in enumerate(base)
                              if i not in drop]
    shared = si.shared_ppg_packets(by_chain, 0)
    assert len(shared) == len(base)
    fits = [si.fit_timebase(shared, 200.0, "segmented-10s")["knots_k"]]
    assert fits[0] is not None
    # An unreliable anchor in one slot does not hide the accepted one of another.
    by_chain[("0xF1", 0)][0] = {**by_chain[("0xF1", 0)][0], "disposition": "unreliable"}
    assert si.shared_ppg_packets(by_chain, 0)[0]["disposition"] == "accepted"
    # A slot that lost its last packets still shares the axis; chains with the
    # same id that do not overlap are not mixed.
    by_chain[("0xF3", 0)] = by_chain[("0xF3", 0)][:-40]
    assert si.shared_ppg_packets(by_chain, 0) is not None
    by_chain[("0xF3", 0)] = [{**p, "sample_index_ext": p["sample_index_ext"] + 10**6}
                             for p in by_chain[("0xF3", 0)]]
    assert si.shared_ppg_packets(by_chain, 0) is None


def test_sync_a3_reports_the_pair_statistics():
    rows = [{"channel": "0xE1", "chain_id": 0, "model": "line",
             "residual_block_max_us": 40.0},
            {"channel": "0xF1", "chain_id": 0, "model": "segmented-10s",
             "residual_block_max_us": 80.0, "residual_block10_max_us": 230.0,
             "line_residual_block_max_us": 10_000.0,
             "segmented60_residual_block_max_us": 800.0, "segment_problem": None}]
    a3 = sa._a3(rows, si.PAIR_MODEL)
    assert a3["passed"] is True
    assert a3["block_s"] == {"0xE1:chain0": 10.0, "0xF1:chain0": 30.0}
    assert a3["ppg_block10_max_us"] == {"0xF1:chain0": 230.0}
    assert a3["ppg_segmented60_block_max_us"] == {"0xF1:chain0": 800.0}
    assert a3["line_block_max_us"] == {"0xF1:chain0": 10_000.0}
