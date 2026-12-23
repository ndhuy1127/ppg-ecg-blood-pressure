"""The analysis of paper 1 on the scored rows (SAP paper 1 sections 4 and 6 to 9).

``analyse`` takes what the reader gives, the analysis config in force and, for each
protocol, whether it may claim anything (``Judgement``). No file is opened here. Each
protocol is learnt and scored on its own; nothing is ever pooled over protocols or
datasets.

- ``fit_models``: out-of-fold predictions of several models on the same rows and the
  MAE of every person; ``estimate``: the mean over people with its interval.
- ``main_analysis``: theta (PPG + delta PAT against PPG), theta0 (against zero change),
  theta_s (against static), and the decision of section 8 where it is allowed.
- ``ENDPOINTS``: the secondary endpoints of section 4.3 by number, with the protocols
  they are defined for. Those of CAS-BP only have no code yet; they come with its
  reader (``CAS_BP_PENDING``).

``ProtocolAnalysis.report`` holds totals, estimates and intervals. The differences per
person, for the figure, and the predictions per row, for the file that stays with the
data, are kept beside it and never enter it.
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from software.data_io.aurora_bp import (
    SEATED_MEASUREMENTS,
    AnalysisInput,
    ScoredSet,
    is_extreme_cuff,
    is_valid_cuff,
)
from software.data_io.paper1_guard import EXPECTED_OUTCOMES
from software.evaluation.mean_intervals import interval
from software.evaluation.paper1_flow import (
    cuff_repeat_report,
    loss_report,
    people_report,
    signal_report,
)
from software.evaluation.paper1_inference import (
    OneSidedTest,
    bootstrap_counts,
    holm_two,
    intersection_union,
    is_degenerate,
    one_sided_p,
    row_weights,
    subject_mae,
)
from software.evaluation.paper1_models import (
    CrossFit,
    check_single_source,
    cross_fit,
    cross_fit_xgboost,
    outer_folds,
)
from software.evaluation.paper1_rows import (
    RowTable,
    extended_ppg_sets,
    main_sets,
    optical_quality_sets,
    position_sets,
    ppg_sets,
    repeat_pairs,
    row_table,
    same_day_sets,
)
from software.evaluation.rq1_sensitivity import reading

OUTCOMES = EXPECTED_OUTCOMES  # ("sbp", "dbp")
AURORA_PROTOCOLS = ("oscillometric", "auscultatory")  # the confirmatory one first
# Reported beside theta_static (SAP section 4.2); the others are in the config.
PPG_VS_STATIC = {"ppg_vs_static": ("ppg", "static")}
CAS_BP_PENDING = (
    "endpoints 1 (day 21 against day 7), 4 (wavelengths) and 6 (cuff difference), the "
    "mean baseline of endpoint 5 and the replication of section 8"
)
# Endpoint 10: share of the bootstrap draws that may be left without a correlation,
# because a column is constant in them, before the interval is (SAP section 4.4).
R_UNDEFINED_MAX = 0.05


@dataclass(frozen=True)
class Judgement:
    """Whether the main comparison of a protocol may claim anything (SAP section 8)."""

    alpha: float | None  # real one-sided level; None: described only
    reason: str | None = None  # why it is described only


@dataclass(frozen=True)
class Study:
    """One protocol under analysis."""

    data: AnalysisInput
    config: Mapping
    judgement: Judgement
    outer: Mapping[str, int]  # outer fold of everybody outside the development group
    sets: Mapping[str, ScoredSet]  # main analysis, by id

    @property
    def level(self) -> float:
        """Level of the intervals that go with no decision."""
        return self.config["inference"]["descriptive_ci_level"]


# ---------------------------------------------------------------------------
# Predictions, MAE per person and their mean
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Scores:
    """Several models on the same rows; people whose fold cannot be estimated are
    out."""

    table: RowTable
    prediction: Mapping[str, np.ndarray]  # model -> (rows, 2)
    mae: Mapping[str, np.ndarray]  # model -> (people, 2), people sorted by id
    fits: Mapping[str, tuple[CrossFit, ...]]  # model -> one per outcome
    not_estimable: int  # people

    def difference(self, model: str, reference: str) -> np.ndarray:
        """(people, 2) MAE of a model minus that of another, per person."""
        return self.mae[model] - self.mae[reference]


def person_mean(values: np.ndarray, table: RowTable) -> np.ndarray:
    """Rows -> days -> person, as MAE_s, for values that are not negative."""
    if not len(table):
        return np.empty((0, *values.shape[1:]))
    return subject_mae(values, table.subject, table.day)[1]


def _scores(
    table: RowTable,
    prediction: Mapping[str, np.ndarray],
    fits: Mapping[str, tuple[CrossFit, ...]] | None = None,
) -> Scores:
    done = np.ones(len(table), dtype=bool)
    for values in prediction.values():
        done &= np.isfinite(values).all(axis=1)
    kept = table.take(done)
    prediction = {model: values[done] for model, values in prediction.items()}
    return Scores(
        kept,
        prediction,
        {m: person_mean(p - kept.delta_bp, kept) for m, p in prediction.items()},
        fits or {},
        len(table.subjects) - len(kept.subjects),
    )


def model_inputs(
    config: Mapping,
    model: str,
    *,
    time: bool = True,
    ppg_features: Sequence[str] | None = None,
) -> list[str]:
    """Input columns of a model by name. ``time`` False leaves the time variable out
    (endpoint 3); ``ppg_features`` replaces the PPG group (endpoint 14)."""
    if ppg_features is None:
        ppg_features = config["models"]["ppg_features"]
    names = []
    for name in config["models"]["inputs"][model]:
        if name == "ppg_features":
            names += ppg_features
        elif time or name != "time_variable":
            names.append(name)
    return names


def fit_models(
    study: Study, table: RowTable, inputs: Mapping[str, Sequence[str]]
) -> Scores:
    """Each model, given by its input columns, learnt on the rows of ``table``: same
    folds, its own alpha, one fit per outcome. A model without inputs is zero change."""
    prediction, fits = {}, {}
    for model, names in inputs.items():
        if not names:
            prediction[model] = np.zeros_like(table.delta_bp)
            continue
        fits[model] = tuple(
            cross_fit(
                table.inputs(names, outcome),
                table.delta_bp[:, outcome],
                table.subject,
                table.day,
                study.outer,
                study.config["seeds"]["inner"],
                model="pat_only" if model == "pat_only" else "ridge",
                n_train=study.config["cross_validation"]["n_train_min"],
            )
            for outcome in range(len(OUTCOMES))
        )
        prediction[model] = np.stack([f.prediction for f in fits[model]], axis=1)
    return _scores(table, prediction, fits)


def _draws(n: int, config: Mapping) -> np.ndarray:
    return bootstrap_counts(
        n, config["inference"]["bootstrap_draws"], config["seeds"]["boot"]
    )


def _test(values: np.ndarray, config: Mapping) -> OneSidedTest:
    if not values.size:
        nan = float("nan")
        return OneSidedTest(0, nan, nan, nan, 1.0, 1.0, 1.0, "no_people")
    return one_sided_p(values, _draws(values.size, config))


def estimate(
    values: np.ndarray, config: Mapping, level: float, method: str | None = None
) -> dict:
    """The mean over people of one value each, in the order of their ids, with its
    two-sided interval; no test is run here. A degenerate sample has a mean and a
    status, no interval (SAP section 7)."""
    n = len(values)
    status = "no_people" if not n else "degenerate" if is_degenerate(values) else "ok"
    low = high = None
    if status == "ok":
        method = method or config["inference"]["ci_method"]
        limits = interval(values[None], _draws(n, config), level, method)
        low, high = (float(limit[0]) for limit in limits)
    return {
        "n": n,
        "mean": float(values.mean()) if n else None,
        "sd": float(values.std(ddof=1)) if n > 1 else None,
        "level": level,
        "low": low,
        "high": high,
        "status": status,
    }


def _read(result: Mapping, delta: float) -> str:
    """The reading of section 9; an interval that does not exist is inconclusive."""
    limits = [np.nan if result[k] is None else result[k] for k in ("low", "high")]
    return str(reading(*limits, delta))


def compare(
    study: Study,
    scores: Scores,
    comparisons: Mapping[str, Sequence[str]],
    levels: Mapping[str, float] | None = None,
) -> dict:
    """{outcome: {comparison: estimate}} of (model, reference) pairs."""
    levels = levels or dict.fromkeys(OUTCOMES, study.level)
    difference = {name: scores.difference(*pair) for name, pair in comparisons.items()}
    return {
        outcome: {
            name: estimate(values[:, j], study.config, levels[outcome])
            for name, values in difference.items()
        }
        for j, outcome in enumerate(OUTCOMES)
    }


def mae_table(study: Study, scores: Scores) -> dict:
    """{model: {outcome: estimate}} of the absolute MAE."""
    return {
        model: {
            outcome: estimate(mae[:, j], study.config, study.level)
            for j, outcome in enumerate(OUTCOMES)
        }
        for model, mae in scores.mae.items()
    }


# ---------------------------------------------------------------------------
# Main analysis and decision
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MainAnalysis:
    table: RowTable  # the main scored set, estimable or not
    scores: Scores
    estimates: dict  # outcome -> comparison -> estimate
    levels: Mapping[str, float]  # level of the intervals of each outcome
    decision: dict | None  # None: described only


def decide(study: Study, scores: Scores) -> dict:
    """Section 8 for theta and theta0: per outcome the larger p of the two, then Holm.

    ``level_to_pass``: alpha / 2 for the outcome with the smaller p, alpha for the
    other one once the first is claimed, None when Holm stopped before it. Of two equal
    p neither is the first: both have alpha / 2. ``ci_level`` is the two-sided level
    that goes with it, that of alpha / 2 for an outcome Holm did not reach.
    """
    alpha, config = study.judgement.alpha, study.config
    pairs = config["models"]["comparisons"]
    tests = {
        name: [_test(column, config) for column in scores.difference(*pairs[name]).T]
        for name in ("theta", "theta_zero")
    }
    p = {
        outcome: intersection_union(tests["theta"][j].p, tests["theta_zero"][j].p)
        for j, outcome in enumerate(OUTCOMES)
    }
    claimed = holm_two(p["sbp"], p["dbp"], alpha)
    first = min(p, key=p.get)
    to_pass = {
        o: alpha / 2 if p[o] == p[first] else alpha if claimed[first] else None
        for o in OUTCOMES
    }
    return {
        "alpha_one_sided": alpha,
        "tests": {
            outcome: {
                name: {key: getattr(test[j], key) for key in ("t", "p_t", "p_bt", "p")}
                for name, test in tests.items()
            }
            for j, outcome in enumerate(OUTCOMES)
        },
        "p_intersection_union": p,
        "level_to_pass": to_pass,
        "claimed": claimed,
        "ci_level": {o: 1 - 2 * (to_pass[o] or alpha / 2) for o in OUTCOMES},
    }


def _limits_disagree(decision: Mapping, estimates: Mapping) -> list[str]:
    """Where an upper limit is below 0 and p is not under its level, or the other way
    round. The decision follows p (SAP section 7)."""
    return [
        f"{outcome} {name}"
        for outcome in OUTCOMES
        for name, test in decision["tests"][outcome].items()
        if (high := estimates[outcome][name]["high"]) is not None
        and (high < 0) != (test["p"] <= (1 - decision["ci_level"][outcome]) / 2)
    ]


def main_analysis(study: Study) -> MainAnalysis:
    config = study.config
    table = row_table(study.sets.values())
    inputs = {
        model: model_inputs(config, model) for model in config["models"]["inputs"]
    }
    scores = fit_models(study, table, inputs)
    decision = decide(study, scores) if study.judgement.alpha is not None else None
    levels = decision["ci_level"] if decision else dict.fromkeys(OUTCOMES, study.level)
    estimates = compare(
        study, scores, config["models"]["comparisons"] | PPG_VS_STATIC, levels
    )
    for outcome, delta in zip(OUTCOMES, (config["delta_mmhg"][o] for o in OUTCOMES)):
        theta = estimates[outcome]["theta"]
        theta["reading"] = _read(theta, delta)
    if decision:
        decision["limits_disagree_with_p"] = _limits_disagree(decision, estimates)
    return MainAnalysis(table, scores, estimates, levels, decision)


def _main_report(study: Study, main: MainAnalysis) -> dict:
    fits = main.scores.fits
    any_fit = next(iter(fits.values()))[0]
    return {
        "people": len(main.table.subjects),
        "rows": len(main.table),
        "people_not_estimable": main.scores.not_estimable,
        "folds_not_estimable": [list(fold) for fold in any_fit.not_estimable],
        "inner_folds_not_usable": {
            str(k): folds for k, folds in any_fit.unusable_inner.items() if folds
        },
        "estimates": main.estimates,
        "beats_static": {
            outcome: (high := main.estimates[outcome]["theta_static"]["high"])
            is not None
            and high < 0
            for outcome in OUTCOMES
        },
        "decision": main.decision,
        "mae": mae_table(study, main.scores),
        "share_of_people_with_smaller_error": {
            outcome: float(np.mean(column < 0)) if column.size else None
            for outcome, column in zip(
                OUTCOMES, main.scores.difference("ppg_pat", "ppg").T
            )
        },
        "alpha_by_outer_fold": {
            model: {
                outcome: [fit.alpha[k] for k in sorted(fit.alpha)]
                for outcome, fit in zip(OUTCOMES, pair)
            }
            for model, pair in fits.items()
        },
        "constant_columns": {
            model: sum(fit.constant_columns for fit in pair)
            for model, pair in fits.items()
        },
    }


# ---------------------------------------------------------------------------
# Secondary endpoints (SAP section 4.3)
# ---------------------------------------------------------------------------


def versus_main(
    study: Study, main: RowTable, sets: Iterable[ScoredSet], table: RowTable
) -> dict:
    """Another selection beside the main analysis: people and rows of the scored sets,
    then the baselines, whether a scored row came of them or not."""
    here, there = set(table.subject), set(main.subject)
    mine, theirs = _baselines(sets), _baselines(study.sets.values())
    return {
        "people": len(here),
        "rows": len(table),
        "main_people_left_out": len(there - here),
        "main_rows_left_out": len(set(main.row_index) - set(table.row_index)),
        "people_not_in_main": len(here - there),
        "baselines": {
            "people": len(mine),
            "changed": sum(mine[p] != theirs[p] for p in mine.keys() & theirs.keys()),
            "only_here": len(mine.keys() - theirs.keys()),
            "only_in_main": len(theirs.keys() - mine.keys()),
        },
    }


def _baselines(sets: Iterable[ScoredSet]) -> dict[str, int]:
    """{id: row of the measurements file} of the people with a baseline."""
    found = (chosen.baseline for chosen in sets)
    return {record.pid: record.row_index for record in found if record is not None}


def _refit(
    study: Study,
    main: MainAnalysis,
    sets: Iterable[ScoredSet],
    inputs: Mapping[str, Sequence[str]] | None = None,
    comparisons: Mapping[str, Sequence[str]] | None = None,
) -> tuple[dict, Scores]:
    """The models learnt again on the rows of another selection; by default the main
    comparisons."""
    models = study.config["models"]
    if inputs is None:
        inputs = {
            model: model_inputs(study.config, model)
            for model in ("static", "ppg", "ppg_pat", "zero_change")
        }
    sets = list(sets)
    table = row_table(sets)
    scores = fit_models(study, table, inputs)
    return {
        **versus_main(study, main.table, sets, table),
        "people_not_estimable": scores.not_estimable,
        "estimates": compare(study, scores, comparisons or models["comparisons"]),
        "mae": mae_table(study, scores),
    }, scores


def pat_alone(study: Study, main: MainAnalysis) -> dict:
    """Endpoint 2: the model with delta PAT only, predictions of the main analysis."""
    pairs = {
        "pat_only_vs_zero": ("pat_only", "zero_change"),
        "ppg_pat_vs_pat_only": ("ppg_pat", "pat_only"),
    }
    return {"estimates": compare(study, main.scores, pairs)}


def same_day(study: Study, main: MainAnalysis) -> dict:
    """Endpoint 3: models without the time variable learnt on the rows of the first
    visit. ``same_day`` is over everybody scored there; people who have both days give
    the mean of each day and of the difference."""
    inputs = {
        model: model_inputs(study.config, model, time=False)
        for model in ("static", "ppg", "ppg_pat")
    }
    theta = study.config["models"]["comparisons"]["theta"]
    report, scores = _refit(
        study,
        main,
        same_day_sets(study.data, study.sets),
        inputs,
        {"same_day": theta},
    )
    _, here, there = np.intersect1d(
        scores.table.subjects, main.scores.table.subjects, return_indices=True
    )
    same = scores.difference(*theta)[here]
    other = main.scores.difference(*theta)[there]
    of_both = {
        "same_day_of_both": same,
        "other_day_of_both": other,
        "same_day_minus_other_day": same - other,
    }
    for j, outcome in enumerate(OUTCOMES):
        for name, values in of_both.items():
            report["estimates"][outcome][name] = estimate(
                values[:, j], study.config, study.level
            )
    del report["main_rows_left_out"]  # the rows are of another visit
    return report


def other_positions(study: Study, main: MainAnalysis) -> dict:
    """Endpoint 5, Aurora-BP: every seated arm position against its own baseline."""
    names = SEATED_MEASUREMENTS[study.data.protocol]["return"]
    report, _ = _refit(study, main, position_sets(study.data, names))
    del report["baselines"]  # one per position
    return report


def xgboost_instead(study: Study, main: MainAnalysis) -> dict:
    """Endpoint 7: XGBoost in place of ridge on the main rows. The intervals have the
    levels of the main table, so their widths compare; "not robust" is said only when
    the decision changes, with what moved. The whole decision is kept beside that of
    ridge: an outcome can lose its claim because Holm stopped at the other one."""
    config, table = study.config, main.table
    spec = config["xgboost_sensitivity"]
    prediction = {}
    for model in spec["models"]:
        names = model_inputs(config, model)
        prediction[model] = np.zeros_like(table.delta_bp)
        for j in range(len(OUTCOMES) if names else 0):
            prediction[model][:, j] = cross_fit_xgboost(
                table.inputs(names, j),
                table.delta_bp[:, j],
                table.subject,
                table.day,
                study.outer,
                config["seeds"]["inner"],
                params=spec["params"],
                seed=spec["seed"],
                n_train=config["cross_validation"]["n_train_min"],
            )
    scores = _scores(table, prediction)
    pairs = {k: config["models"]["comparisons"][k] for k in ("theta", "theta_zero")}
    report = {"estimates": compare(study, scores, pairs, main.levels)}
    report["against_ridge"] = {
        outcome: {
            name: _movement(report["estimates"][outcome][name], ridge[name])
            for name in pairs
        }
        for outcome, ridge in main.estimates.items()
    }
    if main.decision is not None:
        decision = decide(study, scores)
        report["decision"] = decision
        report["decision_changed"] = {
            outcome: decision["claimed"][outcome] != main.decision["claimed"][outcome]
            for outcome in OUTCOMES
        }
    return report


def _movement(new: Mapping, old: Mapping) -> dict:
    """How an estimate and its interval differ from those of the main analysis."""
    if new["mean"] is None or old["mean"] is None:
        return {"sign_changed": None, "change": None, "width_change": None}
    known = None not in (new["low"], old["low"])
    return {
        "sign_changed": bool(np.sign(new["mean"]) != np.sign(old["mean"])),
        "change": new["mean"] - old["mean"],
        "width_change": (new["high"] - new["low"]) - (old["high"] - old["low"])
        if known
        else None,
    }


def other_intervals(study: Study, main: MainAnalysis) -> dict:
    """Endpoint 8: the other kinds of interval, and the decision read from their upper
    limits: an outcome passes a Holm step when the limits of theta and theta0 at the
    level of that step are both below 0. ``estimates`` have the levels of the main
    table; ``holm_steps`` the limits that decided, at the levels of their steps."""
    config = study.config
    pairs = config["models"]["comparisons"]
    difference = {
        name: main.scores.difference(*pairs[name]) for name in ("theta", "theta_zero")
    }
    report = {}
    for method in config["inference"]["ci_sensitivity"]:

        def step(j: int, level: float) -> dict:
            high = {
                name: estimate(values[:, j], config, level, method)["high"]
                for name, values in difference.items()
            }
            passed = all(limit is not None and limit < 0 for limit in high.values())
            return {"level": level, "high": high, "passed": passed}

        report[method] = {
            "estimates": {
                outcome: {
                    name: estimate(values[:, j], config, main.levels[outcome], method)
                    for name, values in difference.items()
                }
                for j, outcome in enumerate(OUTCOMES)
            }
        }
        if main.decision is not None:
            alpha = study.judgement.alpha
            steps = {o: [step(j, 1 - alpha)] for j, o in enumerate(OUTCOMES)}
            if any(taken[0]["passed"] for taken in steps.values()):
                for j, taken in enumerate(steps.values()):
                    if not taken[0]["passed"]:
                        taken.append(step(j, 1 - 2 * alpha))
            report[method]["holm_steps"] = steps
            report[method]["claimed_by_limits"] = {
                outcome: taken[-1]["passed"] for outcome, taken in steps.items()
            }
    return {"methods": report}


def pat_coverage(study: Study, main: MainAnalysis) -> dict:
    """Endpoint 9: rows with every PPG change but no delta PAT, and the error of the
    PPG model there. The model is the one already learnt without that person."""
    table = row_table(
        ppg_sets(study.data, study.sets, study.config["models"]["ppg_features"])
    )
    names = model_inputs(study.config, "ppg")
    fold = np.array([study.outer[pid] for pid in table.subject], dtype=int)
    prediction = np.full_like(table.delta_bp, np.nan)
    for j, fit in enumerate(main.scores.fits["ppg"]):
        x = table.inputs(names, j)
        for k, path in fit.paths.items():
            rows = fold == k
            prediction[rows, j] = path.predict(x[rows], fit.alpha[k])[:, 0]
    with_pat = np.isfinite(table.changes["delta_pat_ms"])
    no_baseline = np.array(
        [study.sets[pid].baseline is None for pid in table.subject], dtype=bool
    )
    groups = {
        "with_delta_pat": with_pat,
        "without_delta_pat": ~with_pat,
        "baseline_without_pat": no_baseline,
        "later_row_without_delta_pat": ~with_pat & ~no_baseline,
    }
    scores = {
        name: _scores(table.take(keep), {"ppg": prediction[keep]})
        for name, keep in groups.items()
    }
    return {
        "people": len(table.subjects),
        "rows": len(table),
        "groups": {
            name: {
                "people": len(np.unique(table.subject[keep])),
                "rows": int(keep.sum()),
                "share_of_rows": float(keep.mean()) if len(table) else None,
                "people_not_estimable": scores[name].not_estimable,
            }
            for name, keep in groups.items()
        },
        "estimates": {
            outcome: {
                f"mae_{name}": estimate(
                    scores[name].mae["ppg"][:, j], study.config, study.level
                )
                for name in ("with_delta_pat", "without_delta_pat")
            }
            for j, outcome in enumerate(OUTCOMES)
        },
    }


def description(study: Study, main: MainAnalysis) -> dict:
    """Endpoint 10: correlation of the reference and predicted change, and the share of
    errors within given limits, every person counting the same."""
    scores = main.scores
    table = scores.table
    limits = study.config["secondary_endpoints"]["e10_abs_error_mmhg"]
    report = {}
    for model, predicted in scores.prediction.items():
        error = np.abs(predicted - table.delta_bp)
        report[model] = {
            outcome: {
                "pearson_r": pearson_r(
                    table, table.delta_bp[:, j], predicted[:, j], study
                ),
                **{
                    f"within_{limit}_mmhg": estimate(
                        person_mean((error[:, j] <= limit).astype(float), table),
                        study.config,
                        study.level,
                    )
                    for limit in limits
                },
            }
            for j, outcome in enumerate(OUTCOMES)
        }
    return {"models": report}


def pearson_r(table: RowTable, x: np.ndarray, y: np.ndarray, study: Study) -> dict:
    """Pearson r over the rows, each person weighing 1 in total, with the percentile
    interval over the bootstrap draws of the people. No r where a column is constant:
    such draws are counted and left out, and more than ``R_UNDEFINED_MAX`` of them leave
    no interval."""
    result = {"r": None, "level": study.level, "low": None, "high": None}
    n = len(table.subjects)
    if n < 2 or np.ptp(x) == 0 or np.ptp(y) == 0:
        return result | {"undefined_draws": None}
    weight = row_weights(table.subject, table.day)
    person = np.unique(table.subject, return_inverse=True)[1]
    drawn = _drawn_r(x, y, weight, person, _draws(n, study.config))
    defined = np.isfinite(drawn)
    result["r"] = float(weighted_r(x, y, weight))
    result["undefined_draws"] = int(np.sum(~defined))
    if np.mean(~defined) <= R_UNDEFINED_MAX:
        tail = (1 - study.level) / 2
        limits = np.quantile(drawn[defined], [tail, 1 - tail])
        result["low"], result["high"] = map(float, limits)
    return result


def weighted_r(x: np.ndarray, y: np.ndarray, weight: np.ndarray) -> float:
    """Pearson r of rows with weights; NaN when a column is constant over the rows
    that have one."""
    x, y, weight = (v[weight > 0] for v in (x, y, weight))
    if np.ptp(x) == 0 or np.ptp(y) == 0:
        return np.nan
    x, y = (v - np.average(v, weights=weight) for v in (x, y))
    r = (weight * x * y).sum()
    r /= np.sqrt((weight * x**2).sum()) * np.sqrt((weight * y**2).sum())
    return np.clip(r, -1.0, 1.0)


def _drawn_r(x, y, weight, person, draws) -> np.ndarray:
    """``weighted_r`` of every draw of the people, from sums per person in one pass."""
    x, y = (v - np.average(v, weights=weight) for v in (x, y))
    of_person = np.zeros((draws.shape[1], 6))
    columns = np.stack([np.ones(len(x)), x, y, x * x, y * y, x * y], axis=1)
    np.add.at(of_person, person, weight[:, None] * columns)
    total, sx, sy, sxx, syy, sxy = (draws @ of_person).T
    spread_x, spread_y = sxx - sx**2 / total, syy - sy**2 / total
    # Where hardly anything of the squares is left, it may be their rounding: such a
    # draw, and every one of a constant column, is done again on its own rows.
    least = np.sqrt(np.finfo(float).eps)
    again = (spread_x <= least * sxx) | (spread_y <= least * syy)
    with np.errstate(divide="ignore", invalid="ignore"):
        r = (sxy - sx * sy / total) / np.sqrt(spread_x * spread_y)
    for b in np.flatnonzero(again):
        r[b] = weighted_r(x, y, weight * draws[b, person])
    return np.clip(r, -1.0, 1.0)


def repeatability(study: Study, main: MainAnalysis) -> dict:
    """Endpoint 11: within-person SD of PAT and of each PPG feature between two days
    with nearly the same cuff readings, so conditional on that. SD = sqrt(M / 2), M the
    mean over people of their mean squared difference; percentile interval."""
    names = [*study.config["models"]["ppg_features"], "delta_pat_ms"]
    limit = study.config["secondary_endpoints"]["e11_pair_difference_max_mmhg"]
    pairs = repeat_pairs(study.data, names)
    near = (np.abs(pairs.bp_difference) <= [limit[o] for o in OUTCOMES]).all(axis=1)
    people, person = np.unique(pairs.subject[near], return_inverse=True)
    report = {
        "people_before": len(np.unique(pairs.subject)),
        "pairs_before": len(near),
        "people": len(people),
        "pairs": int(near.sum()),
        "level": study.level,
        "within_person_sd": {},
    }
    if len(people) < 2:
        return report
    squares = np.zeros((len(people), len(names)))
    np.add.at(squares, person, pairs.change[near] ** 2)
    squares /= np.bincount(person)[:, None]
    draws = _draws(len(people), study.config) @ squares / len(people)
    tail = (1 - study.level) / 2
    limits = np.sqrt(np.quantile(draws, [tail, 1 - tail], axis=0) / 2)
    report["within_person_sd"] = {
        name: {"sd": float(sd), "low": float(low), "high": float(high)}
        for name, sd, low, high in zip(
            names, np.sqrt(squares.mean(axis=0) / 2), *limits
        )
    }
    return report


def arm_up(study: Study, main: MainAnalysis) -> dict:
    """Endpoint 12: baseline and scored row both with the arm held at heart level."""
    name = study.config["secondary_endpoints"]["e12_measurement"]
    return _refit(study, main, position_sets(study.data, [name]))[0]


def optical_quality(study: Study, main: MainAnalysis) -> dict:
    """Endpoint 13: only recordings the dataset scores as a good optical signal."""
    minimum = study.config["secondary_endpoints"]["e13_optical_quality_min"]
    return _refit(study, main, optical_quality_sets(study.sets, minimum))[0]


def extended_ppg(study: Study, main: MainAnalysis) -> dict:
    """Endpoint 14: delta PAT added to eight PPG features, beside the four of the main
    analysis on exactly the same rows."""
    config = study.config
    extra = config["secondary_endpoints"]["e14_extra_ppg_features"]
    eight = [*config["models"]["ppg_features"], *extra]
    inputs = {
        "ppg": model_inputs(config, "ppg"),
        "ppg_pat": model_inputs(config, "ppg_pat"),
        "ppg8": model_inputs(config, "ppg", ppg_features=eight),
        "ppg8_pat": model_inputs(config, "ppg_pat", ppg_features=eight),
    }
    pairs = {
        "theta_eight_features": ("ppg8_pat", "ppg8"),
        "theta_four_features": ("ppg_pat", "ppg"),
    }
    return _refit(study, main, extended_ppg_sets(study.data, extra), inputs, pairs)[0]


def without_extreme_cuffs(study: Study, main: MainAnalysis) -> dict:
    """Section 3.1: cuffs outside the range of the config taken as invalid, so the
    baseline is chosen again. Nothing to run when there is none."""

    def cuff_of(record):
        cuff = study.data.cuff_of(record)
        extreme = is_valid_cuff(*cuff) and is_extreme_cuff(*cuff)
        return (None, None) if extreme else cuff

    count = loss_report(study.data, study.sets)["cuffs"]["outside_range"]
    if not count:
        return {"cuffs_outside_range": 0}
    report, _ = _refit(study, main, main_sets(study.data, cuff_of).values())
    return {"cuffs_outside_range": count, **report}


@dataclass(frozen=True)
class Endpoint:
    title: str
    protocols: tuple[str, ...]  # of Aurora-BP
    run: Callable[[Study, MainAnalysis], dict]


ENDPOINTS = {
    "e2": Endpoint("Model with ΔPAT alone", AURORA_PROTOCOLS, pat_alone),
    "e3": Endpoint("Same day against the other day", ("auscultatory",), same_day),
    "e5": Endpoint("Every seated arm position", ("oscillometric",), other_positions),
    "e7": Endpoint("XGBoost in place of ridge", AURORA_PROTOCOLS, xgboost_instead),
    "e8": Endpoint("Other kinds of interval", AURORA_PROTOCOLS, other_intervals),
    "e9": Endpoint("Rows without ΔPAT", AURORA_PROTOCOLS, pat_coverage),
    "e10": Endpoint("Correlation and error limits", AURORA_PROTOCOLS, description),
    "e11": Endpoint(
        "Repeatability at nearly equal BP", AURORA_PROTOCOLS, repeatability
    ),
    "e12": Endpoint("Arm held at heart level", ("oscillometric",), arm_up),
    "e13": Endpoint("Good optical signal only", AURORA_PROTOCOLS, optical_quality),
    "e14": Endpoint("Eight PPG features", AURORA_PROTOCOLS, extended_ppg),
    "cuff_range": Endpoint(
        "Without extreme cuffs", AURORA_PROTOCOLS, without_extreme_cuffs
    ),
}


# ---------------------------------------------------------------------------
# One protocol, all protocols
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ProtocolAnalysis:
    synthetic: bool  # as the input says of its labels
    report: dict  # totals, estimates and intervals, no id
    differences: np.ndarray  # (people, 2) d_s of theta, for the figure
    main: MainAnalysis  # holds ids: only for the file that stays with the data


def analyse_protocol(
    data: AnalysisInput,
    config: Mapping,
    judgement: Judgement,
    log: Callable[[str], None] = lambda line: None,
) -> ProtocolAnalysis:
    study = Study(
        data,
        config,
        judgement,
        outer_folds([person.pid for person in data.people], config["seeds"]["outer"]),
        main_sets(data),
    )
    log(f"{data.protocol}: main analysis")
    main = main_analysis(study)
    secondary = {}
    for key, endpoint in ENDPOINTS.items():
        if data.protocol in endpoint.protocols:
            log(f"{data.protocol}: endpoint {key}")
            secondary[key] = endpoint.run(study, main)
    report = {
        "protocol": data.protocol,
        "described_only": judgement.reason,
        "flow": loss_report(data, study.sets),
        "signals": signal_report(data, study.sets),
        "people": people_report(data, study.sets),
        "cuff_repeat": cuff_repeat_report(data),
        "main": _main_report(study, main),
        "secondary": secondary,
    }
    return ProtocolAnalysis(
        data.synthetic, report, main.scores.difference("ppg_pat", "ppg"), main
    )


def analyse(
    inputs: Iterable[AnalysisInput],
    config: Mapping,
    judgements: Mapping[str, Judgement],
    log: Callable[[str], None] = lambda line: None,
) -> dict[str, ProtocolAnalysis]:
    """{protocol: analysis} of one dataset."""
    inputs = list(inputs)
    dataset = check_single_source([data.dataset for data in inputs])
    if dataset != "aurora_bp":
        raise NotImplementedError(
            f"no analysis of {dataset} yet: it needs its reader, {CAS_BP_PENDING}"
        )
    return {
        data.protocol: analyse_protocol(data, config, judgements[data.protocol], log)
        for data in inputs
    }
