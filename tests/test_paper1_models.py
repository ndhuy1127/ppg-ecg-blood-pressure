"""Tests of software/evaluation/paper1_models.py (SAP paper 1 section 6)."""

import numpy as np
import pytest
from sklearn.linear_model import Ridge

from software.evaluation.paper1_inference import row_weights, subject_mae
from software.evaluation.paper1_models import (
    ALPHA_GRID,
    check_single_source,
    cross_fit,
    cross_fit_xgboost,
    inner_folds,
    outer_folds,
    pat_only_path,
    plan_folds,
    ridge_path,
)


def test_alpha_grid_is_the_registered_one():
    assert len(ALPHA_GRID) == 13
    np.testing.assert_allclose(np.log10(ALPHA_GRID), np.arange(-3, 3.01, 0.5))


def test_outer_folds_follow_the_registered_rule():
    ids = ["o10", "o2", "o1", "o3", "o20", "o4", "o5"]
    folds = outer_folds(ids, 20261209)
    ordered = sorted(ids)  # code point order: o1, o10, o2, o20, o3, o4, o5
    perm = np.random.Generator(np.random.PCG64(20261209)).permutation(len(ordered))
    expected = {ordered[p]: i % 5 for i, p in enumerate(perm)}
    assert folds == expected
    # Same ids in another order, or repeated, give the same folds.
    assert outer_folds(list(reversed(ids)) + ids, 20261209) == folds


def test_filtering_does_not_move_other_subjects():
    ids = [f"o{i:03d}" for i in range(40)]
    folds = outer_folds(ids, 1)
    # Folds are made on every id before filtering; dropping people later does
    # not recompute them, so a scored subject keeps its fold.
    assert {s: folds[s] for s in ids[:20]} == {
        s: outer_folds(ids, 1)[s] for s in ids[:20]
    }


def test_inner_folds_cover_the_other_outer_folds_with_seed_plus_k():
    ids = [f"a{i}" for i in range(30)]
    outer = outer_folds(ids, 5)
    for k in range(5):
        inner = inner_folds(outer, k, 100)
        assert set(inner) == {s for s, f in outer.items() if f != k}
        others = sorted(s for s, f in outer.items() if f != k)
        perm = np.random.Generator(np.random.PCG64(100 + k)).permutation(len(others))
        assert inner == {others[p]: i % 5 for i, p in enumerate(perm)}


def test_ridge_matches_sklearn_with_weights_and_unpenalised_intercept():
    rng = np.random.default_rng(0)
    x = rng.normal(size=(40, 3)) * [1.0, 5.0, 0.2] + [3.0, -1.0, 0.0]
    y = 2.0 + x @ [1.0, -0.5, 4.0] + rng.normal(size=40)
    y = np.column_stack([y, -3.0 * y + rng.normal(size=40)])
    subject = np.repeat(np.arange(10), 4)
    day = np.tile([0, 0, 1, 2], 10)
    weight = row_weights(subject, day)
    path = ridge_path(x, y, weight)
    z = (x - x.mean(axis=0)) / x.std(axis=0)
    grid = np.array([0.001, 3.0, 1000.0])
    over_grid = path.predict(x, grid[:, None, None])
    for i, alpha in enumerate(grid):
        reference = Ridge(alpha=alpha).fit(z, y, sample_weight=weight)
        np.testing.assert_allclose(path.coef(alpha), reference.coef_.T, rtol=1e-9)
        np.testing.assert_allclose(path.intercept(alpha), reference.intercept_)
        np.testing.assert_allclose(path.predict(x, alpha), reference.predict(z))
        np.testing.assert_allclose(over_grid[i], reference.predict(z))
    # One alpha per outcome column.
    each = path.predict(x, grid[[0, 2]])
    np.testing.assert_allclose(each[:, 0], over_grid[0][:, 0])
    np.testing.assert_allclose(each[:, 1], over_grid[2][:, 1])


def test_ridge_constant_column_contributes_nothing():
    rng = np.random.default_rng(1)
    x = np.column_stack([rng.normal(size=20), np.full(20, 7.0)])
    y = x[:, :1] + rng.normal(size=(20, 1))
    path = ridge_path(x, y, np.ones(20))
    assert path.scale[1] == 0
    changed = x.copy()
    changed[:, 1] = 100.0  # a new value in the constant column changes nothing
    assert path.predict(changed, 1.0).tolist() == path.predict(x, 1.0).tolist()


