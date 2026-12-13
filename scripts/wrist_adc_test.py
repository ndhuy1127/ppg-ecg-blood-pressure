"""Wrist test of the MAX30101 ADC range (protocol 6.1, "Dải ADC"; bring-up tool).

Rule written before the test: hardware/test_reports/2026-11-20_v1_bringup.md
section 12.9. One recording per range. Each condition starts at an operator mark
(event code 4), in the order of ``--labels``; ``--at LABEL=SECONDS`` places a
condition by hand (seconds from the first ECG sample) when a mark is missing.
Each still condition is scored on [10, 40) and [40, 70) s after its mark.

Per range and condition: DC of each colour as % of the ADC ceiling, minimum and
maximum code, samples at either rail, PPG packets with ALC overflow (STATUS bit
6), green in-band beat amplitude, green noise above 10 Hz, and green foot
coverage with the device foot (rise-after-r-v1 at this commit): n_ok over the R
peaks in [1, 29) s of each 30 s window, every other status (edge too) a miss.
BP is never read.

The latency L is not measured yet (sync test), so ECG and PPG times keep it; the
same firmware path is used for every range, so it does not differ between them.

    python scripts/wrist_adc_test.py review  --labels ... --still ... --out DIR REC...
    python scripts/wrist_adc_test.py score   --labels ... --still ... --scores DIR/scores.json
                                             --repeat REC_REPEAT REC...
"""

import argparse
import json
import random
import sys
from pathlib import Path

import numpy as np
from scipy.signal import butter, filtfilt, iirnotch, sosfiltfilt

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from software.data_io.live_monitor import adc_ceiling, led_codes  # noqa: E402
from software.device import features as fe  # noqa: E402
from software.device import session_ingest as si  # noqa: E402
from software.signal_processing import fiducials as fd  # noqa: E402

RANGE_NA = {0: 2048, 1: 4096, 2: 8192, 3: 16384}
WIDEST_FIRST = (16384, 8192, 4096)
OPERATOR_CODE = 4
ALC_BIT = 6
NOISE_HP_HZ = 10.0
RULE = {"skip_s": 10.0, "window_s": 30.0, "windows": 2, "eligible_from_s": 1.0,
        "eligible_to_s": 29.0, "min_eligible_r": 15, "min_coverage": 0.80,
        "review_beats": 5, "min_review_score": 4, "ecg_notch_hz": (50, 100, 150, 200),
        "ecg_notch_q": 30.0}


def chip_state(session):
    states = [s for s in session["afe_config"]["MAX30101"]
              if s["source"] == "chip" and s["configured"]]
    if not states:
        raise SystemExit("no configured MAX30101 state in the recording")
    ranges = {int(s["registers"]["0x0A"], 16) >> 5 & 3 for s in states}
    if len(ranges) != 1:
        raise SystemExit(f"ADC range changed inside the recording: {ranges}")
    return states[-1]["registers"], ranges.pop()


def starts_of(events, labels, at, t_first_us):
    marks = [e["t_us"] for e in events if e["code"] == OPERATOR_CODE]
    out = {}
    for i, label in enumerate(labels):
        if label in at:
            out[label] = t_first_us + at[label] * 1e6
        elif i < len(marks):
            out[label] = marks[i]
    missing = [lb for lb in labels if lb not in out]
    if missing or (len(marks) != len(labels) and not at):
        raise SystemExit(f"{len(marks)} operator marks for {len(labels)} labels; "
                         f"missing {missing}: place them with --at LABEL=SECONDS")
    return out


def rows_in(series, begin, end):
    t = series.t_us
    return np.flatnonzero(np.isfinite(t) & (t >= begin) & (t < end))


def channel(series, rows, values):
    return fd.Channel(values=values, fs_hz=series.fs_nominal_hz, unit="adc_code",
                      clock_id="ESP32_ESP_TIMER_US", timestamps=series.t_us[rows] / 1e6,
                      timestamp_unit="s", processing_delay_s=0.0)


