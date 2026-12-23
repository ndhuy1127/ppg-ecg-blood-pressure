"""Motion status of device windows from SYNTHETIC IMU channels: it verifies code, not
detection on people."""

import json
from dataclasses import replace

import numpy as np
import pytest

from scripts import device_session
from software.data_io.packet_wire import IMU_CHANNELS, WIRE_VERSION_V02, decode_bytes
from software.device import motion as mo
from software.device import session_ingest as si
from software.device.session_ingest import ChannelSeries
from software.device.synthetic_session import SessionSpec, generate
from software.feature_extraction.motion_sqi import MotionConfig
from tests.device_fixtures import (
    DEVICE_CONFIG,
    cuff_row,
    make_recording,
    write_cuff_log,
)

CONFIG = MotionConfig()
STUDY = json.loads(DEVICE_CONFIG.read_text(encoding="utf-8"))
GAP = 1.5
N = 13_000  # 130 s at 100 Hz, from t = 1 s of the MCU clock
START = 1_000_000.0


def channels(shake=(), change=None):
    """Six IMU channels: gravity and gyro bias at rest, 3 Hz shaking in ``shake``
    ((start_s, end_s), seconds from the first sample); ``change(arrays)`` edits
    {key: [chain, index, value, t_us]} before they are joined."""
    rng, t = np.random.default_rng(1), np.arange(N) / 100
    moving = np.zeros(N)
    for start, end in shake:
        moving += np.sin(2 * np.pi * 3 * t) * ((t >= start) & (t < end))
    values = [
        0.1 + 0.5 * moving,
        0 * t,
        1 + 0 * t,
        1.5 + 60 * moving,
        0 * t - 0.8,
        0 * t + 0.4,
    ]
    arrays = {}
    for i, (key, value) in enumerate(zip(si.IMU_KEYS, values)):
        noise, scale = (0.002, 4) if i < 3 else (0.1, 500)
        counts = np.round((value + rng.normal(0, noise, N)) / scale * 32768).astype(
            np.int64
        )
        arrays[key] = [
            np.zeros(N, dtype=np.int64),
            np.arange(N),
            counts,
            START + t * 1e6,
        ]
    if change is not None:
        change(arrays)
    return {
        key: ChannelSeries(key, key, *parts, 100.0, False, None)
        for key, parts in arrays.items()
    }


def cuff(event_id, t0_s, phase="M0"):
    return {"event_id": event_id, "phase": phase, "t0_us": int(START + t0_s * 1e6)}


def mark(t_s, code=4):
    return {"code": code, "t_us": int(START + t_s * 1e6)}


CUFFS = [cuff("E01", 40), cuff("E02", 80), cuff("E03", 125, "M1")]


def status(series, cuffs=CUFFS, events=(), problem=None):
    frames = mo.imu_frames(series, CONFIG)
    bias = mo.rest_bias(frames, cuffs, events, CONFIG, GAP)
    return bias, [
        mo.window_motion(
            frames, c["t0_us"] - 30e6, c["t0_us"], bias, CONFIG, GAP, problem
        )
        for c in cuffs
    ]


def test_shaking_flags_its_own_window_only():
    bias, windows = status(channels(shake=[(60, 61)]))
    assert bias["event_id"] == "E01" and bias["reasons"] == []
    assert np.allclose(bias["bias_dps"], [1.5, -0.8, 0.4], atol=0.05)
    assert [w["status"] for w in windows] == [
        "no_motion_detected",
        "motion",
        "no_motion_detected",
    ]
    assert windows[1]["acc"]["burst"] == pytest.approx(0.5, abs=0.03)
    assert windows[1]["gyro"]["burst"] == pytest.approx(60, abs=3)
    assert [w["context_s"] for w in windows] == [5.0] * 3


def test_shaking_right_before_the_window_or_at_t0_does_not_flag_it():
    # E02 looks at [50, 80) s: shaking that ends 3 s before it, or starts at t0.
    _, windows = status(channels(shake=[(46, 47), (80, 82)]))
    assert windows[1]["status"] == "no_motion_detected"
    _, windows = status(channels(shake=[(79, 80)]))
    assert windows[1]["status"] == "motion"


