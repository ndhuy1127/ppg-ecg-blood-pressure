"""Known-answer tests for scripts/ambient_light_test.py (bring-up 12.20)."""

import importlib.util
from pathlib import Path

import numpy as np
import pytest

SPEC = importlib.util.spec_from_file_location(
    "ambient_light_test", Path(__file__).resolve().parents[1] / "scripts" / "ambient_light_test.py")
alt = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(alt)

FS = 199.906
DURATION_S = 180.0


def samples(seed, tones=(), gap_at_s=None):
    rng = np.random.default_rng(seed)
    t = np.arange(int(DURATION_S * FS)) / FS
    if gap_at_s is not None:
        t = np.where(t >= gap_at_s, t + 0.5, t)  # 0.5 s hole
    v = 100000 + 2.0 * rng.standard_normal(len(t)) + 0.05 * t
    for f, amp in tones:
        v = v + amp * np.sin(2 * np.pi * f * t)
    return t * 1e6, v


def conditions(light_tones, gap_at_s=None):
    out = {}
    for i, label in enumerate(alt.LABELS):
        tones = light_tones if label == alt.LIGHT else ()
        t_us, v = samples(i, tones, gap_at_s)
        out[label] = alt.slot_condition(t_us, v, 200.0)
    return out


def test_folded_flicker_in_band_fails():
    c = conditions([(1.1, 5.0), (99.4, 10.0)])
    v = alt.verdict(c)
    assert not v["pass"]
    assert v["light_peak_f_hz"] == pytest.approx(1.1, abs=0.1)
    assert c[alt.LIGHT]["alias_peak"]["f_hz"] == pytest.approx(99.4, abs=0.1)


def test_flicker_only_near_nyquist_passes():
    c = conditions([(99.4, 10.0)])
    v = alt.verdict(c)
    assert v["pass"]
    assert c[alt.LIGHT]["alias_peak"]["prominence_db"] > 20


def test_rate_measured_from_device_clock():
    c = conditions(())
    assert c["dark"]["fs_hz"] == pytest.approx(FS, rel=1e-4)


def test_gap_splits_runs_and_psd_skips_it():
    c = conditions([(1.1, 5.0)], gap_at_s=60.0)
    assert c[alt.LIGHT]["runs"] == 2
    assert not alt.verdict(c)["pass"]


def test_band_rms_of_a_tone():
    t_us, v = samples(7, [(2.0, 10.0)])
    runs = alt.runs_of(t_us, 200.0)
    rms = alt.band_rms(v, runs, alt.measured_fs(t_us, runs))
    assert rms == pytest.approx(10 / np.sqrt(2), rel=0.05)


def test_missing_mark_needs_at():
    with pytest.raises(SystemExit):
        alt.starts_of([1e6, 2e6], alt.LABELS, {}, 0.0)
    starts = alt.starts_of([1e6, 2e6], alt.LABELS, {"light_off": 400.0}, 0.0)
    assert starts["light_off"] == pytest.approx(400e6)