def notch(values, fs_hz):
    """Zero-phase IIR notches at the mains frequency and its harmonics below
    Nyquist, applied to the ECG before R detection (section 12.9: the home test
    had 50 Hz as 93-97 % of the ECG power; the 0.5-40 Hz order-2 band of the
    config barely attenuates it). No time shift of R."""
    if len(values) < 3 * 13:
        return values
    for f0 in RULE["ecg_notch_hz"]:
        if f0 < fs_hz / 2:
            b, a = iirnotch(f0, RULE["ecg_notch_q"], fs_hz)
            values = filtfilt(b, a, values)
    return values


def green_key(series):
    return next(k for k in si.PPG_KEYS if k in series and series[k].name == "green")


def prepared(series, begin, end, signal):
    """(ECG values, times, R times, green values, times, issues) of one window."""
    e_rows = rows_in(series["0xE1"], begin, end)
    codes, _ = fe.ecg_codes(series["0xE1"].value[e_rows])
    codes = notch(codes.astype(float), series["0xE1"].fs_nominal_hz)
    ev, et, e_issues, _ = fd.prepare(channel(series["0xE1"], e_rows, codes), signal, "ecg")
    g = series[green_key(series)]
    g_rows = rows_in(g, begin, end)
    gv, gt, g_issues, _ = fd.prepare(channel(g, g_rows, g.value[g_rows].astype(float)),
                                     signal, "ppg")
    r = np.array([]) if e_issues else et[fd.r_peaks(ev, et, series["0xE1"].fs_nominal_hz,
                                                    signal)]
    return ev, et, r, gv, gt, {"ecg": e_issues, "green": g_issues}


def foot_window(series, begin, end, signal, foot):
    ev, et, r, gv, gt, issues = prepared(series, begin, end, signal)
    if issues["ecg"] or issues["green"]:
        return {"technical": f"issues {issues}"}
    feet, status, _ = fd.feet_after_r(gv, gt, r, signal,
                                      rise_min_fraction=foot["rise_min_fraction"],
                                      ambiguous_fraction=foot["ambiguous_fraction"],
                                      search_s=foot["search_s"])
    lo, hi = begin / 1e6 + RULE["eligible_from_s"], begin / 1e6 + RULE["eligible_to_s"]
    eligible = [i for i, rt in enumerate(r) if lo <= rt < hi]
    counts = {k: sum(status[i] == k for i in eligible) for k in fe.FOOT_STATUSES}
    out = {"n_r": int(len(r)), "n_eligible": len(eligible), "status": counts,
           "coverage": counts["ok"] / len(eligible) if eligible else None}
    if len(eligible) < RULE["min_eligible_r"]:
        out["technical"] = f"{len(eligible)} eligible R (< {RULE['min_eligible_r']})"
    amps = []
    for i in eligible:
        if status[i] != "ok":
            continue
        stop = min(r[i] + foot["search_s"], r[i + 1] if i + 1 < len(r) else np.inf)
        part = gv[(gt >= r[i]) & (gt < stop)]
        if len(part):
            amps.append(float(part.max() - part.min()))
    out["green_amp_median"] = float(np.median(amps)) if amps else None
    return out