@pytest.mark.parametrize(
    "change",
    [
        # Ten samples of one axis lost on USB, the others whole.
        lambda a: a.__setitem__(
            "0xA5", [np.delete(p, slice(6000, 6010)) for p in a["0xA5"]]
        ),
        # FIFO full with an unknown loss: the index goes on, the time jumps, new chain.
        lambda a: [
            (
                p.__setitem__(3, np.where(p[1] >= 6000, p[3] + 40_000, p[3])),
                p.__setitem__(0, np.where(p[1] >= 6000, 1, 0)),
            )
            for p in a.values()
        ],
        # A new chain on one axis alone, no sample lost.
        lambda a: a["0xA2"].__setitem__(0, np.where(a["0xA2"][1] >= 6000, 1, 0)),
        # A chain without a time axis.
        lambda a: a["0xA6"].__setitem__(
            3, np.where(a["0xA6"][1] >= 6000, np.nan, a["0xA6"][3])
        ),
    ],
    ids=["lost_packet", "unknown_loss", "one_axis_new_chain", "no_time"],
)
def test_a_gap_makes_the_window_not_evaluable(change):
    _, windows = status(channels(change=change))
    assert windows[0]["status"] == "no_motion_detected"
    assert (windows[1]["status"], windows[1]["reasons"]) == ("not_evaluable", ["gap"])


def test_a_gap_right_before_the_window_only_costs_the_context():
    # The window of E02 starts at 50 s, its context at 45 s.
    _, windows = status(
        channels(
            shake=[(60, 61)],
            change=lambda a: a.__setitem__(
                "0xA1", [np.delete(p, slice(4700, 4710)) for p in a["0xA1"]]
            ),
        )
    )
    assert windows[1]["status"] == "motion" and windows[1]["context_s"] == 0.0


def test_samples_that_stop_before_t0_are_a_gap():
    series = {
        k: replace(
            s,
            **{
                name: getattr(s, name)[:7990]
                for name in ("chain", "index", "value", "t_us")
            },
        )
        for k, s in channels().items()
    }
    _, windows = status(series, CUFFS[:2])
    assert windows[1]["status"] == "not_evaluable" and windows[1]["reasons"] == ["gap"]


def test_the_bias_comes_from_the_first_rest_without_an_operator_mark():
    series = channels(shake=[(20, 21)])
    # Marked: the operator saw it, so E01 is no confirmed rest and E02 is taken.
    bias, windows = status(series, events=[mark(15)])
    assert bias["event_id"] == "E02" and bias["bias_dps"] is not None
    assert [w["status"] for w in windows] == [
        "motion",
        "no_motion_detected",
        "no_motion_detected",
    ]
    # Not marked: E01 stays the rest although the IMU saw it move; there is no bias and
    # no search for a stiller one, so no window can be cleared.
    bias, windows = status(series)
    assert bias["event_id"] == "E01" and bias["bias_dps"] is None
    assert bias["reasons"] == ["calibration_motion"]
    assert [w["status"] for w in windows] == [
        "motion",
        "not_evaluable",
        "not_evaluable",
    ]
    assert windows[1]["gyro"]["reasons"] == ["no_gyro_bias"]
    assert windows[1]["bias_reasons"] == ["calibration_motion"]


def test_only_marks_within_a_minute_before_t0_count():
    series, cuffs = channels(), [cuff("E01", 62), cuff("E02", 125)]
    for t_s, event_id in ((1.9, "E01"), (2, "E02"), (61.9, "E02"), (62, "E01")):
        assert status(series, cuffs, [mark(t_s)])[0]["event_id"] == event_id, t_s
    # Codes 1 to 3 are cuff events and the sync pulse, not marks of the operator.
    assert status(series, cuffs, [mark(50, code=2)])[0]["event_id"] == "E01"


def test_without_a_rest_nothing_is_cleared():
    bias, windows = status(channels(), [cuff("E01", 60, "M1")])
    assert bias == {
        "event_id": None,
        "bias_dps": None,
        "reasons": ["no_confirmed_rest"],
    }
    assert windows[0]["status"] == "not_evaluable"
    bias, _ = status(channels(), [cuff("E01", 20)])  # under 30 s of IMU before it
    assert bias["bias_dps"] is None and bias["reasons"] == ["gap"]


