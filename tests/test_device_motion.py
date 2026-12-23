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


def shaking(start_s, end_s, counts):
    t = np.arange(N) / 100
    inside = (t >= start_s) & (t < end_s)
    return np.round(counts * np.sin(2 * np.pi * 3 * t) * inside).astype(np.int64)


def cuff(event_id, t0_s, phase="M0"):
    return {"event_id": event_id, "phase": phase, "t0_us": int(START + t0_s * 1e6)}


def mark(t_s, code=4):
    return {"code": code, "t_us": int(START + t_s * 1e6)}


CUFFS = [cuff("E01", 40), cuff("E02", 80), cuff("E03", 125, "M1")]


def status(series, cuffs=CUFFS, events=(), session=None):
    source = "SYNTHETIC" if session is None else "DEVICE"
    frames = mo.imu_frames(series, CONFIG, session, source)
    bias = mo.rest_bias(frames, cuffs, events, CONFIG, GAP)
    return bias, [
        mo.window_motion(frames, c["t0_us"] - 30e6, c["t0_us"], bias, CONFIG, GAP)
        for c in cuffs
    ]


def ramp(clock):
    """A change of ``channels``: the chip runs at ``clock`` times its nominal rate."""

    def change(arrays):
        for p in arrays.values():
            p[3] = START + (p[3] - START) / clock

    return change


def clip(key, index):
    return lambda arrays: arrays[key][2].__setitem__(index, 32767)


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


def test_a_frame_is_dated_by_the_latest_of_its_axes():
    # Each axis has a time fit of its own: here acceleration X lies 1 us before the
    # others, so its sample 8000 falls before the t0 of E02 and theirs on it.
    def early(arrays):
        arrays["0xA1"][3] -= 1
        clip("0xA5", 8000)(arrays)

    _, windows = status(channels(change=early))
    assert [w["status"] for w in windows[:2]] == ["no_motion_detected"] * 2
    # The sample before it is inside the window.
    _, windows = status(channels(change=clip("0xA5", 7999)))
    assert windows[1]["gyro"]["reasons"] == ["clipping"]


def test_axes_half_a_sample_apart_are_not_one_moment():
    def late(arrays):
        arrays["0xA2"][3] += np.where(arrays["0xA2"][1] >= 6000, 5000, 0)

    _, windows = status(channels(change=late))
    assert windows[0]["status"] == "no_motion_detected"
    assert windows[1]["reasons"] == ["gap"]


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
    assert bias["reasons"] == ["calibration_motion", "acc_motion"]
    assert [w["status"] for w in windows] == [
        "motion",
        "not_evaluable",
        "not_evaluable",
    ]
    assert windows[1]["gyro"]["reasons"] == ["no_gyro_bias"]
    assert windows[1]["bias_reasons"] == ["calibration_motion", "acc_motion"]


def test_a_window_never_uses_a_rest_that_ends_after_its_t0():
    # E01 is marked, so the bias comes from the rest of E02, 40 s after the t0 of E01.
    bias, windows = status(channels(), events=[mark(15)])
    assert (bias["event_id"], bias["t0_us"]) == ("E02", CUFFS[1]["t0_us"])
    assert [w["status"] for w in windows] == [
        "not_evaluable",
        "no_motion_detected",
        "no_motion_detected",
    ]
    assert windows[0]["bias_reasons"] == ["rest_after_window"]
    # Whatever that later rest holds, what is said of E01 stays.
    bias, moved = status(channels(shake=[(60, 61)]), events=[mark(15)])
    assert bias["bias_dps"] is None and moved[1]["status"] == "motion"
    assert moved[0] == windows[0]


@pytest.mark.parametrize(
    "change, reason, first",
    [
        # 0.5 g at 3 Hz on one axis for a second, the gyro still.
        (
            lambda a: a["0xA1"].__setitem__(
                2, a["0xA1"][2] + shaking(20, 21, 0.5 / 4 * 32768)
            ),
            "acc_motion",
            "motion",
        ),
        (clip("0xA3", 2000), "acc_clipping", "not_evaluable"),
        (clip("0xA6", 2000), "clipping", "not_evaluable"),
    ],
)
def test_the_accelerometer_judges_the_rest_too(change, reason, first):
    bias, windows = status(channels(change=change))
    assert bias["event_id"] == "E01" and bias["bias_dps"] is None
    assert bias["reasons"] == [reason]
    assert [w["status"] for w in windows] == [first, "not_evaluable", "not_evaluable"]