def condition(rec, series, start, ceiling, signal, foot, still):
    begin = start + RULE["skip_s"] * 1e6
    end = begin + RULE["windows"] * RULE["window_s"] * 1e6
    out = {"colors": {}}
    for key in si.PPG_KEYS:
        s = series.get(key)
        if s is None:
            continue
        rows = rows_in(s, begin, end)
        v = s.value[rows].astype(float)
        if len(v) < 30:
            out["colors"][s.name] = {"n": int(len(v))}
            continue
        hp = sosfiltfilt(butter(2, NOISE_HP_HZ, "highpass", fs=s.fs_nominal_hz,
                                output="sos"), v)
        alc = sum(1 for p in rec["packets"] if p["channel_id"] == key
                  and begin <= p["t_anchor_us"] < end and p["status"] >> ALC_BIT & 1)
        out["colors"][s.name] = {
            "n": int(len(v)), "dc_pct": round(100 * float(v.mean()) / ceiling, 3),
            "min_code": int(v.min()), "max_code": int(v.max()),
            "headroom_pct": round(100 * (ceiling - float(v.max())) / ceiling, 3),
            "at_ceiling": int((v >= ceiling).sum()), "at_zero": int((v <= 0).sum()),
            "alc_packets": alc, "chains": np.unique(s.chain[rows]).tolist(),
            "noise_hf_rms": round(float(np.sqrt(np.mean(hp ** 2))), 2)}
    out["foot_windows"] = [] if not still else [
        foot_window(series, begin + i * RULE["window_s"] * 1e6,
                    begin + (i + 1) * RULE["window_s"] * 1e6, signal, foot)
        for i in range(RULE["windows"])]
    green = out["colors"].get("green", {})
    amps = [w["green_amp_median"] for w in out["foot_windows"] if w.get("green_amp_median")]
    if amps and green.get("noise_hf_rms"):
        green["amp_median"] = round(float(np.median(amps)), 1)
        green["amp_over_noise"] = round(green["amp_median"] / green["noise_hf_rms"], 1)
    return out


def load(path, config):
    rec = si.load_recording(path)
    sessions = rec["decode"]["sessions"]
    index = max(range(len(sessions)), key=lambda i: sum(
        1 for e in sessions[i]["events"] if e["data"][0] == OPERATOR_CODE))
    series, _, flags = si.session_series(rec, index, si.config_timebase_model(config))
    return rec, index, series, flags


def analyse(path, labels, still, at, config):
    signal, _ = fe.load_config(config)
    rec, index, series, flags = load(path, config)
    registers, rge = chip_state(rec["decode"]["sessions"][index])
    ceiling = adc_ceiling(registers)
    starts = starts_of(si.session_events(rec, index), labels, at,
                       float(np.nanmin(series["0xE1"].t_us)))
    result = {"recording": str(path), "raw_sha256": rec["manifest"]["raw"]["sha256"],
              "device_session": index, "adc_rge": rge, "range_na": RANGE_NA[rge],
              "led_codes": led_codes(registers), "ceiling": ceiling,
              "timebase_flags": flags, "conditions": {}}
    for label in labels:
        result["conditions"][label] = condition(rec, series, starts[label], ceiling,
                                                signal, config["pat_foot"], label in still)
    return result


def entries(recordings, labels):
    """[(path, labels)]: a recording given as ``PATH::L1,L2`` carries its own
    labels (one per operator mark, in order); otherwise ``--labels``. A label
    ending in ``x`` marks an attempt that does not count (a technical failure
    repeated later): it holds a mark but is not analysed."""
    out = []
    for item in recordings:
        path, _, own = str(item).partition("::")
        out.append((Path(path), own.split(",") if own else labels))
    return out


def analyse_all(items, still, at, config):
    """One result per range: the conditions of every recording of that range."""
    by_range = {}
    for path, labels in items:
        r = analyse(path, labels, [lb for lb in labels if lb in still], at, config)
        for lb in [lb for lb in labels if lb.endswith("x")]:
            r["conditions"].pop(lb, None)
        merged = by_range.setdefault(r["range_na"], {**r, "recording": [], "raw_sha256": [],
                                                     "conditions": {}})
        merged["recording"].append(r["recording"])
        merged["raw_sha256"].append(r["raw_sha256"])
        merged["led_codes"] = r["led_codes"]
        merged["conditions"].update(r["conditions"])
    return [by_range[k] for k in sorted(by_range)]


