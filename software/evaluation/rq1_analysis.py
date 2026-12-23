"""RQ1 analysis of a per-cuff feature table, as SAP v1 states it.

docs/protocol/sap_v1.md (decided 2026-11-12): calibration by the mean of the
valid session-1 M0 cuffs (section 4), Ridge with alpha = 1 and no intercept on
delta features divided by their SD over the training cuffs, each training subject
total weight 1 (section 4), leave-one-subject-out over eligible subjects (section
1), no-signal baselines by phase and constant (section 4), phase indicators
(secondary endpoint 10), subject-level CIs (t envelope of bootstrap-t and Student
t, section 5) and Holm between SBP and DBP (option A, section 6).

The model fits and the phase baseline repeat, on ragged real-shaped data, the
array code of ``rq1_holm_loso`` (``loso_ridge``, ``phase_mean_loso``,
``phase_indicators``); tests check that both give the same per-subject values on
the same data. CIs come from ``mean_intervals.interval`` and the Holm steps from
``rq1_holm_loso.holm``. The held-out subject never enters the SD scaling, the
weights, the Ridge fit or the phase baseline of its fold. Its own calibration
(BP0 and feature baseline from its session 1) is part of the design.

No file I/O, no printing. Results on SYNTHETIC tables only verify code.
"""

from datetime import datetime, timedelta, timezone

import numpy as np
from scipy import stats

from software.evaluation.mean_intervals import interval
from software.evaluation.repeated_agreement import agreement
from software.evaluation.rq1_holm_loso import holm
from software.evaluation.rq1_sensitivity import WITHIN_DELTA, draw_counts
from software.evaluation.rq1_sensitivity import reading as sap_reading

# v2 (2026-12-10): seven delta readings with ``within_delta``, a subject-balanced
# ME, and the derived ``ppg_log_amplitude`` of config rq1-analysis-v2.
VERSION = "rq1-analysis-v2"
TARGETS = ("SBP", "DBP")
LABELS = {"SBP": "sbp_mmhg", "DBP": "dbp_mmhg"}
PHASES = ("M0", "M1", "M2")
MANEUVERS = ("M1", "M2")
SENSITIVITY_METHODS = ("percentile", "bca", "bootstrap_t", "student_t")
# SAP section 8 (decided 2026-12-10): where delta comes from, per outcome (None:
# not set yet); "cap_convention" also reports the reading at delta_floor_mmhg.
DELTA_SOURCES = (None, "pilot", "cap_convention")
# SAP section 8: delta = min(cap; max(1 mmHg; 0.5 x sigma_rep)) rounded up to a
# 0.5 mmHg step, so it is a multiple of 0.5 from the floor to the cap; by
# convention it is the cap. Checked before any computation (2026-12-10).
DELTA_CAP_MMHG = {"SBP": 2.0, "DBP": 1.5}
DELTA_FLOOR_MMHG = 1.0
DELTA_STEP_MMHG = 0.5
FLAG_COLUMNS = ("safety_stop", "led_readjusted", "pilot")
# Window flag of software/device/features.py: the MAX30101 did not run with the
# locked LED codes (protocol 6.1). A protocol-compliance flag, not an SQI filter:
# the cuff leaves the main, training and calibration sets and comes back in
# endpoint 6 (SAP sections 2-4, amended 2026-11-15).
LED_NOT_LOCKED = "ppg:led_not_locked"
# A cuff whose recording was cut off: its label holds its place in the schedule, its
# signal is never used (SAP section 2, 2026-12-23), in endpoint 6 either.
INTERRUPTED = "recording:interrupted"
# Two more flags of the feature step that only endpoints 5 and 15 read: the IMU could
# not say whether there was motion, and the window is not wholly inside the time since
# MCU start over which the ECG-PPG offset was checked (added 2026-12-23).
MOTION_UNKNOWN = "motion:not_evaluable"
OUTSIDE_TIME_SPAN = "time:outside_checked_span"
# SAP section 9, rule 3 of the sample-size choice: at least 15 eligible subjects.
# Fewer still runs, but the report carries a warning.
MIN_ELIGIBLE = 15
_TRUE, _FALSE = ("1", "true"), ("0", "false")


def _finite(value):
    try:
        return value is not None and value != "" and np.isfinite(float(value))
    except (TypeError, ValueError):
        return False


# Protocol section 3 (decided 2026-11-19): exactly 2 sessions per subject, no
# session 3; SAP section 2 (amended 2026-11-21). Any other session_id is refused,
# not dropped (added 2026-11-27). An exact lookup, not int(): int() also reads
# non-ASCII digits, so "S００２" would become a second copy of an S002 cuff that
# the duplicate check (on the original text) does not see.
SESSIONS = {"S001": 1, "S002": 2}


def _session_index(row):
    text = row["session_id"]
    if text not in SESSIONS:
        raise ValueError(
            f"session_id {text!r} of subject {row['subject_id']!r}, event "
            f"{row['event_id']!r}, recording {row.get('recording')!r}: only S001 and "
            "S002 exist (protocol section 3, two sessions per subject). Check the "
            "session metadata of that recording; raw data are never edited")
    return SESSIONS[text]


def _start_time(row):
    """``session_start_utc`` (ISO 8601 with offset) as a datetime, or None when the
    column is empty; empty is an error on non-SYNTHETIC rows (added 2026-11-14)."""
    value = row.get("session_start_utc")
    if value is None or value == "":
        if row.get("source_type") == "SYNTHETIC":
            return None
        raise ValueError("Column 'session_start_utc' is required on non-SYNTHETIC rows "
                         f"(cuff {row.get('subject_id')}/{row.get('session_id')}/"
                         f"{row.get('event_id')})")
    try:
        when = datetime.fromisoformat(str(value))
    except ValueError:
        raise ValueError(f"session_start_utc must be ISO 8601, got {value!r}") from None
    if when.tzinfo is None:
        raise ValueError(f"session_start_utc needs a UTC offset, got {value!r}")
    return when


def check_session_order(cuffs):
    """Session numbers must follow time (SAP section 4: BP0 comes from session 1).
    Per subject, every recording of a session must start after every recording
    of the sessions with a lower number (the latest start of session k before the
    earliest start of the next session); sessions without a start time (SYNTHETIC
    only) are skipped. A misnumbered session, or a late recording filed under an
    earlier session, would calibrate on a later visit, so it is an error."""
    spans = {}
    for c in cuffs:
        if c["start"] is not None:
            key = (c["subject"], c["session"])
            low, high = spans.get(key, (c["start"], c["start"]))
            spans[key] = (min(low, c["start"]), max(high, c["start"]))
    for s in sorted({k[0] for k in spans}):
        order = sorted((k, span) for (subject, k), span in spans.items() if subject == s)
        for (k1, (_, last1)), (k2, (first2, _)) in zip(order, order[1:]):
            if not last1 < first2:
                raise ValueError(f"Subject {s}: session S{k2:03d} starts at "
                                 f"{first2.isoformat()}, not after the last recording "
                                 f"of S{k1:03d} ({last1.isoformat()}); session numbers "
                                 "must follow time")


def flag01(row, column):
    """The one reader of every 0/1 column (``safety_stop``, ``led_readjusted``,
    ``pilot``): 0/1, "0"/"1", True/False or "true"/"false" (any case). A missing or
    empty value is 0 only on SYNTHETIC rows; on any other row it is an error, so
    a pilot subject or a re-adjusted session cannot slip in by default."""
    value = row.get(column)
    if value is None or value == "":
        if row.get("source_type") == "SYNTHETIC":
            return False
        raise ValueError(f"Column {column!r} is required on non-SYNTHETIC rows "
                         f"(cuff {row.get('subject_id')}/{row.get('session_id')}/"
                         f"{row.get('event_id')})")
    text = str(value).strip().lower()
    if isinstance(value, bool) or text in _TRUE + _FALSE:
        return bool(value) if isinstance(value, bool) else text in _TRUE
    raise ValueError(f"Column {column!r} must be 0 or 1, got {value!r}")


# Model features computed here from a column of the per-cuff table (the rest are
# the columns themselves).
DERIVED = {"pat_inv_sq": "pat_ms", "ppg_log_amplitude": "ppg_amplitude"}


def derive(row, name):
    """Value of a raw or derived feature: ``pat_inv_sq`` = 1 / PAT^2 (PAT in s),
    the PAT-only feature of SAP section 4; ``ppg_log_amplitude`` = ln of
    ``ppg_amplitude``, missing when the amplitude is not above 0 (SAP section 4,
    decided 2026-12-10). Deltas are taken later, so the delta of the log
    amplitude is ln A minus the median of ln A over the M0 baseline windows: a log
    ratio to their geometric mean when there are two, not to their raw median."""
    if name == "pat_inv_sq":
        pat = row.get("pat_ms")
        return 1.0 / (float(pat) / 1000) ** 2 if _finite(pat) and float(pat) > 0 else None
    if name == "ppg_log_amplitude":
        amplitude = row.get("ppg_amplitude")
        return (float(np.log(float(amplitude)))
                if _finite(amplitude) and float(amplitude) > 0 else None)
    value = row.get(name)
    return float(value) if _finite(value) else None


ADJUDICATION_VERSION = "session-adjudication-v1"
ADJUDICATION_COLUMNS = ("subject_id", "recording", "raw_session_id",
                        "adjudicated_session_id", "visit_date_local", "disposition",
                        "reason", "evidence", "reviewer_1", "reviewer_2", "decided_date")
DISPOSITIONS = ("keep", "remap", "extra_visit", "quarantine")


def site_timezone(offset):
    """``+07:00`` -> a fixed-offset timezone (config ``site_utc_offset``)."""
    sign = -1 if offset.startswith("-") else 1
    hours, minutes = offset.lstrip("+-").split(":")
    return timezone(sign * timedelta(hours=int(hours), minutes=int(minutes)))


