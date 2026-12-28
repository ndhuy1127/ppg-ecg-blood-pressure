"""Simulated blood pressure of the type I error check (SAP paper 1 section 7).

Everything is SYNTHETIC: made-up signals, blood pressure drawn from a seed. The
simulator is compared with ``by_hand``, the text of the SAP written out in plain loops,
and its many-points-at-once runs with the analysis code called one point at a time.
"""

from __future__ import annotations

import copy
from itertools import product
import json
import math
from pathlib import Path

import numpy as np
import pytest

from software.data_io.paper1_guard import (
    ALPHA_PRIME_HALF_MAP,
    EXPECTED_SIZE_A_VALUES,
    clopper_pearson_upper_95,
)
from software.evaluation import paper1_simulation as sim
from software.evaluation.paper1_boundary import replay_search
from software.evaluation.paper1_inference import holm_two, one_sided_p, subject_mae
from software.evaluation.paper1_models import cross_fit
from software.evaluation.rq1_sensitivity import draw_counts
from tests.paper1_lock_fixture import counts_block

CONFIG = json.loads(
    (
        Path(__file__).resolve().parents[1] / "configs/analysis/paper1_analysis_v1.json"
    ).read_text("utf-8")
)
SBP, DBP = 0, 1


def smaller(**runs) -> dict:
    """The config in force with other numbers of runs and fewer bootstrap draws."""
    config = copy.deepcopy(CONFIG)
    config["type_one_error"].update(runs)
    config["inference"]["bootstrap_draws"] = 400
    return config


def counts_of(dataset: str, n_people: int, seed: int = 1) -> list[dict]:
    """A made-up block of the counts file; every fourth person has no row."""
    rng = np.random.default_rng(seed)
    block = []
    for person in counts_block({f"p{i:03d}": [0] for i in range(n_people)}):
        with_rows = int(person["pid"][1:]) % 4 != 0
        if dataset == "aurora_bp":
            block.append(person | {"scored_rows_by_day": [int(with_rows)]})
            continue
        rows = rng.integers(0, 4, size=3).tolist() if with_rows else [0, 0, 0]
        pairs = [
            [day, j, j + 1]
            for day, n in enumerate(rows)
            for j in range(1, n)
            if rng.random() < 0.6
        ]
        block.append(person | {"scored_rows_by_day": rows, "shared_cuff_pairs": pairs})
    return block


def simulation_of(dataset: str, stage: str, config: dict = CONFIG, n_people: int = 60):
    """``(simulation, block)``: at Gate C (``block`` None) or with a counts file."""
    sources = sim.synthetic_sources(dataset, 9, seed=3)
    if stage == "gate_c":
        return sim.Simulation.of_size(config, dataset, sources, n_people), None
    block = counts_of(dataset, n_people)
    return sim.Simulation.from_counts(config, dataset, sources, block), block