def gate(result, still, review):
    """(fails, technical) of one range under the rule; ``review``: {(range, label):
    score of the masked upstroke check}."""
    fails, technical = [], []
    for label in still:
        c = result["conditions"][label]
        for i, w in enumerate(c["foot_windows"]):
            if "technical" in w:
                technical.append(f"{label} w{i + 1}: {w['technical']}")
            elif w["coverage"] < RULE["min_coverage"]:
                fails.append(f"{label} w{i + 1}: coverage {w['coverage']:.2f}")
        g = c["colors"].get("green", {})
        if g.get("at_ceiling") or g.get("at_zero"):
            fails.append(f"{label}: green at a rail")
        if any(col.get("alc_packets") for col in c["colors"].values()):
            fails.append(f"{label}: ALC overflow")
        if any(len(col.get("chains", [])) > 1 for col in c["colors"].values()):
            technical.append(f"{label}: chip reconfigured inside the condition")
        score = review.get((result["range_na"], label))
        if score is None:
            technical.append(f"{label}: masked upstroke check not scored")
        elif score < RULE["min_review_score"]:
            fails.append(f"{label}: upstroke check {score}/{RULE['review_beats']}")
    return fails, technical


def review_cmd(args, config, labels, still, at):
    """Masked sheets: the first five eligible beats of the first window of each
    still condition, green filtered and R lines only, range hidden behind a
    shuffled id."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    signal, _ = fe.load_config(config)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=False)
    items = []
    for path, own in entries(args.recordings, labels):
        rec, index, series, _ = load(path, config)
        _, rge = chip_state(rec["decode"]["sessions"][index])
        starts = starts_of(si.session_events(rec, index), own, at,
                           float(np.nanmin(series["0xE1"].t_us)))
        for label in [lb for lb in own if lb in still]:
            begin = starts[label] + RULE["skip_s"] * 1e6
            ev, et, r, gv, gt, issues = prepared(series, begin, begin + 30e6, signal)
            lo = begin / 1e6 + RULE["eligible_from_s"]
            beats = [x for x in r if x >= lo][:RULE["review_beats"] + 1]
            items.append((RANGE_NA[rge], label, ev, et, gv, gt, beats, issues))
    random.seed(args.seed)
    random.shuffle(items)
    key = {}
    for n, (range_na, label, ev, et, gv, gt, beats, issues) in enumerate(items, 1):
        fig_id = f"H{n:02d}"
        key[fig_id] = {"range_na": range_na, "label": label}
        fig, (top, ax) = plt.subplots(2, 1, figsize=(12, 4.5), sharex=True,
                                      gridspec_kw={"height_ratios": [1, 2]})
        if len(beats) >= 2:
            span = (beats[0] - 0.2, beats[-1] + 0.1)
            keep_e = (et >= span[0]) & (et < span[1])
            top.plot(et[keep_e] - beats[0], ev[keep_e], lw=0.8, color="gray")
            keep = (gt >= span[0]) & (gt < span[1])
            ax.plot(gt[keep] - beats[0], gv[keep], lw=1, color="black")
            for b in beats:
                top.axvline(b - beats[0], color="red", lw=0.8)
                ax.axvline(b - beats[0], color="red", lw=0.8)
        else:
            ax.text(0.5, 0.5, f"fewer than 2 R peaks ({issues}): score 0", ha="center",
                    transform=ax.transAxes)
        top.set_title(f"{fig_id}: ECG (are the red lines on every QRS, none missed or "
                      "doubled?)")
        ax.set_title("PPG: count beats (R to next R) with one clear systolic upstroke")
        top.set_yticks([])
        ax.set_yticks([])
        fig.savefig(out / f"{fig_id}.png", dpi=110, bbox_inches="tight")
        plt.close(fig)
    (out / "key.json").write_text(json.dumps(key, indent=2), encoding="utf-8")
    (out / "scores.json").write_text(json.dumps({k: None for k in key}, indent=2),
                                     encoding="utf-8")
    print(f"{len(key)} sheets in {out}; fill scores.json (0-{RULE['review_beats']}) "
          "without opening key.json")


def score_cmd(args, config, labels, still, at):
    folder = Path(args.scores).parent
    key = json.loads((folder / "key.json").read_text(encoding="utf-8"))
    scores = json.loads(Path(args.scores).read_text(encoding="utf-8"))
    review = {(key[k]["range_na"], key[k]["label"]): v for k, v in scores.items()
              if v is not None}
    results = analyse_all(entries(args.recordings, labels), still, at, config)
    by_range = {}
    for r in results:
        r["fails"], r["technical"] = gate(r, still, review)
        r["verdict"] = "unresolved" if r["technical"] else ("fail" if r["fails"] else "pass")
        by_range[r["range_na"]] = r
    repeat = None
    if args.repeat:
        # The repeated C1 carries its own label (C1R by default) so that its
        # masked sheet is scored apart from the first C1.
        (rpath, rlabels), = entries([args.repeat], ["C1R"])
        rlabel = rlabels[0]
        repeat = analyse(rpath, rlabels, [rlabel], {}, config)
        first = by_range[repeat["range_na"]]
        repeat["fails"], repeat["technical"] = gate(
            repeat, [rlabel], {(repeat["range_na"], rlabel):
                               review.get((repeat["range_na"], rlabel))})
        c1_first = not any(x.startswith("C1 ") or x.startswith("C1:")
                           for x in first["fails"] + first["technical"])
        c1_repeat = not (repeat["fails"] or repeat["technical"])
        repeat["flipped"] = c1_first != c1_repeat
    chosen, reason = None, "no range qualified"
    if repeat is None:
        reason = "repeat of C1 missing"
    elif repeat["flipped"]:
        reason = "inconclusive: the repeated C1 flips pass/fail"
    else:
        for range_na in WIDEST_FIRST:
            r = by_range.get(range_na)
            if r is None or r["verdict"] == "unresolved":
                reason = f"{range_na} nA unresolved; a narrower range cannot be chosen"
                break
            if r["verdict"] == "pass":
                chosen, reason = range_na, "widest passing range"
                break
    for r in results:
        print(f"\n== {r['range_na']} nA  codes {r['led_codes']}  {r['verdict'].upper()}")
        for label, c in r["conditions"].items():
            g = c["colors"].get("green", {})
            covs = [w.get("coverage") for w in c["foot_windows"]]
            covs = [None if v is None else round(v, 2) for v in covs]
            dc = {n: col.get("dc_pct") for n, col in c["colors"].items()}
            print(f"  {label}: DC% {dc}  green amp/noise {g.get('amp_over_noise')}  "
                  f"coverage {covs}")
        for x in r["technical"]:
            print(f"  technical: {x}")
        for x in r["fails"]:
            print(f"  fail: {x}")
    print(f"\nchosen: {chosen} ({reason})")
    if args.output:
        args.output.write_text(json.dumps(
            {"rule": RULE, "still": still, "results": results, "repeat": repeat,
             "review_scores": {f"{a}:{b}": v for (a, b), v in review.items()},
             "chosen_range_na": chosen, "reason": reason}, indent=2), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("review", "score"):
        p = sub.add_parser(name)
        p.add_argument("recordings", nargs="+",
                       help="PATH or PATH::L1,L2 (labels of its marks; a label ending in x is not counted)")
        p.add_argument("--labels", required=True)
        p.add_argument("--still", required=True)
        p.add_argument("--at", action="append", default=[])
        p.add_argument("--config", type=Path,
                       default=REPO / "configs/data/device_session_v2.json")
        if name == "review":
            p.add_argument("--out", required=True)
            p.add_argument("--seed", type=int, default=None)
        else:
            p.add_argument("--scores", required=True)
            p.add_argument("--repeat", help="PATH or PATH::C1,C6")
            p.add_argument("--output", type=Path)
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    labels, still = args.labels.split(","), args.still.split(",")
    at = {k: float(v) for k, v in (a.split("=") for a in args.at)}
    (review_cmd if args.command == "review" else score_cmd)(args, config, labels, still, at)


if __name__ == "__main__":
    main()
