"""ECG-PPG offset with an external optical reference (la-sync-v1).

Implements hardware/test_reports/sync_10min_test_plan.md section 11.9 (approved
2026-12-04): a logic analyzer records GPIO6 (D0, the common stimulus that also
drives the ECG input) and a phototransistor at the MAX30101 window (D1, low
while an LED of the sensor shines). Steps of the plan:

1. clock mapping: the rising D0 edges are paired one-to-one, in order, with the
   ``0xC1`` code 3 events of the session; ``T_e = a + b t_LA`` by least squares;
   consecutive gaps (after the slope) and residuals within 20 us, and no
   unpaired D0 edge from 1.5 s before the first event to 0.5 s after the last
   (edges of an earlier boot lie further out: the stimulus starts 2 s after a
   boot); otherwise the run is not evaluable;
2. emission centres: midpoint of the falling (light on) and rising (light off)
   D1 edges of each pulse; pulses are grouped into frames by the slot spacing,
   the slot is the position in the frame; the slot colours of ``0xD2`` must be
   green, red, IR (the two-colour fallback of the plan is not implemented);
3. frame-to-sample mapping: the first frame of the run is the first after the
   last LED-off interval (>= 20 ms without light) before the first FIFO drain.
   Every drain (one ``FIRST_SAMPLE_INDEX``, ``SAMPLE_COUNT``, ``T_ANCHOR_US`` in
   all three slots) must see exactly ``FIRST_SAMPLE_INDEX + SAMPLE_COUNT``
   completed frames; the first drain must start at index 0. A frame whose last
   edge is under 300 us from the anchor is ambiguous: an ambiguous drain is
   missing evidence, so the run is not evaluable. A count that differs is a
   deviation, confirmed only when the records are complete (no lost packet, no
   slot disagreement, no D1 problem). The mapping is never chosen by the best
   offset;
4. L_PPG per slot ``t'_j(k) - t_light,j(k)`` with ``t'_j(k) = f_PPG(k) + (j - 1) D``
   (the shared PPG axis of the run, latency not applied); the primary L_PPG is
   the green slot (slot 1);
5. offset per event: L_ECG (edge rule of section 5 on the FIFO axis, input
   centre from the two D0 edges) minus the mean green L_PPG of the frames in the
   event's interval (midpoints between all code 3 events, cut at the ends of the
   analysis); A4 with the CI rule of section 5, scored only on a passed frame
   mapping (otherwise the offsets are diagnostics).

The run verdict has the gate layout of ``sync_analysis`` (so its ``a5`` reads
it): A1, A2, A3, A9 (ECG only, plan 11.9), A10, the frame mapping, A4, and A6
on a 120 min run. Not in this version: A11 (an A11 run is not evaluable) and the
continuation after a new PPG chain (status bit 5): only the first chain is
scored and a run with a later chain is not evaluable. Code and tests corrected
2026-12-05 after the first 10 s diagnostic capture (L_PPG seen as a diagnostic;
no offset or blood pressure seen). Pure functions apart from ``read_vcd``;
SYNTHETIC tests only verify code.
"""

import re

import numpy as np

from software.device import session_ingest as si
from software.device import sync_analysis as sa
from software.device.features import ecg_codes

VERSION = "la-sync-v1"
ECG, PPG_SLOTS = sa.ECG, sa.PPG_SLOTS
STIM_CODE, BOUNDARY_CODE = sa.STIM_CODE, sa.BOUNDARY_CODE
COLOURS = ("green", "red", "ir")
LIMITS = {
    "clock_residual_us": 20.0,     # step 1, quality of the measurement
    "clock_gap_us": 20.0,          # step 1, consecutive gaps after the slope
    "unpaired_before_us": 1.5e6,   # step 1, no stray D0 edge this close to the run
    "unpaired_after_us": 0.5e6,
    "ambiguity_us": 300.0,         # step 3, locked before any measurement
    "led_off_gap_us": 20_000.0,    # an interval without light before the first frame
    "jump_us": 2500.0,             # step 3, window flag
    "jump_window_s": 10.0,
    "pe_block_s": 30.0,            # replaces the PE run of section 9
    "pe_block_us": 200.0,
    "a4_half_ci_us": sa.LIMITS["a4_half_ci_us"],
}
# Candidate alignments before the full fit: the clock ratio is estimated on the
# first gaps of the candidate itself, so only gross misfits are dropped here;
# the decision is the full fit with the 20 us rules.
PREFILTER_GAPS, PREFILTER_US, MAX_RATE_ERROR = 8, 60.0, 0.01