def _date(text, what):
    try:
        return datetime.strptime(str(text), "%Y-%m-%d").date()
    except ValueError:
        raise ValueError(f"{what} must be YYYY-MM-DD, got {text!r}") from None


def apply_adjudication(rows, table, site_utc_offset):
    """Session identity from the adjudication table (SAP section 2, decided
    2026-11-27), applied before anything else. ``table``: rows of
    ``ADJUDICATION_COLUMNS``, one per (subject_id, raw_session_id, recording): the
    app names the recordings of both sessions ``cal1``, ``meas1``, ... (session added
    to the key 2026-12-23). Decided by two
    reviewers before any result was seen. ``keep`` leaves the session, ``remap``
    sets it to the other of S001/S002, ``extra_visit`` and ``quarantine`` take the
    recording out of every RQ1 model and endpoint (reported). Every non-SYNTHETIC
    row needs an entry whose ``raw_session_id`` is its own session_id and whose
    ``visit_date_local`` is the local date at the site of the recording start;
    raw data and the feature tables are not changed (new dicts). A subject with
    ``pilot`` on any row, kept or not, stays a pilot on the rows kept. Returns the
    rows kept and a report."""
    site = site_timezone(site_utc_offset)
    entries = {}
    for n, e in enumerate(table, start=2):
        missing = [c for c in ADJUDICATION_COLUMNS if c not in e]
        if missing:
            raise ValueError(f"Adjudication row {n}: missing columns {missing}")
        key = (e["subject_id"], e["raw_session_id"], e["recording"])
        for column in ("subject_id", "raw_session_id", "recording", "evidence"):
            if not str(e[column]).strip():
                raise ValueError(f"Adjudication row {n}: {column} is empty")
        _date(e["visit_date_local"], f"Adjudication row {n}: visit_date_local")
        if key in entries:
            raise ValueError(f"Adjudication row {n}: {key} appears twice")
        if e["disposition"] not in DISPOSITIONS:
            raise ValueError(f"Adjudication row {n}: disposition must be one of "
                             f"{DISPOSITIONS}")
        one, two = (str(e[c]).strip() for c in ("reviewer_1", "reviewer_2"))
        if not one or not two or one == two:
            raise ValueError(f"Adjudication row {n}: two different reviewers are needed")
        _date(e["decided_date"], f"Adjudication row {n}: decided_date")
        raw, new = e["raw_session_id"], e["adjudicated_session_id"]
        if e["disposition"] == "keep" and new != raw:
            raise ValueError(f"Adjudication row {n}: keep needs the same session")
        if e["disposition"] == "remap" and (new == raw or new not in SESSIONS):
            raise ValueError(f"Adjudication row {n}: remap needs the other of S001/S002")
        if e["disposition"] in ("extra_visit", "quarantine") and new:
            raise ValueError(f"Adjudication row {n}: {e['disposition']} has no "
                             "adjudicated session")
        if e["disposition"] != "keep" and not str(e["reason"]).strip():
            raise ValueError(f"Adjudication row {n}: {e['disposition']} needs a reason")
        entries[key] = e
    pilots = {row.get("subject_id") for row in rows if flag01(row, "pilot")}
    kept, used, dropped = [], set(), {d: 0 for d in DISPOSITIONS}
    for row in rows:
        key = (row.get("subject_id"), row.get("session_id"), row.get("recording"))
        e = entries.get(key)
        if e is None:
            if row.get("source_type") == "SYNTHETIC":
                kept.append(row)
                continue
            raise ValueError(f"Cuff {row.get('subject_id')}/{row.get('session_id')}/"
                             f"{row.get('event_id')}: recording {row.get('recording')!r} "
                             "is not in the session adjudication table")
        start = _start_time(row)
        if start is not None and start.astimezone(site).date() != _date(
                e["visit_date_local"], "visit_date_local"):
            raise ValueError(f"Recording {key}: starts on "
                             f"{start.astimezone(site).date()} at the site, the "
                             f"adjudication table says {e['visit_date_local']}")
        used.add(key)
        dropped[e["disposition"]] += 1
        if e["disposition"] in ("keep", "remap"):
            kept.append({**row, "session_id": e["adjudicated_session_id"],
                         "raw_session_id": e["raw_session_id"],
                         **({"pilot": 1} if row.get("subject_id") in pilots else {})})
    by_disposition = {d: sorted("|".join(key) for key, e in entries.items()
                                if e["disposition"] == d) for d in DISPOSITIONS}
    return kept, {"version": ADJUDICATION_VERSION, "recordings": by_disposition,
                  "rows_by_disposition": dropped,
                  "entries_without_rows": sorted("|".join(key) for key in entries
                                                 if key not in used)}


REPEAT_COLUMNS = ("repeat_of_event_id", "repeat_reason")
REPEAT_REASONS = ("no_result", "observed_motion")
MAX_REPEATS = 2
SLOTS_PER_PHASE = {"M0": 2, "M1": 1, "M2": 1}
SELECTIONS = ("first_valid", "motion_repeat")


def _repeat_text(row, column):
    """``repeat_of_event_id`` / ``repeat_reason`` of cuff-log-v2 (SAP section 2,
    decided 2026-11-27). Empty on an original attempt. The column may be absent
    only on SYNTHETIC rows; on any other row a missing column is an error, so a
    repeat cannot pass for a slot of its own."""
    if column not in row:
        if row.get("source_type") == "SYNTHETIC":
            return ""
        raise ValueError(f"Column {column!r} is required on non-SYNTHETIC rows "
                         f"(cuff {row.get('subject_id')}/{row.get('session_id')}/"
                         f"{row.get('event_id')}); the feature table needs cuff-log-v2")
    value = row[column]
    return "" if value is None else str(value).strip()


def select_labels(cuffs, selection="first_valid"):
    """One label per scheduled slot (SAP section 2, decided 2026-11-27).

    A slot is an original attempt and the chain of repeats that name it. The
    links are checked again here (the ingest checks them per cuff log; SYNTHETIC
    tables come straight in): repeats only at M0, of an attempt of the same
    subject, session and phase, each attempt repeated at most once, at most
    ``MAX_REPEATS`` per session. ``first_valid`` (main analysis) labels the slot
    with its first attempt with a valid cuff result, in chain order; the choice
    never looks at the signal. ``motion_repeat`` (endpoint 13): when the
    original is valid and was repeated for an observed motion, the first valid
    repeat is chosen instead. Sets ``selected`` and ``slot`` on every cuff and
    returns the slots as lists of cuffs in chain order."""
    if selection not in SELECTIONS:
        raise ValueError(f"selection must be one of {SELECTIONS}")
    by_key = {(c["subject"], c["session"], c["event_id"]): c for c in cuffs}
    child, repeats = {}, {}
    for c in cuffs:
        if not c["repeat_of"]:
            if c["repeat_reason"]:
                raise ValueError(f"Cuff {c['subject']}/S{c['session']:03d}/{c['event_id']}:"
                                 " repeat_reason without repeat_of_event_id")
            continue
        what = f"Cuff {c['subject']}/S{c['session']:03d}/{c['event_id']}"
        parent = by_key.get((c["subject"], c["session"], c["repeat_of"]))
        if c["repeat_reason"] not in REPEAT_REASONS:
            raise ValueError(f"{what}: repeat_reason must be one of {REPEAT_REASONS}")
        if parent is None or parent is c:
            raise ValueError(f"{what}: repeats {c['repeat_of']!r}, not a cuff of the "
                             "same subject and session")
        if c["phase"] != "M0" or parent["phase"] != "M0":
            raise ValueError(f"{what}: repeats only at M0 (SAP section 2)")
        if parent["status"] == "device_error":
            raise ValueError(f"{what}: a device_error attempt is never repeated "
                             "(protocol 6.4)")
        if c["repeat_reason"] == "no_result" and parent["status"] != "no_result":
            raise ValueError(f"{what}: reason no_result but {c['repeat_of']} has status "
                             f"{parent['status']}")
        if id(parent) in child:
            raise ValueError(f"{what}: {c['repeat_of']} is already repeated")
        child[id(parent)] = c
        key = (c["subject"], c["session"])
        repeats[key] = repeats.get(key, 0) + 1
        if repeats[key] > MAX_REPEATS:
            raise ValueError(f"{c['subject']}/S{c['session']:03d}: more than "
                             f"{MAX_REPEATS} repeats (protocol 6.4)")
    slots, originals = [], {}
    for c in cuffs:
        if c["repeat_of"]:
            continue
        # The schedule (protocol 6.4): M0 x2, M1, M2 per session; an unlinked
        # repeat would otherwise become a slot of its own.
        key = (c["subject"], c["session"], c["phase"])
        originals[key] = originals.get(key, 0) + 1
        if originals[key] > SLOTS_PER_PHASE[c["phase"]]:
            raise ValueError(f"{c['subject']}/S{c['session']:03d}: more than "
                             f"{SLOTS_PER_PHASE[c['phase']]} scheduled {c['phase']} "
                             "attempts; a repeat needs repeat_of_event_id")
        chain, node = [c], child.get(id(c))
        while node is not None:
            if len(chain) > MAX_REPEATS:
                raise ValueError(f"Cuff {c['subject']}/S{c['session']:03d}/"
                                 f"{c['event_id']}: repeat chain too long")
            chain.append(node)
            node = child.get(id(node))
        slots.append(chain)
    if sum(len(chain) for chain in slots) != len(cuffs):
        raise ValueError("Repeat links form a cycle")
    for n, chain in enumerate(slots):
        valid = [c for c in chain if c["raw_valid"]]
        chosen = valid[0] if valid else None
        if (selection == "motion_repeat" and len(chain) > 1 and chain[0]["raw_valid"]
                and chain[1]["repeat_reason"] == "observed_motion"):
            later = [c for c in chain[1:] if c["raw_valid"]]
            chosen = later[0] if later else chosen
        for c in chain:
            c["slot"], c["selected"] = n, c is chosen
    return slots


