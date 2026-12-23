"""The scored rows of paper 1 as arrays: the main analysis and every endpoint that picks
its own rows (SAP paper 1 sections 3.1, 3.2 and 4.3).

Every selection goes through ``aurora_bp.select_rows``: an endpoint only says which
measurements may be the baseline or a scored row, and what "usable" means. No model is
fitted here.

- ``main_sets``: the main analysis, that is the rows the count phase counted.
- ``same_day_sets`` (endpoint 3), ``position_sets`` (5 and 12), ``ppg_sets`` (9),
  ``optical_quality_sets`` (13), ``extended_ppg_sets`` (14).
- ``row_table``: the label of a row, delta BP = BP - BP of the baseline, with the
  baseline BP, the time variable and the signal changes the models take.
- ``repeat_pairs`` (11): two rows of a person on different days with nearly the same
  cuff readings.
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, fields, replace
from itertools import product

import numpy as np

from software.data_io.aurora_bp import (
    SEATED_MEASUREMENTS,
    AnalysisInput,
    CuffOf,
    ScoredSet,
    is_valid_cuff,
    primary_candidates,
    select_rows,
    select_scored_rows,
    usable_records,
)
from software.feature_extraction.paper1_aurora import (
    DeltaFeatureResult,
    WindowFeatureResult,
    compute_delta_features,
)

# Signal changes a row can have, under the names of the analysis config.
CHANGES = tuple(
    field.name
    for field in fields(DeltaFeatureResult)
    if field.name != "ecg_polarity_mismatch"
)


@dataclass(frozen=True)
class RowTable:
    """One line per scored row, sorted by person and row of the measurements file."""

    subject: np.ndarray  # (rows,) ids
    day: np.ndarray  # (rows,) the visit; each visit is one day (SAP section 4.1)
    row_index: np.ndarray  # (rows,) row of the measurements file
    baseline_index: np.ndarray  # (rows,) the same for the baseline of the row
    bp_baseline: np.ndarray  # (rows, 2) SBP and DBP of the baseline cuff
    delta_bp: np.ndarray  # (rows, 2) change from that cuff
    time_variable: np.ndarray  # (rows,) days since the baseline
    changes: Mapping[str, np.ndarray]  # by name; NaN where it cannot be computed

    @property
    def subjects(self) -> np.ndarray:
        """Ids of the people with a row, sorted."""
        return np.unique(self.subject)

    def __len__(self) -> int:
        return len(self.subject)

    def take(self, keep: np.ndarray) -> "RowTable":
        """The rows of a mask."""
        arrays = {
            field.name: getattr(self, field.name)[keep]
            for field in fields(self)
            if field.name != "changes"
        }
        changes = {name: values[keep] for name, values in self.changes.items()}
        return RowTable(**arrays, changes=changes)

    def inputs(self, names: Sequence[str], outcome: int) -> np.ndarray:
        """(rows, inputs) of a model of one outcome (0 SBP, 1 DBP)."""
        own = {
            "bp_baseline": self.bp_baseline[:, outcome],
            "time_variable": self.time_variable,
        }
        columns = [own[name] if name in own else self.changes[name] for name in names]
        x = np.stack(columns, axis=1) if columns else np.empty((len(self), 0))
        if not np.isfinite(x).all():
            raise ValueError("a model input is missing; such rows are dropped before")
        return x


def row_table(sets: Iterable[ScoredSet]) -> RowTable:
    """The rows of the given sets. A person may have several sets, each with its own
    baseline (endpoint 5)."""
    rows = sorted(
        ((chosen.baseline, row) for chosen in sets for row in chosen.rows),
        key=lambda pair: (pair[1].record.pid, pair[1].record.row_index),
    )
    bp, bp_baseline = (
        np.array([(r.sbp, r.dbp) for r in records], dtype=float).reshape(-1, 2)
        for records in ([row.record for _, row in rows], [base for base, _ in rows])
    )
    return RowTable(
        subject=np.array([row.record.pid for _, row in rows], dtype=str),
        day=np.array([row.record.phase for _, row in rows], dtype=str),
        row_index=np.array([row.record.row_index for _, row in rows], dtype=int),
        baseline_index=np.array([base.row_index for base, _ in rows], dtype=int),
        bp_baseline=bp_baseline,
        delta_bp=bp - bp_baseline,
        time_variable=np.array([row.days for _, row in rows], dtype=float),
        changes={
            name: np.array([getattr(row.delta, name) for _, row in rows], dtype=float)
            for name in CHANGES
        },
    )


def main_sets(data: AnalysisInput, cuff_of: CuffOf | None = None) -> dict:
    """{id: ``ScoredSet``} of the main analysis for everybody outside the development
    group. ``cuff_of`` replaces the labels as they are in one sensitivity analysis."""
    return {
        person.pid: select_scored_rows(
            person, features_of=data.features_of, cuff_of=cuff_of or data.cuff_of
        )
        for person in data.people
    }


def same_day_sets(data: AnalysisInput, main: Mapping[str, ScoredSet]) -> list:
    """Endpoint 3: the main baseline with the seated rows of the first visit after it,
    also for people without a row at the return visit."""
    names = SEATED_MEASUREMENTS[data.protocol]["initial"]
    return [
        select_rows(
            [main[person.pid].baseline],
            usable_records(person, "initial", names),
            features_of=data.features_of,
            cuff_of=data.cuff_of,
        )
        for person in data.people
        if main[person.pid].baseline is not None
    ]


def position_sets(data: AnalysisInput, names: Iterable[str]) -> list:
    """Endpoints 5 and 12: each measurement of the return visit against the measurement
    of the same name, so the same arm position, at the first visit."""
    return [
        select_rows(
            usable_records(person, "initial", [name]),
            usable_records(person, "return", [name]),
            features_of=data.features_of,
            cuff_of=data.cuff_of,
        )
        for person in data.people
        for name in names
    ]


def _has(names: Sequence[str]) -> Callable[[DeltaFeatureResult], bool]:
    return lambda delta: all(getattr(delta, name) is not None for name in names)


def _has_core_ppg(features: WindowFeatureResult) -> bool:
    return features.ppg is not None and features.ppg.has_core_four


def ppg_sets(
    data: AnalysisInput, main: Mapping[str, ScoredSet], ppg_features: Sequence[str]
) -> list:
    """Endpoint 9: the return rows with every PPG change, with or without delta PAT.
    The main baseline stays; a person who has none gets the first candidate with a
    valid cuff and the four PPG features."""
    sets = []
    for person in data.people:
        candidates, returns = primary_candidates(person)
        baseline = main[person.pid].baseline
        sets.append(
            select_rows(
                candidates if baseline is None else [baseline],
                returns,
                features_of=data.features_of,
                cuff_of=data.cuff_of,
                baseline_usable=_has_core_ppg,
                change_usable=_has(ppg_features),
            )
        )
    return sets


def optical_quality_sets(main: Mapping[str, ScoredSet], minimum: float) -> list:
    """Endpoint 13: the main sets without the rows below ``minimum`` or without a
    value; a baseline below it takes the person out."""

    def good(record) -> bool:
        quality = record.optical_quality
        return quality is not None and quality >= minimum

    return [
        replace(chosen, rows=tuple(row for row in chosen.rows if good(row.record)))
        for chosen in main.values()
        if chosen.baseline is not None and good(chosen.baseline)
    ]


def extended_ppg_sets(data: AnalysisInput, extra_features: Sequence[str]) -> list:
    """Endpoint 14: its own baseline, the first candidate that also has the four extra
    PPG features, and the rows with every change."""
    has_extra = _has(extra_features)
    return [
        select_rows(
            *primary_candidates(person),
            features_of=data.features_of,
            cuff_of=data.cuff_of,
            baseline_usable=lambda features: features.has_absolute_features
            and features.ppg.has_extended_eight,
            change_usable=lambda delta: delta.has_primary_features and has_extra(delta),
        )
        for person in data.people
    ]


@dataclass(frozen=True)
class RepeatPairs:
    """Pairs of rows of one person on different days, both with a valid cuff and with
    every quantity (endpoint 11)."""

    subject: np.ndarray  # (pairs,)
    bp_difference: np.ndarray  # (pairs, 2) later minus earlier, SBP and DBP
    change: np.ndarray  # (pairs, quantities) in the order asked for


def repeat_pairs(data: AnalysisInput, names: Sequence[str]) -> RepeatPairs:
    """Every baseline candidate against every scored measurement of the return visit:
    the posture and arm position of the main analysis, on two days. A change of PAT
    needs the same ECG orientation, as everywhere (SAP section 5)."""
    subject, bp, change = [], [], []
    has_all = _has(names)
    for person in data.people:
        for first, later in product(*primary_candidates(person)):
            cuffs = data.cuff_of(first), data.cuff_of(later)
            signals = data.features_of(first), data.features_of(later)
            if (
                later.date_time.date() <= first.date_time.date()
                or not all(is_valid_cuff(*cuff) for cuff in cuffs)
                or any(features is None for features in signals)
            ):
                continue
            delta = compute_delta_features(*signals)
            if has_all(delta):
                subject.append(person.pid)
                bp.append(np.subtract(cuffs[1], cuffs[0]))
                change.append([getattr(delta, name) for name in names])
    return RepeatPairs(
        np.array(subject, dtype=str),
        np.array(bp, dtype=float).reshape(-1, 2),
        np.array(change, dtype=float).reshape(-1, len(names)),
    )
