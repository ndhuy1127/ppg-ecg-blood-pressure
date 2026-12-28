"""What paper 1 reports beside its models: who and which rows were lost and why, what
the signals were like, who the people are and how much two cuff readings differ (SAP
paper 1 sections 3, 5, 9, 10 and 11).

Everything returned is a total or a summary over people; no id leaves this module.

- ``loss_report``: people from the published ids to the main scored set, and rows by
  the first step they fail.
- ``signal_report``: checks P4 and P6 to P12 over the recordings.
- ``people_report``: people in the main scored set beside those who are not.
- ``cuff_repeat_report``: sigma_rep, from two cuff readings minutes apart.
"""

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence

import numpy as np

from software.data_io.aurora_bp import (
    GENDERS,
    HYPERTENSION_STATUSES,
    PRIMARY_BASELINE_CANDIDATES,
    PRIMARY_RETURN_MEASUREMENTS,
    ROW_EXCLUSIONS,
    SEATED_MEASUREMENTS,
    AnalysisInput,
    MeasurementRecord,
    ScoredSet,
    VisitRecord,
    after_every_supine,
    is_extreme_cuff,
    is_valid_cuff,
    row_exclusion,
)
from software.data_io.paper1_guard import EXPECTED_OUTCOMES
from software.feature_extraction.paper1_aurora import (
    RECORDING_EXCLUSIONS,
    WINDOW_STATUSES,
    WindowFeatureResult,
    compute_delta_features,
)

# Why a row is not used, in the order checked; a row counts at the first one only.
STEPS = (
    *ROW_EXCLUSIONS,
    "not_after_baseline",
    "invalid_cuff",
    "unreadable_file",
    *(status for status in WINDOW_STATUSES if status != "ok"),
    "no_ppg_features",
    "no_pat",
    "ecg_orientation_differs",
)
KEPT = "kept"
NO_ROW = "no_such_measurement"
# Two consecutive cuff readings of the first visit in one posture (SAP section 9).
CUFF_REPEATS = {
    "oscillometric": ("Supine 1", "Supine 2"),
    "auscultatory": ("Seated calibration 1", "Seated calibration 2"),
}


def _step(
    data: AnalysisInput,
    visit: VisitRecord,
    record: MeasurementRecord,
    chosen: ScoredSet | None = None,
) -> str:
    """The first of ``STEPS`` that a row fails, else ``KEPT``: as a baseline candidate,
    or as a scored row against the baseline of ``chosen``."""
    excluded = row_exclusion(visit, record)
    if excluded is not None:
        return excluded
    if chosen is not None and record.date_time <= chosen.baseline.date_time:
        return "not_after_baseline"
    if not is_valid_cuff(*data.cuff_of(record)):
        return "invalid_cuff"
    features = data.features_of(record)
    if features is None:
        return "unreadable_file"
    if features.window_status != "ok":
        return features.window_status
    if not features.ppg.has_core_four:
        return "no_ppg_features"
    if not features.has_absolute_features:
        return "no_pat"
    if chosen is not None:
        delta = compute_delta_features(chosen.baseline_features, features)
        if delta.ecg_polarity_mismatch:
            return "ecg_orientation_differs"
    return KEPT


def _named(visit: VisitRecord | None, names: Iterable[str]) -> list[MeasurementRecord]:
    if visit is None:
        return []
    return [record for name in names for record in visit.by_name(name)]


def _by_step(steps: Iterable[tuple[str, str]]) -> dict:
    """{step: rows and people} from (id, step) pairs, in the order of ``STEPS``."""
    steps = list(steps)
    return {
        step: {
            "rows": sum(s == step for _, s in steps),
            "people": len({pid for pid, s in steps if s == step}),
        }
        for step in (*STEPS, KEPT)
        if any(s == step for _, s in steps)
    }


def _furthest(steps: Sequence[str]) -> str:
    """Why a person was lost: the last step any of their rows reached."""
    return max(steps, key=STEPS.index) if steps else NO_ROW