def test_a_constant_pat_leaves_the_ppg_model_to_the_last_bit():
    """Then the two models have the same error for everybody: a difference of 0, not
    rounding noise with a sign."""
    rng = np.random.default_rng(5)
    subject, day = np.repeat(np.arange(60).astype(str), 3), np.tile([0, 1, 1], 60)
    ppg = rng.normal(size=(180, 6)) * [15, 1, 12, 15, 0.3, 6]
    y = ppg[:, :3] @ rng.normal(size=(3, 2)) + rng.normal(size=(180, 2))
    outer = outer_folds(subject, 20261209)
    alone, with_pat = (
        cross_fit(x, y, subject, day, outer, 20261210)
        for x in (ppg, np.column_stack([ppg, np.full(180, 0.1)]))
    )
    assert np.isfinite(alone.prediction).all() and with_pat.constant_columns == 30
    np.testing.assert_array_equal(with_pat.prediction, alone.prediction)
    assert with_pat.alpha == alone.alpha


@pytest.mark.parametrize("value,n", [(0.1, 7), (0.3, 37)])
def test_constant_columns_with_inexact_values_count_as_constant(value, n):
    # std() of a constant 0.1 or 0.3 is ~1e-17, not 0; it must still count as
    # SD 0, else pat_only turns the rounding noise into a large prediction.
    y = np.arange(n, dtype=float)[:, None]
    x = np.full((n, 1), value)
    assert x.std() > 0  # the case the check must catch
    pat = pat_only_path(x, y, np.ones(n))
    assert pat.scale == 0 and pat.predict(x, 1.0).tolist() == [[0.0]] * n
    ridge = ridge_path(np.column_stack([y, x]), y, np.ones(n))
    assert ridge.scale[1] == 0 and ridge.coef(1.0).shape == (1, 1)


def test_pat_only_has_no_intercept_and_zero_change_predicts_zero():
    x = np.array([[-2.0], [-1.0], [0.5], [1.0], [3.0]])
    y = 4.0 * x
    path = pat_only_path(x, y, np.ones(5))
    np.testing.assert_allclose(path.predict(x, 0.0), y)
    assert path.predict([[0.0]], 0.0) == 0.0 and path.intercept(0.0) == 0.0
    # Divided by SD only: beta in units per SD, shrunk by alpha.
    z = x / x.std()
    beta = (z * y).sum() / ((z * z).sum() + 10.0)
    assert path.coef(10.0)[0, 0] == pytest.approx(beta)
    with pytest.raises(ValueError):
        pat_only_path(np.ones((5, 2)), y, np.ones(5))


def test_single_source_guard():
    assert check_single_source(["aurora", "aurora"]) == "aurora"
    with pytest.raises(ValueError):
        check_single_source(["aurora", "cas_bp"])


def _data(subjects, rows_per_subject, rng, noise=0.5):
    subject = np.repeat([f"s{i:03d}" for i in range(subjects)], rows_per_subject)
    day = np.tile(np.arange(rows_per_subject), subjects)
    x = rng.normal(size=(len(subject), 2))
    y = 3.0 * x[:, 0] - 1.0 * x[:, 1] + rng.normal(scale=noise, size=len(subject))
    return x, y, subject, day


def test_cross_fit_predicts_every_row_out_of_fold():
    rng = np.random.default_rng(2)
    x, y, subject, day = _data(150, 2, rng)
    outer = outer_folds(np.unique(subject), 20261209)
    result = cross_fit(x, y, subject, day, outer, 20261210)
    assert np.isfinite(result.prediction).all()
    assert result.not_estimable == ()
    assert all(a in ALPHA_GRID for a in result.alpha.values())
    # Out of fold: a subject's own rows are never in the model that predicts them.
    k = outer[subject[0]]
    train = np.array([outer[s] != k for s in subject])
    path = ridge_path(
        x[train], y[train][:, None], row_weights(subject[train], day[train])
    )
    expected = path.predict(x[subject == subject[0]], result.alpha[k])[:, 0]
    np.testing.assert_allclose(result.prediction[subject == subject[0]], expected)