class LaSyncError(ValueError):
    """Input that this method cannot use at all (not a measurement result)."""


# ---------------------------------------------------------------- capture input

_UNITS_US = {"s": 1e6, "ms": 1e3, "us": 1.0, "ns": 1e-3, "ps": 1e-6}


def _parse_lines(lines):
    header, unit, names = [], None, {}
    changes, now, in_body = {}, 0, False
    for line in lines:
        if not in_body:
            header.append(line)
            if "$enddefinitions" in line:
                text = " ".join(header)
                scale = re.search(r"\$timescale\s+(\d+)\s*(s|ms|us|ns|ps)\s+\$end", text)
                if not scale:
                    raise LaSyncError("VCD without $timescale")
                unit = int(scale.group(1)) * _UNITS_US[scale.group(2)]
                for ident, name in re.findall(r"\$var\s+\w+\s+1\s+(\S+)\s+(\S+)\s+\$end",
                                              text):
                    names[ident] = name
                    changes[name] = ([], [])
                in_body = True
            continue
        for token in line.split():
            if token.startswith("#"):
                now = int(token[1:])
            elif token.startswith("$"):
                continue  # $dumpvars / $end around the initial values
            elif token[1:] in names:
                if token[0] not in "01":
                    raise LaSyncError(f"VCD level {token[0]!r} at {now}: only 0/1 are read")
                times, levels = changes[names[token[1:]]]
                if not levels or levels[-1] != int(token[0]):
                    times.append(now * unit)
                    levels.append(int(token[0]))
            else:
                raise LaSyncError(f"Unknown VCD token {token!r}")
    if unit is None:
        raise LaSyncError("VCD without $enddefinitions")
    return {"channels": {k: (np.asarray(t, float), np.asarray(v, np.int8))
                         for k, (t, v) in changes.items()},
            "end_us": now * unit}


def parse_vcd(text):
    """Edges of a sigrok VCD: ``{"channels": {name: (times_us, levels)},
    "end_us": last time stamp}``. ``times_us`` are the times of value changes
    (float, capture clock), ``levels`` the new values (0/1); the first entry of
    each channel is its initial value at time 0. The VCD has no record of lost
    samples: the 120 min recorder trial (plan 11.9) checks the capture."""
    return _parse_lines(text.splitlines())


def read_vcd(path):
    """``parse_vcd`` reading the file line by line (a 120 min capture is large)."""
    with open(path, encoding="ascii") as handle:
        return _parse_lines(handle)


def pulses(times, levels, active):
    """(start, end) arrays of complete pulses at level ``active`` (1: high
    pulses, 0: low pulses); a pulse cut by the start or end of the capture is
    dropped."""
    times, levels = np.asarray(times, float), np.asarray(levels, int)
    on = np.nonzero((levels[1:] == active) & (levels[:-1] != active))[0] + 1
    on = on[on + 1 < len(levels)]
    return times[on], times[on + 1]


# ---------------------------------------------------------------- step 1: clock

def _fit(x, y):
    xm, ym = x.mean(), y.mean()
    b = float(np.sum((x - xm) * (y - ym)) / np.sum((x - xm) ** 2))
    return float(ym - b * xm), b


def _candidates(long_, short):
    """Start indices s where long_[s:s+len(short)] has the first gaps of short,
    after a clock ratio estimated on those gaps."""
    n, m = len(short), min(PREFILTER_GAPS, len(short) - 1)
    out = []
    if len(long_) < n or m < 1:
        return out
    ds = np.diff(short[:m + 1])
    for s in range(len(long_) - n + 1):
        dl = np.diff(long_[s:s + m + 1])
        ratio = ds.sum() / dl.sum()
        if abs(ratio - 1) <= MAX_RATE_ERROR and np.all(np.abs(dl * ratio - ds) <= PREFILTER_US):
            out.append(s)
    return out


def _accept(x, y):
    a, b = _fit(x, y)
    residual = y - (a + b * x)
    gaps = np.diff(y) - b * np.diff(x)
    ok = (np.max(np.abs(residual)) <= LIMITS["clock_residual_us"]
          and np.max(np.abs(gaps)) <= LIMITS["clock_gap_us"])
    return ok, a, b, residual, gaps


