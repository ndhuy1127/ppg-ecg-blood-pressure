"""Type I error check and power table of paper 1 on simulated blood pressure
(SAP paper 1 section 7).

The signals (time, change of four PPG features, delta PAT) come from the development
people; every blood pressure is drawn from a seed. No real label is read here. Each
run goes through the code of the analysis: ``paper1_models.cross_fit``,
``paper1_inference.subject_mae`` and ``one_sided_tests``. Registered values come from the
analysis config in force, never from constants of this module.

One simulated person takes the signals of one development person ("source"), drawn
with replacement, and gets a new id, baseline pressure, person and day part and cuff
errors. For outcome j, with z the z-scores over the rows of all sources::

    true change = k x (z_time + sum of 4 z_PPG + c x z_dPAT) + gamma x z_baseline
                  + person part (+ day part, CAS-BP)

The labels add one error per physical cuff measurement, used again wherever that
measurement is used again. ``gamma`` removes what the observed baseline alone would
say about the observed change. Labels are linear in c and k and a run draws the same
numbers at every grid point, so the points of a stage are the outcome columns of one
``cross_fit``.

- ``Simulation``: who is simulated and one run of it. At Gate C ``rows`` is None and
  everybody has the rows of their source; for the decision the rows, folds and
  shared cuffs are those of the counts file.
- ``Workers``: the runs over processes, one BLAS thread each. A run depends on its
  number only, so the result does not depend on the number of processes.
- ``size_check``: boundaries, check on the two seed sets and decision; the fields of
  the decision file ``paper1-decision-level-v1``.
- ``null_side_check``, ``power_table``, ``signal_retention``: reported at Gate C only.
"""

from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
import contextlib
from dataclasses import dataclass, replace
from fractions import Fraction
from functools import cached_property, lru_cache
from itertools import pairwise, repeat
import math
import multiprocessing
import os
import time

import numpy as np

from software.data_io.paper1_guard import (
    ALPHA_PRIME_HALF_MAP,
    EXPECTED_OUTCOMES,
    EXPECTED_SCENARIOS,
    EXPECTED_SEED_SETS,
    EXPECTED_SIZE_A_VALUES,
    NOMINAL_ALPHA_STR,
    NOMINAL_HALF_ALPHA_STR,
    clopper_pearson_upper_95,
    decision_from_size_runs,
)
from software.evaluation.paper1_boundary import (
    PARAMETERS,
    SearchState,
    boundary_entry,
    coarse_values,
    grid_row,
    monte_carlo,
    search_state,
)
from software.evaluation.paper1_inference import (
    holm_two,
    one_sided_tests,
    subject_mae,
)
from software.evaluation.paper1_models import (
    column_sd,
    cross_fit,
    outer_folds,
    plan_folds,
)
from software.evaluation.rq1_sensitivity import draw_counts

OUTCOMES = EXPECTED_OUTCOMES
# Cuff measurements averaged into one label (SAP sections 3.2 and 3.3).
CUFFS_PER_LABEL = {"aurora_bp": 1, "cas_bp": 2}
N_FEATURES = 6  # time, four PPG changes, delta PAT (last)
RUNS_PER_TASK = 25
BLAS_THREAD_VARIABLES = (
    "OPENBLAS_NUM_THREADS",
    "OMP_NUM_THREADS",
    "MKL_NUM_THREADS",
)
Point = tuple[float, float]  # (c, k)


@dataclass(frozen=True)
class PersonRows:
    """The scored rows of one person; days and cuffs numbered within the person."""

    day: np.ndarray  # (rows,) position of the later day
    day_slot: np.ndarray  # (rows,) 0, 1, ... over the days that have rows
    cuffs: np.ndarray  # (rows, cuffs per label), in time after the baseline cuffs
    n_days: int
    n_cuffs: int  # the baseline ones included


def person_rows(
    rows_by_day: Sequence[int],
    shared_pairs: Sequence[Sequence[int]] = (),
    *,
    cuffs_per_label: int,
) -> PersonRows:
    """``rows_by_day`` and ``shared_pairs`` as in the counts file: ``[day, i, i + 1]``
    says the cuff after row i of that day is the one before row i + 1."""
    shared = {(day, later) for day, _, later in shared_pairs}
    day, day_slot, cuffs = [], [], []
    n_days, n_cuffs = 0, cuffs_per_label
    for position, n_rows in enumerate(rows_by_day):
        for j in range(1, n_rows + 1):
            reused = [cuffs[-1][-1]] if (position, j) in shared else []
            new = range(n_cuffs, n_cuffs + cuffs_per_label - len(reused))
            n_cuffs += len(new)
            cuffs.append([*reused, *new])
            day.append(position)
            day_slot.append(n_days)
        n_days += n_rows > 0
    return PersonRows(
        np.array(day, dtype=int),
        np.array(day_slot, dtype=int),
        np.array(cuffs, dtype=int).reshape(-1, cuffs_per_label),
        n_days,
        n_cuffs,
    )