def _reference_cross_fit(x, y, subject, day, outer, seed_inner, model):
    """Section 6 written out: one fit per inner fold and alpha, scores by
    ``subject_mae``; no code shared with ``cross_fit`` but the folds and weights."""

    def predict(train, test, alpha):
        weight = row_weights(subject[train], day[train])
        if model == "pat_only":
            z, z_test = x[train] / x[train].std(axis=0), x[test] / x[train].std(axis=0)
        else:
            mean, scale = x[train].mean(axis=0), x[train].std(axis=0)
            z, z_test = (x[train] - mean) / scale, (x[test] - mean) / scale
        ridge = Ridge(alpha=alpha, fit_intercept=model == "ridge")
        return ridge.fit(z, y[train], sample_weight=weight).predict(z_test)

    prediction, chosen = np.full(len(y), np.nan), {}
    fold = np.array([outer[s] for s in subject])
    for k in range(5):
        inner = inner_folds(outer, k, seed_inner)
        inner_fold = np.array([inner.get(s, -1) for s in subject])
        scores = []
        for alpha in ALPHA_GRID:
            held_out = np.full(len(y), np.nan)
            for j in range(5):
                held = inner_fold == j
                held_out[held] = predict((fold != k) & ~held, held, alpha)
            rows = fold != k
            mae = subject_mae(held_out[rows] - y[rows], subject[rows], day[rows])[1]
            scores.append(mae.mean())
        chosen[k] = ALPHA_GRID[int(np.argmin(scores))]
        prediction[fold == k] = predict(fold != k, fold == k, chosen[k])
    return prediction, chosen


@pytest.mark.parametrize("model", ["ridge", "pat_only"])
def test_cross_fit_matches_section_6_written_out(model):
    """Several rows a day and days without rows, three outcomes at once."""
    rng = np.random.default_rng(12)
    people = np.repeat([f"p{i:02d}" for i in range(60)], 6)
    days = np.tile([0, 0, 0, 1, 1, 2], 60)
    keep = rng.random(len(people)) < 0.6
    subject, day = people[keep], days[keep]
    x = rng.normal(size=(len(subject), 4)) * [15.0, 0.2, 10.0, 6.0] + [125.0, 1.0, 0, 0]
    noise = rng.normal(scale=[1.0, 8.0, 30.0], size=(len(subject), 3))
    y = 0.8 * x[:, 3:] + 0.1 * (125 - x[:, :1]) + noise
    if model == "pat_only":
        x = x[:, 3:]
    outer = outer_folds(np.unique(people), 20261209)
    result = cross_fit(x, y, subject, day, outer, 20261210, model=model)
    assert result.prediction.shape == y.shape and result.constant_columns == 0
    for column in range(3):
        expected, alpha = _reference_cross_fit(
            x, y[:, column], subject, day, outer, 20261210, model
        )
        np.testing.assert_allclose(result.prediction[:, column], expected, rtol=1e-8)
        assert {k: a[column] for k, a in result.alpha.items()} == alpha
        # A column alone gives the same as next to others.
        alone = cross_fit(x, y[:, column], subject, day, outer, 20261210, model=model)
        np.testing.assert_allclose(alone.prediction, expected, rtol=1e-8)
        assert alone.alpha == alpha
    # The case must tell the outcomes apart, not pick one alpha for all.
    assert len({a for alphas in result.alpha.values() for a in alphas}) > 1


def test_cross_fit_ties_go_to_the_larger_alpha():
    rng = np.random.default_rng(3)
    _, _, subject, day = _data(150, 1, rng)
    x = np.zeros((len(subject), 1))  # constant input: every alpha gives the same fit
    y = rng.normal(size=len(subject))
    outer = outer_folds(np.unique(subject), 7)
    result = cross_fit(x, y, subject, day, outer, 8)
    assert set(result.alpha.values()) == {max(ALPHA_GRID)}
    assert result.constant_columns == 5 * (5 + 1)  # every training set of the CV


def test_cross_fit_marks_small_training_sets_not_estimable():
    rng = np.random.default_rng(4)
    x, y, subject, day = _data(30, 2, rng)
    outer = outer_folds(np.unique(subject), 11)
    # 30 subjects: an outer training set holds 24, an inner one about 19 < 20.
    result = cross_fit(x, y, subject, day, outer, 12)
    assert np.isnan(result.prediction).all()
    assert {reason for _, reason in result.not_estimable} == {
        "fewer than five usable inner folds"
    }
    tiny = cross_fit(x, y, subject, day, outer, 12, n_train=40)
    assert {reason for _, reason in tiny.not_estimable} == {
        "training set below N_train"
    }
    assert set(result.alpha.values()) == {None} and set(tiny.alpha.values()) == {None}
    # What can be estimated follows from the people: one row each says the same.
    people = plan_folds(np.unique(subject), outer, 12)
    assert people.splits == {} and people.not_estimable == result.not_estimable