def session_windows(cuffs, config):
    """Days from session 1 to session 2 per subject (SAP section 2, decided
    2026-11-27): the difference of the local calendar dates at the site
    (``site_utc_offset``) of the earliest recording start of each session, days
    ``session2_window_days`` inclusive. Subjects without both start times
    (SYNTHETIC only) are not checked."""
    site = site_timezone(config["site_utc_offset"])
    low, high = config["session2_window_days"]
    first = {}
    for c in cuffs:
        if c["start"] is not None:
            key = (c["subject"], c["session"])
            first[key] = min(first.get(key, c["start"]), c["start"])
    out = {}
    for s in sorted({k[0] for k in first}):
        if (s, 1) in first and (s, 2) in first:
            days = (first[(s, 2)].astimezone(site).date()
                    - first[(s, 1)].astimezone(site).date()).days
            out[s] = {"days": days, "inside": low <= days <= high}
    return out


def prepare(rows, config, selection="first_valid", window_check=True):
    """Calibration, delta features, computability and eligibility (SAP 2, 4, 10).

    ``rows``: one dict per cuff with subject_id, session_id (S###), event_id,
    phase, status, safety_stop, sbp_mmhg, dbp_mmhg, the feature columns and
    led_readjusted, pilot (0/1; may be absent only on SYNTHETIC rows, see
    ``flag01``) and flags (``;``-separated). ``led_readjusted`` and ``pilot`` act
    on the whole session and the whole subject (SAP section 2), whatever cuff
    carries them. A cuff with ``ppg:led_not_locked`` is out of the calibration
    (BP0, feature baseline), the main set and the training set, on its own
    (SAP sections 2 and 4, amended 2026-11-15).

    One label per slot (decided 2026-11-27, ``select_labels``): ``valid`` is True
    only on the chosen attempt of each slot, so every later step (BP0, the
    feature baseline, the 2-cuff rule, training, evaluation, counts) sees one
    label per slot; ``raw_valid`` keeps the cuff result itself. With
    ``window_check`` a subject whose session 2 lies outside the 7-28 days of SAP
    section 2 is excluded (``session2_outside_window``); endpoint 14 turns it off."""
    models = config["models"]
    names = sorted({f for spec in models.values() for f in spec["features"]})
    main_ppg = models[config["comparison"]["base"]]["features"]
    main_full = models[config["comparison"]["full"]]["features"]
    seen, cuffs = set(), []
    for raw in rows:
        key = (raw["subject_id"], raw["session_id"], raw["event_id"])
        if key in seen:
            raise ValueError(f"Duplicate cuff {key}")
        seen.add(key)
        if raw["phase"] not in PHASES:
            raise ValueError(f"Unknown phase {raw['phase']!r}")
        valid = raw["status"] == "valid" and all(_finite(raw[LABELS[t]]) for t in TARGETS)
        flags = set(filter(None, str(raw.get("flags") or "").split(";")))
        cuffs.append({
            "subject": raw["subject_id"], "session": _session_index(raw),
            "event_id": raw["event_id"], "phase": raw["phase"], "raw_valid": valid,
            "status": raw["status"],
            **dict(zip(("repeat_of", "repeat_reason"),
                       (_repeat_text(raw, column) for column in REPEAT_COLUMNS))),
            **{column: flag01(raw, column) for column in FLAG_COLUMNS},
            "start": _start_time(raw),
            "ecg_ok": _finite(raw.get("ecg_hr_bpm")),
            "pat_ok": _finite(raw.get("pat_ms")),
            "flags": flags, "led_ok": LED_NOT_LOCKED not in flags, "calibrates": False,
            "bp": np.array([float(raw[LABELS[t]]) if valid else np.nan for t in TARGETS]),
            "raw": {name: derive(raw, name) for name in names},
        })
    check_session_order(cuffs)
    slots = select_labels(cuffs, selection)
    for c in cuffs:
        c["valid"] = c["raw_valid"] and c["selected"]
    windows = session_windows(cuffs, config)
    # led_readjusted marks a later session whose LED codes were set again
    # (protocol 6.1); session 1 sets them first, so the flag there is a log error
    # and is refused rather than ignored (added 2026-11-14).
    bad = sorted({f"{c['subject']}|S001" for c in cuffs
                  if c["led_readjusted"] and c["session"] == 1})
    if bad:
        raise ValueError(f"led_readjusted = 1 on session 1 {bad}: the flag is defined "
                         "only for sessions >= 2 (SAP section 2); fix the cuff log")
    subjects = sorted({c["subject"] for c in cuffs})
    # SAP section 2: a later session with led_readjusted is out as a whole.
    readjusted = {(c["subject"], c["session"]) for c in cuffs
                  if c["led_readjusted"] and c["session"] >= 2}
    pilots = {c["subject"] for c in cuffs if c["pilot"]}
    for c in cuffs:
        c["led_session"] = (c["subject"], c["session"]) in readjusted
    excluded, base, calibration_counts = {}, {}, {}
    for s in subjects:
        m0 = [c for c in cuffs if c["subject"] == s and c["session"] == 1
              and c["phase"] == "M0" and c["valid"]]
        # Only M0 cuffs measured with the locked LED codes calibrate (amended
        # 2026-11-15): an unlocked baseline would shift every later delta.
        cal = [c for c in m0 if c["led_ok"]]
        if not cal:
            excluded[s] = ("session1_m0_led_not_locked" if m0
                           else "no_valid_session1_m0")
            continue
        for c in cal:
            c["calibrates"] = True
        bp0 = np.mean([c["bp"] for c in cal], axis=0)
        feat0 = {}
        # BP0 uses every valid session-1 M0 cuff; each feature baseline uses those
        # of them where the feature exists, so the counts can differ (reported).
        counts = {"bp0": len(cal)}
        for name in names:
            values = [c["raw"][name] for c in cal if c["raw"][name] is not None]
            feat0[name] = float(np.median(values)) if values else None
            counts[name] = len(values)
        base[s] = (bp0, feat0)
        calibration_counts[s] = counts
    for c in cuffs:
        if c["subject"] not in base:
            c["delta_bp"], c["x"] = np.full(2, np.nan), {}
            continue
        bp0, feat0 = base[c["subject"]]
        c["delta_bp"] = c["bp"] - bp0
        c["x"] = {n: c["raw"][n] - feat0[n] for n in names
                  if c["raw"][n] is not None and feat0[n] is not None}
        c["main_ok"] = c["valid"] and c["led_ok"] and all(
            n in c["x"] for n in set(main_ppg) | set(main_full))
    for s in subjects:
        if s in excluded:
            continue
        mine = [c for c in cuffs if c["subject"] == s]
        if s in pilots:
            excluded[s] = "pilot"
            continue
        if window_check and s in windows and not windows[s]["inside"]:
            excluded[s] = "session2_outside_window"
            continue
        passing = {k for k in {c["session"] for c in mine}
                   if sum(c["main_ok"] for c in mine if c["session"] == k) >= 2
                   and (s, k) not in readjusted}
        # SAP section 2 (amended 2026-11-21): session 1 AND session 2 must pass.
        if 1 not in passing:
            excluded[s] = "session1_not_passing"
        elif 2 not in passing:
            excluded[s] = "session2_not_passing"
    eligible = [s for s in subjects if s not in excluded]
    for c in cuffs:
        c["eligible"] = c["subject"] in eligible
        c["trainable"] = c["eligible"] and c.get("main_ok", False) and not c["led_session"]
        c["in_main"] = c["trainable"] and c["session"] >= 2
        # The maneuver cuffs of session 1 are predicted in the same folds, for endpoint 8.
        c["same_session"] = (c["trainable"] and c["session"] == 1
                             and c["phase"] in MANEUVERS)
        c["predicted"] = c["in_main"] or c["same_session"]
    return {"cuffs": cuffs, "subjects": subjects, "eligible": eligible,
            "excluded": excluded, "pilots": pilots, "names": names,
            "calibration_counts": calibration_counts,
            "led_readjusted_sessions": sorted(f"{s}|S{k:03d}" for s, k in readjusted),
            "slots": slots, "session_windows": windows, "selection": selection,
            "window_check": window_check}


def phase_columns(cuff):
    """SAP secondary endpoint 10: M1, M2 and session >= 2 as 0/1."""
    return [float(cuff["phase"] == "M1"), float(cuff["phase"] == "M2"),
            float(cuff["session"] >= 2)]


def _design(cuffs, features, with_phase):
    x = np.array([[c["x"][f] for f in features] + (phase_columns(c) if with_phase else [])
                  for c in cuffs], dtype=float)
    return x.reshape(len(cuffs), len(features) + 3 * with_phase)


def loso_ridge(train, test, features, alpha, target, with_phase=False):
    """Ridge of one fold, exactly as ``rq1_holm_loso.loso_ridge``: weight 1 / (cuffs
    of the subject) so each training subject sums to 1, each column divided by its
    SD over the training cuffs (ddof 1, unweighted, no centring), no intercept."""
    x, y = _design(train, features, with_phase), np.array([c["delta_bp"][target] for c in train])
    counts = {}
    for c in train:
        counts[c["subject"]] = counts.get(c["subject"], 0) + 1
    w = np.array([1.0 / counts[c["subject"]] for c in train])
    sd = x.std(axis=0, ddof=1)
    if not np.all(sd > 1e-12 * np.sqrt((x ** 2).mean(axis=0) + 1e-300)):
        raise ValueError("A feature is constant over the training cuffs of a fold")
    z = x / sd
    beta = np.linalg.solve(z.T @ (w[:, None] * z) + alpha * np.eye(z.shape[1]),
                           z.T @ (w * y)) / sd
    return _design(test, features, with_phase) @ beta