def by_hand(simulation, block, seed: int, rho: float, run: int) -> list[dict]:
    """The scored rows of one simulated dataset, word by word from SAP section 7."""
    cas_bp = simulation.dataset == "cas_bp"
    per_label = 2 if cas_bp else 1
    sources = sorted(simulation.sources, key=lambda source: source.pid)
    people = [
        (pid, None, None)
        if block is None
        else (pid, person["scored_rows_by_day"], person.get("shared_cuff_pairs", []))
        for pid, person in zip(simulation.ids, block or simulation.ids)
    ]
    # "People without any row draw nothing", but n counts everybody.
    drawing = [person for person in people if person[1] is None or sum(person[1])]
    stream = np.random.SeedSequence(
        seed, spawn_key=(int(cas_bp), {0.0: 0, 0.6: 1}[rho], len(people), run)
    )
    rng = np.random.Generator(np.random.PCG64(stream))

    # 1. index of the source person; 2. index of the source row (real n only)
    source_of = rng.integers(0, len(sources), size=len(drawing))
    rows = []  # person, day position, place within the day, features
    if block is None:
        for i, s in enumerate(source_of):
            place = dict.fromkeys(range(3), 0)
            for day, features in zip(sources[s].rows.day, sources[s].features):
                place[day] += 1
                rows.append([i, day, place[day], features])
    else:
        drawable = []
        for i, (_, rows_by_day, _) in enumerate(drawing):
            source = sources[source_of[i]]
            for day, n in enumerate(rows_by_day):
                same_day = [
                    f for d, f in zip(source.rows.day, source.features) if d == day
                ]
                for j in range(1, n + 1):
                    rows.append([i, day, j, None])
                    drawable.append(same_day or list(source.features))
        chosen = rng.integers(0, np.array([len(choices) for choices in drawable]))
        for row, choices, index in zip(rows, drawable, chosen):
            row[3] = choices[index]

    def lines(n):
        z = rng.standard_normal((n, 2))
        return [(a, rho * a + math.sqrt(1 - rho**2) * b) for a, b in z]

    # 3. true baseline; 4. part of the person; 5. part of the day; 6. every cuff
    baseline_z, person_z = lines(len(drawing)), lines(len(drawing))
    days_with_rows = sorted({(i, day) for i, day, _, _ in rows})
    day_z = dict(zip(days_with_rows, lines(len(days_with_rows)))) if cas_bp else {}
    cuffs, cuffs_of_row, cuffs_of_baseline = 0, [], {}
    for i, (_, rows_by_day, shared) in enumerate(drawing):
        cuffs_of_baseline[i] = list(range(cuffs, cuffs + per_label))
        cuffs += per_label
        shared_here = shared
        if block is None:
            source = sources[source_of[i]].rows
            place, shared_here = dict.fromkeys(range(3), 0), []
            for r, day in enumerate(source.day.tolist()):
                place[day] += 1
                if r and source.cuffs[r][0] == source.cuffs[r - 1][-1]:
                    shared_here.append([day, place[day] - 1, place[day]])
        for r, (person, day, j, _) in enumerate(rows):
            if person != i:
                continue
            first = [cuffs_of_row[r - 1][-1]] if [day, j - 1, j] in shared_here else []
            new = list(range(cuffs, cuffs + per_label - len(first)))
            cuffs += len(new)
            cuffs_of_row.append(first + new)
    cuff_z = lines(cuffs)

    pool = np.vstack([source.features for source in sources])
    mean, sd = pool.mean(axis=0), pool.std(axis=0)
    out = []
    for r, (i, day, _, features) in enumerate(rows):
        features = np.array(features)
        if cas_bp:
            features[0] = [7, 14, 21][day]
        z = [(f - m) / s for f, m, s in zip(features, mean, sd)]
        row = {
            "pid": drawing[i][0],
            "day": day,
            "features": features,
            "signal": sum(z[:5]),
            "pat": z[5],
            "baseline": [],
            "other": [],
        }
        for o, (level, spread, of_person, of_day, of_cuff) in enumerate(
            [(125, 15, 4, 3, 5), (78, 10, 3, 2, 4)]
        ):
            label_error = (
                sum(of_cuff * cuff_z[q][o] for q in cuffs_of_row[r]) / per_label
            )
            baseline_error = (
                sum(of_cuff * cuff_z[q][o] for q in cuffs_of_baseline[i]) / per_label
            )
            gamma = of_cuff**2 / per_label / spread
            change = gamma * baseline_z[i][o] + of_person * person_z[i][o]
            if cas_bp:
                change += of_day * day_z[i, day][o]
            row["baseline"].append(level + spread * baseline_z[i][o] + baseline_error)
            row["other"].append(change + label_error - baseline_error)
        out.append(row)
    return out


@pytest.mark.parametrize("dataset", ["aurora_bp", "cas_bp"])
@pytest.mark.parametrize("stage", ["gate_c", "counts"])
def test_a_simulated_dataset_is_the_text_of_the_sap(dataset, stage):
    simulation, block = simulation_of(dataset, stage)
    if dataset == "cas_bp":  # some day of three rows shares one of its two pairs
        rows = [person.rows for person in simulation.sources]
        new_cuffs = [
            len(set(r.cuffs[r.day == day].ravel().tolist()))
            for r in rows
            for day in range(3)
            if (r.day == day).sum() == 3
        ]
        assert 5 in new_cuffs
    for seed, rho, run in ((20261214, 0.0, 0), (20261215, 0.6, 7)):
        drawn = simulation.draw(seed, rho, run)
        rows = by_hand(simulation, block, seed, rho, run)
        assert drawn.subject.tolist() == [row["pid"] for row in rows]
        assert drawn.day.tolist() == [row["day"] for row in rows]
        for name in ("features", "signal", "pat", "baseline", "other"):
            expected = np.array([row[name] for row in rows])
            np.testing.assert_allclose(getattr(drawn, name), expected, atol=1e-9)
        # The labels at one point of the grid, for DBP.
        at = drawn.labels(DBP, [(0.7, 0.4)], 1.0)[:, 0]
        for value, row in zip(at, rows, strict=True):
            explained = 0.4 * (row["signal"] + 0.7 * row["pat"])
            assert value == pytest.approx(explained + row["other"][DBP])


