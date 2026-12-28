"""Known-answer tests for scripts/wrist_repeatability_test.py (bring-up 12.22, 12.23)."""

import importlib.util
import json
import tempfile
from pathlib import Path

import numpy as np
import pytest

from tests.device_fixtures import ROOT, make_recording
from software.device.synthetic_session import SessionSpec

SPEC = importlib.util.spec_from_file_location(
    "wrist_repeatability_test",
    Path(__file__).resolve().parents[1] / "scripts" / "wrist_repeatability_test.py",
)
wrt = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(wrt)


def _synthetic_ecg_ppg(duration_s=40.0, hr_hz=1.25, pat_s=0.22, hf_amp=12.0):
    ecg_fs = 512.0
    ppg_fs = 200.0
    ecg_t = np.arange(int(duration_s * ecg_fs)) / ecg_fs
    ppg_t = np.arange(int(duration_s * ppg_fs)) / ppg_fs

    period_s = 1.0 / hr_hz
    beat_times = np.arange(0.5, duration_s - 0.5, period_s)

    ecg_mv = np.zeros_like(ecg_t)
    ppg_pulse = np.zeros_like(ppg_t)
    for bt in beat_times:
        # Sharp symmetric QRS pulse (~1.0 mV peak)
        ecg_mv += 1.0 * np.exp(-0.5 * ((ecg_t - bt) / 0.012) ** 2)
        # Inverted systolic blood-volume pulse (6 counts drop -> rises after flip)
        dt = ppg_t - (bt + pat_s)
        up = (dt >= 0.0) & (dt < 0.12)
        down = (dt >= 0.12) & (dt < 0.45)
        ppg_pulse[up] -= 6.0 * 0.5 * (1.0 - np.cos(np.pi * dt[up] / 0.12))
        ppg_pulse[down] -= 6.0 * 0.5 * (1.0 + np.cos(np.pi * (dt[down] - 0.12) / 0.33))

    # 50 Hz interference of amplitude 12 counts => RMS ~8.49 counts > 6 counts pulse
    hf_ripple = hf_amp * np.sin(2.0 * np.pi * 50.0 * ppg_t)
    ppg_v = 5000.0 + ppg_pulse + hf_ripple
    return ecg_t, ecg_mv, ppg_t, ppg_v


def test_separates_inband_pulse_from_high_frequency_noise():
    ecg_t, ecg_mv, ppg_t, ppg_v = _synthetic_ecg_ppg()
    res = wrt.analyze_window_arrays(ecg_t, ecg_mv, ppg_t, ppg_v, 10.0, 40.0)
    assert res is not None
    assert res["ok_pct"] >= 85.0, res
    assert 4.5 <= res["green_amp"] <= 7.5, res["green_amp"]
    assert res["green_hf_rms"] > res["green_amp"], res
    assert res["green_inband_rms"] < 3.5, res["green_inband_rms"]
    assert res["green_inband_noise_floor_rms"] < 1.0, res[
        "green_inband_noise_floor_rms"
    ]
    assert res["pat_med_ms"] is not None and np.isfinite(res["pat_med_ms"])
    json.dumps(res, allow_nan=False)


def test_low_ok_count_yields_null_pat_and_valid_json():
    ecg_t, ecg_mv, _, _ = _synthetic_ecg_ppg()
    ppg_t = np.arange(int(40.0 * 200.0)) / 200.0
    ppg_v = np.full_like(ppg_t, 5000.0)
    res = wrt.analyze_window_arrays(ecg_t, ecg_mv, ppg_t, ppg_v, 10.0, 40.0)
    assert res is not None
    assert res["n_ok"] < wrt.MIN_OK_FOR_PAT, res
    assert res["pat_med_ms"] is None
    assert res["pat_iqr_ms"] is None
    json.dumps(res, allow_nan=False)


def test_ecg_without_qrs_gives_no_pat_and_keeps_the_ppg_numbers():
    # Bring-up 12.23: a poor contact left a flat level near 6.3 mV with 0.015 mV of
    # noise, far under the 35 mV lead-off level; R peaks were then found in the noise.
    ecg_t, ecg_mv, ppg_t, ppg_v = _synthetic_ecg_ppg(hf_amp=2.0)
    noise = 6.3 + 0.015 * np.random.default_rng(1).standard_normal(ecg_t.size)
    good = wrt.analyze_window_arrays(ecg_t, ecg_mv, ppg_t, ppg_v, 10.0, 40.0)
    res = wrt.analyze_window_arrays(ecg_t, noise, ppg_t, ppg_v, 10.0, 40.0)
    assert good["ecg_usable"] and good["ecg_p99_mv"] > 0.5
    assert not res["ecg_usable"] and res["ecg_p99_mv"] < 0.1
    assert res["n_r"] == res["n_ok"] == 0
    for key in ("hr_bpm", "ok_pct", "pat_med_ms", "pat_iqr_ms", "green_amp"):
        assert res[key] is None, key
    # What the ECG has no part in is the same number for both.
    for key in ("green_amp_ppg_only", "ppg_hr_bpm", "green_inband_rms", "green_hf_rms"):
        assert res[key] == good[key], key
    assert res["ppg_hr_bpm"] == pytest.approx(75.0, abs=1.0)
    assert good["green_amp_ppg_only"] == pytest.approx(good["green_amp"], rel=0.05)
    json.dumps(res, allow_nan=False)