def phase_mean(train, test, target, by_phase=True, use_median=False):
    """No-signal baseline (SAP 4): per training subject the mean delta BP of its
    main-set cuffs of each phase (sessions >= 2), then the equal-weight mean (or
    median, endpoint 11) over subjects; 0 when no training subject has the phase.
    Returns (predictions, phases with no training cuff)."""
    label = (lambda c: c["phase"]) if by_phase else (lambda c: "all")
    per = {}
    for c in train:
        if c["in_main"]:
            per.setdefault(label(c), {}).setdefault(c["subject"], []).append(
                c["delta_bp"][target])
    level, empty = {}, set()
    for c in test:
        p = label(c)
        if p not in level:
            means = [np.mean(v) for v in per.get(p, {}).values()]
            if not means:
                empty.add(p)
            level[p] = 0.0 if not means else float(
                np.median(means) if use_median else np.mean(means))
    return np.array([level[label(c)] for c in test]), sorted(empty)


def _fold_predictions(prep, config, eval_key="in_main"):
    """Predictions of every model for every evaluated cuff, LOSO over eligible
    subjects; ``eval_key`` picks the evaluated cuffs: ``in_main``, ``predicted`` (with
    the cuffs of endpoint 8, which change nothing of the fit) or an endpoint set.

    A model outside the main comparison (PAT-only, ablation, the endpoint 10
    models) that cannot be fitted in a fold (a constant column, say) has no
    prediction in that fold; the fold is listed in ``failures`` ("SBP|pat_only":
    [{held_out, reason}]) and the run goes on (added 2026-11-15: the outer loop
    runs once, so a secondary model must not stop the main result). A failure of
    the two models of the main comparison still stops the run.
    Returns (predictions, empty-phase fold counts, failures)."""
    alpha = config["ridge"]["alpha"]
    required = {config["comparison"]["full"], config["comparison"]["base"]}
    out, failures = {}, {}
    empty_phase = {t: {p: 0 for p in PHASES} for t in TARGETS}
    for held in prep["eligible"]:
        train = [c for c in prep["cuffs"] if c["trainable"] and c["subject"] != held]
        test = [c for c in prep["cuffs"] if c["subject"] == held and c.get(eval_key)]
        if not test:
            continue
        for ti, target in enumerate(TARGETS):
            preds = {"zero_change": np.zeros(len(test))}
            for name, spec in config["models"].items():
                ok = [all(f in c["x"] for f in spec["features"]) for c in test]
                values = np.full(len(test), np.nan)
                rows = [c for c, good in zip(test, ok) if good]
                # Models whose features the main set does not require (PAT-only,
                # ablation) train on the trainable cuffs that have them.
                fit_on = [c for c in train if all(f in c["x"] for f in spec["features"])]
                if rows:
                    try:
                        values[np.array(ok)] = loso_ridge(
                            fit_on, rows, spec["features"], alpha, ti,
                            spec.get("phase_indicators", False))
                    except ValueError as exc:
                        if name in required:
                            raise
                        failures.setdefault(f"{target}|{name}", []).append(
                            {"held_out": held, "reason": str(exc)})
                preds[name] = values
            preds["phase_mean"], empty = phase_mean(train, test, ti)
            for p in empty:
                empty_phase[target][p] += any(c["in_main"] and c["phase"] == p for c in test)
            preds["phase_median"], _ = phase_mean(train, test, ti, use_median=True)
            preds["constant"], _ = phase_mean(train, test, ti, by_phase=False)
            for name, values in preds.items():
                for c, v in zip(test, values):
                    out.setdefault((target, name), {})[id(c)] = v
    return out, empty_phase, failures


def subject_mae(prep, preds, target, model, select=lambda c: c["in_main"]):
    """{subject: MAE_s} over the selected cuffs that have a prediction."""
    ti = TARGETS.index(target)
    errors = {}
    for c in prep["cuffs"]:
        value = preds.get((target, model), {}).get(id(c))
        if select(c) and value is not None and np.isfinite(value):
            errors.setdefault(c["subject"], []).append(abs(value - c["delta_bp"][ti]))
    return {s: float(np.mean(v)) for s, v in errors.items()}


def paired_subject_mae(prep, preds, target, model, reference,
                       select=lambda c: c["in_main"]):
    """MAE_s of two models on the same cuffs: the selected cuffs where both have a
    finite prediction (added 2026-11-14). A model with extra features (ablation,
    PAT-only) can lack a prediction on some cuffs; comparing it with a reference
    scored on more cuffs would mix a model effect with a cuff-set effect.
    Returns ({subject: MAE_s model}, {subject: MAE_s reference}, cuffs used)."""
    a, b = preds.get((target, model), {}), preds.get((target, reference), {})

    def both(c):
        return (select(c) and all(np.isfinite(p.get(id(c), np.nan)) for p in (a, b)))

    used = sum(both(c) for c in prep["cuffs"])
    return (subject_mae(prep, preds, target, model, both),
            subject_mae(prep, preds, target, reference, both), used)


def _ci(values, counts, level, method):
    low, high = interval(np.asarray(values, float)[None, :], counts, level, method)
    return [float(low[0]), float(high[0])]


def reading(low, high, delta):
    """SAP section 7, on the CI [L; U] of the mean d_s: one of the seven readings
    of ``rq1_sensitivity.reading`` (same code as the simulation, 2026-12-10)."""
    if delta is None:
        return "delta_not_set"
    return str(sap_reading(low, high, delta))


def _contrast(maes, model, reference, subjects):
    common = [s for s in subjects if s in maes[model] and s in maes[reference]]
    return common, np.array([maes[model][s] - maes[reference][s] for s in common])


def check_delta_settings(config):
    """SAP section 8, per outcome: delta is null with no source, or a value the
    rule can give (a multiple of 0.5 mmHg from the 1 mmHg floor to the cap) with
    its source, and "cap_convention" is the cap itself; ``delta_floor_mmhg`` is the
    floor of the rule. A v1 config has no source and keeps delta alone. Raises
    ValueError otherwise (2026-12-10; before, a source with a null delta gave
    "delta_not_set" next to a reading at the floor, and any cap or floor passed)."""
    sources = config.get("delta_source") or {}
    if set(sources) - set(TARGETS):
        raise ValueError(f"delta_source has outcomes other than {TARGETS}")
    floor = config.get("delta_floor_mmhg", DELTA_FLOOR_MMHG)
    if floor != DELTA_FLOOR_MMHG:
        raise ValueError(f"delta_floor_mmhg must be {DELTA_FLOOR_MMHG} (SAP section 8)")
    for t in TARGETS:
        delta, source = config["delta_mmhg"].get(t), sources.get(t)
        if source not in DELTA_SOURCES:
            raise ValueError(f"delta_source of {t} must be one of {DELTA_SOURCES}")
        if delta is None:
            if source is not None:
                raise ValueError(f"delta_source of {t} is {source!r} but delta_mmhg "
                                 "is null")
            continue
        cap = DELTA_CAP_MMHG[t]
        steps = ((delta - DELTA_FLOOR_MMHG) / DELTA_STEP_MMHG
                 if isinstance(delta, (int, float)) and not isinstance(delta, bool)
                 and np.isfinite(delta) else None)
        if steps is None or not DELTA_FLOOR_MMHG <= delta <= cap or steps != round(steps):
            raise ValueError(f"delta_mmhg of {t} must be a multiple of "
                             f"{DELTA_STEP_MMHG} from {DELTA_FLOOR_MMHG} to {cap} mmHg "
                             "(SAP section 8)")
        if source is None and config["version"] != "rq1-analysis-v1":
            raise ValueError(f"delta_mmhg of {t} is set without its delta_source")
        if source == "cap_convention" and delta != cap:
            raise ValueError(f"delta_source cap_convention sets delta_mmhg of {t} to "
                             f"the cap, {cap} mmHg (SAP section 8)")


def analyze(rows, config, people=None, planned=None):
    """Full SAP v1 analysis; returns a JSON-ready report. ``people``: what session 1
    says of each subject (``session_index.participants``), for endpoint 16 and the
    description of the subjects. ``planned``: the planned-visit log
    (``session_index.read_planned_visits``), to count what was not measured.
    ``cuff_predictions`` holds one row per cuff and outcome, for the figures of SAP
    section 11 and the CSV of the run."""
    check_delta_settings(config)
    prep = prepare(rows, config)
    # One LOSO loop: the main result, endpoints 1, 2, 4 and 8 to 11, the agreement, the
    # figures and the table of predictions all read these.
    folds = _fold_predictions(prep, config, "predicted")
    preds = folds[0]
    report = {"version": VERSION, "config_version": config["version"],
              **data_report(prep, planned), "main": _core(prep, config, folds),
              "secondary": _secondary(rows, prep, config, folds, people)}
    report["secondary"]["8_rq2b"] = _same_vs_other_session(prep, preds, config)
    report["bland_altman"] = _bland_altman(prep, preds, config)
    report["cuff_predictions"] = (
        _cuff_predictions(prep, preds, "main", lambda c: c["in_main"])
        + _cuff_predictions(prep, preds, "session1_maneuver", lambda c: c["same_session"]))
    report["participants"] = None if people is None else {
        "all": _participants(people, _not_pilots(prep, people)),
        "eligible": _participants(people, prep["eligible"])}
    return report