def map_clock(d0_rise_us, event_us):
    """One-to-one ordered pairing of D0 rising edges with the code 3 events.

    ``status`` "ok"; "partial" (every edge of a short capture paired to a
    contiguous part of the events: diagnostics only); or why it failed. When
    paired: ``a``, ``b`` (``T_e = a + b t_LA``; also as exact strings), the
    residual per pair, ``first_edge`` and ``first_event``."""
    rise = np.asarray(d0_rise_us, float)
    ev = np.asarray(event_us, float)
    if len(ev) < 3 or len(rise) < 3:
        return {"status": "too_few_pulses", "n_events": int(len(ev)),
                "n_edges": int(len(rise))}
    found = []
    for s in _candidates(rise, ev):
        ok, a, b, residual, gaps = _accept(rise[s:s + len(ev)], ev)
        if ok:
            found.append((s, 0, a, b, residual, gaps))
    partial = False
    if not found:
        for s in _candidates(ev, rise):
            ok, a, b, residual, gaps = _accept(rise, ev[s:s + len(rise)])
            if ok:
                found.append((0, s, a, b, residual, gaps))
                partial = True
    if not found:
        return {"status": "no_alignment", "n_edges": int(len(rise)),
                "n_events": int(len(ev))}
    if len(found) > 1:
        return {"status": "alignment_not_unique", "n_candidates": len(found)}
    s, e0, a, b, residual, gaps = found[0]
    n = len(residual)
    out = {"status": "partial" if partial else "ok", "a": a, "b": b,
           "a_exact": repr(a), "b_exact": repr(b),
           "mcu_per_la_ppm": (b - 1) * 1e6, "la_rate_vs_mcu_ppm": (1 / b - 1) * 1e6,
           "first_edge": int(s), "first_event": int(e0), "n_paired": int(n),
           "residual_max_us": float(np.max(np.abs(residual))),
           "residual_sd_us": float(np.std(residual, ddof=1)) if n > 2 else None,
           "gap_max_us": float(np.max(np.abs(gaps))),
           "residuals": [[float(t), float(r)] for t, r in zip(ev[e0:e0 + n], residual)]}
    if not partial:
        mapped = a + b * rise
        stray = np.ones(len(rise), bool)
        stray[s:s + n] = False
        near = stray & (mapped >= ev[0] - LIMITS["unpaired_before_us"]) & (
            mapped <= ev[-1] + LIMITS["unpaired_after_us"])
        if near.any():
            return {"status": "unpaired_edges", "n_unpaired": int(near.sum()),
                    "first_unpaired_us": float(mapped[near][0])}
    return out


# ---------------------------------------------------------------- step 2: frames

def group_frames(start, spacing_us):
    """Frames of D1 pulses (mapped times): a new frame starts when the start of
    a pulse is more than 1.5 slot spacings after the start of the previous
    pulse. Returns a list of index arrays into the pulses."""
    if not len(start):
        return []
    breaks = np.nonzero(np.diff(start) > 1.5 * spacing_us)[0] + 1
    return np.split(np.arange(len(start)), breaks)


def session_frames(start, end, frames, first_drain_us, capture_start_us, dark_at_start):
    """Index (into ``frames``) of the first frame of the run: the first frame
    after the last LED-off interval (>= ``led_off_gap_us`` without a pulse; the
    capture start counts only when D1 was dark there) that begins before the
    first drain. None when there is no such interval before the first drain."""
    gap = LIMITS["led_off_gap_us"]
    first = None
    previous_end = capture_start_us if dark_at_start else None
    for i, members in enumerate(frames):
        s = start[members[0]]
        if s >= first_drain_us:
            break
        if previous_end is not None and s - previous_end >= gap:
            first = i
        previous_end = end[members[-1]]
    return first


# ---------------------------------------------------------------- step 3: drains

