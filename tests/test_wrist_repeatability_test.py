"""Known-answer tests for scripts/wrist_repeatability_test.py (bring-up 12.22)."""

import importlib.util
import json
import tempfile
from pathlib import Path

import numpy as np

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
    test_write_json_refuses_overwrite()
    print("All wrist_repeatability_test checks passed.")