def test_cuffs_are_numbered_in_time_and_shared_ones_once():
    # Day 0: three rows, the first two share the cuff between them; day 2: two rows
    # that share theirs. Two cuffs of the baseline come first.
    rows = sim.person_rows([3, 0, 2], [[0, 1, 2], [2, 1, 2]], cuffs_per_label=2)
    assert rows.cuffs.tolist() == [[2, 3], [3, 4], [5, 6], [7, 8], [8, 9]]
    assert rows.day.tolist() == [0, 0, 0, 2, 2]
    assert rows.day_slot.tolist() == [0, 0, 0, 1, 1]
    assert (rows.n_days, rows.n_cuffs) == (2, 10)
    one = sim.person_rows([2], cuffs_per_label=1)
    assert (one.cuffs.tolist(), one.n_cuffs) == ([[1], [2]], 3)


@pytest.mark.parametrize("dataset", ["aurora_bp", "cas_bp"])
def test_the_observed_baseline_says_nothing_about_the_change_without_signal(dataset):
    """gamma does what section 7 wants of it, and the pair SBP-DBP has its rho."""
    simulation, _ = simulation_of(dataset, "counts", n_people=600)
    draws = [simulation.draw(20261214, 0.6, run) for run in range(60)]
    baseline = np.vstack([draw.baseline for draw in draws])
    change = np.vstack([draw.other for draw in draws])  # the labels at k = 0
    errors_per_label = {"aurora_bp": 1, "cas_bp": 2}[dataset]
    for o, (level, spread, cuff) in enumerate(((125, 15, 5), (78, 10, 4))):
        error_variance = cuff**2 / errors_per_label
        assert baseline[:, o].mean() == pytest.approx(level, abs=0.6)
        assert baseline[:, o].std() == pytest.approx(
            math.hypot(spread, math.sqrt(error_variance)), rel=0.03
        )
        # Without gamma the covariance would be minus the variance of the error.
        covariance = np.cov(baseline[:, o], change[:, o])[0, 1]
        assert abs(covariance) < 0.15 * error_variance
    assert np.corrcoef(baseline.T)[0, 1] == pytest.approx(0.6, abs=0.03)
    assert np.corrcoef(change.T)[0, 1] == pytest.approx(0.6, abs=0.03)


def test_people_without_rows_keep_their_fold_and_get_no_signal():
    simulation, block = simulation_of("cas_bp", "counts")
    assert simulation.outer == {p["pid"]: p["outer_fold"] for p in block}
    with_rows = [p["pid"] for p in block if sum(p["scored_rows_by_day"])]
    assert simulation.with_rows.tolist() == with_rows and len(with_rows) < len(block)
    assert simulation.n_estimable == len(with_rows)
    few = sim.Simulation.of_size(CONFIG, "aurora_bp", simulation.sources, 20)
    assert few.n_estimable == 0  # at most 16 people train any fold, 20 are needed


