"""Boundary search of the type I error check of paper 1 (SAP paper 1 section 7).

Only the rules: which grid points to run next, where the boundary is, and whether a
recorded table is the one these rules lead to. The simulation searches with them and
the lock module replays the search recorded in the decision file, so there is one
implementation. Nothing is simulated and no file is opened here.

A search moves one parameter, c or k, from 0 (the side of H0) upwards. The value of
a grid point is the mean over the runs of theta (scenario 1) or theta zero (scenario
2), with two one-sided 95 % Monte Carlo bounds:

1. coarse grid from 0; U is its first point whose upper bound is <= 0. Without one
   the grid is doubled once with the same step ("extension"); still without one the
   boundary is not bracketed;
2. L is the last point before U whose lower bound is > 0, or 0 without such a point;
3. fine grid from L to U; the boundary is its first point with an upper bound <= 0
   (U at the latest: a point that was run before keeps its numbers).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import math

import numpy as np

GRID_EXTENSIONS = 1  # how often the coarse grid may be doubled
PARAMETERS = {1: "c", 2: "k"}  # what each scenario moves
GRID_ROW_KEYS = frozenset(
    {"stage", "value", "n_runs", "estimate", "mc_se", "mc_lower95", "mc_upper95"}
)


@dataclass(frozen=True)
class SearchState:
    """Where a search stands: the points to run next, or its result."""

    stage: str | None = None  # "coarse", "extension", "fine"; None: it is over
    values: tuple[float, ...] = ()
    value: float | None = None  # the boundary; None when it is not bracketed
    lower_value: float | None = None  # L; None when the fine grid starts from 0


def grid_values(start: float, stop: float, step: float) -> tuple[float, ...]:
    """start, start + step, ..., stop, without the rounding of repeated sums."""
    count = round((stop - start) / step)
    return tuple(round(start + i * step, 10) for i in range(count + 1))


def coarse_values(steps: Mapping[str, float]) -> tuple[float, ...]:
    return grid_values(0.0, steps["coarse_max"], steps["coarse_step"])


def monte_carlo(per_run) -> tuple[float, float]:
    """Mean over the runs and its Monte Carlo SE (SD with ddof 1 over sqrt(runs))."""
    values = np.asarray(per_run, dtype=float)
    return float(values.mean()), float(values.std(ddof=1) / math.sqrt(values.size))


def grid_row(stage: str, value: float, run_means, z: float) -> dict:
    """One grid point from the mean of every run at it."""
    estimate, mc_se = monte_carlo(run_means)
    return {
        "stage": stage,
        "value": value,
        "n_runs": len(run_means),
        "estimate": estimate,
        "mc_se": mc_se,
        "mc_lower95": estimate - z * mc_se,
        "mc_upper95": estimate + z * mc_se,
    }


def search_state(rows: Sequence[Mapping], steps: Mapping[str, float]) -> SearchState:
    """The next points of a search whose points so far are ``rows``, or its result.

    ``steps`` is the grid of the parameter in the analysis config
    (``type_one_error.grid``): ``coarse_max``, ``coarse_step``, ``fine_step``.
    """
    stages = {row["stage"] for row in rows}
    if "coarse" not in stages:
        return SearchState("coarse", coarse_values(steps))
    scanned = [row for row in rows if row["stage"] != "fine"]
    first = next((i for i, row in enumerate(scanned) if row["mc_upper95"] <= 0), None)
    if first is None:
        if "extension" in stages:
            return SearchState()
        top = steps["coarse_max"]
        doubled = grid_values(top, 2 * top, steps["coarse_step"])
        return SearchState("extension", doubled[1:])
    lower = next(
        (row["value"] for row in reversed(scanned[:first]) if row["mc_lower95"] > 0),
        None,
    )
    if "fine" not in stages:
        upper = scanned[first]["value"]
        fine = grid_values(lower or 0.0, upper, steps["fine_step"])
        return SearchState("fine", fine, lower_value=lower)
    value = next(
        row["value"]
        for row in rows
        if row["stage"] == "fine" and row["mc_upper95"] <= 0
    )
    return SearchState(value=value, lower_value=lower)


def sign_changes(rows: Sequence[Mapping]) -> int:
    """How often the estimate changes sign from the smallest to the largest value of
    all points run; a point at exactly 0 is skipped."""
    by_value = {row["value"]: row["estimate"] for row in rows}
    signs = [by_value[v] > 0 for v in sorted(by_value) if by_value[v] != 0]
    return sum(a != b for a, b in zip(signs, signs[1:]))


def boundary_entry(
    rho: float,
    outcome: str,
    scenario: int,
    grid: Sequence[Mapping],
    state: SearchState,
    boundary_c: float | None,
) -> dict:
    """One element of ``boundaries`` in the decision file (SAP section 2) from a
    finished search. An empty ``grid`` means it was not run, because a boundary of
    scenario 1 is not bracketed. ``boundary_c`` is the c of scenario 1, which
    scenario 2 keeps."""
    entry = {
        "rho": rho,
        "outcome": outcome,
        "scenario": scenario,
        "parameter": PARAMETERS[scenario],
        "c": None,
        "k": None,
        "estimate": None,
        "mc_se": None,
        "mc_lower95": None,
        "mc_upper95": None,
        "bracketed": state.value is not None,
        "bracket_lower_value": state.lower_value,
        "sign_changes": sign_changes(grid) if grid else None,
        "grid": list(grid),
        "leave_largest_source_out": None,
    }
    if state.value is None:
        return entry
    at = next(row for row in grid if row["value"] == state.value)
    c, k = (state.value, 1.0) if scenario == 1 else (boundary_c, state.value)
    return entry | {
        "c": c,
        "k": k,
        **{key: at[key] for key in ("estimate", "mc_se", "mc_lower95", "mc_upper95")},
    }


def _check_row(row: object, n_runs: int, z: float) -> None:
    if not isinstance(row, Mapping) or set(row) != GRID_ROW_KEYS:
        raise ValueError(f"a grid point needs exactly {sorted(GRID_ROW_KEYS)}")
    numbers = [row[key] for key in sorted(GRID_ROW_KEYS - {"stage"})]
    if not all(
        isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)
        for x in numbers
    ):
        raise ValueError("a grid point has a value that is not a finite number")
    if row["n_runs"] != n_runs:
        raise ValueError(f"a grid point has {row['n_runs']} runs, not {n_runs}")
    # The same sums as in ``grid_row``, and JSON keeps every bit: no tolerance, since
    # the sign of a bound decides the search.
    half = z * row["mc_se"]
    if (
        half < 0
        or row["mc_lower95"] != row["estimate"] - half
        or row["mc_upper95"] != row["estimate"] + half
    ):
        raise ValueError("the bounds of a grid point are not estimate +/- z x SE")


def replay_search(
    rows: Sequence[Mapping], steps: Mapping[str, float], *, n_runs: int, z: float
) -> SearchState:
    """The result of a finished search with the table ``rows``.

    ValueError when the rules would have led to another table: a point missing, one
    too many or out of order, another number of runs, bounds that do not follow from
    the estimate, or two entries for one value that disagree.
    """
    numbers: dict[float, dict] = {}
    for row in rows:
        _check_row(row, n_runs, z)
        without_stage = {key: x for key, x in row.items() if key != "stage"}
        if numbers.setdefault(row["value"], without_stage) != without_stage:
            raise ValueError(f"two different results for the value {row['value']}")
    done = 0
    while (state := search_state(rows[:done], steps)).stage is not None:
        block = rows[done : done + len(state.values)]
        if [(row["stage"], row["value"]) for row in block] != [
            (state.stage, value) for value in state.values
        ]:
            raise ValueError(
                f"the {state.stage} grid is not {state.values[0]} to "
                f"{state.values[-1]} in {len(state.values)} points"
            )
        done += len(block)
    if done != len(rows):
        raise ValueError("grid points after the end of the search")
    return state