def test_lost_ppg_samples_give_no_filtered_number():
    # ``prepare`` returns a channel with a gap unfiltered: 80 ms lost used to give an
    # in-band RMS near the DC level (5000 counts) instead of about 2.
    ecg_t, ecg_mv, ppg_t, ppg_v = _synthetic_ecg_ppg(hf_amp=2.0)
    keep = np.ones(ppg_t.size, bool)
    keep[4000:4016] = False
    res = wrt.analyze_window_arrays(ecg_t, ecg_mv, ppg_t[keep], ppg_v[keep], 10.0, 40.0)
    assert res["gflags"] == ["time_gap"]
    assert res["n_r"] > 30 and res["n_ok"] == 0
    for key in (
        "ok_pct",
        "pat_med_ms",
        "green_amp",
        "green_amp_ppg_only",
        "green_inband_rms",
        "green_inband_noise_floor_rms",
        "green_hf_rms",
    ):
        assert res[key] is None, key
    assert res["dc_green"] == pytest.approx(100.0 * 5000.0 / wrt.ADC_CEILING, rel=0.01)


@pytest.fixture(scope="module")
def recording(tmp_path_factory):
    # PAT 200 ms; operator marks at 6 s (both windows fit) and 78 s (only the first).
    spec = SessionSpec(duration_s=120.0, events=((4, 6.0), (4, 78.0)))
    return make_recording(tmp_path_factory.mktemp("wrist"), spec)[0]


def _analyze(recording):
    return wrt.analyze_recording(
        recording, ROOT / "configs/data/device_session_v2.json", labels=("M1", "M2")
    )


def test_whole_recording_gives_the_known_pat(recording):
    result = _analyze(recording)
    first, second = result["conditions"]
    assert second["w2"] is None
    for win in (first["w1"], first["w2"], second["w1"]):
        assert win["ecg_usable"] and win["ok_pct"] == 100.0
        assert win["pat_med_ms"] == pytest.approx(200.0, abs=3.0)
        assert win["ppg_hr_bpm"] == pytest.approx(70.0, abs=1.0)
    assert wrt.unusable_ecg_windows(result) == []
    result.pop("plot_context")
    json.dumps(result, allow_nan=False)


def test_invalid_ecg_samples_carry_no_voltage(recording, monkeypatch):
    # A fast-recovery word (ETAG 001) holds no valid voltage: here -50 mV for 20 samples.
    read = wrt.si.session_series

    def with_fast_recovery(*args, **kwargs):
        channels, *rest = read(*args, **kwargs)
        ecg = channels["0xE1"]
        first = int(np.searchsorted(ecg.t_us, ecg.t_us[0] + 25e6))
        ecg.value[first : first + 20] = (0x20000 << 6) | (1 << 3)
        return (channels, *rest)

    clean = _analyze(recording)
    monkeypatch.setattr(wrt.si, "session_series", with_fast_recovery)
    result = _analyze(recording)
    assert clean["continuity_after_mark1"]["ecg"]["invalid_etag"] == 0
    assert result["continuity_after_mark1"]["ecg"]["invalid_etag"] == 20
    before, after = (r["conditions"][0]["w1"] for r in (clean, result))
    assert after["max_abs_ecg_mv"] == pytest.approx(before["max_abs_ecg_mv"], rel=0.05)
    assert after["pat_med_ms"] == pytest.approx(before["pat_med_ms"], abs=1.0)


def test_windows_without_qrs_are_named(recording, monkeypatch):
    monkeypatch.setattr(wrt, "ECG_MIN_P99_MV", 1000.0)
    lines = wrt.unusable_ecg_windows(_analyze(recording))
    assert [line.split(":")[0] for line in lines] == ["M1 W1", "M1 W2", "M2 W1"]


def test_write_json_refuses_overwrite(tmp_path=None):
    def _check(base_dir):
        target = Path(base_dir) / "out.json"
        target.write_text("{}\n", encoding="utf-8")
        try:
            wrt.write_json_exclusive(target, {"a": 1})
        except (FileExistsError, SystemExit):
            return
        raise AssertionError("Expected FileExistsError or SystemExit on overwrite")

    if tmp_path is not None:
        _check(tmp_path)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            _check(tmp)


if __name__ == "__main__":
    test_separates_inband_pulse_from_high_frequency_noise()
    test_low_ok_count_yields_null_pat_and_valid_json()
    test_ecg_without_qrs_gives_no_pat_and_keeps_the_ppg_numbers()
    test_lost_ppg_samples_give_no_filtered_number()
    test_write_json_refuses_overwrite()
    print("All wrist_repeatability_test checks passed.")