@dataclass(frozen=True)
class SourcePerson:
    """One development person with a usable baseline and a usable later row."""

    pid: str
    rows: PersonRows
    features: np.ndarray  # (rows, 6)


@dataclass(frozen=True)
class _Layout:
    """The rows of all simulated people that have rows, one after the other."""

    person: np.ndarray  # (rows,) index among the people with rows
    day: np.ndarray
    day_slot: np.ndarray  # (rows,) index among the days with rows of all people
    row_cuffs: np.ndarray  # (rows, cuffs per label) index among all cuff measurements
    baseline_cuffs: np.ndarray  # (people, cuffs per label)
    n_day_slots: int
    n_cuffs: int


def _layout(people: Sequence[PersonRows]) -> _Layout:
    n_rows = [len(rows.day) for rows in people]
    first_slot = np.cumsum([0, *(rows.n_days for rows in people)])
    first_cuff = np.cumsum([0, *(rows.n_cuffs for rows in people)])
    row_cuffs = np.concatenate([rows.cuffs for rows in people])
    return _Layout(
        person=np.repeat(np.arange(len(people)), n_rows),
        day=np.concatenate([rows.day for rows in people]),
        day_slot=np.concatenate([rows.day_slot for rows in people])
        + np.repeat(first_slot[:-1], n_rows),
        row_cuffs=row_cuffs + np.repeat(first_cuff[:-1], n_rows)[:, None],
        baseline_cuffs=first_cuff[:-1, None] + np.arange(row_cuffs.shape[1]),
        n_day_slots=int(first_slot[-1]),
        n_cuffs=int(first_cuff[-1]),
    )


@dataclass(frozen=True)
class Draw:
    """One simulated dataset; ``labels`` turns it into observed changes."""

    subject: np.ndarray  # (rows,) id
    day: np.ndarray
    features: np.ndarray  # (rows, 6) as the analysis would see them
    baseline: np.ndarray  # (rows, outcomes) observed baseline pressure
    signal: np.ndarray  # (rows,) z_time + sum of 4 z_PPG
    pat: np.ndarray  # (rows,) z_dPAT
    other: np.ndarray  # (rows, outcomes) the part of the observed change without k

    def labels(self, outcome: int, points: Sequence[Point], coefficient: float):
        """(rows, points) observed change of one outcome at every (c, k)."""
        c, k = np.array(points, dtype=float).T
        explained = self.signal[:, None] + c * self.pat[:, None]
        return coefficient * k * explained + self.other[:, [outcome]]


@lru_cache(maxsize=1)
def bootstrap_counts(n: int, draws: int, seed: int) -> np.ndarray:
    """The draws of section 7 for n people, the same as in the analysis."""
    return draw_counts(draws, n, np.random.Generator(np.random.PCG64(seed)))