def loss_report(data: AnalysisInput, main: Mapping[str, ScoredSet]) -> dict:
    """People and rows of the flow chart and the loss table of the main analysis.

    ``no_baseline`` and ``no_scored_row`` count people once, by the last step their
    rows reached. ``baseline_rows`` holds the candidates looked at, that is up to the
    first usable one, and ``return_rows`` the rows of people with a baseline.
    """
    seated_of = SEATED_MEASUREMENTS[data.protocol]
    candidates_of = PRIMARY_BASELINE_CANDIDATES[data.protocol]
    returns_of = PRIMARY_RETURN_MEASUREMENTS[data.protocol]
    seated, baseline_rows, return_rows, cuffs = [], [], [], []
    no_baseline, no_scored_row = Counter(), Counter()
    replaced = rows_without_baseline = 0
    for person in data.people:
        initial, back = person.get_visit("initial"), person.get_visit("return")
        for phase, visit in (("initial", initial), ("return", back)):
            for record in _named(visit, seated_of[phase]):
                reason = row_exclusion(visit, record)
                if reason is not None:
                    seated.append((person.pid, reason))
        candidates, returns = _named(initial, candidates_of), _named(back, returns_of)
        cuffs += [
            data.cuff_of(record)
            for visit, records in ((initial, candidates), (back, returns))
            for record in records
            if row_exclusion(visit, record) is None
        ]
        chosen = main[person.pid]
        tried = []
        for record in candidates:
            tried.append(_step(data, initial, record))
            if tried[-1] == KEPT:
                break
        baseline_rows += [(person.pid, step) for step in tried]
        if (KEPT in tried) != (chosen.baseline is not None):
            raise ValueError("the loss table and the selection disagree on a baseline")
        if chosen.baseline is None:
            no_baseline[_furthest(tried)] += 1
            rows_without_baseline += len(returns)
            continue
        replaced += chosen.baseline.measurement != candidates_of[0]
        steps = [_step(data, back, record, chosen) for record in returns]
        return_rows += [(person.pid, step) for step in steps]
        if steps.count(KEPT) != len(chosen.rows):
            raise ValueError("the loss table and the selection disagree on the rows")
        if not chosen.rows:
            no_scored_row[_furthest(steps)] += 1
    valid = [cuff for cuff in cuffs if is_valid_cuff(*cuff)]
    n_people = len(data.people)
    return {
        "people": {
            "published": n_people + data.n_development,
            "development_group": data.n_development,
            "outside_development_group": n_people,
            "with_baseline": n_people - no_baseline.total(),
            "scored": n_people - no_baseline.total() - no_scored_row.total(),
        },
        "no_baseline": _ordered(no_baseline),
        "no_scored_row": _ordered(no_scored_row),
        "baseline_replaced": replaced,
        "return_rows_without_baseline": rows_without_baseline,
        "baseline_rows": _by_step(baseline_rows),
        "return_rows": _by_step(return_rows),
        "seated_rows_left_out": _by_step(seated),
        "cuffs": {
            "valid": len(valid),
            "outside_range": sum(is_extreme_cuff(*cuff) for cuff in valid),
        },
    }


def _ordered(counts: Counter) -> dict:
    return {step: counts[step] for step in (NO_ROW, *STEPS) if counts[step]}


def signal_report(data: AnalysisInput, main: Mapping[str, ScoredSet]) -> dict:
    """The signal checks over every seated recording that was read, and over the
    baselines and scored rows of the main analysis."""
    scored = [
        features
        for chosen in main.values()
        if chosen.rows
        for features in (chosen.baseline_features, *(r.features for r in chosen.rows))
    ]
    return {
        "all_seated": _signal_counts(data.features.values()),
        "main_scored_set": _signal_counts(scored),
    }


def _signal_counts(results: Iterable[WindowFeatureResult | None]) -> dict:
    results = list(results)
    read = [r for r in results if r is not None]
    window = Counter(r.window_status for r in read)
    # The ECG is judged on its own, so also where only the PPG failed.
    judged = [r for r in read if r.window_status not in RECORDING_EXCLUSIONS]
    ecg = Counter(
        "no_signal" if r.ecg_polarity is None else r.ecg_polarity.status for r in judged
    )
    pat = [r.pat for r in read if r.pat is not None]
    status = Counter(p.jump_status for p in pat)
    drift = [p.drift_ms_per_min for p in pat if p.jump_status == "ok"]
    return {
        "recordings": len(results),
        "unreadable_file": len(results) - len(read),
        **{name: window[name] for name in WINDOW_STATUSES},
        "accelerometer_missing": sum(
            r.posture is not None and r.posture.accel_missing for r in read
        ),
        "ecg_no_signal": ecg["no_signal"],
        "ecg_too_few_beats": ecg["too_few_candidates"],
        "ecg_orientation_unclear": ecg["ambiguous_polarity"],
        "ecg_orientation_downward": sum(
            r.ecg_polarity is not None and r.ecg_polarity.polarity < 0 for r in judged
        ),
        "ecg_orientation_by_wave_order": sum(
            r.ecg_polarity is not None and r.ecg_polarity.by_wave_order for r in judged
        ),
        "ppg_four_features": sum(
            r.ppg is not None and r.ppg.has_core_four for r in read
        ),
        "pat_usable": status["ok"],
        "pat_below_n_min": status["below_n_min"],
        "pat_below_two_blocks": status["between_n_min_and_2k"],
        "pat_jump": status["pat_jump"],
        "beats": sum(p.n_r for p in pat),
        "beats_changed_by_other_bounds": sum(
            p.n_sensitivity_status_changed for p in pat
        ),
        "recordings_changed_by_other_bounds": sum(
            p.n_sensitivity_status_changed > 0 for p in pat
        ),
        "drift_ms_per_min": quartiles([d for d in drift if d is not None]),
    }