@pytest.mark.parametrize(
    "clock, index, usable",
    [
        # The rest of E01 is [10, 40) s of the clock of the MCU, however many samples
        # it holds: 2,997 at 99.9 Hz and 3,003 at 100.1 Hz.
        (0.999, 998, True),  # 9.98999 s
        (0.999, 1000, False),  # 10.01001 s
        (1.001, 1000, True),  # 9.99001 s
        (1.001, 1002, False),  # 10.00999 s
    ],
)
def test_the_rest_is_30_s_of_time_not_3000_samples(clock, index, usable):
    def change(arrays):
        clip("0xA4", index)(arrays)
        ramp(clock)(arrays)

    bias, _ = status(channels(change=change), CUFFS[:2])
    assert (bias["bias_dps"] is not None) is usable
    assert bias["reasons"] == ([] if usable else ["clipping"])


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
        "t0_us": None,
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
    bias, windows = status(channels(shake=[(60, 61)]), session={})
    assert bias["reasons"] == ["imu_range_unverified"]
    assert {(w["status"], *w["reasons"]) for w in windows} == {
        ("not_evaluable", "imu_range_unverified")
    }


def _bmi270(t_s, source="chip", configured=True, **registers):
    return {
        "t_anchor_us": START + t_s * 1e6,
        "first_seq": int(t_s * 10) + 100,
        "source": source,
        "configured": configured,
        "registers": {"0x41": "0x01", "0x43": "0x02", **registers},
    }


def test_counts_are_converted_by_the_state_in_effect_at_their_time():
    states = [
        _bmi270(60, **{"0x41": "0x02"}),  # +/- 8 g
        _bmi270(5),
        _bmi270(70, configured=False),
        _bmi270(80, source="fake"),
        _bmi270(90),
        _bmi270(99, **{"0x43": None}),
    ]
    session = {"afe_config": {"BMI270": states}}
    t_us = START + np.array([0, 4.9, 5, 59.9, 60, 75, 85, 90, 98.9, 99]) * 1e6
    codes = mo.range_codes(session, "DEVICE", t_us)
    differs, unverified = (
        mo.RANGE_PROBLEMS.index(f"imu_range_{w}") for w in ("differs", "unverified")
    )
    assert codes.tolist() == [
        *[unverified] * 2,
        *[0] * 2,
        differs,
        *[unverified] * 2,
        *[0] * 2,
        differs,
    ]
    assert mo.range_codes({}, "DEVICE", t_us).tolist() == [unverified] * 10
    assert mo.range_codes(None, "SYNTHETIC", t_us).tolist() == [0] * 10


@pytest.mark.parametrize(
    "states, reasons, context_s",
    [
        ([_bmi270(0)], [[], [], []], 5.0),
        # A later state says nothing about E01 and E02, wherever it is right or wrong.
        ([_bmi270(0), _bmi270(80, **{"0x41": "0x02"})], [[], []], 5.0),
        ([_bmi270(80)], [["imu_range_unverified"]] * 2, None),
        # In the 5 s before the window of E02 only: the window is judged alone.
        ([_bmi270(0), _bmi270(47, **{"0x41": "0x02"}), _bmi270(49)], [[], []], 0.0),
        (
            [_bmi270(0), _bmi270(79, **{"0x41": "0x02"})],
            [[], ["imu_range_differs"]],
            None,
        ),
    ],
)
def test_a_later_state_of_the_chip_says_nothing_about_a_window(
    states, reasons, context_s
):
    session = {"afe_config": {"BMI270": states}}
    _, windows = status(channels(), CUFFS[: len(reasons)], session=session)
    assert [w["reasons"] for w in windows] == reasons
    assert windows[1].get("context_s") == context_s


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


def test_an_imu_without_a_nominal_rate_costs_the_motion_status_only(
    tmp_path, monkeypatch
):
    spec = SessionSpec(duration_s=80, imu_fs_hz=100.0, events=((1, 70.0), (2, 74.0)))
    directory, _ = make_recording(tmp_path, spec)
    log = write_cuff_log(tmp_path / "cuff_log.csv", [cuff_row("E01", "M0", 0, end=1)])
    load = si.load_recording

    def without_rate(directory):
        recording = load(directory)
        recording["metadata"]["channels"]["0xA3"]["fs_nominal_mhz"] = None
        return recording

    _, (good,) = device_session.run(directory, log, DEVICE_CONFIG, tmp_path / "good")
    monkeypatch.setattr(si, "load_recording", without_rate)
    summary, (row,) = device_session.run(
        directory, log, DEVICE_CONFIG, tmp_path / "out"
    )
    assert summary["gyro_bias"]["reasons"] == ["imu_rate_unknown"]
    assert row == {**good, "flags": "motion:not_evaluable"} and good["flags"] == ""
    assert row["pat_ms"] is not None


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