@dataclass(frozen=True)
class Simulation:
    """Who is simulated, from which sources, with which registered values."""

    config: Mapping  # the analysis config in force
    dataset: str
    sources: tuple[SourcePerson, ...]  # sorted by id
    ids: tuple[str, ...]  # everybody simulated, sorted; all of them get a fold
    rows: tuple[PersonRows | None, ...] | None  # one per id, None without a row

    @classmethod
    def of_size(cls, config, dataset, sources, n: int) -> "Simulation":
        """Gate C: ``n`` people, each with exactly the rows of their source."""
        width = len(str(n - 1))
        ids = tuple(f"{i:0{width}d}" for i in range(n))
        return cls(config, dataset, tuple(sources), ids, None)

    @classmethod
    def from_counts(cls, config, dataset, sources, block) -> "Simulation":
        """The people of one protocol block of a checked counts file."""
        rows = tuple(
            person_rows(
                person["scored_rows_by_day"],
                person.get("shared_cuff_pairs", ()),
                cuffs_per_label=CUFFS_PER_LABEL[dataset],
            )
            if sum(person["scored_rows_by_day"])
            else None
            for person in block
        )
        ids = tuple(person["pid"] for person in block)
        return cls(config, dataset, tuple(sources), ids, rows)

    def without_largest_source(self) -> "Simulation | None":
        """The same people from the other sources: the one with the most rows is left
        out, the smallest id on a tie. None when there is only one source."""
        largest = min(self.sources, key=lambda s: (-len(s.rows.day), s.pid))
        others = tuple(s for s in self.sources if s is not largest)
        return replace(self, sources=others) if others else None

    @cached_property
    def outer(self) -> dict[str, int]:
        return outer_folds(self.ids, self.config["seeds"]["outer"])

    @cached_property
    def with_rows(self) -> np.ndarray:
        """Ids of the people that have a scored row, in order."""
        if self.rows is None:
            return np.array(self.ids)
        named = zip(self.ids, self.rows, strict=True)
        return np.array([pid for pid, rows in named if rows is not None])

    @cached_property
    def n_estimable(self) -> int:
        """People that get an out-of-fold prediction (N_train rule of section 6)."""
        seed_inner = self.config["seeds"]["inner"]
        return plan_folds(self.with_rows, self.outer, seed_inner).n_predicted

    @cached_property
    def _pool(self):
        """Source rows on top of each other, and where every source starts."""
        features = np.concatenate([source.features for source in self.sources])
        starts = np.cumsum([0, *(len(source.features) for source in self.sources)])
        return features, starts

    @cached_property
    def _z_scale(self):
        features, _ = self._pool
        return features.mean(axis=0), column_sd(features)

    def z_scores(self, features: np.ndarray) -> np.ndarray:
        """z-scores of the generator: mean and SD over the rows of all sources."""
        mean, scale = self._z_scale
        moved = features - mean
        return np.divide(moved, scale, out=np.zeros_like(moved), where=scale > 0)

    @cached_property
    def _fixed_layout(self) -> _Layout:
        return _layout([rows for rows in self.rows if rows is not None])

    @cached_property
    def _candidates(self):
        """``(count, table)``: the source rows a target row of (source, day) can take
        its signals from: those of that day, or all rows of the source without one."""
        _, starts = self._pool
        n_days = 1 + int(self._fixed_layout.day.max())
        lists = [
            [
                start
                + (
                    same
                    if (same := np.flatnonzero(s.rows.day == day)).size
                    else np.arange(len(s.rows.day))
                )
                for day in range(n_days)
            ]
            for s, start in zip(self.sources, starts)
        ]
        count = np.array([[rows.size for rows in days] for days in lists])
        table = np.zeros((*count.shape, count.max()), dtype=int)
        for s, days in enumerate(lists):
            for day, rows in enumerate(days):
                table[s, day, : rows.size] = rows
        return count, table

    @cached_property
    def _labels(self) -> dict[str, np.ndarray]:
        """Registered means and SDs, one value per outcome, and gamma."""
        generator = self.config["type_one_error"]["generator"]
        values = {
            name: np.array([generator[name][outcome] for outcome in OUTCOMES])
            for name in (
                "bp_baseline_mean",
                "bp_baseline_sd",
                "person_sd",
                "day_sd_cas_bp",
                "cuff_error_sd",
            )
        }
        # Baseline and scored rows are on different days, so they share no cuff:
        # gamma = Var(E0) / SD(baseline), E0 the mean error of the baseline cuffs.
        variance = values["cuff_error_sd"] ** 2 / CUFFS_PER_LABEL[self.dataset]
        values["gamma"] = variance / values["bp_baseline_sd"]
        return values

    def draw(self, seed: int, rho: float, run: int) -> Draw:
        """Run ``run``: one stream of its own, arrays drawn in the registered order."""
        key = self.config["type_one_error"]["spawn_key"]
        spawn_key = (
            key["dataset"][self.dataset],
            key["rho"][str(float(rho))],
            len(self.ids),
            run,
        )
        rng = np.random.Generator(
            np.random.PCG64(np.random.SeedSequence(seed, spawn_key=spawn_key))
        )
        pool, starts = self._pool
        source = rng.integers(0, len(self.sources), size=self.with_rows.size)
        if self.rows is None:
            layout = _layout([self.sources[s].rows for s in source])
            taken = np.concatenate(
                [np.arange(starts[s], starts[s + 1]) for s in source]
            )
        else:
            layout = self._fixed_layout
            count, table = self._candidates
            of_row = source[layout.person]
            taken = table[
                of_row, layout.day, rng.integers(0, count[of_row, layout.day])
            ]
        features = pool[taken]
        if self.dataset == "cas_bp":  # nominal days of the simulated row
            days = np.array(self.config["cas_bp"]["scored_days"], dtype=float)
            features[:, 0] = days[layout.day]

        def pairs(lines: int) -> np.ndarray:
            z = rng.standard_normal((lines, 2))
            return np.column_stack(
                [z[:, 0], rho * z[:, 0] + math.sqrt(1 - rho**2) * z[:, 1]]
            )

        sd = self._labels
        true_baseline = pairs(self.with_rows.size)
        change = sd["gamma"] * true_baseline
        change = change + sd["person_sd"] * pairs(self.with_rows.size)
        other = change[layout.person]
        if self.dataset == "cas_bp":
            day_part = sd["day_sd_cas_bp"] * pairs(layout.n_day_slots)
            other = other + day_part[layout.day_slot]
        cuff_error = sd["cuff_error_sd"] * pairs(layout.n_cuffs)
        baseline_error = cuff_error[layout.baseline_cuffs].mean(axis=1)
        other = other + cuff_error[layout.row_cuffs].mean(axis=1)
        other = other - baseline_error[layout.person]
        baseline = (
            sd["bp_baseline_mean"]
            + sd["bp_baseline_sd"] * true_baseline
            + baseline_error
        )
        z = self.z_scores(features)
        return Draw(
            subject=self.with_rows[layout.person],
            day=layout.day,
            features=features,
            baseline=baseline[layout.person],
            signal=z[:, :-1].sum(axis=1),
            pat=z[:, -1],
            other=other,
        )

    def run(
        self,
        seed: int,
        rho: float,
        run: int,
        points: Sequence[Sequence[Point]],
        p_values: bool = False,
    ) -> list[np.ndarray]:
        """One run at the points of each outcome: per outcome a (points, 4) array of
        mean d_s, mean d⁰_s, p_d and p_d⁰ (the last two NaN without ``p_values``).

        d_s = MAE_s(PPG + delta PAT) - MAE_s(PPG), d⁰_s the same against zero change,
        over the people that get a prediction, in the order of their ids.
        """
        draw = self.draw(seed, rho, run)
        seeds, inference = self.config["seeds"], self.config["inference"]
        coefficient = self.config["type_one_error"]["generator"][
            "coefficient_mmhg_per_sd"
        ]
        people = (draw.subject, draw.day)
        results = []
        for outcome, of_outcome in enumerate(points):
            result = np.full((len(of_outcome), 4), np.nan)
            results.append(result)
            if not of_outcome:
                continue
            y = draw.labels(outcome, of_outcome, coefficient)
            x = np.column_stack([draw.baseline[:, outcome], draw.features])
            ppg = cross_fit(x[:, :-1], y, *people, self.outer, seeds["inner"])
            full = cross_fit(x, y, *people, self.outer, seeds["inner"])
            scored = np.isfinite(full.prediction[:, 0])
            mae_full, mae_ppg, mae_zero = (
                subject_mae(error[scored], *(a[scored] for a in people))[1]
                for error in (full.prediction - y, ppg.prediction - y, -y)
            )
            # One row per sample of d_s, then of d⁰_s; one sample per point.
            samples = np.hstack([mae_full - mae_ppg, mae_full - mae_zero]).T
            result[:, :2] = samples.mean(axis=1).reshape(2, -1).T
            if p_values:
                counts = bootstrap_counts(
                    samples.shape[1], inference["bootstrap_draws"], seeds["boot"]
                )
                p = [test.p for test in one_sided_tests(samples, counts)]
                result[:, 2:] = np.reshape(p, (2, -1)).T
        return results


