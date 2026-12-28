"""The analysis of paper 1 against the SAP written out in plain loops (SAP paper 1
sections 4 and 6 to 9), on SYNTHETIC people.

``plain_rows`` picks rows and computes labels and signal changes straight from the
records and features, without the row tables; ``plain_mae`` learns on them with the
cross-validation that ``test_paper1_models.py`` checks by itself.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from sklearn.linear_model import Ridge
from xgboost import XGBRegressor

from software.data_io.aurora_bp import (
    PRIMARY_BASELINE_CANDIDATES,
    PRIMARY_RETURN_MEASUREMENTS,
    SEATED_MEASUREMENTS,
)
from software.evaluation import paper1_analysis
from software.evaluation.mean_intervals import interval
from software.evaluation.paper1_analysis import (
    ENDPOINTS,
    PPG_VS_STATIC,
    Judgement,
    MainAnalysis,
    Scores,
    Study,
    analyse,
    analyse_protocol,
    decide,
    estimate,
    fit_models,
    main_analysis,
    model_inputs,
    other_intervals,
    pearson_r,
    without_extreme_cuffs,
)
from software.evaluation.paper1_inference import one_sided_p, row_weights
from software.evaluation.paper1_models import cross_fit, outer_folds
from software.evaluation.paper1_rows import main_sets, row_table
from software.evaluation.rq1_sensitivity import draw_counts
from tests.paper1_people import UP, analysis_input, features, made_up, person, row

CONFIG = json.loads(
    (Path(__file__).parents[1] / "configs/analysis/paper1_analysis_v1.json").read_text(
        "utf-8"
    )
)
CONFIG["inference"]["bootstrap_draws"] = 400  # the only change: a test need not wait
SEEDS = CONFIG["seeds"]
OUTCOMES = ("sbp", "dbp")
PROTOCOLS = ("oscillometric", "auscultatory")
FOUR = ["rise_time_ms", "width_50_ms", "log_amplitude", "ppg_hr_bpm"]
EIGHT = [
    *FOUR,
    "width_25_ms",
    "width_75_ms",
    "norm_max_upslope_per_s",
    "time_to_max_upslope_ms",
]
STATIC = ["bp", "days"]


def study_of(data, alpha=None) -> Study:
    folds = outer_folds([p.pid for p in data.people], SEEDS["outer"])
    return Study(data, CONFIG, Judgement(alpha), folds, main_sets(data))


@pytest.fixture(scope="module", params=PROTOCOLS)
def made(request):
    """(data, report) of one protocol; the oscillometric one may claim."""
    data = made_up(request.param)
    alpha = 0.025 if request.param == "oscillometric" else None
    return data, analyse_protocol(data, CONFIG, Judgement(alpha)).report


@pytest.fixture(scope="module")
def ausc():
    data = made_up("auscultatory")
    return data, analyse_protocol(data, CONFIG, Judgement(None)).report


@pytest.fixture(scope="module")
def osc():
    data = made_up("oscillometric")
    return data, analyse_protocol(data, CONFIG, Judgement(0.025)).report


# ---------------------------------------------------------------------------
# The SAP in plain loops
# ---------------------------------------------------------------------------


def valid(record):
    return record.sbp is not None and record.sbp > record.dbp


def absolute(signal, needed=FOUR):
    """The PPG features by name and PAT, or None when one is missing."""
    if signal is None or signal.window_status != "ok":
        return None
    values = {name: getattr(signal.ppg, name) for name in needed}
    if signal.pat.pat_median_ms is not None:
        values["pat"] = signal.pat.pat_median_ms
        values["inverse"] = 1.0 / (signal.pat.pat_median_ms / 1000.0) ** 2
    return None if None in values.values() else values


def records_of(someone):
    return {
        (r.phase, r.measurement): r
        for visit in someone.visits.values()
        for r in visit.measurements
    }


def plain_baselines(data, *, first=None, needed=FOUR, keep=valid):
    """{id: (record, values)} of the first candidate that will do."""
    found = {}
    for someone in data.people:
        records = records_of(someone)
        for name in first or PRIMARY_BASELINE_CANDIDATES[data.protocol]:
            record = records.get(("initial", name))
            if record is None or not keep(record):
                continue
            values = absolute(data.features[record.row_index], needed)
            if values and "pat" in values:
                found[someone.pid] = record, values
                break
    return found


def plain_rows(
    data, *, first=None, later=None, needed=FOUR, pat=True, keep=valid, quality=None
):
    """[{column: value}] per scored row, sorted by person and file order. ``first`` and
    ``later``: names of the candidates, in order, and of the scored measurements, by
    default those of the main analysis. ``pat`` False: rows without PAT stay in;
    ``quality``: the least optical quality, asked only after the baseline is chosen."""
    baselines = plain_baselines(data, first=first, needed=needed, keep=keep)
    phase, names = later or ("return", PRIMARY_RETURN_MEASUREMENTS[data.protocol])

    def good(record):
        known = record.optical_quality is not None
        return quality is None or (known and record.optical_quality >= quality)

    rows = []
    for someone in data.people:
        records = records_of(someone)
        if someone.pid not in baselines or not good(baselines[someone.pid][0]):
            continue
        record0, start = baselines[someone.pid]
        found = [records[phase, n] for n in names if (phase, n) in records]
        for record in sorted(found, key=lambda r: r.row_index):
            values = absolute(data.features[record.row_index], needed)
            if not keep(record) or not values or record.date_time <= record0.date_time:
                continue
            if not good(record):
                continue
            same_side = (
                data.features[record.row_index].ecg_polarity.polarity
                == data.features[record0.row_index].ecg_polarity.polarity
            )
            has_pat = "pat" in values and same_side
            if pat and not has_pat:
                continue
            rows.append(
                {
                    "pid": someone.pid,
                    "days": (record.date_time - record0.date_time).total_seconds()
                    / 86400,
                    "bp": (record0.sbp, record0.dbp),
                    "y": (record.sbp - record0.sbp, record.dbp - record0.dbp),
                    "has_pat": has_pat,
                    **{name: values[name] - start[name] for name in values},
                }
            )
    return rows


def matrix(rows, columns, j):
    return np.array(
        [[r["bp"][j] if c == "bp" else r[c] for c in columns] for r in rows]
    )


def by_person(rows, values):
    """{id: mean over the rows}; one visit is one day."""
    people = {}
    for r, value in zip(rows, values):
        people.setdefault(r["pid"], []).append(value)
    return {pid: float(np.mean(v)) for pid, v in people.items()}


def plain_mae(data, rows, columns, j, model="ridge"):
    """{id: MAE} of one model for one outcome, predictions out of fold."""
    y = np.array([r["y"][j] for r in rows])
    if not columns:
        return by_person(rows, np.abs(y))
    fitted = cross_fit(
        matrix(rows, columns, j),
        y,
        [r["pid"] for r in rows],
        ["return"] * len(rows),
        outer_folds([p.pid for p in data.people], SEEDS["outer"]),
        SEEDS["inner"],
        model=model,
    )
    return by_person(rows, np.abs(fitted.prediction - y))


def assert_estimate(found, values, level=0.95, method="t_envelope"):
    """``values``: {id: value}. Mean, number of people and interval on the registered
    draws of the people sorted by id."""
    values = np.array([values[pid] for pid in sorted(values)])
    draws = draw_counts(
        CONFIG["inference"]["bootstrap_draws"],
        len(values),
        np.random.Generator(np.random.PCG64(SEEDS["boot"])),
    )
    low, high = interval(values[None], draws, level, method)
    assert found["n"] == len(values) and found["level"] == pytest.approx(level)
    assert found["mean"] == pytest.approx(values.mean(), rel=1e-9)
    if np.isnan(low[0]):
        assert (found["low"], found["high"], found["status"]) == (
            *[None] * 2,
            "degenerate",
        )
        return
    assert (found["low"], found["high"]) == pytest.approx((low[0], high[0]), rel=1e-6)


def minus(a, b):
    return {pid: a[pid] - b[pid] for pid in a}


# ---------------------------------------------------------------------------
# Main analysis
# ---------------------------------------------------------------------------


def test_main_estimates_are_those_of_the_sap_written_out(made):
    data, report = made
    rows = plain_rows(data)
    main = report["main"]
    assert (main["rows"], main["people"]) == (len(rows), len({r["pid"] for r in rows}))
    assert main["people_not_estimable"] == 0 and main["folds_not_estimable"] == []
    for j, outcome in enumerate(OUTCOMES):
        mae = {
            "static": plain_mae(data, rows, STATIC, j),
            "ppg": plain_mae(data, rows, [*STATIC, *FOUR], j),
            "ppg_pat": plain_mae(data, rows, [*STATIC, *FOUR, "pat"], j),
            "pat_only": plain_mae(data, rows, ["inverse"], j, model="pat_only"),
            "zero_change": plain_mae(data, rows, [], j),
        }
        assert set(main["mae"]) == set(mae)
        for model, values in mae.items():
            assert_estimate(main["mae"][model][outcome], values)
        level = main["decision"]["ci_level"][outcome] if main["decision"] else 0.95
        for name, reference in {
            "theta": "ppg",
            "theta_zero": "zero_change",
            "theta_static": "static",
        }.items():
            found = main["estimates"][outcome][name]
            assert_estimate(found, minus(mae["ppg_pat"], mae[reference]), level)
        assert_estimate(
            main["estimates"][outcome]["ppg_vs_static"],
            minus(mae["ppg"], mae["static"]),
            level,
        )
        d = minus(mae["ppg_pat"], mae["ppg"])
        share = main["share_of_people_with_smaller_error"][outcome]
        assert share == pytest.approx(np.mean([v < 0 for v in d.values()]))
        for name, column in (("pat_only_vs_zero", ("pat_only", "zero_change")),):
            found = report["secondary"]["e2"]["estimates"][outcome][name]
            assert_estimate(found, minus(mae[column[0]], mae[column[1]]))


def test_the_config_names_the_models_of_the_sap():
    changes = CONFIG["models"]["ppg_features"]
    assert model_inputs(CONFIG, "static") == ["bp_baseline", "time_variable"]
    assert model_inputs(CONFIG, "ppg") == ["bp_baseline", "time_variable", *changes]
    assert model_inputs(CONFIG, "ppg_pat")[-1] == "delta_pat_ms"
    assert model_inputs(CONFIG, "ppg_pat")[:-1] == model_inputs(CONFIG, "ppg")
    assert model_inputs(CONFIG, "pat_only") == ["delta_pat_inv_sq"]
    assert model_inputs(CONFIG, "zero_change") == []
    assert model_inputs(CONFIG, "ppg", time=False) == ["bp_baseline", *changes]
    assert PPG_VS_STATIC == {"ppg_vs_static": ("ppg", "static")}


@pytest.mark.parametrize("protocol", PROTOCOLS)
def test_the_labels_of_a_fold_reach_no_prediction_in_it(protocol):
    """Another blood pressure at the return visit of every person of fold 2 changes the
    models that predict the other folds, and nothing in fold 2."""
    data = made_up(protocol)
    study = study_of(data)
    rng = np.random.default_rng(1)

    def changed(someone):
        if study.outer[someone.pid] != 2 or "return" not in someone.visits:
            return someone
        back = someone.visits["return"]
        shifted = tuple(
            replace(r, sbp=r.sbp + rng.normal(60.0, 5.0)) if valid(r) else r
            for r in back.measurements
        )
        visits = {**someone.visits, "return": replace(back, measurements=shifted)}
        return replace(someone, visits=visits)

    other = replace(data, people=tuple(map(changed, data.people)))
    before, after = (main_analysis(study_of(d)).scores for d in (data, other))
    assert (before.table.row_index == after.table.row_index).all()
    held_out = np.array([study.outer[pid] == 2 for pid in before.table.subject])
    assert (
        before.table.delta_bp[held_out, 0] != after.table.delta_bp[held_out, 0]
    ).all()
    for model in ("static", "ppg", "ppg_pat", "pat_only"):
        a, b = before.prediction[model], after.prediction[model]
        np.testing.assert_array_equal(a[held_out], b[held_out])
        assert (a[~held_out, 0] != b[~held_out, 0]).all()  # the check can fail
        for old, new in zip(before.fits[model], after.fits[model]):
            assert old.alpha[2] == new.alpha[2]


def test_analysing_twice_gives_the_same_numbers(osc):
    data, report = osc
    again = analyse_protocol(data, CONFIG, Judgement(0.025)).report
    assert json.dumps(again) == json.dumps(report)
    # The order in which people come in changes nothing either.
    turned = replace(data, people=data.people[::-1])
    turned = analyse_protocol(turned, CONFIG, Judgement(0.025)).report
    assert json.dumps(turned["main"]) == json.dumps(report["main"])


# ---------------------------------------------------------------------------
# Decision
# ---------------------------------------------------------------------------


def scores_of(theta, theta_zero, spread=1.0, n=60) -> Scores:
    """Scores whose mean differences are given per outcome, SD ``spread``."""
    shape = np.random.default_rng(3).normal(size=(n, 2))
    shape = spread * (shape - shape.mean(axis=0)) / shape.std(axis=0, ddof=1)
    model = 10.0 + shape
    mae = {
        "ppg_pat": model,
        "ppg": np.full((n, 2), 10.0) - theta,
        "zero_change": np.full((n, 2), 10.0) - theta_zero,
    }
    return Scores(None, {}, mae, {}, 0)


@pytest.mark.parametrize("alpha", [0.025, 0.02])
def test_holm_sets_the_levels_of_the_intervals(alpha):
    study = study_of(made_up("oscillometric", 5), alpha)
    strong, weak, none = -0.8, -0.275, 0.1

    def run(sbp, dbp, zero=(strong, strong)):
        return decide(study, scores_of((sbp, dbp), zero))

    both = run(strong, weak)  # weak passes the second step only
    assert alpha / 2 < both["p_intersection_union"]["dbp"] <= alpha
    assert both["claimed"] == {"sbp": True, "dbp": True}
    assert both["level_to_pass"] == {"sbp": alpha / 2, "dbp": alpha}
    assert both["ci_level"] == {"sbp": 1 - alpha, "dbp": 1 - 2 * alpha}
    first = run(none, strong)
    assert first["claimed"] == {"sbp": False, "dbp": True}
    assert first["ci_level"] == {"dbp": 1 - alpha, "sbp": 1 - 2 * alpha}
    stopped = run(weak, weak)
    assert stopped["claimed"] == {"sbp": False, "dbp": False}
    assert stopped["ci_level"] == {"sbp": 1 - alpha, "dbp": 1 - alpha}

    # The same DBP loses its claim when SBP does not pass the first step.
    alone = run(none, weak)
    assert alone["tests"]["dbp"] == both["tests"]["dbp"]
    assert alone["claimed"] == {"sbp": False, "dbp": False}
    assert alone["level_to_pass"] == {"sbp": None, "dbp": alpha / 2}
    assert alone["ci_level"] == {"sbp": 1 - alpha, "dbp": 1 - alpha}

    # Two equal p, as when no draw reaches either: neither outcome is the first.
    tied = run(strong, strong)
    assert set(tied["p_intersection_union"].values()) == {1 / 401}
    assert tied["claimed"] == {"sbp": True, "dbp": True}
    assert tied["level_to_pass"] == {"sbp": alpha / 2, "dbp": alpha / 2}
    assert tied["ci_level"] == {"sbp": 1 - alpha, "dbp": 1 - alpha}

    # Better than PPG is not enough: zero change has to be beaten as well.
    not_better = run(strong, strong, zero=(none, strong))
    assert not_better["claimed"] == {"sbp": False, "dbp": True}
    tests = not_better["tests"]["sbp"]
    assert tests["theta"]["p"] < 0.01 < tests["theta_zero"]["p"]
    assert not_better["p_intersection_union"]["sbp"] == tests["theta_zero"]["p"]


def test_p_values_are_those_of_the_registered_draws(osc):
    data, report = osc
    rows = plain_rows(data)
    decision = report["main"]["decision"]
    for j, outcome in enumerate(OUTCOMES):
        pat = plain_mae(data, rows, [*STATIC, *FOUR, "pat"], j)
        for name, columns in (("theta", [*STATIC, *FOUR]), ("theta_zero", [])):
            d = minus(pat, plain_mae(data, rows, columns, j))
            values = np.array([d[pid] for pid in sorted(d)])
            draws = draw_counts(
                400, len(d), np.random.Generator(np.random.PCG64(SEEDS["boot"]))
            )
            expected = one_sided_p(values, draws)
            found = decision["tests"][outcome][name]
            assert found["p"] == pytest.approx(expected.p, rel=1e-6)
            assert found["p"] == max(found["p_t"], found["p_bt"])
        assert decision["p_intersection_union"][outcome] == max(
            test["p"] for test in decision["tests"][outcome].values()
        )


def test_a_limit_that_disagrees_with_p_is_named():
    study = study_of(made_up("oscillometric", 5), 0.025)
    from software.evaluation.paper1_analysis import _limits_disagree

    decision = decide(study, scores_of((-0.8, 0.1), (-0.8, -0.8)))
    limits = {
        "sbp": {"theta": {"high": -0.1}, "theta_zero": {"high": 0.01}},
        "dbp": {"theta": {"high": 0.4}, "theta_zero": {"high": None}},
    }
    assert _limits_disagree(decision, limits) == ["sbp theta_zero"]


def keys_of(value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from keys_of(item)
    elif isinstance(value, list):
        for item in value:
            yield from keys_of(item)


def test_a_described_protocol_has_no_p_value_and_no_decision(ausc, osc):
    judged = {
        "decision",
        "p",
        "p_t",
        "p_bt",
        "p_intersection_union",
        "level_to_pass",
        "claimed",
        "claimed_by_limits",
        "holm_steps",
        "decision_changed",
    }
    assert set(keys_of(ausc[1])) & judged == {"decision"}
    assert ausc[1]["main"]["decision"] is None
    assert set(keys_of(osc[1])) >= judged  # the words of the check are the right ones
    levels = {
        estimate["level"]
        for outcome in OUTCOMES
        for estimate in ausc[1]["main"]["estimates"][outcome].values()
    }
    assert levels == {0.95}


def test_a_described_protocol_runs_no_test(monkeypatch):
    def refused(*args):
        raise AssertionError("a p-value was computed")

    monkeypatch.setattr(paper1_analysis, "one_sided_p", refused)
    data = made_up("auscultatory", 60)
    analyse_protocol(data, CONFIG, Judgement(None))
    with pytest.raises(AssertionError, match="p-value"):
        analyse_protocol(data, CONFIG, Judgement(0.025))


def test_too_few_people_are_reported_without_an_interval():
    data = made_up("oscillometric", 12)
    report = analyse_protocol(data, CONFIG, Judgement(0.025)).report
    main = report["main"]
    assert main["people"] > 0 and main["people_not_estimable"] == main["people"]
    assert len(main["folds_not_estimable"]) == 5
    for outcome in OUTCOMES:
        theta = main["estimates"][outcome]["theta"]
        assert (theta["n"], theta["mean"], theta["low"]) == (0, None, None)
        assert theta["reading"] == "inconclusive"
        assert main["beats_static"][outcome] is False
    assert main["decision"]["p_intersection_union"] == {"sbp": 1.0, "dbp": 1.0}
    assert main["decision"]["claimed"] == {"sbp": False, "dbp": False}


def test_a_degenerate_sample_has_a_mean_and_no_interval():
    same = estimate(np.full(30, -3.0), CONFIG, 0.95)
    assert (same["n"], same["mean"], same["low"], same["high"]) == (
        30,
        -3.0,
        None,
        None,
    )
    assert same["status"] == "degenerate"
    one = estimate(np.array([1.5]), CONFIG, 0.95)
    assert (one["n"], one["sd"], one["low"]) == (1, None, None)
    # Two people have no bootstrap-t, so no interval of any kind.
    for method in ("t_envelope", *CONFIG["inference"]["ci_sensitivity"]):
        two = estimate(np.array([-1.0, -3.0]), CONFIG, 0.95, method)
        assert (two["mean"], two["low"], two["status"]) == (-2.0, None, "degenerate")


# ---------------------------------------------------------------------------
# Secondary endpoints
# ---------------------------------------------------------------------------


def check_refit(data, found, rows, models, comparisons):
    """Estimates of an endpoint that learns again on ``rows``."""
    assert (found["rows"], found["people"]) == (
        len(rows),
        len({r["pid"] for r in rows}),
    )
    for j, outcome in enumerate(OUTCOMES):
        mae = {name: plain_mae(data, rows, cols, j) for name, cols in models.items()}
        for name, (model, reference) in comparisons.items():
            assert_estimate(
                found["estimates"][outcome][name], minus(mae[model], mae[reference])
            )


def check_baselines(data, found, mine):
    """``mine``: {id: (record, ...)} of the people with a baseline in an endpoint."""
    theirs = plain_baselines(data)
    assert found["baselines"] == {
        "people": len(mine),
        "changed": sum(
            mine[pid][0].row_index != theirs[pid][0].row_index
            for pid in mine
            if pid in theirs
        ),
        "only_here": len(set(mine) - set(theirs)),
        "only_in_main": len(set(theirs) - set(mine)),
    }


THREE = {
    "static": STATIC,
    "ppg": [*STATIC, *FOUR],
    "ppg_pat": [*STATIC, *FOUR, "pat"],
    "zero": [],
}
MAIN_PAIRS = {
    "theta": ("ppg_pat", "ppg"),
    "theta_zero": ("ppg_pat", "zero"),
    "theta_static": ("ppg_pat", "static"),
}


def test_every_endpoint_of_aurora_bp_runs_where_it_is_defined(ausc, osc):
    assert set(osc[1]["secondary"]) == set(ENDPOINTS) - {"e3"}
    assert set(ausc[1]["secondary"]) == set(ENDPOINTS) - {"e5", "e12"}


def test_same_day_against_the_other_day(ausc):
    """Endpoint 3: no time variable; the mean over everybody scored that day, then each
    day and the difference over people with both."""
    data, report = ausc
    found = report["secondary"]["e3"]
    names = SEATED_MEASUREMENTS["auscultatory"]["initial"]
    rows = plain_rows(data, later=("initial", names))
    other = plain_rows(data)
    assert found["people_not_in_main"] == len(
        {r["pid"] for r in rows} - {r["pid"] for r in other}
    )
    for j, outcome in enumerate(OUTCOMES):
        here = minus(
            plain_mae(data, rows, ["bp", *FOUR, "pat"], j),
            plain_mae(data, rows, ["bp", *FOUR], j),
        )
        there = minus(
            plain_mae(data, other, [*STATIC, *FOUR, "pat"], j),
            plain_mae(data, other, [*STATIC, *FOUR], j),
        )
        both = here.keys() & there.keys()
        assert 0 < len(both) < min(len(here), len(there))
        here_of_both, there_of_both = ({p: d[p] for p in both} for d in (here, there))
        expected = {
            "same_day": here,
            "same_day_of_both": here_of_both,
            "other_day_of_both": there_of_both,
            "same_day_minus_other_day": minus(here_of_both, there_of_both),
        }
        assert found["estimates"][outcome].keys() == expected.keys()
        for name, values in expected.items():
            assert_estimate(found["estimates"][outcome][name], values)
    check_baselines(data, found, plain_baselines(data))


def test_arm_positions(osc):
    """Endpoints 5 and 12: a position against itself, all of them or the arm up."""
    data, report = osc
    names = SEATED_MEASUREMENTS["oscillometric"]["return"]
    rows = {n: plain_rows(data, first=[n], later=("return", [n])) for n in names}
    together = sorted(
        (r for name in names for r in rows[name]), key=lambda r: (r["pid"], r["days"])
    )
    check_refit(data, report["secondary"]["e5"], together, THREE, MAIN_PAIRS)
    assert "baselines" not in report["secondary"]["e5"]  # several of one person
    check_refit(data, report["secondary"]["e12"], rows[UP], THREE, MAIN_PAIRS)
    up = plain_baselines(data, first=[UP])
    check_baselines(data, report["secondary"]["e12"], up)


def test_good_optical_quality_and_eight_features(made):
    """Endpoint 13 drops people with a poor baseline; 14 chooses its own baseline and
    learns four models on the same rows."""
    data, report = made
    rows, every = plain_rows(data, quality=0.65), plain_rows(data)
    assert len({r["pid"] for r in every}) - len({r["pid"] for r in rows}) > 0
    check_refit(data, report["secondary"]["e13"], rows, THREE, MAIN_PAIRS)
    good = {
        pid: found
        for pid, found in plain_baselines(data).items()
        if (found[0].optical_quality or 0) >= 0.65
    }
    check_baselines(data, report["secondary"]["e13"], good)

    models = {
        "ppg": THREE["ppg"],
        "ppg_pat": THREE["ppg_pat"],
        "ppg8": [*STATIC, *EIGHT],
        "ppg8_pat": [*STATIC, *EIGHT, "pat"],
    }
    pairs = {
        "theta_eight_features": ("ppg8_pat", "ppg8"),
        "theta_four_features": ("ppg_pat", "ppg"),
    }
    rows = plain_rows(data, needed=EIGHT)
    found = report["secondary"]["e14"]
    check_refit(data, found, rows, models, pairs)
    check_baselines(data, found, plain_baselines(data, needed=EIGHT))
    # Whose first candidate lacks a feature has another one, or none.
    several = data.protocol == "auscultatory"
    assert found["baselines"]["changed"] == several
    assert found["baselines"]["only_in_main"] == (not several)


def test_cuffs_out_of_range_are_taken_out_once(made):
    data, report = made

    def inside(record):
        return valid(record) and 60 <= record.sbp <= 260 and 30 <= record.dbp <= 160

    found = report["secondary"]["cuff_range"]
    assert found["cuffs_outside_range"] == 1
    assert found["main_rows_left_out"] == 1
    check_refit(data, found, plain_rows(data, keep=inside), THREE, MAIN_PAIRS)
    check_baselines(data, found, plain_baselines(data, keep=inside))

    clean = made_up(data.protocol, 20)
    report = analyse_protocol(clean, CONFIG, Judgement(None)).report
    assert report["secondary"]["cuff_range"] == {"cuffs_outside_range": 0}


def test_a_baseline_counts_as_changed_without_a_scored_row_before():
    """The extreme cuff is on a recording whose ECG is turned against the return visit.
    Without it the next candidate is the baseline, and only then has the person a
    scored row."""
    data = made_up("auscultatory", 60)
    first, second = PRIMARY_BASELINE_CANDIDATES["auscultatory"][:2]
    [later, *_] = PRIMARY_RETURN_MEASUREMENTS["auscultatory"]
    record, signals = person(
        "a00100",
        [
            row(first, 9.0, (265.0, 80.0), features(polarity=-1)),
            row(second, 9.1),
            row(later, 33.0, (118.0, 79.0), phase="return"),
        ],
    )
    data = replace(
        data, people=(*data.people, record), features={**data.features, **signals}
    )
    study = study_of(data)
    main = main_analysis(study)
    assert "a00100" not in main.table.subject
    found = without_extreme_cuffs(study, main)
    assert found["people_not_in_main"] == found["baselines"]["changed"] == 1
    assert found["baselines"]["only_here"] == found["baselines"]["only_in_main"] == 0


def test_rows_without_pat_are_predicted_by_the_model_of_their_fold(made):
    """Endpoint 9, with the training written out: nothing of a person, nor a row
    without delta PAT, is in the model that predicts them."""
    data, report = made
    found = report["secondary"]["e9"]
    train = plain_rows(data)
    with_pat = {(r["pid"], r["days"]) for r in train}
    every = plain_rows(data, pat=False)  # people with a main baseline
    folds = outer_folds([p.pid for p in data.people], SEEDS["outer"])
    alphas = report["main"]["alpha_by_outer_fold"]["ppg"]
    groups = found["groups"]
    assert groups["with_delta_pat"]["rows"] == len(train)
    assert groups["later_row_without_delta_pat"]["rows"] == len(every) - len(train) > 0
    alone = {"oscillometric": 1, "auscultatory": 0}[data.protocol]
    assert groups["baseline_without_pat"]["people"] == alone
    assert groups["without_delta_pat"]["rows"] == len(every) - len(train) + alone
    assert found["rows"] == len(every) + alone
    if alone:  # their baseline has no PAT, so ``plain_rows`` does not have them
        return
    columns = [*STATIC, *FOUR]
    for j, outcome in enumerate(OUTCOMES):
        x = matrix(train, columns, j)
        y = np.array([r["y"][j] for r in train])
        fold = np.array([folds[r["pid"]] for r in train])
        error = {True: [], False: []}
        for r in every:
            rows = fold != folds[r["pid"]]
            mean, scale = x[rows].mean(axis=0), x[rows].std(axis=0)
            weight = row_weights(
                [t["pid"] for t, k in zip(train, rows) if k], ["d"] * sum(rows)
            )
            model = Ridge(alpha=alphas[outcome][folds[r["pid"]]])
            model.fit((x[rows] - mean) / scale, y[rows], sample_weight=weight)
            guess = model.predict((matrix([r], columns, j) - mean) / scale)[0]
            error[(r["pid"], r["days"]) in with_pat].append((r, abs(guess - r["y"][j])))
        for has, name in (
            (True, "mae_with_delta_pat"),
            (False, "mae_without_delta_pat"),
        ):
            rows, values = zip(*error[has])
            assert_estimate(found["estimates"][outcome][name], by_person(rows, values))


def test_correlation_and_shares_count_every_person_once(ausc):
    """Endpoint 10; the interval of r over the same draws, one weighted r each."""
    data, report = ausc
    rows = plain_rows(data)
    found = report["secondary"]["e10"]["models"]
    people = sorted({r["pid"] for r in rows})
    size = {pid: sum(r["pid"] == pid for r in rows) for pid in people}
    weight = np.array([1 / size[r["pid"]] for r in rows])
    person_of = np.array([people.index(r["pid"]) for r in rows])
    draws = draw_counts(
        400, len(people), np.random.Generator(np.random.PCG64(SEEDS["boot"]))
    )

    def r_of(x, y, w):
        covariance = np.cov(x, y, aweights=w, ddof=0)
        return covariance[0, 1] / np.sqrt(covariance[0, 0] * covariance[1, 1])

    for j, outcome in enumerate(OUTCOMES):
        y = np.array([r["y"][j] for r in rows])
        guess = cross_fit(
            matrix(rows, [*STATIC, *FOUR, "pat"], j),
            y,
            [r["pid"] for r in rows],
            ["return"] * len(rows),
            outer_folds([p.pid for p in data.people], SEEDS["outer"]),
            SEEDS["inner"],
        ).prediction
        result = found["ppg_pat"][outcome]
        r = result["pearson_r"]
        assert r["r"] == pytest.approx(r_of(y, guess, weight), rel=1e-9)
        drawn = [r_of(y, guess, weight * draw[person_of]) for draw in draws]
        assert (r["low"], r["high"]) == pytest.approx(
            np.quantile(drawn, [0.025, 0.975])
        )
        for limit in (5, 10):
            close = by_person(rows, np.abs(guess - y) <= limit)
            assert_estimate(result[f"within_{limit}_mmhg"], close)
        assert found["zero_change"][outcome]["pearson_r"]["r"] is None
        assert_estimate(
            found["zero_change"][outcome]["within_5_mmhg"],
            by_person(rows, np.abs(y) <= 5),
        )


def r_by_draw(x, y, draws):
    """Pearson r of every draw of the people, one row each, from the rows it takes;
    None where a column is constant."""
    found = []
    for draw in draws.astype(int):
        a, b = np.repeat(x, draw), np.repeat(y, draw)
        constant = np.ptp(a) == 0 or np.ptp(b) == 0
        found.append(None if constant else np.corrcoef(a, b)[0, 1])
    return found


def one_row_each(n):
    pids = np.array([f"o{i:05d}" for i in range(n)])
    table = SimpleNamespace(subject=pids, day=np.full(n, "return"), subjects=pids)
    draws = draw_counts(400, n, np.random.Generator(np.random.PCG64(SEEDS["boot"])))
    return table, SimpleNamespace(config=CONFIG, level=0.95), draws


def test_a_draw_without_spread_has_no_correlation():
    """Endpoint 10. Of seven people hardly any draw is of one value. Of thirty with one
    who differs, a third of the draws are, and an interval over the others would be
    about other people."""
    table, study, draws = one_row_each(7)
    x, y = np.random.default_rng(1).normal(size=(2, 7)).round(1)
    x[:4] = x[0]
    drawn = r_by_draw(x, y, draws)
    found = pearson_r(table, x, y, study)
    assert 0 < found["undefined_draws"] == drawn.count(None) <= 0.05 * 400
    limits = np.quantile([r for r in drawn if r is not None], [0.025, 0.975])
    assert (found["low"], found["high"]) == pytest.approx(limits, rel=1e-9)

    table, study, draws = one_row_each(30)
    x = np.r_[np.zeros(29), 1.0]
    found = pearson_r(table, x, 1.0 - x, study)
    assert found["r"] == pytest.approx(-1.0)
    assert found["undefined_draws"] == np.sum(draws[:, -1] == 0) > 0.05 * 400
    assert found["low"] is found["high"] is None


def test_a_draw_with_hardly_any_spread_keeps_its_correlation():
    """Values a billionth apart, beside others far away: the squares of the whole
    sample leave nothing of their spread, the values themselves do."""
    n = 6
    _, _, draws = one_row_each(n)
    small_x = np.array([0.0, 1e-9, 3e-9, 4e-9, 6.0, 8.0])
    small_y = np.array([0.0, 2e-9, -1e-9, 1e-9, 3.0, -5.0])
    x, y = small_x + 1.0, small_y + 2.0
    drawn = r_by_draw(x - 1.0, y - 2.0, draws)
    near = (draws[:, 4:] == 0).all(axis=1)
    assert sum(near) > 20
    found = paper1_analysis._drawn_r(x, y, np.ones(n), np.arange(n), draws)
    assert (np.abs(found[np.isfinite(found)]) <= 1).all()
    for r, expected in zip(found, drawn, strict=True):
        if expected is None:
            assert np.isnan(r)
        else:
            assert r == pytest.approx(expected, abs=1e-6)


def test_repeatability_between_two_days_at_nearly_equal_pressure(made):
    """Endpoint 11: SD = sqrt(M / 2), M the mean over people of their mean square."""
    data, report = made
    found = report["secondary"]["e11"]
    squares, before = {}, 0
    for someone in data.people:
        records = records_of(someone)
        for first in PRIMARY_BASELINE_CANDIDATES[data.protocol]:
            for later in PRIMARY_RETURN_MEASUREMENTS[data.protocol]:
                pair = [records.get(("initial", first)), records.get(("return", later))]
                if None in pair or not all(map(valid, pair)):
                    continue
                signals = [data.features[r.row_index] for r in pair]
                values = [absolute(s) for s in signals]
                if None in values or not all("pat" in v for v in values):
                    continue
                if signals[0].ecg_polarity.polarity != signals[1].ecg_polarity.polarity:
                    continue
                before += 1
                gap = [abs(getattr(pair[1], o) - getattr(pair[0], o)) for o in OUTCOMES]
                if max(gap) <= 5:
                    squares.setdefault(someone.pid, []).append(
                        {k: (values[1][k] - values[0][k]) ** 2 for k in values[0]}
                    )
    assert (found["pairs_before"], found["people"]) == (before, len(squares))
    assert found["pairs"] == sum(map(len, squares.values())) > 0
    draws = draw_counts(
        400, len(squares), np.random.Generator(np.random.PCG64(SEEDS["boot"]))
    )
    names = {
        "delta_pat_ms": "pat",
        "delta_rise_time_ms": "rise_time_ms",
        "log_amplitude_ratio": "log_amplitude",
    }
    for name, column in names.items():
        mean = np.array(
            [np.mean([p[column] for p in squares[s]]) for s in sorted(squares)]
        )
        sd = found["within_person_sd"][name]
        assert sd["sd"] == pytest.approx(np.sqrt(mean.mean() / 2))
        drawn = [np.sqrt(np.average(mean, weights=draw) / 2) for draw in draws]
        assert (sd["low"], sd["high"]) == pytest.approx(
            np.quantile(drawn, [0.025, 0.975]), rel=1e-3
        )


def test_the_other_intervals_decide_by_their_limits(osc, ausc):
    """Endpoint 8, step by step: 1 - alpha for both, then 1 - 2 alpha for the other."""
    for (data, report), alpha in ((osc, 0.025), (ausc, None)):
        main = main_analysis(study_of(data, alpha))
        found = report["secondary"]["e8"]["methods"]
        assert set(found) == {"percentile", "bca", "bootstrap_t", "student_t"}
        d = {
            "theta": main.scores.difference("ppg_pat", "ppg"),
            "theta_zero": main.scores.difference("ppg_pat", "zero_change"),
        }
        draws = draw_counts(
            400, len(d["theta"]), np.random.Generator(np.random.PCG64(SEEDS["boot"]))
        )
        for method, result in found.items():
            if alpha is None:
                assert set(result) == {"estimates"}
                continue

            def limits(j, level):
                return {
                    name: interval(values[None, :, j], draws, level, method)[1][0]
                    for name, values in d.items()
                }

            taken = [[(1 - alpha, limits(j, 1 - alpha))] for j in (0, 1)]
            passed = [max(steps[0][1].values()) < 0 for steps in taken]
            if any(passed):
                for j in (0, 1):
                    if not passed[j]:
                        high = limits(j, 1 - 2 * alpha)
                        taken[j].append((1 - 2 * alpha, high))
                        passed[j] = max(high.values()) < 0
            assert result["claimed_by_limits"] == dict(zip(OUTCOMES, passed))
            for outcome, steps in zip(OUTCOMES, taken):
                found_steps = result["holm_steps"][outcome]
                for (level, high), one in zip(steps, found_steps, strict=True):
                    assert one["level"] == level
                    assert one["high"] == pytest.approx(high, rel=1e-6)
                    assert one["passed"] == (max(high.values()) < 0)
            for outcome in OUTCOMES:
                level = report["main"]["estimates"][outcome]["theta"]["level"]
                assert result["estimates"][outcome]["theta"]["level"] == level


def plain_trees(data, rows, columns, j):
    """{id: MAE} of XGBoost with the locked parameters, learnt without the fold."""
    spec = CONFIG["xgboost_sensitivity"]
    folds = outer_folds([p.pid for p in data.people], SEEDS["outer"])
    x, y = matrix(rows, columns, j), np.array([r["y"][j] for r in rows])
    fold = np.array([folds[r["pid"]] for r in rows])
    guess = np.empty(len(rows))
    for k in range(5):
        train = fold != k
        pids = [r["pid"] for r, use in zip(rows, train) if use]
        trees = XGBRegressor(**spec["params"], random_state=spec["seed"])
        weight = row_weights(pids, ["return"] * len(pids))
        trees.fit(x[train], y[train], sample_weight=weight)
        guess[~train] = trees.predict(x[~train])
    return by_person(rows, np.abs(guess - y))


def test_the_other_intervals_need_both_comparisons_at_the_level_of_the_step():
    config = CONFIG | {"inference": CONFIG["inference"] | {"bootstrap_draws": 10_000}}
    study = study_of(made_up("oscillometric", 5), 0.025)
    study = replace(study, config=config)
    # Below 0 with every kind of interval at 95 %, with none at 97.5 %.
    strong, weak, none = -0.8, -0.272, 0.1

    def claimed(sbp, dbp, zero=(strong, strong)):
        scores = scores_of((sbp, dbp), zero)
        levels = dict.fromkeys(OUTCOMES, 0.95)
        main = MainAnalysis(None, scores, {}, levels, decide(study, scores))
        found = other_intervals(study, main)["methods"]
        [answer] = {tuple(r["claimed_by_limits"].values()) for r in found.values()}
        return answer

    assert claimed(strong, weak) == (True, True)  # the weak one at 1 - 2 alpha
    assert claimed(weak, weak) == (False, False)
    assert claimed(strong, none) == (True, False)
    assert claimed(strong, strong, zero=(none, strong)) == (False, True)


def test_the_limits_behind_a_claim_are_reported_at_its_own_level():
    """p stops Holm at the first step, by a hair, so the main table has 97.5 % for both;
    the percentile interval passes SBP there and DBP at 95 %. The limits shown beside
    the claim on DBP have to be those at 95 %."""
    values = (np.arange(100) - 49.5) / 10
    differences = np.column_stack([values - 0.6602, values - 0.60])
    zero = np.zeros_like(differences)
    mae = {"ppg_pat": differences, "ppg": zero, "zero_change": zero}
    config = CONFIG | {"inference": CONFIG["inference"] | {"bootstrap_draws": 10_000}}
    study = replace(study_of(made_up("oscillometric", 5), 0.025), config=config)
    scores = Scores(None, {}, mae, {}, 0)
    decision = decide(study, scores)
    assert decision["claimed"] == {"sbp": False, "dbp": False}
    main = MainAnalysis(None, scores, {}, decision["ci_level"], decision)
    found = other_intervals(study, main)["methods"]["percentile"]
    assert found["claimed_by_limits"] == {"sbp": True, "dbp": True}
    first, second = found["holm_steps"]["dbp"]
    assert (first["level"], second["level"]) == (0.975, 0.95)
    shown = found["estimates"]["dbp"]["theta"]
    assert shown["high"] == first["high"]["theta"] > 0 > second["high"]["theta"]


def test_xgboost_moves_the_estimate_and_says_what_moved(osc, ausc):
    """Endpoint 7: the same people and level as ridge; only a changed decision is
    called not robust."""
    for data, report in (osc, ausc):
        found, main = report["secondary"]["e7"], report["main"]
        rows = plain_rows(data)
        larger_p = {}
        for j, outcome in enumerate(OUTCOMES):
            level = main["estimates"][outcome]["theta"]["level"]
            pat = plain_trees(data, rows, [*STATIC, *FOUR, "pat"], j)
            ppg = plain_trees(data, rows, [*STATIC, *FOUR], j)
            assert_estimate(
                found["estimates"][outcome]["theta"], minus(pat, ppg), level
            )
            zero = minus(pat, plain_mae(data, rows, [], j))
            assert_estimate(found["estimates"][outcome]["theta_zero"], zero, level)
            draws = draw_counts(
                400, len(pat), np.random.Generator(np.random.PCG64(SEEDS["boot"]))
            )
            larger_p[outcome] = max(
                one_sided_p([d[pid] for pid in sorted(d)], draws).p
                for d in (minus(pat, ppg), zero)
            )
        for outcome in OUTCOMES:
            for name, moved in found["against_ridge"][outcome].items():
                new, old = (
                    found["estimates"][outcome][name],
                    main["estimates"][outcome][name],
                )
                assert (new["n"], new["level"]) == (old["n"], old["level"])
                assert moved["change"] == pytest.approx(new["mean"] - old["mean"])
                assert moved["sign_changed"] == (new["mean"] * old["mean"] < 0)
                assert moved["width_change"] == pytest.approx(
                    (new["high"] - new["low"]) - (old["high"] - old["low"])
                )
        if main["decision"]:
            decision = found["decision"]
            assert decision["p_intersection_union"] == pytest.approx(larger_p)
            low, high = sorted(larger_p.values())
            claimed = {
                o: low <= 0.0125 and p <= (0.0125 if p == low else 0.025)
                for o, p in larger_p.items()
            }
            assert decision["claimed"] == claimed
            assert found["decision_changed"] == {
                o: claimed[o] != main["decision"]["claimed"][o] for o in OUTCOMES
            }
        else:
            assert not {"decision", "decision_changed"} & found.keys()


# ---------------------------------------------------------------------------
# One dataset at a time
# ---------------------------------------------------------------------------


def test_two_datasets_never_meet_in_one_run():
    aurora = analysis_input([person("o00001", [row(UP, 9.0)])])
    cas = replace(aurora, dataset="cas_bp")
    judgements = {"oscillometric": Judgement(None)}
    with pytest.raises(ValueError):
        analyse([aurora, cas], CONFIG, judgements)
    with pytest.raises(NotImplementedError, match="endpoints 1 .* 4 .* 6"):
        analyse([cas], CONFIG, judgements)


def test_nothing_but_the_config_sets_the_registered_values():
    """Another seed or feature list in the config reaches the numbers."""
    data = made_up("oscillometric", 60)
    study = study_of(data)
    table = row_table(study.sets.values())
    before = fit_models(study, table, {"ppg": model_inputs(CONFIG, "ppg")})
    config = deepcopy(CONFIG)
    config["seeds"]["inner"] += 1
    config["models"]["ppg_features"] = config["models"]["ppg_features"][:2]
    after = fit_models(
        replace(study, config=config), table, {"ppg": model_inputs(config, "ppg")}
    )
    assert after.fits["ppg"][0].paths[0].scale.size == 4
    assert (before.prediction["ppg"] != after.prediction["ppg"]).any()