def data_report(prep, planned=None):
    """The part of the report on the data themselves: subjects, cuffs, flags and planned
    visits. Of a reading it uses only whether there is one, so the label-blind trial run
    (scripts/rq1_trial_run.py) writes the same."""
    n = len(prep["eligible"])
    return {"subjects": {"total": len(prep["subjects"]), "eligible": n,
                         "excluded": prep["excluded"],
                         "min_eligible_sap": MIN_ELIGIBLE,
                         "below_min_eligible": n < MIN_ELIGIBLE},
            "warnings": ([f"Only {n} eligible subjects, below the {MIN_ELIGIBLE} of SAP "
                          "section 9; the CIs do not hold their level"]
                         if n < MIN_ELIGIBLE else []),
            "counts": {**_counts(prep), "flags": _flag_counts(prep),
                       "planned": None if planned is None else _planned(prep, planned)}}


def main_decision(upper):
    """SAP sections 6-7 from the CI upper bounds of the main contrasts.

    ``upper[target][level][contrast]`` is the upper CI limit of the mean d_s
    (contrast "d") and d0_s ("d0") at level 0.975 or 0.95. An outcome passes a
    level when both limits are below 0 (intersection-union). Holm (option A):
    both outcomes at 97.5 %; only when exactly one passes is the other judged at
    95 %; when none passes at 97.5 %, nothing is declared. Returns, per target,
    ``declared``, ``level_used`` (the level whose CI is reported), and the
    pass/fail at each level."""
    steps = {level: {t: bool(upper[t][level]["d"] < 0 and upper[t][level]["d0"] < 0)
                     for t in TARGETS} for level in (0.975, 0.95)}
    declared = holm(*(np.array([steps[level][t]]) for level in (0.975, 0.95)
                      for t in TARGETS))
    one_first = any(steps[0.975].values())
    out = {}
    for t, flag in zip(TARGETS, declared):
        out[t] = {"declared": bool(flag[0]),
                  "level_used": 0.95 if one_first and not steps[0.975][t] else 0.975,
                  "passes_at_975": steps[0.975][t], "passes_at_95": steps[0.95][t]}
    return out


def _main_contrasts(maes, full, base, eligible, counts, method):
    """CIs of d and d0 at both Holm levels with one CI method."""
    out = {}
    for name, reference in (("d", base), ("d0", "zero_change")):
        _, d = _contrast(maes, full, reference, eligible)
        out[name] = {level: _ci(d, counts, level, method) for level in (0.975, 0.95)}
    return out


def _core(prep, config, folds=None):
    """The main result; ``folds``: what ``_fold_predictions`` gave, when already run."""
    eligible = prep["eligible"]
    if len(eligible) < 3:
        raise ValueError("At least three eligible subjects are needed for LOSO and CIs")
    preds, empty_phase, failures = folds or _fold_predictions(prep, config)
    comparison = config["comparison"]
    full, base = comparison["full"], comparison["base"]
    boot = config["bootstrap"]
    counts = draw_counts(boot["draws"], len(eligible), np.random.default_rng(boot["seed"]))
    models = ["zero_change", "constant", "phase_mean", "phase_median", *config["models"]]
    out = {"targets": {}, "phase_baseline_empty_phase_folds": empty_phase,
           "n_folds": len(eligible), "model_fit_failures": failures}
    contrasts = {"d": base, "d0": "zero_change", "d_phase": "phase_mean"}
    all_maes = {}
    for target in TARGETS:
        maes = {m: subject_mae(prep, preds, target, m) for m in models}
        if any(set(maes[m]) != set(eligible) for m in (full, base, "zero_change")):
            raise ValueError("Every eligible subject needs main-set cuffs")
        all_maes[target] = maes
        result = {"models": _model_table(prep, preds, target, models), "contrasts": {}}
        for name, reference in contrasts.items():
            _, d = _contrast(maes, full, reference, eligible)
            result["contrasts"][name] = {
                "reference": reference, "mean": float(d.mean()),
                "ci_975": _ci(d, counts, 0.975, config["ci_method"]),
                "ci_95": _ci(d, counts, 0.95, config["ci_method"]),
                "per_subject": dict(zip(eligible, d.tolist()))}
        d = np.array([maes[full][s] - maes[base][s] for s in eligible])
        result["wilcoxon_p"] = (float(stats.wilcoxon(d).pvalue)
                                if np.any(d != 0) else None)
        out["targets"][target] = result
    decision = main_decision({t: {level: {name: out["targets"][t]["contrasts"][name][key][1]
                                          for name in ("d", "d0")}
                                  for level, key in ((0.975, "ci_975"), (0.95, "ci_95"))}
                              for t in TARGETS})
    for t in TARGETS:
        result = out["targets"][t]
        # SAP 6-7: the CI at the level actually used for this outcome.
        key = "ci_975" if decision[t]["level_used"] == 0.975 else "ci_95"
        low, high = result["contrasts"]["d"][key]
        delta = config["delta_mmhg"].get(t)
        # Checked against SAP section 8 by check_delta_settings.
        source = (config.get("delta_source") or {}).get(t)
        label = reading(low, high, delta)
        result["main_conclusion"] = {
            **decision[t], "reading": label, "delta_mmhg": delta, "delta_source": source,
            # CI inside [-delta, delta] whatever its sign (SAP section 7).
            "within_delta": None if label == "delta_not_set" else label in WITHIN_DELTA,
            "phase_baseline_beaten": result["contrasts"]["d_phase"]["ci_95"][1] < 0}
        if source == "cap_convention":
            # SAP section 8 (decided 2026-12-10): delta at the cap by convention when
            # the pilot cannot estimate it, so the reading at the floor is given too.
            result["main_conclusion"]["reading_at_floor"] = reading(
                low, high, config["delta_floor_mmhg"])
    out["ci_sensitivity"] = _ci_sensitivity(all_maes, full, base, eligible, counts,
                                            decision)
    return out


def _ci_sensitivity(all_maes, full, base, eligible, counts, decision):
    """SAP section 5: the main conclusion (d and d0, Holm) redone with each
    sensitivity CI method; ``changed`` lists the methods whose declared outcomes
    differ from the main CI, which then reads as not robust."""
    out, changed = {}, []
    for method in SENSITIVITY_METHODS:
        cis = {t: _main_contrasts(all_maes[t], full, base, eligible, counts, method)
               for t in TARGETS}
        redo = main_decision({t: {level: {name: cis[t][name][level][1]
                                          for name in ("d", "d0")}
                                  for level in (0.975, 0.95)} for t in TARGETS})
        out[method] = {t: {**redo[t],
                           "d_ci_975": cis[t]["d"][0.975], "d_ci_95": cis[t]["d"][0.95],
                           "d0_ci_975": cis[t]["d0"][0.975],
                           "d0_ci_95": cis[t]["d0"][0.95]} for t in TARGETS}
        if any(redo[t]["declared"] != decision[t]["declared"] for t in TARGETS):
            changed.append(method)
    return {"methods": out, "changed": changed, "robust": not changed}


def _model_table(prep, preds, target, models):
    """MAE (mean of MAE_s), ME and SD of errors, overall and per phase.

    ``me_subject_balanced`` (added 2026-12-10, SAP v1 section 11): the mean over
    subjects of each subject's mean error, weighted like the MAE and like
    ``evaluate_bp``'s subject-balanced bias; ``me``, ``sd`` and ``mae_pooled`` pool
    the cuffs, so subjects with more cuffs weigh more."""
    ti = TARGETS.index(target)
    table = {}
    for m in models:
        rows = [(c, preds[(target, m)][id(c)]) for c in prep["cuffs"]
                if c["in_main"] and id(c) in preds.get((target, m), {})]
        rows = [(c, v) for c, v in rows if np.isfinite(v)]
        maes = subject_mae(prep, preds, target, m)
        # n_subjects: a secondary model with fit failures (model_fit_failures) has
        # its MAE over fewer subjects than the main models (added 2026-11-15).
        entry = {"mae": float(np.mean(list(maes.values()))) if maes else None,
                 "n_subjects": len(maes)}
        for phase in (None, *PHASES):
            chosen = [(c["subject"], v - c["delta_bp"][ti]) for c, v in rows
                      if phase is None or c["phase"] == phase]
            errs = np.array([e for _, e in chosen])
            by_subject = {}
            for subject, error in chosen:
                by_subject.setdefault(subject, []).append(error)
            key = "all" if phase is None else phase
            entry[key] = {"n": len(errs),
                          "me": float(errs.mean()) if len(errs) else None,
                          "me_subject_balanced": float(np.mean(
                              [np.mean(e) for e in by_subject.values()]))
                          if by_subject else None,
                          "sd": float(errs.std(ddof=1)) if len(errs) > 1 else None,
                          "mae_pooled": float(np.abs(errs).mean()) if len(errs) else None}
        table[m] = entry
    ref = np.array([c["delta_bp"][ti] for c in prep["cuffs"] if c["in_main"]])
    table["reference_delta"] = {
        "sd": float(ref.std(ddof=1)) if len(ref) > 1 else None,
        "share_abs_above_5": float(np.mean(np.abs(ref) > 5)) if len(ref) else None,
        "by_phase": {p: {"sd": _sd([c["delta_bp"][ti] for c in prep["cuffs"]
                                     if c["in_main"] and c["phase"] == p]),
                         "share_abs_above_5": _share([c["delta_bp"][ti]
                                                      for c in prep["cuffs"]
                                                      if c["in_main"] and c["phase"] == p])}
                     for p in PHASES}}
    return table


def _sd(values):
    return float(np.std(values, ddof=1)) if len(values) > 1 else None


def _share(values):
    return float(np.mean(np.abs(values) > 5)) if len(values) else None


