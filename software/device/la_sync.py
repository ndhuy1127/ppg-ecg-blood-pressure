"""ECG-PPG offset with an external optical reference (la-sync-v2).

Implements hardware/test_reports/sync_10min_test_plan.md section 11.9 (approved
2026-12-04): a logic analyzer records GPIO6 (D0, the common stimulus that also
drives the ECG input) and a phototransistor at the MAX30101 window (D1, low
while an LED of the sensor shines). Steps of the plan:

1. clock mapping: the rising D0 edges are paired one-to-one, in order, with the
   ``0xC1`` code 3 events of the session; ``T_e = f(t_LA)``, a continuous
   piecewise-linear least-squares fit with knots every ``clock_knot_s`` of
   ``T_e`` from the first paired event (placed on t_LA by interpolation between
   the pairs; a last knot under half a spacing before the last event is
   dropped, so the final segment spans 0.5-1.5 spacings and a run up to 1.5
   spacings is one line; the end segments extrapolate); every pair kept, residuals within
   ``clock_residual_us`` and consecutive gaps ``dT_e - df(t_LA)`` within
   ``clock_gap_us``, and no unpaired D0 edge from 1.5 s before the first event
   to 0.5 s after the last (edges of an earlier boot lie further out: the
   stimulus starts 2 s after a boot); otherwise the run is not evaluable.
   Pairs over 20 us are listed in ``clock.excursions``. Changed 2026-12-06
   (la-sync-v2) from one line with 20 us limits: on the 120 min recorder trial
   the clock rate drifted 0.2 ppm, mostly while the board warmed up (one line:
   190 us), and lone events were 15-26 us late;
2. emission centres: midpoint of the falling (light on) and rising (light off)
   D1 edges of each pulse, after the D1 glitch filter (decided 2026-12-06: a
   dark gap under ``glitch_us`` between two light pulses is closed, then a light
   pulse under ``glitch_us`` is dropped; counts in ``d1.glitches``); pulses are grouped into frames by the slot spacing,
   the slot is the position in the frame; the slot colours of ``0xD2`` must be
   green, red, IR (the two-colour fallback of the plan is not implemented);
3. frame-to-sample mapping: the first frame of the run is the first after the
   last LED-off interval (>= 20 ms without light) before the first FIFO drain.
   Every drain (one ``FIRST_SAMPLE_INDEX``, ``SAMPLE_COUNT``, ``T_ANCHOR_US`` in
   all three slots) must see exactly ``FIRST_SAMPLE_INDEX + SAMPLE_COUNT``
   completed frames; the first drain must start at index 0. A new PPG chain
   (status bit 5) continues the count only with evidence of a reconfiguration:
   an LED-off interval after the last drain of the chain before and a new first
   frame before its own first drain; then frame q of the chain is sample
   ``k0 + q`` (k0: ``FIRST_SAMPLE_INDEX`` of its first drain). Without that
   evidence the run is not evaluable. A frame whose end (light-on edge of its
   last pulse plus ``LED_PW``, decided 2026-12-05) is under 300 us from the
   anchor is ambiguous: an ambiguous drain is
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
it): A1, A2, A3, A9 (ECG only, plan 11.9), A10, the frame mapping, A4, A6 on
a 120 min run and A11 on an A11 run (plan 11.7: each block refitted on its own
anchors, see ``_a11``). Not in this version: the two-colour fallback. Code and
tests corrected 2026-12-05 after the first 10 s diagnostic capture (L_PPG seen
as a diagnostic; no offset or blood pressure seen); A11 and the chain
continuation added the same day. Pure functions apart from ``read_vcd``;
SYNTHETIC tests only verify code.
"""

import re

import numpy as np

from software.device import session_ingest as si
from software.device import sync_analysis as sa
from software.device.features import ecg_codes
from software.device.max30101 import LED_PW_US, SLOT_SPACING_US

VERSION = "la-sync-v2"
ECG, PPG_SLOTS = sa.ECG, sa.PPG_SLOTS
STIM_CODE, BOUNDARY_CODE = sa.STIM_CODE, sa.BOUNDARY_CODE
COLOURS = ("green", "red", "ir")
LIMITS = {
    "clock_residual_us": 50.0,     # step 1, quality of the measurement (2026-12-06)
    "clock_gap_us": 30.0,          # step 1, consecutive gaps after the map (2026-12-06)
    "clock_knot_s": 300.0,         # step 1, spline knot spacing on T_e (2026-12-06)
    "clock_report_us": 20.0,       # step 1, pairs listed in clock.excursions
    "unpaired_before_us": 1.5e6,   # step 1, no stray D0 edge this close to the run
    "unpaired_after_us": 0.5e6,
    "ambiguity_us": 300.0,         # step 3, locked before any measurement
    "glitch_us": 20.0,             # step 2, D1 glitch filter (shortest LED_PW 69 us)
    "led_off_gap_us": 20_000.0,    # an interval without light before the first frame
    "jump_us": 2500.0,             # step 3, window flag
    "jump_window_s": 10.0,
    "pe_block_s": 30.0,            # replaces the PE run of section 9
    "pe_block_us": 200.0,
    "a4_half_ci_us": sa.LIMITS["a4_half_ci_us"],
}
# Candidate alignments before the full fit: the clock ratio is estimated on the
# first gaps of the candidate itself, so only gross misfits are dropped here;
# the decision is the full fit with the step 1 limits. Bound (2026-12-06): on
# an alignment that passes step 1, the first 8 gaps lie on one segment of slope
# b with errors g_i = ds_i - b dl_i, |g_i| <= G (30 us), and sum g_i is the
# difference of two residuals, |sum g| <= 2 R (100 us); the prefilter error
# dl_i sum(g) / sum(dl) - g_i is then at most G + 2 R / 8 = 42.5 us for gaps of
# equal length (stimulus gaps are 1 s within a few ms), under the 60 us here,
# so the prefilter drops no eligible alignment.
PREFILTER_GAPS, PREFILTER_US, MAX_RATE_ERROR = 8, 60.0, 0.01
ECG_CLIP = (-(1 << 17), (1 << 17) - 1)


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