@pytest.mark.parametrize(
    ("dataset", "n_people"), [("aurora_bp", 60), ("cas_bp", 60), ("aurora_bp", 42)]
)
def test_a_run_is_the_analysis_code_at_every_point(dataset, n_people):
    config = smaller()
    simulation, _ = simulation_of(dataset, "counts", config, n_people)
    # With 42 people some outer folds have too few to learn from.
    assert (simulation.n_estimable < simulation.with_rows.size) == (n_people == 42)
    points = [[(0.0, 1.0), (1.5, 1.0), (0.5, 0.4)], [(2.0, 0.3)]]
    results = simulation.run(20261215, 0.6, 3, points, p_values=True)
    without_p = simulation.run(20261215, 0.6, 3, points)

    drawn = simulation.draw(20261215, 0.6, 3)
    people = (drawn.subject, drawn.day)
    for outcome, of_outcome in enumerate(points):
        assert results[outcome].shape == (len(of_outcome), 4)
        np.testing.assert_array_equal(
            results[outcome][:, :2], without_p[outcome][:, :2]
        )
        assert np.isnan(without_p[outcome][:, 2:]).all()
        for i, point in enumerate(of_outcome):
            y = drawn.labels(outcome, [point], 1.0)[:, 0]
            x = np.column_stack([drawn.baseline[:, outcome], drawn.features])
            errors = {"zero": -y}
            for name, columns in (("ppg", 6), ("ppg_pat", 7)):
                fit = cross_fit(x[:, :columns], y, *people, simulation.outer, 20261210)
                errors[name] = fit.prediction - y
            fitted = np.isfinite(errors["ppg_pat"])
            mae = {
                name: subject_mae(e[fitted], *(of_rows[fitted] for of_rows in people))[
                    1
                ]
                for name, e in errors.items()
            }
            counts = draw_counts(
                400, len(mae["ppg"]), np.random.Generator(np.random.PCG64(20261211))
            )
            tests = [
                one_sided_p(mae["ppg_pat"] - mae[other], counts)
                for other in ("ppg", "zero")
            ]
            expected = [t.mean for t in tests] + [t.p for t in tests]
            np.testing.assert_allclose(results[outcome][i], expected, atol=1e-9)
            assert tests[0].n == simulation.n_estimable


def test_the_result_does_not_depend_on_the_number_of_processes():
    simulation, _ = simulation_of("cas_bp", "counts", smaller())
    arguments = (simulation, 20261215, 0.6, 60, [[(0.5, 1.0)], [(1.0, 0.5)]], True)
    with sim.Workers(0) as workers:
        inline = workers.run(*arguments)
    with sim.Workers(2) as workers:
        spread = workers.run(*arguments)
    for one, other in zip(inline, spread, strict=True):
        assert one.shape == (60, 1, 4)
        np.testing.assert_allclose(one, other, rtol=1e-12)
    # A run is its number: the third one alone gives the third row.
    alone = simulation.run(20261215, 0.6, 2, [[(0.5, 1.0)], []], True)
    np.testing.assert_allclose(alone[SBP], inline[SBP][2])
    assert alone[DBP].shape == (0, 4)


def noisier(factor: float, **runs) -> dict:
    """``smaller`` with the person part and the cuff errors times ``factor``."""
    config = smaller(**runs)
    generator = config["type_one_error"]["generator"]
    for name in ("person_sd", "cuff_error_sd"):
        generator[name] = {o: factor * sd for o, sd in generator[name].items()}
    return config


def test_boundaries_come_from_runs_at_each_value_of_the_grid():
    config = noisier(0.2, runs_per_grid_point=12)
    simulation, _ = simulation_of("aurora_bp", "gate_c", config, n_people=60)
    size = config["type_one_error"]
    with sim.Workers(0) as workers:
        boundaries = sim.find_boundaries(simulation, workers, log=lambda line: None)
    keys = [(e["rho"], e["outcome"], e["scenario"]) for e in boundaries]
    assert keys == list(product((0.0, 0.6), ("sbp", "dbp"), (1, 2)))
    assert all(entry["bracketed"] for entry in boundaries)
    for entry, before in zip(boundaries, [None, *boundaries]):
        rows, scenario = entry["grid"], entry["scenario"]
        steps = size["grid"][entry["parameter"]]
        state = replay_search(rows, steps, n_runs=12, z=1.645)
        found = (state.value, 1.0) if scenario == 1 else (before["c"], state.value)
        assert (entry["c"], entry["k"]) == found
        # One value of the coarse grid and one of the fine one, run on their own.
        for row in (rows[1], rows[-2]):
            value = row["value"]
            point = (value, 1.0) if scenario == 1 else (before["c"], value)
            points = [[point], []] if entry["outcome"] == "sbp" else [[], [point]]
            values = [
                simulation.run(20261214, entry["rho"], run, points)[
                    sim.OUTCOMES.index(entry["outcome"])
                ][0, scenario - 1]
                for run in range(12)
            ]
            assert row["estimate"] == pytest.approx(np.mean(values))
            assert row["mc_se"] == pytest.approx(np.std(values, ddof=1) / 12**0.5)