def mean_sd(values: Iterable[float]) -> dict:
    values = np.array(list(values), dtype=float)
    return {
        "n": values.size,
        "mean": float(values.mean()) if values.size else None,
        "sd": float(values.std(ddof=1)) if values.size > 1 else None,
    }


def quartiles(values: Iterable[float]) -> dict:
    values = np.array(list(values), dtype=float)
    if not values.size:
        return {"n": 0, "median": None, "q1": None, "q3": None}
    q1, median, q3 = (float(q) for q in np.quantile(values, [0.25, 0.5, 0.75]))
    return {"n": values.size, "median": median, "q1": q1, "q3": q3}


def people_report(data: AnalysisInput, main: Mapping[str, ScoredSet]) -> dict:
    """Description of the people in the main scored set, and of the others outside the
    development group. Only described: no one is left out or grouped by it."""
    groups = {"scored": [], "not_scored": []}
    for person in data.people:
        groups["scored" if main[person.pid].rows else "not_scored"].append(person.pid)
    report = {
        name: _describe([data.participants.get(pid) for pid in pids])
        for name, pids in groups.items()
    }
    scored = [main[pid] for pid in groups["scored"]]
    before = np.array([data.cuff_of(s.baseline) for s in scored]).reshape(-1, 2)
    after = np.array(
        [np.mean([data.cuff_of(r.record) for r in s.rows], axis=0) for s in scored]
    ).reshape(-1, 2)
    for side, outcome in enumerate(EXPECTED_OUTCOMES):
        report["scored"][f"baseline_{outcome}"] = mean_sd(before[:, side])
        report["scored"][f"delta_{outcome}"] = mean_sd((after - before)[:, side])
    report["scored"] |= {
        "baseline_pat_ms": mean_sd(
            s.baseline_features.pat.pat_median_ms for s in scored
        ),
        "delta_pat_ms": mean_sd(
            np.mean([r.delta.delta_pat_ms for r in s.rows]) for s in scored
        ),
        "days_between": quartiles(np.mean([r.days for r in s.rows]) for s in scored),
    }
    return report


def _describe(infos: Sequence) -> dict:
    """``infos``: one ``ParticipantInfo`` per person, None without a row in the file."""

    def values(name):
        return [getattr(info, name) if info is not None else None for info in infos]

    def counts(name, words):
        found = Counter(values(name))
        return {word: found[value] for word, value in words} | {"missing": found[None]}

    return {
        "n": len(infos),
        "age_years": mean_sd(v for v in values("age_years") if v is not None),
        "bmi": mean_sd(v for v in values("bmi") if v is not None),
        "gender": counts("gender", zip(GENDERS, GENDERS)),
        "hypertension": counts(
            "hypertension", zip(HYPERTENSION_STATUSES, HYPERTENSION_STATUSES)
        ),
        "cvd_meds": counts("cvd_meds", (("yes", True), ("no", False))),
    }


def cuff_repeat_report(data: AnalysisInput) -> dict:
    """sigma_rep = SD of the difference of two readings / sqrt(2), per outcome.

    A pair counts when both cuffs are valid, the second comes later and no other
    measurement of the visit has a time between them or no time at all; a seated
    pair of the auscultatory protocol also comes after every supine measurement.
    Short-term changes of the person are part of it, not the cuff alone.
    """
    first_name, second_name = CUFF_REPEATS[data.protocol]
    differences, minutes = [], []
    not_adjacent = invalid = 0
    for person in data.people:
        visit = person.get_visit("initial")
        pair = [*_named(visit, [first_name]), *_named(visit, [second_name])]
        if [record.measurement for record in pair] != [first_name, second_name]:
            continue
        if not _adjacent(visit, *pair):
            not_adjacent += 1
            continue
        cuffs = [data.cuff_of(record) for record in pair]
        if not all(is_valid_cuff(*cuff) for cuff in cuffs):
            invalid += 1
            continue
        differences.append(np.subtract(cuffs[1], cuffs[0]))
        minutes.append((pair[1].date_time - pair[0].date_time).total_seconds() / 60)
    differences = np.array(differences, dtype=float).reshape(-1, 2)
    report = {
        "measurements": [first_name, second_name],
        "pairs": len(minutes),
        "not_adjacent": not_adjacent,
        "invalid_cuff": invalid,
        "minutes_apart": quartiles(minutes),
    }
    for outcome, values in zip(EXPECTED_OUTCOMES, differences.T):
        summary = mean_sd(values)
        sd = summary["sd"]
        report[outcome] = {
            "mean_difference": summary["mean"],
            "sigma_rep": None if sd is None else sd / np.sqrt(2.0),
        }
    return report


def _adjacent(
    visit: VisitRecord, first: MeasurementRecord, second: MeasurementRecord
) -> bool:
    times = [record.date_time for record in visit.measurements]
    if None in times or second.date_time <= first.date_time:
        return False
    if first.protocol == "auscultatory" and not after_every_supine(visit, first):
        return False
    return sum(first.date_time <= time <= second.date_time for time in times) == 2