def deglitch(start, end, min_us):
    """D1 glitch filter (step 2, decided 2026-12-06). ``start``/``end``: light
    pulses in time order. A dark gap shorter than ``min_us`` between two pulses is
    closed (one pulse, from the first light-on to the last light-off edge), then
    a pulse shorter than ``min_us`` is dropped. The 3DU output rises slowly
    through the logic threshold after a pulse, so noise can cross it twice and
    add a light pulse of about 1 us (seen 2026-12-06 at 47 kOhm); real pulses are
    at least 69 us (LED_PW code 0) with at least 358 us of darkness between
    slots. A merged pulse made only of raw pulses shorter than ``min_us`` (chatter
    that adds up to ``min_us`` or more) is dropped too, and its light-on time is
    listed in ``chatter_at``: ``analyze`` makes the run not evaluable if one lies
    from ``led_off_gap_us`` before the first frame of the run (step 3, after the
    LED-off interval; not the first pulse group of the capture, fixed 2026-12-06)
    to the end of the last frame used by the checks (the later of the last
    checked frame and the last drain anchor plus ``ambiguity_us``)
    (it could hide a missing slot or cut the darkness before the first frame;
    seen 2026-12-06 only on the floating D1 of an unpowered board). Returns
    ``(start, end, {"gaps_closed": n, "pulses_dropped": m, "chatter_at": [...]})``
    (``pulses_dropped`` includes the chatter)."""
    start, end = np.asarray(start, float), np.asarray(end, float)
    if len(start) == 0:
        return start, end, {"gaps_closed": 0, "pulses_dropped": 0, "chatter_at": []}
    short_gap = (start[1:] - end[:-1]) < min_us
    keep_start = np.r_[True, ~short_gap]
    keep_end = np.r_[~short_gap, True]
    # Merged pulse of each raw pulse, and whether any raw part reaches min_us.
    group = np.cumsum(keep_start) - 1
    solid = np.zeros(int(group[-1]) + 1, bool)
    np.logical_or.at(solid, group, (end - start) >= min_us)
    start, end = start[keep_start], end[keep_end]
    wide = (end - start) >= min_us
    keep = wide & solid
    return start[keep], end[keep], {"gaps_closed": int(short_gap.sum()),
                                    "pulses_dropped": int((~keep).sum()),
                                    "chatter_at": start[wide & ~solid].tolist()}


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


def clock_eval(model, t_la):
    """MCU time of LA times on the piecewise-linear map ``model`` (its
    ``knots_la_us`` and ``knots_mcu_us``); the end segments extrapolate."""
    xk = np.asarray(model["knots_la_us"], float)
    yk = np.asarray(model["knots_mcu_us"], float)
    t = np.asarray(t_la, float)
    slope = np.diff(yk) / np.diff(xk)
    i = np.clip(np.searchsorted(xk, t, side="right") - 1, 0, len(slope) - 1)
    return yk[i] + slope[i] * (t - xk[i])