def test_a_boundary_that_is_not_found_ends_the_check():
    # So much noise that delta PAT never helps: no U, not even on the longer grid.
    config = noisier(20.0, runs_per_grid_point=4)
    simulation, _ = simulation_of("aurora_bp", "gate_c", config, n_people=40)
    with sim.Workers(0) as workers:
        check = sim.size_check(
            simulation, workers, source_pool_sha256="a" * 64, log=lambda line: None
        )
    fields = check.fields
    assert check.p_values == {}
    assert (fields["status"], fields["reason_code"]) == (
        "descriptive_only",
        "boundary_not_bracketed",
    )
    assert fields["size_runs"] is None and fields["criteria"] is None
    assert fields["diagnostics"]["false_claims"] is None
    for entry in fields["boundaries"]:
        assert entry["leave_largest_source_out"] is None
        if entry["scenario"] == 2:
            assert entry["grid"] == [] and not entry["bracketed"]
        elif not entry["bracketed"]:
            assert [row["stage"] for row in entry["grid"]].count("extension") == 6
            assert entry["grid"][-1]["value"] == 6.0 and entry["c"] is None
    assert not all(e["bracketed"] for e in fields["boundaries"][::2])


def test_nothing_is_run_without_sources_or_estimable_people():
    sources = sim.synthetic_sources("aurora_bp", 5)
    for people, reason, n_sources in (
        (sim.Simulation.of_size(CONFIG, "aurora_bp", (), 60), "empty_source_pool", 0),
        (
            sim.Simulation.of_size(CONFIG, "aurora_bp", sources, 20),
            "no_estimable_subjects",
            5,
        ),
    ):
        check = sim.size_check(people, None, source_pool_sha256="a" * 64)
        assert check.fields["reason_code"] == reason
        assert check.fields["n_source_subjects"] == n_sources
        assert check.fields["boundaries"] is None and check.p_values == {}


def test_the_source_with_most_rows_is_left_out_and_the_smallest_id_on_a_tie():
    simulation, _ = simulation_of("cas_bp", "gate_c")
    n_rows = {s.pid: len(s.rows.day) for s in simulation.sources}
    most = max(n_rows.values())
    left_out = min(pid for pid, n in n_rows.items() if n == most)
    reduced = simulation.without_largest_source()
    assert [s.pid for s in reduced.sources] == [p for p in n_rows if p != left_out]
    # z-scores of the generator are those of the sources that are left.
    features = np.vstack([s.features for s in reduced.sources])
    np.testing.assert_allclose(reduced.z_scores(features).mean(axis=0), 0, atol=1e-12)
    np.testing.assert_allclose(reduced.z_scores(features).std(axis=0), 1)
    aurora, _ = simulation_of("aurora_bp", "gate_c")  # one row each: a tie
    ids = [s.pid for s in aurora.sources]
    assert [s.pid for s in aurora.without_largest_source().sources] == ids[1:]
    alone = sim.Simulation.of_size(CONFIG, "aurora_bp", aurora.sources[:1], 30)
    assert alone.without_largest_source() is None


def made_up_p(seed: int, n_runs: int = 40) -> dict:
    """p-values near the levels of the check: (runs, outcomes, scenarios, 2)."""
    rng = np.random.default_rng(seed)
    return {
        (seed_set, rho): rng.choice(
            [0.0, 0.005, 0.0051, 0.0125, 0.02, 0.025, 0.0251, 0.6], (n_runs, 2, 2, 2)
        )
        for seed_set in ("check", "confirm")
        for rho in (0.0, 0.6)
    }