def synthetic_sources(
    dataset: str, n_people: int, *, seed: int = 0, days=(7.0, 14.0, 21.0)
) -> tuple[SourcePerson, ...]:
    """Made-up sources (SYNTHETIC) for tests and for timing a run."""
    rng = np.random.default_rng(seed)
    sources = []
    for i in range(n_people):
        rows_by_day = [1] if dataset == "aurora_bp" else rng.integers(0, 4, 3).tolist()
        if not sum(rows_by_day):
            rows_by_day[0] = 1
        pairs = [
            [day, j, j + 1]
            for day, n in enumerate(rows_by_day)
            for j in range(1, n)
            if rng.random() < 0.6
        ]
        rows = person_rows(rows_by_day, pairs, cuffs_per_label=CUFFS_PER_LABEL[dataset])
        features = rng.normal(size=(len(rows.day), N_FEATURES))
        features *= [0.1, 12.0, 15.0, 0.3, 6.0, 9.0]
        # Part of delta PAT follows the PPG changes, as heart rate would make it.
        features[:, -1] -= 0.5 * features[:, 4]
        features[:, 0] += 1.0
        if dataset == "cas_bp":
            features[:, 0] = np.array(days)[rows.day]
        sources.append(SourcePerson(f"s{i:03d}", rows, features))
    return tuple(sources)


# ---------------------------------------------------------------------------
# Many runs
# ---------------------------------------------------------------------------


def _run_block(simulation, seed, rho, runs, points, p_values):
    results = [simulation.run(seed, rho, int(r), points, p_values) for r in runs]
    return [np.stack(of_outcome) for of_outcome in zip(*results)]


@contextlib.contextmanager
def _one_blas_thread():
    """Processes started inside read these variables when they load NumPy."""
    before = {name: os.environ.get(name) for name in BLAS_THREAD_VARIABLES}
    os.environ.update(dict.fromkeys(BLAS_THREAD_VARIABLES, "1"))
    try:
        yield
    finally:
        for name, value in before.items():
            if value is None:
                del os.environ[name]
            else:
                os.environ[name] = value


