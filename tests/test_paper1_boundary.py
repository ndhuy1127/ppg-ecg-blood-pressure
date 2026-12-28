"""Tests of software/evaluation/paper1_boundary.py (SAP paper 1 section 7, "lưới và
tìm biên"); every table here is made up."""

import json
from pathlib import Path

import numpy as np
import pytest

from software.evaluation.paper1_boundary import (
    coarse_values,
    grid_row,
    grid_values,
    replay_search,
    search_state,
    sign_changes,
)

CONFIG = json.loads(
    (
        Path(__file__).resolve().parents[1] / "configs/analysis/paper1_analysis_v1.json"
    ).read_text(encoding="utf-8")
)["type_one_error"]
GRID, Z = CONFIG["grid"], CONFIG["z_one_sided"]
N_RUNS = 2000


def row(stage, value, estimate, se=0.01):
    return {
        "stage": stage,
        "value": value,
        "n_runs": N_RUNS,
        "estimate": estimate,
        "mc_se": se,
        "mc_lower95": estimate - Z * se,
        "mc_upper95": estimate + Z * se,
    }


def search(theta, parameter="c", se=0.01):
    """Every row of a search on a known curve ``theta(value)``."""
    rows = []
    while (state := search_state(rows, GRID[parameter])).stage is not None:
        rows += [row(state.stage, value, theta(value), se) for value in state.values]
    return rows, state


def test_grids_are_the_registered_ones_without_rounding_noise():
    assert coarse_values(GRID["c"]) == (0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0)
    assert coarse_values(GRID["k"]) == (0.0, 0.25, 0.5, 0.75, 1.0, 1.25, 1.5)
    assert grid_values(0.5, 1.0, 0.1) == (0.5, 0.6, 0.7, 0.8, 0.9, 1.0)
    # A fine value meets a coarse one exactly, or it would be run twice.
    assert set(coarse_values(GRID["k"])) <= set(grid_values(0.0, 1.5, 0.05))


def test_grid_row_has_the_two_one_sided_bounds_of_the_mean():
    means = np.array([1.0, 2.0, 3.0, 6.0])
    point = grid_row("coarse", 0.5, means, Z)
    se = means.std(ddof=1) / 2
    assert point["estimate"] == 3.0 and point["n_runs"] == 4
    assert point["mc_se"] == pytest.approx(se)
    assert point["mc_lower95"] == pytest.approx(3.0 - 1.645 * se)
    assert point["mc_upper95"] == pytest.approx(3.0 + 1.645 * se)


def test_boundary_is_the_first_fine_point_whose_upper_bound_is_not_above_0():
    # theta = 0.3 - 0.24 c: 0 at 1.25; the upper bound is <= 0 from 1.3186 on, so
    # U = 1.5, L = 1.0 (lower bound 0.0436) and the boundary is 1.4.
    rows, state = search(lambda c: 0.3 - 0.24 * c)
    assert [r["stage"] for r in rows] == ["coarse"] * 7 + ["fine"] * 6
    assert [r["value"] for r in rows[7:]] == [1.0, 1.1, 1.2, 1.3, 1.4, 1.5]
    assert (state.value, state.lower_value) == (1.4, 1.0)
    assert replay_search(rows, GRID["c"], n_runs=N_RUNS, z=Z) == state


def test_l_is_the_nearest_point_clearly_under_h0_not_the_nearest_point():
    # 1.0 is above 0 but not clearly (lower bound < 0), so L is 0.5.
    curve = {0.0: 0.3, 0.5: 0.1, 1.0: 0.005}
    rows, state = search(lambda c: curve.get(c, -0.2))
    assert state.lower_value == 0.5
    assert [r["value"] for r in rows[7:]] == [
        0.5,
        0.6,
        0.7,
        0.8,
        0.9,
        1.0,
        1.1,
        1.2,
        1.3,
        1.4,
        1.5,
    ]
    assert state.value == 0.6


def test_without_a_point_under_h0_the_fine_grid_starts_from_0():
    # theta(0) about 0: no L, reported as None; the search still ends.
    rows, state = search(lambda c: 0.005 - 0.1 * c)
    assert state.lower_value is None
    assert [r["value"] for r in rows if r["stage"] == "fine"] == [
        0.0,
        0.1,
        0.2,
        0.3,
        0.4,
        0.5,
    ]
    assert state.value == 0.3
    # Already at or past the boundary at 0: the fine grid is that one point.
    rows, state = search(lambda c: -0.5 - c)
    assert (state.value, state.lower_value) == (0.0, None)
    assert [r["stage"] for r in rows] == ["coarse"] * 7 + ["fine"]


def test_the_grid_is_doubled_once_and_then_it_is_not_bracketed():
    rows, state = search(lambda k: 0.4 - 0.2 * k, "k")  # 0 at 2.0, past 1.5
    assert [r["value"] for r in rows if r["stage"] == "extension"] == [
        1.75,
        2.0,
        2.25,
        2.5,
        2.75,
        3.0,
    ]
    assert (state.value, state.lower_value) == (2.1, 1.75)
    rows, state = search(lambda k: 0.4 - 0.1 * k, "k")  # 0 at 4.0, past 3.0
    assert len(rows) == 13 and state.value is None and state.lower_value is None
    assert replay_search(rows, GRID["k"], n_runs=N_RUNS, z=Z) == state


def test_sign_changes_are_counted_over_every_value_once():
    rows = [row("coarse", v, e) for v, e in ((0, 1), (0.5, -1), (1, 1), (1.5, 0))]
    rows += [row("coarse", 2, 1), row("fine", 0.5, -1), row("fine", 0.6, -1)]
    assert sign_changes(rows) == 2  # + (- -) + 0 +
    assert sign_changes([row("coarse", 0, 0.0)]) == 0


def test_replay_refuses_any_other_table():
    rows, _ = search(lambda c: 0.3 - 0.24 * c)

    def refused(changed, words):
        with pytest.raises(ValueError, match=words):
            replay_search(changed, GRID["c"], n_runs=N_RUNS, z=Z)

    refused(rows[:-1], "the fine grid is not 1.0 to 1.5 in 6 points")
    refused(rows[:6], "the coarse grid is not 0.0 to 3.0 in 7 points")
    refused([rows[1], rows[0], *rows[2:]], "the coarse grid")
    refused([*rows, row("fine", 1.6, -0.1)], "after the end of the search")
    refused([], "the coarse grid")
    # An extension nobody needed.
    refused([*rows[:7], row("extension", 3.5, -1.0), *rows[7:]], "the fine grid")
    refused([{**rows[0], "n_runs": 200}, *rows[1:]], "200 runs, not 2000")
    refused([{**rows[0], "mc_upper95": 0.0}, *rows[1:]], "z x SE")
    # A bound on the other side of 0 by less than anybody would notice.
    near = [row("coarse", 0.0, 0.01 * Z + 5e-10), *rows[1:]]
    near[0] = {**near[0], "mc_lower95": -near[0]["mc_lower95"]}
    refused(near, "z x SE")
    refused([{**rows[0], "mc_se": float("nan")}, *rows[1:]], "finite")
    refused([{**rows[0], "estimate": True}, *rows[1:]], "finite")
    refused([{**rows[0], "note": 1}, *rows[1:]], "exactly")
    # The fine point at U must keep the numbers of the coarse one.
    refused([*rows[:-1], row("fine", 1.5, -0.2)], "two different results")