def _drains(packets, sid, version, chain):
    """FIFO drains of one PPG chain: one per distinct (index, count, anchor) in
    any slot, with the slots that carry it (a drain must be in all three)."""
    seen = {}
    for p in packets:
        if ((p["session_id"], p["version"]) != (sid, version) or p["chain_id"] != chain
                or p["channel_id"] not in PPG_SLOTS or p["disposition"] != "accepted"):
            continue
        key = (p["sample_index_ext"], p["sample_count"], p["t_anchor_us"])
        seen.setdefault(key, set()).add(p["channel_id"])
    return [{"first": k[0], "count": k[1], "t_anchor_us": float(k[2]),
             "slots": sorted(v), "slots_agree": len(v) == 3}
            for k, v in sorted(seen.items())]


def _count_check(frame_end, drain):
    """(n_lo, n_hi, verdict) of one drain: frames completed by anchor - 300 us
    (inclusive) and before anchor + 300 us; a frame ending under 300 us from the
    anchor makes them differ. "match", "ambiguous" or "mismatch"."""
    margin = LIMITS["ambiguity_us"]
    t = drain["t_anchor_us"]
    n_lo = int(np.searchsorted(frame_end, t - margin, side="right"))
    n_hi = int(np.searchsorted(frame_end, t + margin, side="left"))
    expected = drain["first"] + drain["count"]
    if n_lo == n_hi:
        return n_lo, n_hi, "match" if n_lo == expected else "mismatch"
    return n_lo, n_hi, "ambiguous" if n_lo <= expected <= n_hi else "mismatch"


def _stats(values):
    values = np.asarray([v for v in values if v is not None], float)
    if not len(values):
        return {"n": 0, "mean_us": None, "sd_us": None}
    return {"n": int(len(values)), "mean_us": float(values.mean()),
            "sd_us": float(values.std(ddof=1)) if len(values) > 1 else None,
            "min_us": float(values.min()), "max_us": float(values.max())}


def _pulse_stats(frames, start, end, spacing):
    """Widths per slot and slot spacings (start to start and centre to centre)
    minus the nominal spacing D, of the frames with three pulses."""
    full = [f for f in frames if len(f) == 3]
    centre = [(start[f] + end[f]) / 2 for f in full]
    return {
        "width_us": {k: _stats([end[f[j]] - start[f[j]] for f in full])
                     for j, k in enumerate(PPG_SLOTS)},
        "red_minus_green_start_minus_d_us": _stats(
            [start[f[1]] - start[f[0]] - spacing for f in full]),
        "ir_minus_red_start_minus_d_us": _stats(
            [start[f[2]] - start[f[1]] - spacing for f in full]),
        "red_minus_green_centre_minus_d_us": _stats([c[1] - c[0] - spacing for c in centre]),
        "ir_minus_red_centre_minus_d_us": _stats([c[2] - c[1] - spacing for c in centre]),
    }


# ---------------------------------------------------------------- main analysis