def _counts(prep):
    """SAP sections 2, 4 and 10: cuffs by subject, session and phase; share of
    ECG-lost cuffs per subject; cuffs of each phase that did not reach the main
    set and later sessions with no main-set cuff of a phase; the ECG/PAT states
    of session 2 over every non-pilot subject, eligible or not."""
    by = {}
    for c in prep["cuffs"]:
        if c["in_main"]:
            key = f"{c['subject']}|S{c['session']:03d}|{c['phase']}"
            by[key] = by.get(key, 0) + 1
    ecg_loss = {}
    later = [c for c in prep["cuffs"] if c["eligible"] and c["session"] >= 2]
    for s in prep["eligible"]:
        mine = [c for c in later if c["subject"] == s and c["valid"]]
        # ECG lost: no ECG heart rate in the cuff window (SAP 10, "mất ECG").
        ecg_loss[s] = sum(not c["ecg_ok"] for c in mine) / len(mine) if mine else None
    # The three ways a valid later cuff lacks PAT, by subject and by phase
    # (added 2026-11-14): no ECG samples in the window (flag ecg:absent), ECG
    # present but no ECG heart rate, ECG heart rate but no valid PAT.
    def ecg_state(c):
        if "ecg:absent" in c["flags"]:
            return "ecg_absent"
        if not c["ecg_ok"]:
            return "ecg_unusable"
        return "pat_failed" if not c["pat_ok"] else "pat_available"

    states = ("ecg_absent", "ecg_unusable", "pat_failed", "pat_available")
    ecg_by_subject = {s: dict.fromkeys(states, 0) for s in prep["eligible"]}
    ecg_by_phase = {p: dict.fromkeys(states, 0) for p in PHASES}
    for c in later:
        if c["valid"]:
            ecg_by_subject[c["subject"]][ecg_state(c)] += 1
            ecg_by_phase[c["phase"]][ecg_state(c)] += 1
    by_phase = {}
    for p in PHASES:
        rows = [c for c in later if c["phase"] == p]
        sessions = {(c["subject"], c["session"]) for c in later}
        with_phase = {(c["subject"], c["session"]) for c in rows if c["in_main"]}
        by_phase[p] = {
            "rows": len(rows), "main": sum(c["in_main"] for c in rows),
            "not_valid": sum(not c["raw_valid"] for c in rows),
            "valid_not_chosen": sum(c["raw_valid"] and not c["selected"] for c in rows),
            "led_not_locked": sum(c["valid"] and not c["led_ok"] for c in rows),
            "valid_not_computable": sum(c["valid"] and c["led_ok"]
                                        and not c.get("main_ok", False) for c in rows),
            "led_readjusted_session": sum(c["valid"] and c.get("main_ok", False)
                                          and c["led_session"] for c in rows),
            "later_sessions_without_main_cuff": len(sessions - with_phase)}
    # The same ECG/PAT states over every non-pilot subject with session-2 rows,
    # eligible or not (added 2026-11-27 after review). The summaries above cover
    # eligible subjects only, so someone who lost ECG on every session-2 cuff (and
    # so failed session 2) would vanish from them. Descriptive only; nothing here
    # feeds a model, a contrast or eligibility. Denominator: valid cuffs.
    pilots = {c["subject"] for c in prep["cuffs"] if c["pilot"]}
    session2 = [c for c in prep["cuffs"] if c["session"] == 2 and c["subject"] not in pilots]
    all_by_subject, all_by_phase = {}, {p: dict.fromkeys(states, 0) for p in PHASES}
    for c in session2:
        entry = all_by_subject.setdefault(
            c["subject"], {"rows": 0, "valid_cuffs": 0, "ecg_lost": 0,
                           **dict.fromkeys(states, 0)})
        entry["rows"] += 1
        if c["valid"]:
            entry["valid_cuffs"] += 1
            entry["ecg_lost"] += not c["ecg_ok"]
            entry[ecg_state(c)] += 1
            all_by_phase[c["phase"]][ecg_state(c)] += 1
    readjusted = set(prep["led_readjusted_sessions"])
    for s, entry in all_by_subject.items():
        valid = entry["valid_cuffs"]
        entry["ecg_loss_share"] = entry["ecg_lost"] / valid if valid else None
        entry["led_readjusted"] = f"{s}|S002" in readjusted
        entry["eligible"] = s in prep["eligible"]
        entry["excluded_reason"] = prep["excluded"].get(s)
    return {"main_cuffs": sum(c["in_main"] for c in prep["cuffs"]),
            "by_subject_session_phase": by, "ecg_loss_share": ecg_loss,
            "ecg_pat_by_subject": ecg_by_subject, "ecg_pat_by_phase": ecg_by_phase,
            "session2_all_subjects": {"by_subject": all_by_subject,
                                      "ecg_pat_by_phase": all_by_phase},
            "calibration_counts": prep["calibration_counts"],
            "skipped_by_phase": by_phase,
            # Valid cuffs measured without the locked LED codes, every session.
            "led_not_locked_by_subject": {
                s: sum(c["valid"] and not c["led_ok"] for c in prep["cuffs"]
                       if c["subject"] == s) for s in prep["subjects"]},
            "led_readjusted_sessions": prep["led_readjusted_sessions"],
            "safety_stop_in_main": sum(c["in_main"] and c["safety_stop"]
                                       for c in prep["cuffs"]),
            "repeats": _repeat_counts(prep),
            "session_windows": prep["session_windows"]}


def _flag_counts(prep):
    """Labelled cuffs of everyone who is not a pilot, with those that carry each flag and
    those without PAT, by session and phase and by subject (SQI v1 section 7). The
    excluded subjects are in: a poor signal is a reason to be excluded."""
    out = {"by_phase": {}, "by_subject": {}}
    for c in prep["cuffs"]:
        if c["valid"] and c["subject"] not in prep["pilots"]:
            for table, key in (("by_phase", f"S{c['session']:03d}|{c['phase']}"),
                               ("by_subject", c["subject"])):
                entry = out[table].setdefault(key, {"cuffs": 0, "without_pat": 0, "flags": {}})
                entry["cuffs"] += 1
                entry["without_pat"] += not c["pat_ok"]
                for flag in sorted(c["flags"]):
                    entry["flags"][flag] = entry["flags"].get(flag, 0) + 1
    return out


def _planned(prep, planned):
    """Visits and cuffs planned against those measured, for everyone who is not a pilot
    (SAP sections 4, 10 and 13; added 2026-12-23): a visit or a cuff that never took
    place has no row in the feature tables. ``planned`` comes from
    ``session_index.check_planned_visits``. ``pressed``: scheduled cuffs pressed, also
    when stopped before a result; ``labelled``: slots with a chosen label."""
    visits = {s: {"planned": 0, "missed": 0} for s in ("S001", "S002")}
    cuffs = {f"{s}|{p}": dict.fromkeys(("planned", "planned_in_missed_visits", "pressed",
                                        "labelled"), 0) for s in visits for p in PHASES}
    missed = []
    for (subject, session), row in sorted(planned.items()):
        if row["pilot"]:
            continue
        lost = row["outcome"] == "missed"
        visits[session]["planned"] += 1
        visits[session]["missed"] += lost
        if lost:
            missed.append({"subject_id": subject, "session_id": session,
                           "reason": row["reason"]})
        for p in PHASES:
            cuffs[f"{session}|{p}"]["planned"] += row[p.lower()]
            cuffs[f"{session}|{p}"]["planned_in_missed_visits"] += row[p.lower()] * lost
            cuffs[f"{session}|{p}"]["pressed"] += row["pressed"][p]
    for chain in prep["slots"]:
        if chain[0]["subject"] not in prep["pilots"]:
            entry = cuffs[f"S{chain[0]['session']:03d}|{chain[0]['phase']}"]
            entry["labelled"] += any(c["selected"] for c in chain)
    return {"visits": visits, "missed_visits": missed, "cuffs": cuffs}


def _repeat_counts(prep):
    """SAP sections 2 and 3 (decided 2026-11-27): repeats by reason and phase,
    valid attempts not chosen for their slot, and slots without a label by phase
    (every subject, descriptive)."""
    reasons = dict.fromkeys(REPEAT_REASONS, 0)
    for c in prep["cuffs"]:
        if c["repeat_of"]:
            reasons[c["repeat_reason"]] += 1
    missing = dict.fromkeys(PHASES, 0)
    for chain in prep["slots"]:
        if not any(c["selected"] for c in chain):
            missing[chain[0]["phase"]] += 1
    return {"by_reason": reasons, "slots": len(prep["slots"]),
            "slots_without_label_by_phase": missing,
            "valid_not_chosen": sum(c["raw_valid"] and not c["selected"]
                                    for c in prep["cuffs"])}


def _without(flags, name):
    """The ``;``-separated flags of a row without ``name``."""
    return ";".join(f for f in str(flags or "").split(";") if f and f != name)


def _chosen(prep):
    """Slot (subject, session, original event_id) -> chosen event_id or None."""
    return {(chain[0]["subject"], chain[0]["session"], chain[0]["event_id"]):
            next((c["event_id"] for c in chain if c["selected"]), None)
            for chain in prep["slots"]}


def _rerun(rows, config, keep, main_cuffs, main_prep=None, **options):
    """A sensitivity endpoint: the full analysis on the rows ``keep`` retains,
    with the rows dropped and the main-set cuffs it loses against the main run.
    ``options`` go to ``prepare`` (label selection, window check). With
    ``main_prep`` the slots whose chosen attempt differs from the main analysis
    are reported (SAP section 3, endpoints 12-14)."""
    sub = [r for r in rows if keep(r)]
    info = {"rows_dropped": len(rows) - len(sub)}
    try:
        prep = prepare(sub, config, **options)
        info.update(eligible_subjects=len(prep["eligible"]), excluded=prep["excluded"])
        out = _core(prep, config)
    except ValueError as exc:
        return {**info, "not_computed": str(exc)}
    kept = sum(c["in_main"] for c in prep["cuffs"])
    changed = {}
    if main_prep is not None:
        before, after = _chosen(main_prep), _chosen(prep)
        changed = {k: (before.get(k), after.get(k)) for k in before.keys() | after.keys()
                   if before.get(k) != after.get(k)}
    return {**info, "main_cuffs": kept,
            "main_cuffs_change": kept - main_cuffs,
            "slots_changed": len(changed),
            "subjects_with_changed_slots": sorted({k[0] for k in changed}),
            "slots_without_label_by_phase": _repeat_counts(prep)[
                "slots_without_label_by_phase"], **out}