class Workers:
    """``with Workers(n) as workers``: runs over n processes; 0 stays in this one."""

    def __init__(self, processes: int):
        self.processes = processes
        self._pool: ProcessPoolExecutor | None = None
        self._stack = contextlib.ExitStack()

    def __enter__(self) -> "Workers":
        if self.processes:
            self._stack.enter_context(_one_blas_thread())
            self._pool = self._stack.enter_context(
                ProcessPoolExecutor(
                    self.processes, mp_context=multiprocessing.get_context("spawn")
                )
            )
        return self

    def __exit__(self, *exc) -> None:
        if self._pool is not None:
            self._pool.shutdown(cancel_futures=True)
            self._pool = None
        self._stack.close()

    def run(
        self,
        simulation: Simulation,
        seed: int,
        rho: float,
        n_runs: int,
        points: Sequence[Sequence[Point]],
        p_values: bool = False,
    ) -> list[np.ndarray]:
        """Runs 0 ... n_runs - 1: per outcome a (runs, points, 4) array, the columns
        of ``Simulation.run``."""
        blocks = np.array_split(np.arange(n_runs), math.ceil(n_runs / RUNS_PER_TASK))
        spread = map if self._pool is None else self._pool.map
        parts = list(
            spread(
                _run_block,
                repeat(simulation),
                repeat(seed),
                repeat(rho),
                blocks,
                repeat(points),
                repeat(p_values),
            )
        )
        return [np.concatenate(of_outcome) for of_outcome in zip(*parts)]


# ---------------------------------------------------------------------------
# The check of the size of both component tests
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SizeCheck:
    """Result of ``size_check``. ``fields`` are those of the decision file that come
    from the simulation; ``p_values[seed_set, rho]`` is (runs, outcomes, scenarios,
    2): p_d and p_d⁰ at the boundary of each scenario (empty after an early stop)."""

    fields: dict
    p_values: dict


def _stopped(reason_code: str, n_sources: int | None, **known) -> SizeCheck:
    """A check that ends before the size runs: the parts not run are null."""
    fields = {
        "n_source_subjects": n_sources,
        "boundaries": None,
        "size_runs": None,
        "criteria": None,
        "alpha_prime_search": None,
        "diagnostics": None,
        "status": "descriptive_only",
        "reason_code": reason_code,
        "alpha_one_sided": None,
        "holm_levels": None,
        **known,
    }
    return SizeCheck(fields, {})


def not_run(reason_code: str) -> SizeCheck:
    """The result when the check may not run at all (technical acceptance failed)."""
    return _stopped(reason_code, None)


def _search(simulation, workers, rho, scenario, fixed_c) -> dict[str, tuple]:
    """The boundary search of one scenario: per outcome its grid and end state."""
    size = simulation.config["type_one_error"]
    steps = size["grid"][PARAMETERS[scenario]]
    tables = {outcome: [] for outcome in OUTCOMES}
    while True:
        states = {o: search_state(rows, steps) for o, rows in tables.items()}
        if all(state.stage is None for state in states.values()):
            return {o: (tables[o], states[o]) for o in OUTCOMES}
        known = {o: {row["value"]: row for row in tables[o]} for o in OUTCOMES}
        new = {o: [v for v in states[o].values if v not in known[o]] for o in OUTCOMES}
        points = [
            [(v, 1.0) if scenario == 1 else (fixed_c[o], v) for v in new[o]]
            for o in OUTCOMES
        ]
        results = [np.empty((0, 0, 2))] * len(OUTCOMES)
        if any(points):
            results = workers.run(
                simulation,
                simulation.config["seeds"]["size_boundary"],
                rho,
                size["runs_per_grid_point"],
                points,
            )
        for o, runs in zip(OUTCOMES, results, strict=True):
            column = dict(zip(new[o], runs[:, :, scenario - 1].T, strict=True))
            # A fine point that is a coarse one keeps its numbers.
            tables[o] += [
                {**known[o][v], "stage": states[o].stage}
                if v in known[o]
                else grid_row(states[o].stage, v, column[v], size["z_one_sided"])
                for v in states[o].values
            ]


def find_boundaries(
    simulation: Simulation, workers: Workers, log: Callable[[str], None] = print
) -> list[dict]:
    """The eight entries of ``boundaries``: every rho, outcome and scenario. Scenario
    2 is not run when a boundary of scenario 1 is not bracketed."""
    rhos = simulation.config["type_one_error"]["rho"]
    entries = {}
    for scenario in EXPECTED_SCENARIOS:
        go_on = all(entry["bracketed"] for entry in entries.values())
        for rho in rhos:
            fixed_c = dict.fromkeys(OUTCOMES)
            if scenario == 2:
                fixed_c = {o: entries[rho, o, 1]["c"] for o in OUTCOMES}
            found = dict.fromkeys(OUTCOMES, ([], SearchState()))
            if go_on:
                found = _search(simulation, workers, rho, scenario, fixed_c)
            for o in OUTCOMES:
                entry = boundary_entry(rho, o, scenario, *found[o], fixed_c[o])
                entries[rho, o, scenario] = entry
                log(
                    f"  boundary rho={rho} {o} scenario {scenario}: "
                    f"{entry['parameter']}={entry[entry['parameter']]}"
                )
    return [entries[rho, o, s] for rho in rhos for o in OUTCOMES for s in (1, 2)]