def analyze(recording, capture, session_index=0, stabilization_s=sa.STABILIZATION_S,
            d0="D0", d1="D1"):
    """One run: ``recording`` from ``session_ingest.load_recording``, ``capture``
    from ``parse_vcd``/``read_vcd``. See the module docstring. ``status`` is
    "evaluable" or "not_evaluable" (a problem of the measurement, listed in
    ``reasons``); ``verdict`` holds the gates."""
    reasons, flags = [], []
    decode = recording["decode"]
    session = decode["sessions"][session_index]
    sid = session["session_id"]
    version = int(session["packet_schema"].rsplit("v0.", 1)[1])
    packets = [p for p in recording["packets"]
               if (p["session_id"], p["version"]) == (sid, version)]
    if any(p["channel_id"] == ECG and p["status"] >> 8 & 1 for p in packets):
        raise LaSyncError("ECG packets carry SAMP anchors (bit 8): this analysis is for "
                          "FIFO anchors")
    series, timebase, ingest_flags = si.session_series(recording, session_index,
                                                       si.PAIR_MODEL)
    for key in (ECG, *PPG_SLOTS):
        if key not in series:
            raise LaSyncError(f"No {key} samples in the session")
        if series[key].latency_applied:
            raise LaSyncError(f"{key}: latency_l_us is set; the sync run measures L")
    spacing = series[PPG_SLOTS[1]].slot_offset_us
    if spacing is None:
        raise LaSyncError("PPG slot spacing unknown (no 0xD2 LED_PW)")
    events = si.session_events(recording, session_index)
    stim = [e for e in events if e["code"] == STIM_CODE]
    channels = capture["channels"]
    for name in (d0, d1):
        if name not in channels:
            raise LaSyncError(f"Channel {name} not in the capture")
    result = {"method": VERSION, "limits": LIMITS, "session_id": sid,
              "timebase_model": si.PAIR_MODEL, "slot_spacing_us": spacing,
              "capture_end_us": capture["end_us"], "ingest_flags": ingest_flags}
    colours = tuple(series[k].name for k in PPG_SLOTS)
    result["slot_colours"] = list(colours)
    if colours != COLOURS:
        reasons.append(f"slot colours {colours} are not green, red, IR (the two-colour "
                       "fallback is not implemented)")

    def finish():
        result.update(status="not_evaluable" if reasons else "evaluable",
                      reasons=reasons, flags=flags)
        result["verdict"] = _verdict(result)
        return result

    # Step 1: clock mapping.
    d0_rise, d0_fall = pulses(*channels[d0], active=1)
    clock = map_clock(d0_rise, [e["t_us"] for e in stim])
    result["clock"] = clock
    if clock["status"] not in ("ok", "partial"):
        reasons.append(f"clock mapping: {clock['status']}")
        return finish()
    if clock["status"] == "partial":
        reasons.append("clock mapping: the capture does not cover every stimulus event "
                       "(diagnostics only)")

    def to_mcu(t_la):
        return clock["a"] + clock["b"] * np.asarray(t_la, float)

    paired = slice(clock["first_edge"], clock["first_edge"] + clock["n_paired"])
    paired_stim = stim[clock["first_event"]:clock["first_event"] + clock["n_paired"]]
    d0_centre = to_mcu((d0_rise[paired] + d0_fall[paired]) / 2)
    te_paired = np.array([e["t_us"] for e in paired_stim], float)
    result["d0"] = {"width_us": _stats((d0_fall - d0_rise)[paired] * clock["b"]),
                    "centre_minus_te_plus_half_width_us": _stats(
                        d0_centre - (te_paired + sa.WIDTH_US / 2))}

    # Step 2: optical pulses and frames.
    d1_times, d1_levels = channels[d1]
    l_start, l_end = pulses(d1_times, d1_levels, active=0)
    start, end = to_mcu(l_start), to_mcu(l_end)
    frames = group_frames(start, spacing)
    result["d1"] = {"pulses": int(len(start)), "frames": len(frames)}
    if not frames:
        reasons.append("D1: no light pulse")
        return finish()

    # Step 3: frame-to-sample mapping on the first PPG chain.
    green = series[PPG_SLOTS[0]]
    known = np.isfinite(green.t_us)
    chain = int(green.chain[known][0]) if known.any() else int(green.chain[0])
    if len(np.unique(green.chain)) > 1:
        reasons.append("new PPG chain (bit 5): continuation is not implemented")
    drains = _drains(packets, sid, version, chain)
    if not drains:
        raise LaSyncError("No PPG drain in the first chain")
    period = (float(np.median(np.diff([start[f[0]] for f in frames])))
              if len(frames) > 1 else None)
    result["d1"]["frame_period_us"] = period
    sizes = np.array([len(f) for f in frames])
    result["d1"]["pulses_per_frame"] = {int(n): int(c) for n, c in
                                        zip(*np.unique(sizes, return_counts=True))}
    full_end = np.array([end[f[-1]] for f in frames if len(f) == 3])
    since = []
    for d in drains:
        i = int(np.searchsorted(full_end, d["t_anchor_us"], side="right")) - 1
        if i >= 0 and d["t_anchor_us"] - full_end[i] < (period or np.inf):
            since.append(d["t_anchor_us"] - full_end[i])
    result["d1"]["anchor_minus_last_frame_end_us"] = _stats(since)
    first_frame = session_frames(start, end, frames, drains[0]["t_anchor_us"],
                                 float(to_mcu(0.0)), dark_at_start=int(d1_levels[0]) == 1)
    if first_frame is None:
        reasons.append("D1: no LED-off interval before the first drain (capture must "
                       "start before the reset)")
        result["d1"].update(_pulse_stats(frames, start, end, spacing))
        if clock["status"] == "partial":
            result["diagnostic"] = _relative_mapping(timebase, chain, frames, start, end,
                                                     spacing, drains)
        return finish()
    run_frames = frames[first_frame:]
    result["d1"].update(_pulse_stats(run_frames, start, end, spacing))
    k_max = int(green.index[green.chain == chain].max())
    needed = max(drains[-1]["first"] + drains[-1]["count"], k_max + 1)
    check_frames = run_frames[:needed]
    bad_size = [i for i, f in enumerate(check_frames) if len(f) != 3]
    f_start = np.array([start[f[0]] for f in check_frames])
    gaps = np.nonzero(np.diff(f_start) > 1.5 * (period or np.inf))[0]
    result["d1"]["run_frames_checked"] = len(check_frames)
    if len(check_frames) < needed:
        reasons.append(f"D1: {len(check_frames)} frames in the run, samples and drains "
                       f"need {needed}")
    if bad_size:
        reasons.append(f"D1: {len(bad_size)} frames without 3 pulses (first at frame "
                       f"{bad_size[0]})")
    if len(gaps):
        reasons.append(f"D1: {len(gaps)} gaps in the frames (first after frame {gaps[0]})")
    frame_end = np.array([end[f[-1]] for f in run_frames])
    checks = []
    for d in drains:
        n_lo, n_hi, verdict = _count_check(frame_end, d)
        checks.append({"t_anchor_us": d["t_anchor_us"], "first": d["first"],
                       "expected": d["first"] + d["count"], "n_lo": n_lo, "n_hi": n_hi,
                       "verdict": verdict, "slots": d["slots"]})
    first = checks[0]
    first_ok = (drains[0]["first"] == 0 and drains[0]["slots_agree"]
                and sum(d["first"] == 0 for d in drains) == 1)
    disagree = [c for c, d in zip(checks, drains) if not d["slots_agree"]]
    fm = {"first_drain": first, "first_drain_packets_ok": first_ok, "drains": len(checks),
          "match": sum(c["verdict"] == "match" for c in checks),
          "ambiguous": sum(c["verdict"] == "ambiguous" for c in checks),
          "mismatch": sum(c["verdict"] == "mismatch" for c in checks),
          "slots_disagree": len(disagree),
          "mismatches": [c for c in checks if c["verdict"] == "mismatch"],
          "ambiguous_drains": [c for c in checks if c["verdict"] == "ambiguous"],
          "disagreeing_drains": disagree[:50]}
    if not first_ok:
        reasons.append("first drain: the three slots do not share one FIRST_SAMPLE_INDEX "
                       "0, SAMPLE_COUNT and T_ANCHOR_US")
    if disagree:
        reasons.append(f"{len(disagree)} drains not in all three slots (missing evidence)")
    a1 = sa._a1(decode, session)
    result["a1"] = a1
    if not a1["passed"]:
        reasons.append("A1: lost packets, AFE FIFO overflow or decode errors")
    if fm["ambiguous"]:
        reasons.append(f"{fm['ambiguous']} drains ambiguous (a frame under 300 us from "
                       "T_ANCHOR_US)")
    complete = not reasons and clock["status"] == "ok"
    if fm["mismatch"]:
        fm["passed"] = False if complete else None
    else:
        fm["passed"] = True if complete else None
    result["frame_mapping"] = fm

    # Step 4: L_PPG per slot on the shared PPG axis.
    fit = sa._fit_at(timebase, PPG_SLOTS[0], chain)
    if fit is None or fit.get("nominal_rate") or fit.get("segment_problem"):
        reasons.append("PPG time axis not valid for the first chain")
        return finish()
    usable = [(q, f) for q, f in enumerate(run_frames[:k_max + 1]) if len(f) == 3]
    k = np.array([q for q, _ in usable], float)
    t_axis = np.asarray(si.timebase_at(fit, k), float)
    l_slot = {PPG_SLOTS[j]: t_axis + j * spacing
              - np.array([(start[f[j]] + end[f[j]]) / 2 for _, f in usable])
              for j in range(3)}
    result["l_ppg_us"] = {key: _stats(v) for key, v in l_slot.items()}
    green_l = l_slot[PPG_SLOTS[0]]
    result["jump_flags"] = _jumps(t_axis, green_l)
    result["pe_check"] = _pe_check(t_axis, green_l)

    # Step 5: offset per event.
    rows = []
    if clock["status"] == "ok" and len(t_axis):
        rows = _event_rows(series, timebase, stim, d0_centre, t_axis, green_l,
                           stabilization_s)
    used = [r for r in rows if r["offset_us"] is not None]
    result["offset_scope"] = "confirmatory" if fm["passed"] is True else "diagnostic"
    result["events_total"] = len(rows)
    result["events_used"] = len(used)
    result["ecg_rejections"] = _count(rows)
    result["l_ecg_us"] = _stats([r["l_ecg_us"] for r in rows])
    result["offset"] = sa.offset_summary([r["offset_us"] for r in used],
                                         [r["t_event_us"] for r in used])
    result["a9"] = {ECG: sa.phase_coverage([r["ecg_phase"] for r in used
                                            if r["ecg_phase"] is not None])}
    result["a2"] = sa._a2(timebase)
    result["a3"] = sa._a3(timebase, si.PAIR_MODEL)
    result["a10"] = sa.a10.check(packets)
    analysed = [e["t_us"] for e in stim if rows and e["t_us"] >= rows[0]["t_event_us"]]
    result["a6"] = sa._a6(used, analysed)
    marks = [e for e in events if e["code"] == BOUNDARY_CODE]
    result["a11"] = ({"status": "not_implemented"} if marks
                     else {"status": "not_an_a11_run"})
    if marks:
        reasons.append("A11 run: optical A11 is not implemented in this version")
    result["events"] = rows
    return finish()