def _abs_delta_bp(cuffs):
    """Median and quartiles of |delta BP| (mmHg) of ``cuffs``, by target."""
    out = {}
    for ti, target in enumerate(TARGETS):
        values = [abs(c["delta_bp"][ti]) for c in cuffs]
        out[target] = {"cuffs": len(values), "quartiles": [
            float(q) for q in np.percentile(values, (25, 50, 75))] if values else None}
    return out


def _filtered(prep, config, drop, main_cuffs, left_out=()):
    """Endpoints 5, 7 and 15 (SAP section 3, rule of 2026-11-14): BP0, the feature
    baseline and eligibility stay those of the main analysis; the cuffs ``drop``
    selects leave both the training and the evaluated sets, then the folds are
    refitted. A subject left without evaluated cuffs has no d_s here (reported).
    ``left_out``: subjects who leave with every cuff (endpoint 15). The |delta BP| of
    the evaluated cuffs that left and stayed say whether the filter takes the large
    changes away (SQI v1 section 7)."""
    cuffs = [dict(c) for c in prep["cuffs"]]
    flagged = from_training = from_evaluation = 0
    gone, stayed = [], []
    for c in cuffs:
        out = c["subject"] in left_out or drop(c)
        if c["in_main"]:
            (gone if out else stayed).append(c)
        if out:
            flagged += 1
            from_training += bool(c["trainable"])
            from_evaluation += bool(c["in_main"])
            c["in_main"] = c["trainable"] = False
    remaining = {c["subject"] for c in cuffs if c["in_main"]}
    lost = [s for s in prep["eligible"] if s not in remaining and s not in left_out]
    sub = {**prep, "cuffs": cuffs, "eligible": [s for s in prep["eligible"] if s in remaining]}
    main_per = {}
    for c in prep["cuffs"]:
        if c["in_main"]:
            main_per[c["subject"]] = main_per.get(c["subject"], 0) + 1
    kept_per = {}
    for c in cuffs:
        if c["in_main"]:
            kept_per[c["subject"]] = kept_per.get(c["subject"], 0) + 1
    n = len(sub["eligible"])
    info = {"confirmatory": False, "rows_dropped": flagged,
            "dropped_from_training": from_training,
            "dropped_from_evaluation": from_evaluation,
            "calibration": "main_analysis", "n_evaluated_subjects": n,
            "below_min_eligible": n < MIN_ELIGIBLE,
            "subjects_left_out": sorted(left_out),
            "subjects_without_evaluated_cuffs": lost,
            "abs_delta_bp": {"left": _abs_delta_bp(gone), "stayed": _abs_delta_bp(stayed)},
            "evaluated_cuffs_by_subject": {s: [kept_per.get(s, 0), n]
                                           for s, n in sorted(main_per.items())}}
    try:
        out = _core(sub, config)
    except ValueError as exc:
        return {**info, "not_computed": str(exc)}
    kept = sum(c["in_main"] for c in cuffs)
    return {**info, "main_cuffs": kept, "main_cuffs_change": kept - main_cuffs, **out}


def _not_pilots(prep, people):
    """Everyone who is not a pilot, also a person whose visits hold no cuff."""
    pilots = prep["pilots"] | {s for s, p in people.items() if p.get("pilot")}
    return sorted((set(prep["subjects"]) | set(people)) - pilots)


def _participants(people, subjects):
    """Who the subjects are (SAP section 2, what is reported; decided 2026-12-23):
    ranges and counts from the session-1 indexes, no value of a single person."""
    told = [people.get(s, {}) for s in subjects]
    known = {s: p for s, p in zip(subjects, told) if "sex" in p}
    out = {"n": len(subjects), "without_record": sorted(set(subjects) - set(known))}
    for name in ("age_years", "arm_circumference_cm"):
        values = [float(p[name]) for p in known.values() if _finite(p.get(name))]
        out[name] = {"n": len(values), "min": min(values), "median": float(np.median(values)),
                     "max": max(values), "mean": float(np.mean(values)),
                     "sd": _sd(values)} if values else None
    for name in ("sex", "handedness", "cuff_size"):
        values = [str(p.get(name)) for p in known.values()]
        out[name] = {v: values.count(v) for v in sorted(set(values))}
    # Two arms were compared or not, whatever else the record holds (endpoint 16).
    out["interarm_diff"] = sum(p.get("interarm_diff") is True for p in told)
    out["interarm_not_known"] = sum(p.get("interarm_diff") is None for p in told)
    return out


def _secondary(rows, prep, config, folds, people=None):
    """Secondary endpoints of SAP section 3 (descriptive, not confirmatory). ``folds``:
    ``_fold_predictions`` of the main analysis."""
    full, base = config["comparison"]["full"], config["comparison"]["base"]
    preds, _, failures = folds
    out = {}
    for target in TARGETS:
        ti = TARGETS.index(target)
        entry = {}
        for name, select in (("1_m0_only", lambda c: c["in_main"] and c["phase"] == "M0"),
                             *((f"2_phase_{p}", (lambda p: lambda c: c["in_main"]
                                                 and c["phase"] == p)(p)) for p in PHASES)):
            a = subject_mae(prep, preds, target, full, select)
            b = subject_mae(prep, preds, target, base, select)
            common = sorted(set(a) & set(b))
            d = np.array([a[s] - b[s] for s in common])
            entry[name] = {"n_subjects": len(common),
                           "mean_d": float(d.mean()) if len(d) else None,
                           "ci_95": _ci(d, draw_counts(
                               config["bootstrap"]["draws"], len(d),
                               np.random.default_rng(config["bootstrap"]["seed"])),
                               0.95, config["ci_method"]) if len(d) >= 3 else None}
        main_set = sum(c["in_main"] for c in prep["cuffs"])
        for name in [m for m in config["models"] if m not in (full, base)]:
            maes = subject_mae(prep, preds, target, name)
            # The difference to PPG-only on the cuffs where both predict.
            a, b, used = paired_subject_mae(prep, preds, target, name, base)
            common = sorted(set(a) & set(b))
            entry[f"model_{name}"] = {
                "mae": float(np.mean(list(maes.values()))) if maes else None,
                "n_subjects": len(maes),
                "mean_minus_" + base: float(np.mean([a[s] - b[s] for s in common]))
                if common else None,
                "paired_cuffs": used, "main_set_cuffs": main_set,
                "paired_subjects": len(common),
                "fit_failures": failures.get(f"{target}|{name}", [])}
        phase_ppg = config["comparison"].get("with_phase")
        if phase_ppg:
            entry["10_pat_given_phase"] = _endpoint_10(prep, preds, target, phase_ppg,
                                                       config, failures, main_set)
        a = subject_mae(prep, preds, target, full)
        m = subject_mae(prep, preds, target, "phase_median")
        d = np.array([a[s] - m[s] for s in prep["eligible"]])
        counts = draw_counts(config["bootstrap"]["draws"], len(d),
                             np.random.default_rng(config["bootstrap"]["seed"]))
        entry["11_phase_median_baseline"] = {
            "mean_d": float(d.mean()), "ci_95": _ci(d, counts, 0.95, config["ci_method"])}
        pairs = np.array([(preds[(target, full)][id(c)], c["delta_bp"][ti])
                          for c in prep["cuffs"] if c["in_main"]])
        err = np.abs(pairs[:, 0] - pairs[:, 1])
        entry["9_descriptive"] = {
            "pearson_r": float(np.corrcoef(pairs[:, 0], pairs[:, 1])[0, 1])
            if len(pairs) > 2 else None,
            "share_abs_error_le_5": float(np.mean(err <= 5)),
            "share_abs_error_le_10": float(np.mean(err <= 10))}
        out[target] = entry
    try:
        out["3_ppg_only_all_cuffs"] = _ppg_all_cuffs(prep, config)
    except ValueError as exc:
        out["3_ppg_only_all_cuffs"] = {"not_computed": str(exc)}
    exclusion = set(config["sqi_exclusion_flags"])
    main_cuffs = sum(c["in_main"] for c in prep["cuffs"])
    out["5_sqi_filtered"] = _filtered(prep, config, lambda c: bool(exclusion & c["flags"]),
                                      main_cuffs)
    # SQI v1 section 5: a second time without the cuffs whose motion is not known.
    stricter = exclusion | {MOTION_UNKNOWN}
    out["5_sqi_filtered_motion_known"] = _filtered(
        prep, config, lambda c: bool(stricter & c["flags"]), main_cuffs)
    # Endpoint 6 also takes back the cuffs measured without the locked LED codes,
    # in the calibration too (amended 2026-11-15), but not those of an interrupted
    # recording: their label would enter BP0 with no signal behind it.
    out["6_with_led_readjusted"] = _rerun(
        [{**r, "led_readjusted": 0, "flags": r.get("flags") if INTERRUPTED in str(
            r.get("flags")).split(";") else _without(r.get("flags"), LED_NOT_LOCKED)}
         for r in rows], config, lambda r: True, main_cuffs)
    out["7_without_safety_stops"] = _filtered(prep, config, lambda c: c["safety_stop"],
                                              main_cuffs)
    # Endpoints 12-14 (SAP section 3, decided 2026-11-27) rerun everything:
    # they change labels or the set of subjects.
    out["12_originals_only"] = _rerun(
        rows, config, lambda r: not _repeat_text(r, "repeat_of_event_id"), main_cuffs,
        prep)
    out["13_motion_repeat"] = _rerun(rows, config, lambda r: True, main_cuffs, prep,
                                     selection="motion_repeat")
    # Every timing deviation is reported; only the subjects the window alone
    # excluded are taken back (a pilot outside the window stays out, and so does who
    # fails session 2 as well).
    outside = {s: w for s, w in prep["session_windows"].items() if not w["inside"]}
    with_them = _rerun(rows, config, lambda r: True, main_cuffs, prep, window_check=False)
    back = sorted(set(prep["excluded"]) - set(with_them["excluded"]))
    low, _ = config["session2_window_days"]
    out["14_with_session2_outside_window"] = {
        "timing_deviations": {s: w["days"] for s, w in sorted(outside.items())},
        "readmitted": back,
        "readmitted_early": [s for s in back if outside[s]["days"] < low],
        "readmitted_late": [s for s in back if outside[s]["days"] >= low], **with_them}
    # Endpoint 15 (decided 2026-12-10): only windows inside the checked time span. A
    # person with a calibration window outside it leaves as a whole, since a feature
    # baseline from part of the M0 cuffs would not match BP0.
    out["15_checked_time_span"] = _filtered(
        prep, config, lambda c: OUTSIDE_TIME_SPAN in c["flags"], main_cuffs,
        {c["subject"] for c in prep["cuffs"]
         if c["eligible"] and c["calibrates"] and OUTSIDE_TIME_SPAN in c["flags"]})
    # Endpoint 16 (decided 2026-12-23) leaves out the people whose two arms differed at
    # screening; an unknown difference is no flag, the person stays and is counted.
    if people is None:
        out["16_without_interarm_diff"] = {"not_computed": "no session indexes given"}
    else:
        flagged = {s for s, p in people.items() if p["interarm_diff"] is True}
        out["16_without_interarm_diff"] = {
            "subjects_left_out": len(flagged & set(_not_pilots(prep, people))),
            "eligible_left_out": len(flagged & set(prep["eligible"])),
            "eligible_not_known": sum(people.get(s, {}).get("interarm_diff") is None
                                      for s in prep["eligible"]),
            **_rerun(rows, config, lambda r: r["subject_id"] not in flagged, main_cuffs,
                     prep)}
    return out