def _boundary_points(boundaries: Sequence[Mapping], rho: float) -> list[list[Point]]:
    """Per outcome the (c, k) of the boundary of scenario 1 and of scenario 2."""
    return [
        [
            (entry["c"], entry["k"])
            for entry in boundaries
            if entry["rho"] == rho and entry["outcome"] == outcome
        ]
        for outcome in OUTCOMES
    ]


def _leave_largest_source_out(simulation, workers, boundaries) -> None:
    """Run every boundary again without the source that has the most rows; the
    z-scores of the generator are those of the sources that are left."""
    reduced = simulation.without_largest_source()
    if reduced is None:
        return
    size, seeds = simulation.config["type_one_error"], simulation.config["seeds"]
    for rho in size["rho"]:
        results = workers.run(
            reduced,
            seeds["size_boundary"],
            rho,
            size["runs_per_grid_point"],
            _boundary_points(boundaries, rho),
        )
        for entry in boundaries:
            if entry["rho"] != rho:
                continue
            of_outcome = results[OUTCOMES.index(entry["outcome"])]
            s = entry["scenario"] - 1  # the point and the column of the scenario
            estimate, mc_se = monte_carlo(of_outcome[:, s, s])
            entry["leave_largest_source_out"] = {
                "value": entry[entry["parameter"]],
                "estimate": estimate,
                "mc_se": mc_se,
            }


def _rejections(p_values: Mapping[tuple[str, float], np.ndarray]) -> list[dict]:
    """``size_runs``: how often each component test rejects at its own boundary."""
    entries = []
    for (seed_set, rho), p in p_values.items():
        for j, outcome in enumerate(OUTCOMES):
            for scenario in EXPECTED_SCENARIOS:
                component = p[:, j, scenario - 1, scenario - 1]
                for level in sorted(EXPECTED_SIZE_A_VALUES, key=float):
                    n_reject = int(np.count_nonzero(component <= float(level)))
                    entries.append(
                        {
                            "seed_set": seed_set,
                            "rho": rho,
                            "outcome": outcome,
                            "scenario": scenario,
                            "a": level,
                            "n_runs": len(component),
                            "n_reject": n_reject,
                            "cp_upper": clopper_pearson_upper_95(
                                n_reject, len(component)
                            ),
                        }
                    )
    return entries


def claims(p: np.ndarray, alpha: float) -> np.ndarray:
    """(runs, outcomes) whether each outcome is claimed after Holm; ``p`` is (runs,
    outcomes, 2) with p_d and p_d⁰, joined by their maximum (intersection-union)."""
    joined = p.max(axis=2)
    claimed = [tuple(holm_two(sbp, dbp, alpha).values()) for sbp, dbp in joined]
    return np.array(claimed).reshape(-1, len(OUTCOMES))


def _false_claims(p_values: Mapping[tuple[str, float], np.ndarray]) -> list[dict]:
    """How often the whole procedure claims anything when both outcomes sit at the
    boundary of a scenario, where every claim is false."""
    return [
        {
            "seed_set": seed_set,
            "rho": rho,
            "scenario": scenario,
            "alpha": alpha,
            "n_runs": len(p),
            "n_false": int(
                claims(p[:, :, scenario - 1], float(alpha)).any(axis=1).sum()
            ),
        }
        for (seed_set, rho), p in p_values.items()
        for scenario in EXPECTED_SCENARIOS
        for alpha in ALPHA_PRIME_HALF_MAP
    ]


def source_summary(simulation: Simulation) -> dict:
    """What the boundary of theta depends on: SD of the sum of the four PPG z-scores
    and R² of delta PAT on them and time, over the rows of all sources."""
    z = simulation.z_scores(simulation._pool[0])
    ppg_and_time, pat = z[:, :-1], z[:, -1]
    r_squared = None
    if pat.any():
        design = np.column_stack([np.ones(len(z)), ppg_and_time])
        residual = pat - design @ np.linalg.lstsq(design, pat, rcond=None)[0]
        r_squared = float(np.clip(1 - residual.var() / pat.var(), 0.0, 1.0))
    return {
        "sd_sum_ppg_features": float(z[:, 1:-1].sum(axis=1).std()),
        "r2_pat_on_ppg_and_time": r_squared,
    }