def test_missing_axis_or_unknown_range_is_not_evaluable():
    series = channels(shake=[(60, 61)])
    series.pop("0xA4")
    bias, windows = status(series)
    assert bias["reasons"] == ["no_imu"]
    assert {(w["status"], *w["reasons"]) for w in windows} == {
        ("not_evaluable", "no_imu")
    }
    _, windows = status(channels(shake=[(60, 61)]), problem="imu_range_differs")
    assert {(w["status"], *w["reasons"]) for w in windows} == {
        ("not_evaluable", "imu_range_differs")
    }


def _session(**registers):
    return {
        "afe_config": {
            "BMI270": [
                {
                    "source": "chip",
                    "configured": True,
                    "registers": {"0x41": "0x01", "0x43": "0x02", **registers},
                }
            ]
        }
    }


@pytest.mark.parametrize(
    "session, source, problem",
    [
        (_session(), "DEVICE", None),
        (_session(**{"0x41": "0x02"}), "DEVICE", "imu_range_differs"),
        (_session(**{"0x43": None}), "DEVICE", "imu_range_differs"),
        ({}, "DEVICE", "imu_range_unverified"),
        ({}, "SYNTHETIC", None),
    ],
)
def test_counts_are_converted_only_at_the_ranges_of_the_schema(
    session, source, problem
):
    assert mo.range_problem(session, source) == problem


def test_config_names_every_value():
    for name in ("device_session_v1.json", "device_session_v2.json"):
        block = json.loads((DEVICE_CONFIG.parent / name).read_text(encoding="utf-8"))
        assert mo.load_motion_config(block) == CONFIG
    short = {k: v for k, v in STUDY["motion_sqi"].items() if k != "acc_threshold_g"}
    for block in (short, {**STUDY["motion_sqi"], "extra": 1}):
        with pytest.raises(ValueError, match="motion_sqi needs exactly"):
            mo.load_motion_config({"motion_sqi": block})


def test_from_the_recording_to_the_table(tmp_path):
    spec = SessionSpec(
        duration_s=130,
        imu_fs_hz=100.0,
        imu_motion=((60.0, 61.0, 0.5, 60.0),),
        events=((1, 40.0), (2, 44.0), (1, 75.0), (2, 79.0), (1, 125.0), (2, 129.0)),
    )
    directory, _ = make_recording(tmp_path, spec)
    log = write_cuff_log(
        tmp_path / "cuff_log.csv",
        [
            cuff_row(f"E0{i + 1}", phase, 2 * i, end=2 * i + 1)
            for i, phase in enumerate(("M0", "M0", "M1"))
        ],
    )
    summary, rows = device_session.run(directory, log, DEVICE_CONFIG, tmp_path / "out")
    assert ["motion" in r["flags"].split(";") for r in rows] == [False, True, False]
    assert not any("motion:not_evaluable" in r["flags"] for r in rows)
    assert summary["gyro_bias"]["event_id"] == "E01"
    # The flag stops nothing: PAT and the PPG features are there.
    assert all(r["pat_ms"] is not None and r["ppg_hr_bpm"] is not None for r in rows)
    stored = json.loads((tmp_path / "out" / "cuff_features.json").read_text("utf-8"))
    assert [w["motion"]["status"] for w in stored] == [
        "no_motion_detected",
        "motion",
        "no_motion_detected",
    ]
    # The IMU stays out of the channels of the summary and of the stored windows.
    assert set(summary["channels"]) == {"0xE1", "0xF1", "0xF2", "0xF3"}
    text = (tmp_path / "out" / "window_samples.csv").read_text(encoding="utf-8")
    assert "0xA1" not in text


def test_the_other_channels_do_not_change_with_the_imu():
    def packets(spec):
        found, _ = decode_bytes(
            generate(spec)[0], supported_versions=(WIRE_VERSION_V02,)
        )
        return [p.packet for p in found]

    spec = SessionSpec(duration_s=3)
    with_imu = packets(replace(spec, imu_fs_hz=100.0))
    assert [p for p in with_imu if p.channel_id not in IMU_CHANNELS] == packets(spec)
    assert sum(p.channel_id in IMU_CHANNELS for p in with_imu) == 6 * 30