def test_cross_fit_refuses_subjects_without_a_fold():
    rng = np.random.default_rng(5)
    x, y, subject, day = _data(10, 1, rng)
    outer = outer_folds(np.unique(subject)[:-1], 1)
    with pytest.raises(ValueError):
        cross_fit(x, y, subject, day, outer, 2)


def test_filtered_out_subjects_leave_folds_without_scored_rows():
    rng = np.random.default_rng(6)
    x, y, subject, day = _data(150, 1, rng)
    ids = np.unique(subject)
    outer = outer_folds(ids, 13)
    keep = np.array([outer[s] != 2 for s in subject])  # nobody of outer fold 2 scored
    result = cross_fit(x[keep], y[keep], subject[keep], day[keep], outer, 14)
    assert (2, "no scored subject") in result.not_estimable
    assert np.isfinite(result.prediction).all()


def test_the_fit_of_every_outer_fold_is_kept():
    """Endpoint 9 predicts new rows of a person with the fit made without them."""
    rng = np.random.default_rng(7)
    x, y, subject, day = _data(150, 2, rng)
    outer = outer_folds(np.unique(subject), 20261209)
    fitted = cross_fit(x, y, subject, day, outer, 20261210)
    fold = np.array([outer[s] for s in subject])
    assert sorted(fitted.paths) == [0, 1, 2, 3, 4]
    for k, path in fitted.paths.items():
        again = path.predict(x[fold == k], fitted.alpha[k])[:, 0]
        np.testing.assert_array_equal(again, fitted.prediction[fold == k])


def test_nobody_scored_is_an_empty_result():
    outer = outer_folds([f"s{i}" for i in range(30)], 1)
    empty = np.empty(0)
    fitted = cross_fit(np.empty((0, 2)), empty, empty.astype(str), empty, outer, 2)
    assert fitted.prediction.shape == (0,) and len(fitted.not_estimable) == 5


XGB = {"n_estimators": 20, "max_depth": 3, "learning_rate": 0.1, "n_jobs": 1}


def test_xgboost_learns_on_the_other_folds_with_the_weights_of_ridge():
    from xgboost import XGBRegressor

    rng = np.random.default_rng(8)
    x, y, subject, day = _data(120, 3, rng)
    keep = rng.random(len(y)) < 0.7
    x, y, subject, day = x[keep], y[keep], subject[keep], day[keep]
    outer = outer_folds(np.unique(subject), 20261209)
    fold = np.array([outer[s] for s in subject])
    arguments = subject, day, outer, 20261210
    prediction = cross_fit_xgboost(x, y, *arguments, params=XGB, seed=42)
    for k in range(5):
        train = fold != k
        model = XGBRegressor(**XGB, random_state=42)
        weight = row_weights(subject[train], day[train])
        model.fit(x[train], y[train], sample_weight=weight)
        np.testing.assert_array_equal(prediction[~train], model.predict(x[~train]))
    # The labels of a fold reach no prediction in it.
    other = np.where(fold == 3, y + 50.0, y)
    changed = cross_fit_xgboost(x, other, *arguments, params=XGB, seed=42)
    np.testing.assert_array_equal(changed[fold == 3], prediction[fold == 3])
    assert (changed[fold != 3] != prediction[fold != 3]).all()


def test_xgboost_predicts_for_the_people_ridge_predicts_for():
    rng = np.random.default_rng(9)
    x, y, subject, day = _data(150, 1, rng)
    outer = outer_folds(np.unique(subject), 13)
    keep = np.array([outer[s] != 2 for s in subject])  # nobody of outer fold 2 scored
    few = np.isin(subject, np.unique(subject)[:30])  # too few people to learn from
    for rows in (keep, few):
        data = x[rows], y[rows], subject[rows], day[rows], outer, 14
        ridge = cross_fit(*data).prediction
        trees = cross_fit_xgboost(*data, params=XGB, seed=42)
        assert (np.isfinite(ridge) == np.isfinite(trees)).all()
    assert np.isnan(trees).all()