def size_check(
    simulation: Simulation,
    workers: Workers,
    *,
    source_pool_sha256: str,
    log: Callable[[str], None] = print,
) -> SizeCheck:
    """The type I error check of section 7 for one set of simulated people."""
    started = time.monotonic()
    n_sources = len(simulation.sources)
    if not n_sources:
        return _stopped("empty_source_pool", 0)
    if not simulation.n_estimable:
        return _stopped("no_estimable_subjects", n_sources)
    size, seeds = simulation.config["type_one_error"], simulation.config["seeds"]
    log(
        f"size check: {len(simulation.ids)} people, {simulation.n_estimable} "
        f"estimable, {n_sources} sources"
    )
    boundaries = find_boundaries(simulation, workers, log)
    diagnostics = {
        **source_summary(simulation),
        "n_estimable_subjects": simulation.n_estimable,
        "source_pool_sha256": source_pool_sha256,
        "false_claims": None,
    }
    if not all(entry["bracketed"] for entry in boundaries):
        diagnostics["elapsed_seconds"] = time.monotonic() - started
        return _stopped(
            "boundary_not_bracketed",
            n_sources,
            boundaries=boundaries,
            diagnostics=diagnostics,
        )
    _leave_largest_source_out(simulation, workers, boundaries)

    p_values = {}
    for seed_set in EXPECTED_SEED_SETS:
        for rho in size["rho"]:
            results = workers.run(
                simulation,
                seeds[f"size_{seed_set}"],
                rho,
                size["runs_per_check"],
                _boundary_points(boundaries, rho),
                p_values=True,
            )
            p_values[seed_set, rho] = np.stack(results, axis=1)[..., 2:]
            log(f"  size runs {seed_set} rho={rho} done")
    size_runs = _rejections(p_values)
    decision = decision_from_size_runs(size_runs)
    diagnostics["false_claims"] = _false_claims(p_values)
    diagnostics["elapsed_seconds"] = time.monotonic() - started
    log(
        f"  {decision.status}, level {decision.alpha_one_sided}, "
        f"{diagnostics['elapsed_seconds']:.0f} s"
    )
    fields = {
        "n_source_subjects": n_sources,
        "boundaries": boundaries,
        "size_runs": size_runs,
        "criteria": list(decision.criteria),
        "alpha_prime_search": decision.alpha_prime_search,
        "diagnostics": diagnostics,
        "status": decision.status,
        "reason_code": decision.reason_code,
        "alpha_one_sided": decision.alpha_one_sided,
        "holm_levels": decision.holm_levels and list(decision.holm_levels),
    }
    return SizeCheck(fields, p_values)


# ---------------------------------------------------------------------------
# Reported at Gate C only
# ---------------------------------------------------------------------------


def null_side_check(
    simulation: Simulation, check: SizeCheck, workers: Workers
) -> list[dict]:
    """Rejection rates deep in H0 (c = 0 for scenario 1, k = 0 for scenario 2) next
    to those at the boundary, for rho = 0 on the check seeds. The same runs are used,
    so the Monte Carlo SE is that of a paired difference; ``above_boundary`` marks a
    rate more than two of them higher, against the assumption of section 7."""
    size, seeds = simulation.config["type_one_error"], simulation.config["seeds"]
    results = workers.run(
        simulation,
        seeds["size_check"],
        0.0,
        size["runs_per_check"],
        [[(0.0, 1.0), (0.0, 0.0)]] * len(OUTCOMES),
        p_values=True,
    )
    entries = []
    for j, outcome in enumerate(OUTCOMES):
        for s in range(len(EXPECTED_SCENARIOS)):
            deep, boundary = (
                results[j][:, s, 2 + s],
                check.p_values["check", 0.0][:, j, s, s],
            )
            for level in (NOMINAL_HALF_ALPHA_STR, NOMINAL_ALPHA_STR):
                rejects, at_boundary = (p <= float(level) for p in (deep, boundary))
                difference, mc_se = monte_carlo(rejects.astype(float) - at_boundary)
                entries.append(
                    {
                        "outcome": outcome,
                        "scenario": s + 1,
                        "a": level,
                        "n_runs": len(deep),
                        "n_reject": int(rejects.sum()),
                        "n_reject_at_boundary": int(at_boundary.sum()),
                        "difference": difference,
                        "mc_se": mc_se,
                        "above_boundary": difference > 2 * mc_se,
                    }
                )
    return entries


def share_of(fraction: float, whole: int, rounding: Callable) -> int:
    """``rounding(fraction x whole)`` with the decimal the config shows, not its
    binary neighbour (0.6 x 5 is 3, not a hair above it)."""
    return rounding(Fraction(str(fraction)) * whole)


def interpolate(x: Sequence[float], y: Sequence[float], target: float) -> float | None:
    """y at ``target`` on the first pair of neighbouring points whose x hold it
    between them (an end counts); None outside the grid."""
    for (x0, y0), (x1, y1) in pairwise(zip(x, y, strict=True)):
        if min(x0, x1) <= target <= max(x0, x1):
            return y0 if x0 == x1 else y0 + (y1 - y0) * (target - x0) / (x1 - x0)
    return None