def _same_vs_other_session(prep, preds, config):
    """Endpoint 8 (RQ2b; docs/research_questions_v0.1.md section 5.B; coded 2026-12-23):
    the error on the maneuver cuffs (M1, M2) of the calibration session against that of
    the later sessions, every delta from the same BP0. ``preds`` are those of the main
    folds: the session-1 cuffs of the held-out person are only predicted.

    Per person and set, the MAE of each maneuver, then their equal-weight mean over the
    maneuvers the person has in both sets, so e_s = MAE_s(other) - MAE_s(same) does not
    grow because the harder maneuver is more frequent later. ``pooled_cuffs`` takes the
    cuffs as they are, so it also holds that change of mix; ``both_maneuvers`` keeps the
    people with M1 and M2 in both sets."""
    models = ("zero_change", config["comparison"]["base"], config["comparison"]["full"])
    cuffs = {s: {k: {p: [] for p in MANEUVERS} for k in ("same", "other")}
             for s in prep["eligible"]}
    for c in prep["cuffs"]:
        if c["predicted"] and c["phase"] in MANEUVERS:
            cuffs[c["subject"]]["same" if c["same_session"] else "other"][
                c["phase"]].append(c)
    shared = {s: [p for p in MANEUVERS if sets["same"][p] and sets["other"][p]]
              for s, sets in cuffs.items()}
    groups = {"by_maneuver": {s: ps for s, ps in shared.items() if ps},
              "both_maneuvers": {s: ps for s, ps in shared.items()
                                 if len(ps) == len(MANEUVERS)},
              **{f"phase_{p}": {s: [p] for s, ps in shared.items() if p in ps}
                 for p in MANEUVERS}}
    out = {"confirmatory": False,
           "cuffs": {k: {p: sum(len(sets[k][p]) for sets in cuffs.values())
                         for p in MANEUVERS} for k in ("same", "other")},
           "cuffs_of_shared_maneuvers": {
               k: {p: sum(len(cuffs[s][k][p]) for s, ps in shared.items() if p in ps)
                   for p in MANEUVERS} for k in ("same", "other")},
           "subjects_without_shared_maneuver": [s for s, ps in shared.items() if not ps]}
    for ti, target in enumerate(TARGETS):
        out[target] = {}
        for model in models:
            errors = {s: {k: {p: [abs(preds[(target, model)][id(c)] - c["delta_bp"][ti])
                                  for c in sets[k][p]] for p in MANEUVERS}
                          for k in ("same", "other")} for s, sets in cuffs.items()}
            entry = {}
            for name, members in groups.items():
                maes = {s: [float(np.mean([np.mean(errors[s][k][p]) for p in ps]))
                            for k in ("same", "other")] for s, ps in members.items()}
                entry[name] = _session_difference(maes, config)
            entry["pooled_cuffs"] = _session_difference(
                {s: [float(np.mean(e["M1"] + e["M2"])) for e in (sets["same"], sets["other"])]
                 for s, sets in errors.items()
                 if all(e["M1"] + e["M2"] for e in sets.values())}, config)
            out[target][model] = entry
    return out


def _session_difference(maes, config):
    """Summary of e_s = other - same and of both MAEs over ``maes`` {subject: [MAE same,
    MAE other]}, with the CI of SAP section 5 at 95 % on the same draws (None below three
    people)."""
    if not maes:
        return {"n_subjects": 0}
    same, other = np.array(list(maes.values())).T
    e = other - same
    counts = draw_counts(config["bootstrap"]["draws"], len(e),
                         np.random.default_rng(config["bootstrap"]["seed"]))
    ci, ci_same, ci_other = (_ci(v, counts, 0.95, config["ci_method"]) if len(v) >= 3
                             else None for v in (e, same, other))
    return {"n_subjects": len(e), "mae_same_session": float(same.mean()),
            "mae_other_session": float(other.mean()), "mean_e": float(e.mean()),
            "ci_95": ci, "ci_95_same_session": ci_same, "ci_95_other_session": ci_other,
            "per_subject": dict(zip(maes, e.tolist()))}


def _bland_altman(prep, preds, config):
    """SAP section 11, descriptive: limits of agreement for repeated measurements of the
    two models of the main comparison on the main set, with the subject draws of
    section 5."""
    boot = config["bootstrap"]
    counts = draw_counts(boot["draws"], len(prep["eligible"]),
                         np.random.default_rng(boot["seed"]))
    out = {}
    for ti, target in enumerate(TARGETS):
        out[target] = {}
        for model in (config["comparison"]["base"], config["comparison"]["full"]):
            errors = {s: [] for s in prep["eligible"]}
            for c in prep["cuffs"]:
                if c["in_main"]:
                    errors[c["subject"]].append(
                        preds[(target, model)][id(c)] - c["delta_bp"][ti])
            out[target][model] = agreement(list(errors.values()), counts)
    return out


def _cuff_predictions(prep, preds, cuff_set, select):
    """One row per selected cuff and outcome: the reference delta BP and what each model
    predicted (None without a prediction)."""
    rows = []
    for ti, target in enumerate(TARGETS):
        models = [m for t, m in preds if t == target]
        for c in prep["cuffs"]:
            if select(c):
                values = {m: preds[(target, m)].get(id(c), np.nan) for m in models}
                rows.append({"subject_id": c["subject"], "session_id": f"S{c['session']:03d}",
                             "event_id": c["event_id"], "phase": c["phase"],
                             "cuff_set": cuff_set, "target": target,
                             "delta_bp_mmhg": float(c["delta_bp"][ti]),
                             **{m: float(v) if np.isfinite(v) else None
                                for m, v in values.items()}})
    return rows


def _endpoint_10(prep, preds, target, models, config, failures, main_set):
    """Endpoint 10: phase + PPG + PAT against phase + PPG, on paired cuffs. When an
    eligible subject has no paired prediction (a fold where a phase column is
    constant, say), the endpoint is not computed rather than reported on a subset
    (changed 2026-11-15; before, it stopped the whole analysis)."""
    a, b, used = paired_subject_mae(prep, preds, target, *models)
    if set(a) != set(prep["eligible"]) or set(b) != set(prep["eligible"]):
        return {"not_computed": "Endpoint 10 needs paired cuffs for every eligible "
                                "subject",
                "paired_subjects": len(set(a) & set(b)),
                "fit_failures": {m: failures.get(f"{target}|{m}", []) for m in models}}
    d = np.array([a[s] - b[s] for s in prep["eligible"]])
    counts = draw_counts(config["bootstrap"]["draws"], len(d),
                         np.random.default_rng(config["bootstrap"]["seed"]))
    return {"mean_d": float(d.mean()), "ci_95": _ci(d, counts, 0.95, config["ci_method"]),
            "paired_cuffs": used, "main_set_cuffs": main_set, "paired_subjects": len(d)}


def _ppg_all_cuffs(prep, config):
    """Endpoint 3: PPG-only on every valid session >= 2 cuff of eligible subjects
    with PPG features, including cuffs without PAT (lost ECG); not the cuffs
    measured without the locked LED codes (amended 2026-11-15)."""
    base = config["comparison"]["base"]
    features = config["models"][base]["features"]
    for c in prep["cuffs"]:
        c["ppg_eval"] = (c["eligible"] and c["valid"] and c["session"] >= 2
                         and all(f in c["x"] for f in features)
                         and not c["led_session"] and c["led_ok"])
    preds, _, _ = _fold_predictions(prep, config, "ppg_eval")
    out = {}
    for target in TARGETS:
        maes = subject_mae(prep, preds, target, base, lambda c: c["ppg_eval"])
        out[target] = {"mae": float(np.mean(list(maes.values()))) if maes else None,
                       "n_cuffs": sum(c["ppg_eval"] for c in prep["cuffs"])}
    return out