def _event_rows(series, timebase, stim, d0_centre, t_axis, green_l, stabilization_s):
    """Per stimulus event after the warm-up: L_ECG from the D0 centre, the
    green L_PPG of the frames in its interval and the offset."""
    ecg = series[ECG]
    values = ecg_codes(ecg.value)[0].astype(float)
    te = np.array([e["t_us"] for e in stim], float)
    bounds = np.concatenate([[-np.inf], (te[1:] + te[:-1]) / 2, [np.inf]])
    lo_all = te[0] + stabilization_s * 1e6
    hi_all = t_axis[-1]
    rows = []
    for i, e in enumerate(stim):
        if e["t_us"] < lo_all:
            continue
        r = sa.event_response(ecg.t_us, values, ecg.chain, ecg.index, e["t_us"], "ecg",
                              (-(1 << 17), (1 << 17) - 1))
        near = sa._nearest(ecg.t_us, e["t_us"])
        fit = sa._fit_at(timebase, ECG, int(ecg.chain[near]))
        row = {"event_ordinal": e["event_ordinal"], "t_event_us": e["t_us"],
               "ecg_status": r["status"],
               "d0_centre_minus_te_us": float(d0_centre[i] - e["t_us"]),
               "ecg_phase": None if fit is None else float(sa._phase(e["t_us"], fit))}
        row["l_ecg_us"] = (r["center_us"] - float(d0_centre[i])
                           if r["status"] == "ok" else None)
        lo, hi = max(bounds[i], lo_all), min(bounds[i + 1], hi_all)
        inside = (t_axis >= lo) & ((t_axis < hi) | ((t_axis == hi_all) & (hi == hi_all)))
        row["n_frames"] = int(inside.sum())
        row["l_ppg_green_us"] = float(green_l[inside].mean()) if inside.any() else None
        row["offset_us"] = (row["l_ecg_us"] - row["l_ppg_green_us"]
                            if row["l_ecg_us"] is not None
                            and row["l_ppg_green_us"] is not None else None)
        rows.append(row)
    return rows