def power_table(
    simulation: Simulation,
    check: SizeCheck,
    workers: Workers,
    log: Callable[[str], None] = print,
) -> list[dict]:
    """Probability of a claim by share of people kept, for the sources of
    ``simulation`` (Aurora-BP, oscillometric). Reported only.

    Both outcomes have the same (c, k) in a cell. Scenario 1 moves c with k = 1;
    scenario 2 moves k with c at the larger of the two boundaries of scenario 1 found
    by ``check`` at the same rho, and is left out at a rho without both of them.
    ``claim_at`` reads the table at theta (theta zero) of -delta and -2 delta.
    """
    config = simulation.config
    power, size = config["power"], config["type_one_error"]
    levels = [NOMINAL_ALPHA_STR]
    if check.fields["status"] == "alpha_prime":
        levels.append(check.fields["alpha_one_sided"])
    largest_c = {}
    for rho in power["rho"]:
        found = [
            entry["c"]
            for entry in check.fields["boundaries"] or ()
            if entry["rho"] == rho and entry["scenario"] == 1
        ]
        if found and None not in found:
            largest_c[rho] = max(found)
    tables = []
    for name, denominator in power["denominators"].items():
        for retention in power["retention"]:
            n = share_of(retention, denominator, math.floor)
            people = Simulation.of_size(
                config, simulation.dataset, simulation.sources, n
            )
            for rho in power["rho"]:
                cells = {1: [(c, 1.0) for c in coarse_values(size["grid"]["c"])]}
                if rho in largest_c:
                    c = largest_c[rho]
                    cells[2] = [(c, k) for k in coarse_values(size["grid"]["k"])]
                points = [
                    point for of_scenario in cells.values() for point in of_scenario
                ]
                runs = np.stack(
                    workers.run(
                        people,
                        config["seeds"]["power"],
                        rho,
                        power["runs_per_cell"],
                        [points] * len(OUTCOMES),
                        p_values=True,
                    ),
                    axis=1,
                )  # (runs, outcomes, points, 4)
                first = 0
                for scenario, of_scenario in cells.items():
                    part = runs[:, :, first : first + len(of_scenario)]
                    first += len(of_scenario)
                    tables.append(
                        {
                            "denominator": name,
                            "retention": retention,
                            "n_subjects": n,
                            "rho": rho,
                            "scenario": scenario,
                            **_read_power(part, of_scenario, scenario, levels, config),
                        }
                    )
                log(f"  power {name} {retention} (n={n}) rho={rho} done")
    return tables


def _read_power(runs, points, scenario, levels, config) -> dict:
    """The cells of one line of the power table and the claims read off it."""
    n_runs = len(runs)
    claimed = {
        level: np.stack(
            [claims(runs[:, :, i, 2:], float(level)) for i in range(len(points))],
            axis=2,
        ).mean(axis=0)
        for level in levels
    }  # (outcomes, points)
    mean = runs[..., :2].mean(axis=0)  # (outcomes, points, theta / theta zero)
    mc_se = runs[..., :2].std(axis=0, ddof=1) / math.sqrt(n_runs)
    cells = [
        {
            "c": c,
            "k": k,
            **{
                outcome: {
                    "theta": float(mean[j, i, 0]),
                    "theta_mc_se": float(mc_se[j, i, 0]),
                    "theta_zero": float(mean[j, i, 1]),
                    "theta_zero_mc_se": float(mc_se[j, i, 1]),
                    "claimed": {level: float(claimed[level][j, i]) for level in levels},
                }
                for j, outcome in enumerate(OUTCOMES)
            },
        }
        for i, (c, k) in enumerate(points)
    ]
    claim_at = [
        {
            "outcome": outcome,
            "effect_mmhg": (effect := share * config["delta_mmhg"][outcome]),
            "level": level,
            "claimed": interpolate(
                mean[j, :, scenario - 1].tolist(), claimed[level][j].tolist(), effect
            ),
        }
        for j, outcome in enumerate(OUTCOMES)
        for share in config["power"]["targets_in_delta"]
        for level in levels
    ]
    return {"n_runs": n_runs, "cells": cells, "claim_at": claim_at}


def signal_retention(usable: Sequence[bool], config: Mapping) -> dict:
    """f_signal: the share of development people with a baseline-scored pair in the
    file structure whose signals give one too, with a percentile bootstrap interval
    over people (``usable`` in the order of their ids; draws of section 7)."""
    values = np.asarray(usable, dtype=float)
    n = values.size
    if not n:
        return {"n_structure": 0, "n_usable": 0, "share": None, "interval95": None}
    counts = bootstrap_counts(
        n, config["inference"]["bootstrap_draws"], config["seeds"]["boot"]
    )
    draws = counts @ values / n
    return {
        "n_structure": n,
        "n_usable": int(values.sum()),
        "share": float(values.mean()),
        "interval95": [float(q) for q in np.quantile(draws, [0.025, 0.975])],
    }
