"""Room-light flicker on the wrist PPG, no person (bring-up procedure section 8 step 10).

Rule written before the recording: hardware/test_reports/2026-11-20_v1_bringup.md
section 12.20. One recording with three conditions, each started by an operator
mark (event code 4) in the order of ``--labels``: dark box, room light on, room
light off. ``--at LABEL=SECONDS`` places a condition by hand (seconds from the
first PPG sample) when a mark is missing. Each condition is scored on
[10, 190) s after its mark.

Per PPG slot and condition: Welch PSD of the raw codes (Hann, 2048 samples, 50 %
overlap, linear detrend per segment, segments only inside gap-free runs), the
largest bin in 0.5-8 Hz and its prominence over the median PSD of that band,
the PSD at that frequency in the other conditions, the 0.5-8 Hz band RMS
(zero-phase Butterworth order 2, 2 s trimmed at each run end) and the largest
bin from 90 Hz to just below Nyquist (where the 100 Hz flicker folds at about
200 sps). A slot fails when, under room light, the 0.5-8 Hz peak is >= 10 dB
over the band median and >= 10 dB over the same frequency in both the dark box
and the light-off condition. BP is never read; there is no person.

    python scripts/ambient_light_test.py --out DIR REC
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfiltfilt, welch

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

OPERATOR_CODE = 4
RULE = {"skip_s": 10.0, "score_s": 180.0, "nperseg": 2048, "overlap": 0.5,
        "band_hz": (0.5, 8.0), "alias_from_hz": 90.0, "nyquist_margin_hz": 0.2,
        "gap_periods": 1.5, "trim_s": 2.0, "filter_order": 2,
        "prominence_db": 10.0, "excess_db": 10.0}
LABELS = ("dark", "light_on", "light_off")
LIGHT, REFERENCES = "light_on", ("dark", "light_off")


def runs_of(t_us, fs_nominal_hz):
    """Index ranges [start, stop) of gap-free runs (step <= gap_periods / fs)."""
    if len(t_us) == 0:
        return []
    gap_us = RULE["gap_periods"] * 1e6 / fs_nominal_hz
    breaks = np.flatnonzero(np.diff(t_us) > gap_us) + 1
    edges = np.concatenate(([0], breaks, [len(t_us)]))
    return [(int(a), int(b)) for a, b in zip(edges[:-1], edges[1:]) if b > a]


def measured_fs(t_us, runs):
    """Sample rate from the device clock, pooled over runs of two or more samples."""
    n = sum(b - a - 1 for a, b in runs if b - a > 1)
    span_s = sum((t_us[b - 1] - t_us[a]) / 1e6 for a, b in runs if b - a > 1)
    if n <= 0 or span_s <= 0:
        raise ValueError("not enough samples to measure the rate")
    return n / span_s


def psd(values, runs, fs_hz):
    """Welch PSD averaged over all segments of all runs long enough for one."""
    nperseg = RULE["nperseg"]
    noverlap = int(nperseg * RULE["overlap"])
    step = nperseg - noverlap
    total, segments, freqs = None, 0, None
    for a, b in runs:
        n = b - a
        if n < nperseg:
            continue
        k = 1 + (n - nperseg) // step
        f, p = welch(values[a:b], fs=fs_hz, window="hann", nperseg=nperseg,
                     noverlap=noverlap, detrend="linear", scaling="density")
        total = p * k if total is None else total + p * k
        segments += k
        freqs = f
    if segments == 0:
        raise ValueError(f"no gap-free run of {nperseg} samples")
    return freqs, total / segments, segments


def band_rms(values, runs, fs_hz):
    """RMS in the PPG band, zero-phase, trim_s dropped at both ends of each run."""
    sos = butter(RULE["filter_order"], RULE["band_hz"], btype="bandpass", fs=fs_hz,
                 output="sos")
    trim = int(round(RULE["trim_s"] * fs_hz))
    parts = []
    for a, b in runs:
        if b - a <= 2 * trim + 3 * (2 * RULE["filter_order"] + 1):
            continue
        parts.append(sosfiltfilt(sos, values[a:b] - values[a:b].mean())[trim:-trim])
    if not parts:
        return None
    x = np.concatenate(parts)
    return float(np.sqrt(np.mean(x ** 2)))


def peak(freqs, p, lo, hi):
    """(frequency, PSD, prominence dB over the band median) of the largest bin."""
    sel = np.flatnonzero((freqs >= lo) & (freqs <= hi))
    if len(sel) == 0:
        return None
    i = sel[np.argmax(p[sel])]
    median = float(np.median(p[sel]))
    return {"f_hz": float(freqs[i]), "psd": float(p[i]),
            "prominence_db": float(10 * np.log10(p[i] / median)) if median > 0 else None}


def psd_at(freqs, p, f_hz):
    return float(np.interp(f_hz, freqs, p))


def slot_condition(t_us, values, fs_nominal_hz):
    """All per-condition numbers of one slot from its samples in the scored window."""
    runs = runs_of(t_us, fs_nominal_hz)
    fs = measured_fs(t_us, runs)
    freqs, p, segments = psd(values.astype(float), runs, fs)
    lo, hi = RULE["band_hz"]
    return {"n": int(len(values)), "runs": len(runs), "segments": segments,
            "fs_hz": round(fs, 4), "freqs": freqs, "psd": p,
            "band_peak": peak(freqs, p, lo, hi),
            "alias_peak": peak(freqs, p, RULE["alias_from_hz"],
                               fs / 2 - RULE["nyquist_margin_hz"]),
            "band_rms": band_rms(values.astype(float), runs, fs)}


def verdict(conditions):
    """Compare the light-on 0.5-8 Hz peak with the same frequency in the references."""
    light = conditions[LIGHT]["band_peak"]
    excess = {}
    for ref in REFERENCES:
        c = conditions[ref]
        level = psd_at(c["freqs"], c["psd"], light["f_hz"])
        excess[ref] = float(10 * np.log10(light["psd"] / level)) if level > 0 else None
    fails = (light["prominence_db"] is not None
             and light["prominence_db"] >= RULE["prominence_db"]
             and all(v is not None and v >= RULE["excess_db"] for v in excess.values()))
    return {"light_peak_f_hz": light["f_hz"], "light_prominence_db": light["prominence_db"],
            "excess_db": excess, "pass": not fails}


def starts_of(marks_us, labels, at, t_first_us):
    out = {}
    for i, label in enumerate(labels):
        if label in at:
            out[label] = t_first_us + at[label] * 1e6
        elif i < len(marks_us):
            out[label] = marks_us[i]
    missing = [lb for lb in labels if lb not in out]
    if missing or (len(marks_us) != len(labels) and not at):
        raise SystemExit(f"{len(marks_us)} operator marks for {len(labels)} labels; "
                         f"missing {missing}: place them with --at LABEL=SECONDS")
    return out


def rounded(c):
    return {k: v for k, v in c.items() if k not in ("freqs", "psd")}


def analyse(path, labels, at, config):
    from software.device import session_ingest as si

    rec = si.load_recording(path)
    sessions = rec["decode"]["sessions"]
    index = max(range(len(sessions)), key=lambda i: sum(
        1 for e in sessions[i]["events"] if e["data"][0] == OPERATOR_CODE))
    series, _, flags = si.session_series(rec, index, si.config_timebase_model(config))
    keys = [k for k in si.PPG_KEYS if k in series]
    if not keys:
        raise SystemExit("no PPG slot in the recording")
    t_first = float(min(np.nanmin(series[k].t_us) for k in keys))
    marks = [e["t_us"] for e in si.session_events(rec, index) if e["code"] == OPERATOR_CODE]
    starts = starts_of(marks, labels, at, t_first)
    out = {"recording": str(path), "session_index": index, "rule": RULE,
           "starts_s": {k: round((v - t_first) / 1e6, 3) for k, v in starts.items()},
           "timebase_flags": flags, "slots": {}}
    for key in keys:
        s = series[key]
        per = {}
        for label in labels:
            begin = starts[label] + RULE["skip_s"] * 1e6
            end = begin + RULE["score_s"] * 1e6
            rows = np.flatnonzero(np.isfinite(s.t_us) & (s.t_us >= begin) & (s.t_us < end))
            per[label] = slot_condition(s.t_us[rows], s.value[rows], s.fs_nominal_hz)
        out["slots"][s.name] = {"key": key,
                                "conditions": {k: rounded(v) for k, v in per.items()},
                                "verdict": verdict(per)}
    out["pass"] = all(v["verdict"]["pass"] for v in out["slots"].values())
    return out


def table(result):
    lines = ["| Khe | Điều kiện | fs (sps) | Đỉnh 0,5–8 Hz (Hz) | Nổi so với trung vị (dB) "
             "| RMS 0,5–8 Hz (mã) | Đỉnh ≥ 90 Hz (Hz) | Nổi (dB) |",
             "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for name, slot in result["slots"].items():
        for label, c in slot["conditions"].items():
            bp, ap = c["band_peak"], c["alias_peak"] or {}
            rms = "—" if c["band_rms"] is None else f"{c['band_rms']:.2f}"
            lines.append(f"| {name} | {label} | {c['fs_hz']:.3f} | {bp['f_hz']:.2f} | "
                         f"{bp['prominence_db']:.1f} | {rms} | "
                         f"{ap.get('f_hz', float('nan')):.2f} | "
                         f"{ap.get('prominence_db', float('nan')):.1f} |")
    lines += ["", "| Khe | Đỉnh dưới đèn (Hz) | Nổi (dB) | Hơn hộp tối (dB) | Hơn tắt đèn (dB) "
              "| Kết quả |", "| --- | --- | --- | --- | --- | --- |"]
    for name, slot in result["slots"].items():
        v = slot["verdict"]
        lines.append(f"| {name} | {v['light_peak_f_hz']:.2f} | {v['light_prominence_db']:.1f} | "
                     f"{v['excess_db']['dark']:.1f} | {v['excess_db']['light_off']:.1f} | "
                     f"{'đạt' if v['pass'] else 'không đạt'} |")
    return "\n".join(lines)


def parse_at(items):
    out = {}
    for item in items or []:
        label, _, sec = item.partition("=")
        out[label] = float(sec)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("recording", type=Path)
    ap.add_argument("--labels", default=",".join(LABELS))
    ap.add_argument("--at", nargs="*", help="LABEL=SECONDS when a mark is missing")
    ap.add_argument("--config", type=Path,
                    default=REPO / "configs" / "data" / "device_session_v2.json")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    labels = tuple(args.labels.split(","))
    if set(labels) != set(LABELS):
        raise SystemExit(f"--labels must name {LABELS}")
    config = json.loads(args.config.read_text(encoding="utf-8"))
    result = analyse(args.recording, labels, parse_at(args.at), config)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "result.json").write_text(json.dumps(result, indent=1, ensure_ascii=False),
                                          encoding="utf-8", newline="\n")
    md = table(result)
    (args.out / "summary.md").write_text(md + "\n", encoding="utf-8", newline="\n")
    sys.stdout.reconfigure(encoding="utf-8")
    print(md)
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