def _count(rows):
    out = {}
    for r in rows:
        out[r["ecg_status"]] = out.get(r["ecg_status"], 0) + 1
    return dict(sorted(out.items()))


def _jumps(t_axis, l_green):
    """10 s windows from the first frame whose mean L changes >= 2.5 ms from the
    previous window (a trigger for the per-drain check, not a verdict)."""
    if not len(t_axis):
        return []
    w = np.floor((t_axis - t_axis[0]) / (LIMITS["jump_window_s"] * 1e6)).astype(int)
    means = [float(l_green[w == i].mean()) if np.any(w == i) else None
             for i in range(w.max() + 1)]
    return [{"window": i, "change_us": means[i] - means[i - 1]}
            for i in range(1, len(means))
            if None not in (means[i], means[i - 1])
            and abs(means[i] - means[i - 1]) >= LIMITS["jump_us"]]


def _pe_check(t_axis, l_green):
    """Section 9 PE statistic, measured optically: the residual of the PPG axis
    against the emission centres is L minus its run median; per complete 30 s
    block its median; the largest |block median| must be <= 0.2 ms. Needs two
    complete blocks."""
    if not len(t_axis):
        return {"passed": None, "complete_blocks": 0}
    width = LIMITS["pe_block_s"] * 1e6
    b = np.floor((t_axis - t_axis[0]) / width).astype(int)
    complete = [i for i in np.unique(b) if t_axis[0] + (i + 1) * width <= t_axis[-1]]
    if len(complete) < 2:
        return {"passed": None, "complete_blocks": len(complete)}
    residual = l_green - np.median(l_green)
    medians = np.array([np.median(residual[b == i]) for i in complete])
    worst = float(np.max(np.abs(medians)))
    return {"complete_blocks": len(complete), "max_abs_block_median_us": worst,
            "passed": worst <= LIMITS["pe_block_us"]}