def clock_fit(x, y):
    """Continuous piecewise-linear least squares of ``y`` (MCU) on ``x`` (LA),
    knots every ``clock_knot_s`` of ``y`` from ``y[0]`` (placed on ``x`` by
    interpolation between the pairs); a last knot under half a spacing before
    ``y[-1]`` is dropped, so a short final segment cannot absorb the last
    events. Returns the model: knots on both clocks, from ``x[0]`` to
    ``x[-1]``."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    step = LIMITS["clock_knot_s"] * 1e6
    ky = np.arange(y[0] + step, y[-1], step)
    if len(ky) and y[-1] - ky[-1] < step / 2:
        ky = ky[:-1]
    kx = np.interp(ky, y, x)
    xk = np.r_[x[0], kx, x[-1]]

    def basis(t):  # seconds from x[0]: conditioned columns
        s = (t - x[0]) * 1e-6
        return np.column_stack([np.ones_like(s), s]
                               + [np.maximum(s - (k - x[0]) * 1e-6, 0.0) for k in kx])
    coef, *_ = np.linalg.lstsq(basis(x), y - y[0], rcond=None)
    yk = basis(xk) @ coef + y[0]
    return {"knots_la_us": xk.tolist(), "knots_mcu_us": yk.tolist()}


def _accept(x, y):
    model = clock_fit(x, y)
    mapped = clock_eval(model, x)
    residual = y - mapped
    gaps = np.diff(y) - np.diff(mapped)
    ok = (np.max(np.abs(residual)) <= LIMITS["clock_residual_us"]
          and np.max(np.abs(gaps)) <= LIMITS["clock_gap_us"])
    return ok, model, residual, gaps


def map_clock(d0_rise_us, event_us):
    """One-to-one ordered pairing of D0 rising edges with the code 3 events.

    ``status`` "ok"; "partial" (every edge of a short capture paired to a
    contiguous part of the events: diagnostics only); or why it failed. When
    paired: the map (``knots_la_us``, ``knots_mcu_us``: evaluate with
    ``clock_eval``), slopes per segment, ``b_mean`` (with ``a``, ``b`` and exact
    strings when the map is one line), the residual per pair, the pairs over
    ``clock_report_us`` (residual or gap to the pair before), ``first_edge``
    and ``first_event``."""
    rise = np.asarray(d0_rise_us, float)
    ev = np.asarray(event_us, float)
    if len(ev) < 3 or len(rise) < 3:
        return {"status": "too_few_pulses", "n_events": int(len(ev)),
                "n_edges": int(len(rise))}
    found = []
    for s in _candidates(rise, ev):
        ok, model, residual, gaps = _accept(rise[s:s + len(ev)], ev)
        if ok:
            found.append((s, 0, model, residual, gaps))
    partial = False
    if not found:
        for s in _candidates(ev, rise):
            ok, model, residual, gaps = _accept(rise, ev[s:s + len(rise)])
            if ok:
                found.append((0, s, model, residual, gaps))
                partial = True
    if not found:
        return {"status": "no_alignment", "n_edges": int(len(rise)),
                "n_events": int(len(ev))}
    if len(found) > 1:
        return {"status": "alignment_not_unique", "n_candidates": len(found)}
    s, e0, model, residual, gaps = found[0]
    n = len(residual)
    xk, yk = np.array(model["knots_la_us"]), np.array(model["knots_mcu_us"])
    slopes = np.diff(yk) / np.diff(xk)
    b_mean = float((yk[-1] - yk[0]) / (xk[-1] - xk[0]))
    te = ev[e0:e0 + n]
    report = LIMITS["clock_report_us"]
    big = np.abs(residual) > report
    big[1:] |= np.abs(gaps) > report
    out = {"status": "partial" if partial else "ok", **model,
           "n_segments": int(len(slopes)), "segment_mcu_per_la_ppm": ((slopes - 1) * 1e6).tolist(),
           "b_mean": b_mean,
           "mcu_per_la_ppm": (b_mean - 1) * 1e6, "la_rate_vs_mcu_ppm": (1 / b_mean - 1) * 1e6,
           "first_edge": int(s), "first_event": int(e0), "n_paired": int(n),
           "residual_max_us": float(np.max(np.abs(residual))),
           "residual_sd_us": float(np.std(residual, ddof=1)) if n > 2 else None,
           "gap_max_us": float(np.max(np.abs(gaps))) if len(gaps) else 0.0,
           "excursions": [{"t_event_us": float(te[i]), "residual_us": float(residual[i]),
                           "gap_us": float(gaps[i - 1]) if i else None}
                          for i in np.flatnonzero(big)],
           "residuals": [[float(t), float(r)] for t, r in zip(te, residual)]}
    if len(slopes) == 1:
        b = float(slopes[0])
        a = float(yk[0] - b * xk[0])
        out.update(a=a, b=b, a_exact=repr(a), b_exact=repr(b))
    if not partial:
        mapped = clock_eval(out, rise)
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


def session_frames(start, end, frames, first_drain_us, capture_start_us, dark_at_start,
                   after_us=None):
    """Index (into ``frames``) of the first frame of a chain: the first frame
    after the last LED-off interval (>= ``led_off_gap_us`` without a pulse; the
    capture start counts only when D1 was dark there) that begins before the
    chain's first drain. For a later chain the darkness counts only from
    ``after_us`` (the last drain of the chain before): at least
    ``led_off_gap_us`` without light after that drain. None when there is no
    such interval."""
    gap = LIMITS["led_off_gap_us"]
    first = None
    previous_end = capture_start_us if dark_at_start else None
    for i, members in enumerate(frames):
        s = start[members[0]]
        if s >= first_drain_us:
            break
        if previous_end is not None and s - (
                previous_end if after_us is None else max(previous_end, after_us)) >= gap:
            first = i
        previous_end = end[members[-1]]
    return first


# ---------------------------------------------------------------- step 3: drains

def _drains(packets, sid, version, chain, accepted_only=True):
    """FIFO drains of one PPG chain: one per distinct (index, count, anchor) in
    any slot, with the slots that carry it (a drain must be in all three).
    ``accepted_only`` False also takes packets with an unreliable anchor (to
    find the identity of a chain's first drain, not to check it)."""
    seen = {}
    for p in packets:
        if ((p["session_id"], p["version"]) != (sid, version) or p["chain_id"] != chain
                or p["channel_id"] not in PPG_SLOTS
                or (p["disposition"] != "accepted" if accepted_only
                    else not str(p["disposition"]).startswith("accepted"))):
            continue
        key = (p["sample_index_ext"], p["sample_count"], p["t_anchor_us"])
        seen.setdefault(key, set()).add(p["channel_id"])
    return [{"first": k[0], "count": k[1], "t_anchor_us": float(k[2]),
             "slots": sorted(v), "slots_agree": len(v) == 3}
            for k, v in sorted(seen.items())]


def _frame_end(frames, start, led_pw):
    """End of each frame for the drain count and the ambiguity check: light-on
    edge of its last pulse plus the LED pulse width ``LED_PW`` (decided
    2026-12-05: the light-off edge of the phototransistor is late by an amount
    that grows with the pull-up; the light-on edge is fast)."""
    return np.array([start[f[-1]] + led_pw for f in frames], float)


def _count_check(frame_end, drain, base=0):
    """(n_lo, n_hi, verdict) of one drain: frames of the chain completed by
    anchor - 300 us (inclusive) and before anchor + 300 us; a frame ending under
    300 us from the anchor makes them differ. Expected count
    ``FIRST_SAMPLE_INDEX + SAMPLE_COUNT - base`` (base: index of the chain's
    first frame). "match", "ambiguous" or "mismatch"."""
    margin = LIMITS["ambiguity_us"]
    t = drain["t_anchor_us"]
    n_lo = int(np.searchsorted(frame_end, t - margin, side="right"))
    n_hi = int(np.searchsorted(frame_end, t + margin, side="left"))
    expected = drain["first"] + drain["count"] - base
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
            d0="D0", d1="D1", timebase_model=si.PAIR_MODEL):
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
    if timebase_model not in si.PAIR_MODELS:
        raise LaSyncError(f"timebase_model must be one of {si.PAIR_MODELS}")
    series, timebase, ingest_flags = si.session_series(recording, session_index,
                                                       timebase_model)
    for key in (ECG, *PPG_SLOTS):
        if key not in series:
            raise LaSyncError(f"No {key} samples in the session")
        if series[key].latency_applied:
            raise LaSyncError(f"{key}: latency_l_us is set; the sync run measures L")
    spacing = series[PPG_SLOTS[1]].slot_offset_us
    if spacing is None:
        raise LaSyncError("PPG slot spacing unknown (no 0xD2 LED_PW)")
    led_pw = {SLOT_SPACING_US[c]: LED_PW_US[c] for c in SLOT_SPACING_US}[spacing]
    events = si.session_events(recording, session_index)
    stim = [e for e in events if e["code"] == STIM_CODE]
    channels = capture["channels"]
    for name in (d0, d1):
        if name not in channels:
            raise LaSyncError(f"Channel {name} not in the capture")
    result = {"method": VERSION, "limits": LIMITS, "session_id": sid,
              "timebase_model": timebase_model, "slot_spacing_us": spacing,
              "led_pw_us": led_pw,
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
        return clock_eval(clock, t_la)

    paired = slice(clock["first_edge"], clock["first_edge"] + clock["n_paired"])
    paired_stim = stim[clock["first_event"]:clock["first_event"] + clock["n_paired"]]
    d0_centre = (to_mcu(d0_rise[paired]) + to_mcu(d0_fall[paired])) / 2
    te_paired = np.array([e["t_us"] for e in paired_stim], float)
    result["d0"] = {"width_us": _stats(to_mcu(d0_fall[paired]) - to_mcu(d0_rise[paired])),
                    "centre_minus_te_plus_half_width_us": _stats(
                        d0_centre - (te_paired + sa.WIDTH_US / 2))}

    # Step 2: optical pulses and frames.
    d1_times, d1_levels = channels[d1]
    l_start, l_end = pulses(d1_times, d1_levels, active=0)
    raw_pulses = len(l_start)
    l_start, l_end, glitches = deglitch(l_start, l_end, LIMITS["glitch_us"])
    start, end = to_mcu(l_start), to_mcu(l_end)
    frames = group_frames(start, spacing)
    chatter = to_mcu(glitches.pop("chatter_at"))
    glitches["chatter_us"] = chatter.tolist()
    result["d1"] = {"pulses": int(len(start)), "frames": len(frames),
                    "glitches": {"raw_pulses": int(raw_pulses), **glitches}}
    if not frames:
        reasons.append("D1: no light pulse")
        return finish()

    # Step 3: frame-to-sample mapping, chain by chain (a new chain, status bit 5,
    # continues the count only after an LED-off interval and a new first frame).
    green = series[PPG_SLOTS[0]]
    # Every chain with a PPG sample or packet must be checked; its first drain is
    # identified on all decoded packets (an unreliable anchor included), and
    # checked on the packets with an accepted anchor only.
    required = {int(c) for key in PPG_SLOTS for c in np.unique(series[key].chain)}
    required |= {int(p["chain_id"]) for p in packets
                 if p["channel_id"] in PPG_SLOTS and p["chain_id"] is not None}
    identity = {c: _drains(packets, sid, version, c, accepted_only=False) for c in required}
    identity = {c: d for c, d in identity.items() if d}
    if not identity:
        raise LaSyncError("No PPG drain in the session")
    chain_drains = {c: _drains(packets, sid, version, c) for c in identity}
    order = sorted(identity, key=lambda c: identity[c][0]["t_anchor_us"])
    for c in sorted(required - set(identity)):
        reasons.append(f"PPG chain {c}: samples without a decoded drain (missing evidence)")
    all_drains = [d for c in order for d in chain_drains[c]]
    period = (float(np.median(np.diff([start[f[0]] for f in frames])))
              if len(frames) > 1 else None)
    result["d1"]["frame_period_us"] = period
    sizes = np.array([len(f) for f in frames])
    result["d1"]["pulses_per_frame"] = {int(n): int(c) for n, c in
                                        zip(*np.unique(sizes, return_counts=True))}
    full = [f for f in frames if len(f) == 3]
    for name, full_end in (
            ("anchor_minus_last_frame_end_us", _frame_end(full, start, led_pw)),
            ("anchor_minus_last_light_off_us", np.array([end[f[-1]] for f in full]))):
        since = []
        for d in all_drains:
            i = int(np.searchsorted(full_end, d["t_anchor_us"], side="right")) - 1
            if i >= 0 and d["t_anchor_us"] - full_end[i] < (period or np.inf):
                since.append(d["t_anchor_us"] - full_end[i])
        result["d1"][name] = _stats(since)
    capture_start, dark = float(to_mcu(0.0)), int(d1_levels[0]) == 1
    a1 = sa._a1(decode, session)
    result["a1"] = a1
    chain_out, checks, usable = [], [], []   # usable: (k, chain, frame members)
    # Pass 1: the first frame of every chain (a later chain after darkness that
    # follows the last drain of the chain before).
    firsts, after = [], None
    for pos, c in enumerate(order):
        ff = session_frames(start, end, frames, identity[c][0]["t_anchor_us"],
                            capture_start, dark, after)
        if ff is None and pos == 0:
            reasons.append("D1: no LED-off interval before the first drain (capture must "
                           "start before the reset)")
            result["d1"].update(_pulse_stats(frames, start, end, spacing))
            if clock["status"] == "partial":
                result["diagnostic"] = _relative_mapping(timebase, c, frames, start, end,
                                                         spacing, led_pw, chain_drains[c])
            return finish()
        if ff is None:
            reasons.append(f"PPG chain {c} (bit 5): no LED-off interval of "
                           f"{LIMITS['led_off_gap_us'] / 1e3:g} ms after the last drain of "
                           "the chain before and new first frame before its first drain, so "
                           "no evidence of a reconfiguration; the rest of the run is not "
                           "evaluable")
            break
        firsts.append(ff)
        after = identity[c][-1]["t_anchor_us"]
    # Pass 2: each chain on its own frames (up to the next chain's first frame).
    checked, last_end = 0, -np.inf
    for pos, first_frame in enumerate(firsts):
        c = order[pos]
        dr = chain_drains[c]
        base = identity[c][0]["first"]
        label = "" if pos == 0 else f" (chain {c})"
        if not dr:
            reasons.append(f"PPG chain {c}: no drain with a reliable anchor (missing "
                           "evidence)")
            continue
        run = frames[first_frame:firsts[pos + 1] if pos + 1 < len(firsts) else None]
        if pos == 0:
            result["d1"].update(_pulse_stats(run, start, end, spacing))
        k_max = int(green.index[green.chain == c].max()) if np.any(green.chain == c)             else dr[-1]["first"] + dr[-1]["count"] - 1
        needed = max(dr[-1]["first"] + dr[-1]["count"], k_max + 1) - base
        check = run[:needed]
        checked += len(check)
        if check:
            last_end = max(last_end, float(end[check[-1][-1]]))
        # The drain check counts frames up to each anchor (plus the ambiguity
        # band), possibly beyond run[:needed].
        last_end = max(last_end, float(dr[-1]["t_anchor_us"]) + LIMITS["ambiguity_us"])
        bad_size = [i for i, f in enumerate(check) if len(f) != 3]
        f_start = np.array([start[f[0]] for f in check])
        gaps = np.nonzero(np.diff(f_start) > 1.5 * (period or np.inf))[0]
        if len(check) < needed:
            reasons.append(f"D1: {len(check)} frames in the chain, samples and drains need "
                           f"{needed}{label}")
        if bad_size:
            reasons.append(f"D1: {len(bad_size)} frames without 3 pulses (first at frame "
                           f"{bad_size[0]}){label}")
        if len(gaps):
            reasons.append(f"D1: {len(gaps)} gaps in the frames (first after frame "
                           f"{gaps[0]}){label}")
        frame_end = _frame_end(run, start, led_pw)
        mine = []
        for d in dr:
            n_lo, n_hi, verdict = _count_check(frame_end, d, base)
            mine.append({"chain": c, "t_anchor_us": d["t_anchor_us"], "first": d["first"],
                         "expected": d["first"] + d["count"] - base, "n_lo": n_lo,
                         "n_hi": n_hi, "verdict": verdict, "slots": d["slots"],
                         "slots_agree": d["slots_agree"]})
        head = identity[c][0]
        first_ok = ((dr[0]["first"], dr[0]["count"], dr[0]["t_anchor_us"])
                    == (head["first"], head["count"], head["t_anchor_us"])
                    and dr[0]["slots_agree"]
                    and (pos > 0 or (base == 0 and sum(d["first"] == 0 for d in dr) == 1)))
        if not first_ok:
            reasons.append(
                "first drain: the three slots do not share one FIRST_SAMPLE_INDEX 0, "
                "SAMPLE_COUNT and T_ANCHOR_US with an accepted anchor" if pos == 0 else
                f"first drain of chain {c}: not in all three slots with an accepted anchor")
        chain_out.append({"chain": c, "base_index": base, "first_frame": first_frame,
                          "first_drain": mine[0], "first_drain_packets_ok": first_ok,
                          "drains": len(mine),
                          "match": sum(m["verdict"] == "match" for m in mine),
                          "ambiguous": sum(m["verdict"] == "ambiguous" for m in mine),
                          "mismatch": sum(m["verdict"] == "mismatch" for m in mine)})
        checks += mine
        usable += [(base + q, c, f) for q, f in enumerate(run[:k_max + 1 - base])
                   if len(f) == 3]
    result["d1"]["run_frames_checked"] = checked
    # Chatter from led_off_gap_us before the run's first frame to the end of the
    # last frame used by the checks (fixed 2026-12-06: the window began at the first pulse
    # group of the capture, which on a long cold start is noise of the floating
    # D1 of the unpowered board, minutes before the run).
    if firsts:
        lo = start[frames[firsts[0]][0]] - LIMITS["led_off_gap_us"]
        hi = last_end if np.isfinite(last_end) else end[frames[-1][-1]]
        near = int(np.sum((chatter >= lo) & (chatter <= hi)))
        result["d1"]["glitches"]["chatter_near_frames"] = near
        if near:
            reasons.append(f"D1: {near} chatter pulses (made only of pulses under "
                           f"{LIMITS['glitch_us']:g} us) between {LIMITS['led_off_gap_us'] / 1e3:g} ms "
                           "before the first frame of the run and the end of the last frame "
                           "used by the checks")
    disagree = [m for m in checks if not m["slots_agree"]]
    if not chain_out:
        return finish()
    fm = {"first_drain": chain_out[0]["first_drain"],
          "first_drain_packets_ok": chain_out[0]["first_drain_packets_ok"],
          "chains": chain_out, "drains": len(checks),
          "match": sum(m["verdict"] == "match" for m in checks),
          "ambiguous": sum(m["verdict"] == "ambiguous" for m in checks),
          "mismatch": sum(m["verdict"] == "mismatch" for m in checks),
          "slots_disagree": len(disagree),
          "mismatches": [m for m in checks if m["verdict"] == "mismatch"],
          "ambiguous_drains": [m for m in checks if m["verdict"] == "ambiguous"],
          "disagreeing_drains": disagree[:50]}
    if disagree:
        reasons.append(f"{len(disagree)} drains not in all three slots (missing evidence)")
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

    # Step 4: L_PPG per slot on the shared PPG axis of each chain.
    k = np.array([u[0] for u in usable], float)
    f_chain = np.array([u[1] for u in usable], int)
    t_axis = np.full(len(usable), np.nan)
    for c in np.unique(f_chain):
        fit = sa._fit_at(timebase, PPG_SLOTS[0], int(c))
        if fit is None or fit.get("nominal_rate") or fit.get("segment_problem"):
            reasons.append(f"PPG time axis not valid for chain {int(c)}")
            return finish()
        mask = f_chain == c
        t_axis[mask] = si.timebase_at(fit, k[mask])
    centre = {key: np.array([(start[u[2][j]] + end[u[2][j]]) / 2 for u in usable])
              for j, key in enumerate(PPG_SLOTS)}
    l_slot = {key: t_axis + j * spacing - centre[key] for j, key in enumerate(PPG_SLOTS)}
    result["l_ppg_us"] = {key: _stats(v) for key, v in l_slot.items()}
    green_l = l_slot[PPG_SLOTS[0]]
    result["jump_flags"] = _jumps(t_axis, green_l, f_chain)
    result["pe_check"] = _pe_check(t_axis, green_l, f_chain)

    # Step 5: offset per event.
    rows = []
    if clock["status"] == "ok" and len(t_axis):
        rows = _event_rows(series, timebase, stim, d0_centre, t_axis, green_l, f_chain,
                           stabilization_s)
    used = [r for r in rows if r["offset_us"] is not None]
    result["offset_scope"] = "confirmatory" if fm["passed"] is True else "diagnostic"
    result["events_total"] = len(rows)
    result["events_used"] = len(used)
    result["ecg_rejections"] = _count(rows)
    result["l_ecg_us"] = _stats([r["l_ecg_us"] for r in rows])
    result["offset"] = sa.offset_summary([r["offset_us"] for r in used],
                                         [r["t_event_us"] for r in used])
    # Report only (plan section 9, amended 2026-12-06): minute means beside A6.
    result["offset_by_minute_us"] = sa._by_minute(used)
    result["a9"] = {ECG: sa.phase_coverage([r["ecg_phase"] for r in used
                                            if r["ecg_phase"] is not None])}
    result["a2"] = sa._a2(timebase)
    result["a3"] = sa._a3(timebase, timebase_model)
    result["a10"] = sa.a10.check(packets)
    # A6 blocks are measured from the first code 3 event of the session (all
    # events, amended 2026-12-06), the same origin as the interval cuts.
    result["a6"] = sa._a6(used, [e["t_us"] for e in stim])
    frames_info = {"k": k, "chain": f_chain, "centre_green": centre[PPG_SLOTS[0]]}
    result["a11"] = _a11(events, stim, rows, d0_centre, packets, series, frames_info,
                         timebase, timebase_model)
    result["events"] = rows
    return finish()


def _chain_spans(t_axis, f_chain):
    return {int(c): (float(t_axis[f_chain == c].min()), float(t_axis[f_chain == c].max()))
            for c in np.unique(f_chain)}


def _chain_of(t, spans):
    """The PPG chain whose frames span ``t``; before the first or after the last
    chain, that chain; None for an event between two chains (in a restart gap:
    no PPG frames for it). An event's interval is cut at the chain boundaries
    (plan 11.9 step 5)."""
    for c, (lo, hi) in spans.items():
        if lo <= t <= hi:
            return c
    first = min(spans, key=lambda c: spans[c][0])
    last = max(spans, key=lambda c: spans[c][1])
    if t < spans[first][0]:
        return first
    if t > spans[last][1]:
        return last
    return None


def _green_in(t_axis, green_l, f_chain, chain, lo, hi, last):
    """Green L of the frames of ``chain`` in [lo, hi); the last frame of the
    analysis (``last``) belongs to the interval that ends there. No chain
    (event in a restart gap): no frame."""
    if chain is None:
        return 0, None
    inside = (f_chain == chain) & (t_axis >= lo) & (
        (t_axis < hi) | ((t_axis == last) & (hi >= last)))
    return int(inside.sum()), (float(green_l[inside].mean()) if inside.any() else None)


def _event_rows(series, timebase, stim, d0_centre, t_axis, green_l, f_chain,
                stabilization_s):
    """Per stimulus event after the warm-up: L_ECG from the D0 centre, the
    green L_PPG of the frames in its interval (midpoints between all code 3
    events, cut at the ends of the analysis, at the PPG chain boundaries and at
    the A6 blocks, from ``sa.a6_origin`` of all code 3 events) and the
    offset."""
    ecg = series[ECG]
    values = ecg_codes(ecg.value)[0].astype(float)
    te = np.array([e["t_us"] for e in stim], float)
    bounds = np.concatenate([[-np.inf], (te[1:] + te[:-1]) / 2, [np.inf]])
    lo_all = te[0] + stabilization_s * 1e6
    hi_all = float(np.max(t_axis))
    spans = _chain_spans(t_axis, f_chain)
    analysed = te[te >= lo_all]
    a6_start, a6_width = sa.a6_origin(te), sa.A6_BLOCK_S * 1e6
    rows = []
    for i, e in enumerate(stim):
        if e["t_us"] < lo_all:
            continue
        r = sa.event_response(ecg.t_us, values, ecg.chain, ecg.index, e["t_us"], "ecg",
                              ECG_CLIP)
        near = sa._nearest(ecg.t_us, e["t_us"])
        fit = sa._fit_at(timebase, ECG, int(ecg.chain[near]))
        chain = _chain_of(e["t_us"], spans)
        row = {"event_ordinal": e["event_ordinal"], "t_event_us": e["t_us"],
               "ecg_status": r["status"], "ppg_chain": chain,
               "d0_centre_minus_te_us": float(d0_centre[i] - e["t_us"]),
               "ecg_phase": None if fit is None else float(sa._phase(e["t_us"], fit))}
        row["l_ecg_us"] = (r["center_us"] - float(d0_centre[i])
                           if r["status"] == "ok" else None)
        block = a6_start + np.floor((e["t_us"] - a6_start) / a6_width) * a6_width
        lo = max(bounds[i], lo_all, block)
        hi = min(bounds[i + 1], hi_all, block + a6_width)
        row["n_frames"], row["l_ppg_green_us"] = _green_in(t_axis, green_l, f_chain, chain,
                                                           lo, hi, hi_all)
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


def _jumps(t_axis, l_green, f_chain):
    """10 s windows from the first frame of each chain whose mean L changes
    >= 2.5 ms from the previous window (a trigger for the per-drain check, not
    a verdict)."""
    out = []
    for c in np.unique(f_chain):
        t, y = t_axis[f_chain == c], l_green[f_chain == c]
        w = np.floor((t - t[0]) / (LIMITS["jump_window_s"] * 1e6)).astype(int)
        means = [float(y[w == i].mean()) if np.any(w == i) else None
                 for i in range(w.max() + 1)]
        out += [{"chain": int(c), "window": i, "change_us": means[i] - means[i - 1]}
                for i in range(1, len(means))
                if None not in (means[i], means[i - 1])
                and abs(means[i] - means[i - 1]) >= LIMITS["jump_us"]]
    return out


def _pe_check(t_axis, l_green, f_chain):
    """Section 9 PE statistic, measured optically: the residual of the PPG axis
    against the emission centres is L minus its run median; per complete 30 s
    block (blocks from the first frame of each chain) its median; the largest
    |block median| must be <= 0.2 ms. Needs two complete blocks."""
    if not len(t_axis):
        return {"passed": None, "complete_blocks": 0}
    width = LIMITS["pe_block_s"] * 1e6
    residual = l_green - np.median(l_green)
    medians = []
    for c in np.unique(f_chain):
        t, y = t_axis[f_chain == c], residual[f_chain == c]
        b = np.floor((t - t[0]) / width).astype(int)
        medians += [float(np.median(y[b == i])) for i in np.unique(b)
                    if t[0] + (i + 1) * width <= t[-1]]
    if len(medians) < 2:
        return {"passed": None, "complete_blocks": len(medians)}
    worst = float(np.max(np.abs(medians)))
    return {"complete_blocks": len(medians), "max_abs_block_median_us": worst,
            "passed": worst <= LIMITS["pe_block_us"]}


def _block_axis(pool, lo, hi, fs_nominal_hz, model):
    """Time axis fitted with ``model`` to the anchors in [lo, hi) only; None
    when it is not valid (as ``sync_analysis._block_refit``)."""
    fit = si.fit_timebase([p for p in pool if lo <= p["t_anchor_us"] < hi],
                          fs_nominal_hz, model)
    if fit is None or fit["nominal_rate"] or fit.get("segment_problem"):
        return None
    return fit


def _a11(events, stim, rows, d0_centre, packets, series, frames, timebase,
         timebase_model=si.PAIR_MODEL):
    """A11 on an A11 run (code 2 boundaries), plan 11.7 with the optical PPG of
    11.9. Same boundary rules as ``sync_analysis._a11`` (13 marks, spacing,
    10 s guard, response window before the next mark). Each block is a session
    of its own: the ECG axis (fit model of ``timebase_model``) and the shared
    PPG axis (segmented-10s) are refitted to the anchors of the block only; per event, L_ECG on the block
    ECG axis (input centre from D0) minus the mean green L_PPG of the frames in
    its interval on the block PPG axis (intervals cut at the block ends and the
    chain boundaries). Only the chains that an event of the block needs are
    fitted; one without a valid fit leaves the block without offset. A9 of the
    ECG per load with block-fit phases; A9 failed or a block without offset: not
    evaluable. Passes when |high - normal| <= 0.3 ms. ``residual_corrected``
    (run-axis offsets plus the block's mean ECG minus PPG anchor residual) is
    reported, not a criterion."""
    marks = [e["t_us"] for e in events if e["code"] == BOUNDARY_CODE]
    if not marks:
        return {"status": "not_an_a11_run"}
    spec = sa.A11
    if len(marks) != spec["boundaries"]:
        return {"status": "not_evaluable",
                "reason": f"{len(marks)} boundaries, not {spec['boundaries']}"}
    gaps = np.diff(marks) / 1e6
    if np.any(np.abs(gaps - spec["block_s"]) > spec["spacing_tolerance_s"]):
        return {"status": "not_evaluable", "reason": "boundary spacing off",
                "spacing_s": gaps.tolist()}
    if not rows:
        return {"status": "not_evaluable", "reason": "no analysed event"}
    by_chain = {}
    for p in packets:
        if (p["channel_id"] in (ECG, *PPG_SLOTS) and p["chain_id"] is not None
                and p["disposition"] == "accepted"):
            by_chain.setdefault((p["channel_id"], p["chain_id"]), []).append(p)
    ecg = series[ECG]
    ecg_values = ecg_codes(ecg.value)[0].astype(float)
    ppg_model = si.chain_model(timebase_model, PPG_SLOTS[0])
    ecg_model = si.chain_model(timebase_model, ECG)
    te = np.array([e["t_us"] for e in stim], float)
    bounds = np.concatenate([[-np.inf], (te[1:] + te[:-1]) / 2, [np.inf]])
    index_of = {e["event_ordinal"]: i for i, e in enumerate(stim)}
    k, f_chain, centre = frames["k"], frames["chain"], frames["centre_green"]
    residuals = sa._anchor_residuals(packets, timebase)
    offsets = {"normal": [], "high": []}
    phases = {"normal": [], "high": []}
    corrected = {"normal": [], "high": []}
    per_block = []
    for b in range(spec["boundaries"] - 1):
        lo, hi = marks[b] + spec["guard_s"] * 1e6, marks[b + 1]
        load = "normal" if b % 2 == 0 else "high"
        last = hi - sa.EDGE["post_us"][1]
        inside = [r for r in rows if lo <= r["t_event_us"] < last]
        # Report only (plan 11.7): run-axis offsets shifted by the block's mean
        # ECG anchor residual minus its mean PPG anchor residual.
        shift = []
        for key in (ECG, PPG_SLOTS[0]):
            pts = residuals[key]
            sel = pts[(pts[:, 0] >= lo) & (pts[:, 0] < hi), 1] if len(pts) else pts
            shift.append(float(sel.mean()) if len(sel) else None)
        if None not in shift:
            corrected[load] += [r["offset_us"] + shift[0] - shift[1] for r in inside
                                if r["offset_us"] is not None]
        ppg_t, ppg_axes, ecg_axes = np.full(len(k), np.nan), {}, {}
        values, block_phases, valid = [], [], True
        for r in inside:
            i = index_of[r["event_ordinal"]]
            pc = r["ppg_chain"]
            if pc is None:
                continue  # stimulus in a restart gap: no PPG frames
            if pc not in ppg_axes:
                pool = (si.shared_ppg_packets(by_chain, pc)
                        or by_chain.get((PPG_SLOTS[0], pc), []))
                fit = _block_axis(pool, lo, hi, series[PPG_SLOTS[0]].fs_nominal_hz,
                                  ppg_model)
                ppg_axes[pc] = fit
                if fit is not None:
                    mask = f_chain == pc
                    ppg_t[mask] = si.timebase_at(fit, k[mask])
            c = int(ecg.chain[sa._nearest(ecg.t_us, r["t_event_us"])])
            if c not in ecg_axes:
                fit = _block_axis(by_chain.get((ECG, c), []), lo, hi, ecg.fs_nominal_hz,
                                  ecg_model)
                if fit is None:
                    ecg_axes[c] = None
                else:
                    mask = ecg.chain == c
                    order = np.argsort(ecg.index[mask], kind="stable")
                    ix = ecg.index[mask][order]
                    ecg_axes[c] = (fit, si.timebase_at(fit, ix), ecg_values[mask][order],
                                   ecg.chain[mask][order], ix)
            if ppg_axes[pc] is None or ecg_axes[c] is None:
                valid = False  # a chain that an event of the block needs has no valid fit
                break
            fit, t, x, ch, ix = ecg_axes[c]
            resp = sa.event_response(t, x, ch, ix, r["t_event_us"], "ecg", ECG_CLIP)
            known = np.isfinite(ppg_t)
            _, l_ppg = _green_in(ppg_t[known], (ppg_t - centre)[known], f_chain[known], pc,
                                 max(bounds[i], lo), min(bounds[i + 1], hi), np.inf)
            if resp["status"] != "ok" or l_ppg is None:
                continue
            values.append(resp["center_us"] - float(d0_centre[i]) - l_ppg)
            block_phases.append(float(sa._phase(r["t_event_us"], fit)))
        if not valid:
            values, block_phases = [], []
        offsets[load] += values
        phases[load] += block_phases
        per_block.append({"block": b, "load": load, "n": len(inside), "n_used": len(values),
                          "valid_fit": valid, "anchor_shift_ecg_us": shift[0],
                          "anchor_shift_ppg_us": shift[1],
                          "offset_us": float(np.mean(values)) if values else None})
    a9 = {load: sa.phase_coverage(p) for load, p in phases.items()}
    if any(c["passed"] is not True for c in a9.values()):
        return {"status": "not_evaluable", "reason": "A9 (ECG) failed for a load type",
                "a9": a9, "blocks": per_block}
    if any(b["offset_us"] is None for b in per_block):
        return {"status": "not_evaluable", "reason": "a block has no refitted offset",
                "a9": a9, "blocks": per_block}
    means = {load: float(np.mean(v)) for load, v in offsets.items()}
    diff = means["high"] - means["normal"]
    pairs = [per_block[i + 1]["offset_us"] - per_block[i]["offset_us"]
             for i in range(0, len(per_block) - 1, 2)]
    side = {load: float(np.mean(v)) if v else None for load, v in corrected.items()}
    side_diff = None if None in side.values() else side["high"] - side["normal"]
    return {"status": "evaluated", "offset_us": means, "diff_us": diff,
            "passed": abs(diff) <= sa.LIMITS["a11_diff_us"], "pair_diffs_us": pairs,
            "residual_corrected": {"offset_us": side, "diff_us": side_diff},
            "blocks": per_block, "a9": a9}


def _verdict(result):
    """Gates in the layout of ``sync_analysis._verdict``: A1, A2, A3, A9 (ECG),
    A10, the frame mapping and A4 (scored only on a passed mapping, A3 and A9),
    A6 and A11 when the run is one of those (same condition). A not evaluable
    measurement leaves every gate it touches open (None)."""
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
    if result["a11"]["status"] in ("evaluated", "not_evaluable"):
        gates["a11"] = result["a11"].get("passed") if base_ok else None
    failed = [k for k, v in gates.items() if v is False]
    open_ = [k for k, v in gates.items() if v is None]
    return {"gates": gates, "failed": failed, "not_evaluable": open_,
            "run_passed": not failed and not open_, "a8": "not_evaluable",
            "needs_other_runs": ["a5"] + ([] if "a6" in gates else ["a6"])}


def _relative_mapping(timebase, chain, frames, start, end, spacing, led_pw, drains):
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
    frame_end = _frame_end(full, start, led_pw)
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