def test_rejections_and_false_claims_are_counted_run_by_run():
    p_values = made_up_p(5)
    entries = sim._rejections(p_values)
    assert len(entries) == 192
    assert {entry["a"] for entry in entries} == EXPECTED_SIZE_A_VALUES
    for entry in entries:
        p = p_values[entry["seed_set"], entry["rho"]]
        j, s = sim.OUTCOMES.index(entry["outcome"]), entry["scenario"] - 1
        n_reject = sum(run[j, s, s] <= float(entry["a"]) for run in p)
        assert (entry["n_runs"], entry["n_reject"]) == (40, n_reject)
        assert entry["cp_upper"] == clopper_pearson_upper_95(n_reject, 40)

    false_claims = sim._false_claims(p_values)
    assert len(false_claims) == 2 * 2 * 2 * len(ALPHA_PRIME_HALF_MAP)
    for entry in false_claims:
        s, alpha = entry["scenario"] - 1, float(entry["alpha"])
        n_false = 0
        for run in p_values[entry["seed_set"], entry["rho"]]:
            sbp, dbp = max(run[SBP, s]), max(run[DBP, s])
            n_false += any(holm_two(sbp, dbp, alpha).values())
        assert (entry["n_runs"], entry["n_false"]) == (40, n_false)
    assert {entry["n_false"] for entry in false_claims} != {0}


def test_source_summary_is_the_regression_of_pat_on_ppg_and_time():
    simulation, _ = simulation_of("cas_bp", "gate_c")
    rows = np.vstack([s.features for s in simulation.sources])
    z = (rows - rows.mean(axis=0)) / rows.std(axis=0)
    summary = sim.source_summary(simulation)
    assert summary["sd_sum_ppg_features"] == pytest.approx(z[:, 1:5].sum(axis=1).std())
    # R² is the squared correlation of the fit with delta PAT.
    design = np.column_stack([np.ones(len(z)), z[:, :5]])
    fit = design @ np.linalg.pinv(design) @ z[:, 5]
    r_squared = np.corrcoef(fit, z[:, 5])[0, 1] ** 2
    assert summary["r2_pat_on_ppg_and_time"] == pytest.approx(r_squared)
    # No change of PAT at all: nothing to explain.
    flat = tuple(
        sim.SourcePerson(s.pid, s.rows, np.where(np.arange(6) == 5, 1.0, s.features))
        for s in simulation.sources
    )
    constant = sim.Simulation.of_size(CONFIG, "cas_bp", flat, 60)
    assert sim.source_summary(constant)["r2_pat_on_ppg_and_time"] is None


def test_share_of_counts_with_the_decimal_that_is_written():
    assert sim.share_of(0.6, 5, math.ceil) == 3
    assert sim.share_of(0.6, 441, math.ceil) == 265  # 264.6
    assert sim.share_of(0.7, 10, math.floor) == 7  # 0.7 x 10 is 7, not under it
    assert [sim.share_of(f, 501, math.floor) for f in CONFIG["power"]["retention"]] == [
        250,
        300,
        350,
        400,
        450,
    ]
    assert [sim.share_of(f, 224, math.floor) for f in CONFIG["power"]["retention"]] == [
        112,
        134,
        156,
        179,
        201,
    ]


def test_interpolation_takes_the_first_pair_that_holds_the_target():
    x, y = [0.5, -1.0, -3.0, -1.0], [0.0, 0.3, 0.7, 0.9]
    assert sim.interpolate(x, y, -2.0) == pytest.approx(0.5)  # not the pair after it
    assert sim.interpolate(x, y, -1.0) == pytest.approx(0.3)
    assert sim.interpolate(x, y, 0.5) == 0.0
    assert sim.interpolate(x, y, -3.1) is None
    assert sim.interpolate(x, y, 0.6) is None
    assert sim.interpolate([1.0, 1.0], [0.2, 0.4], 1.0) == 0.2


def test_signal_retention_resamples_people():
    usable = [True] * 6 + [False] * 2
    report = sim.signal_retention(usable, CONFIG)
    assert (report["n_structure"], report["n_usable"], report["share"]) == (8, 6, 0.75)
    index = np.random.Generator(np.random.PCG64(20261211)).integers(0, 8, (10000, 8))
    shares = np.array(usable)[index].mean(axis=1)
    np.testing.assert_allclose(
        report["interval95"], np.quantile(shares, [0.025, 0.975])
    )
    nobody = sim.signal_retention([], CONFIG)
    assert nobody["share"] is None and nobody["interval95"] is None