def _verdict(result):
    """Gates in the layout of ``sync_analysis._verdict``: A1, A2, A3, A9 (ECG),
    A10, the frame mapping and A4 (scored only on a passed mapping, A3 and A9),
    A6 and A11 when the run is one of those. A not evaluable measurement leaves
    every gate it touches open (None)."""
    if "frame_mapping" not in result or "offset" not in result:
        return {"gates": {}, "failed": [], "not_evaluable": ["measurement"],
                "run_passed": False, "a8": "not_evaluable", "needs_other_runs": ["a5"]}
    fm = result["frame_mapping"]["passed"]
    a9 = result["a9"][ECG]["passed"]
    a3 = result["a3"]["passed"]
    gates = {"a1": result["a1"]["passed"], "a2": result["a2"]["passed"], "a3": a3,
             "a9": a9, "a10": result["a10"]["passed"], "frame_mapping": fm}
    half = result["offset"].get("a4_half_ci_us")
    base_ok = fm is True and a3 is True and a9 is True and result["status"] == "evaluable"
    gates["a4"] = None if half is None or not base_ok else half <= LIMITS["a4_half_ci_us"]
    if result["a6"]["status"] in ("evaluated", "not_evaluable"):
        gates["a6"] = result["a6"].get("passed") if base_ok else None
    if result["a11"]["status"] != "not_an_a11_run":
        gates["a11"] = None
    failed = [k for k, v in gates.items() if v is False]
    open_ = [k for k, v in gates.items() if v is None]
    return {"gates": gates, "failed": failed, "not_evaluable": open_,
            "run_passed": not failed and not open_, "a8": "not_evaluable",
            "needs_other_runs": ["a5"] + ([] if "a6" in gates else ["a6"])}


def _relative_mapping(timebase, chain, frames, start, end, spacing, drains):
    """Diagnostic for a capture that misses the boot (probe runs). For every
    drain inside the capture, ``c = FIRST_SAMPLE_INDEX + SAMPLE_COUNT - n``, with
    n the three-pulse frames of the capture completed by ``T_ANCHOR_US`` (no
    ambiguity margin). One value of c for all drains means the counts move with
    the light; L per slot is then computed with k = q + c. The absolute mapping
    is not checked (no first frame), so this is never a criterion."""
    full = [f for f in frames if len(f) == 3]
    fit = sa._fit_at(timebase, PPG_SLOTS[0], chain)
    if fit is None or not full:
        return None
    frame_end = np.array([end[f[-1]] for f in full])
    cs = []
    for d in drains:
        n = int(np.searchsorted(frame_end, d["t_anchor_us"], side="right"))
        if 0 < n < len(full):
            cs.append(d["first"] + d["count"] - n)
    if not cs:
        return None
    values, counts = np.unique(cs, return_counts=True)
    c = int(values[np.argmax(counts)])
    out = {"note": "relative frame count per drain; the absolute mapping is not "
                   "checked, so this is not a criterion",
           "drains_in_capture": len(cs),
           "count_offsets": {int(v): int(n) for v, n in zip(values, counts)}}
    k = np.arange(len(full)) + c
    t_axis = np.asarray(si.timebase_at(fit, k), float)
    for j, key in enumerate(PPG_SLOTS):
        centre = np.array([(start[f[j]] + end[f[j]]) / 2 for f in full])
        out[key] = _stats(t_axis + j * spacing - centre)
    return out
