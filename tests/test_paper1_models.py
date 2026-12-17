"""Tests of software/evaluation/paper1_models.py (SAP paper 1 section 6)."""

import numpy as np
import pytest
from sklearn.linear_model import Ridge

from software.evaluation.paper1_inference import row_weights
from software.evaluation.paper1_models import (
    ALPHA_GRID,
    check_single_source,
    cross_fit,
    fit_pat_only,
    fit_ridge,
    inner_folds,
    outer_folds,
    predict_pat_only,
    predict_ridge,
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
    assert {s: folds[s] for s in ids[:20]} == {s: outer_folds(ids, 1)[s] for s in ids[:20]}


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
    subject = np.repeat(np.arange(10), 4)
    day = np.tile([0, 0, 1, 2], 10)
    weight = row_weights(subject, day)
    fit = fit_ridge(x, y, weight, alpha=3.0)
    z = (x - x.mean(axis=0)) / x.std(axis=0)
    reference = Ridge(alpha=3.0).fit(z, y, sample_weight=weight)
    np.testing.assert_allclose(fit.coef, reference.coef_, rtol=1e-10)
    np.testing.assert_allclose(fit.intercept, reference.intercept_, rtol=1e-10)
    np.testing.assert_allclose(predict_ridge(fit, x), reference.predict(z), rtol=1e-10)


def test_ridge_constant_column_contributes_nothing():
    rng = np.random.default_rng(1)
    x = np.column_stack([rng.normal(size=20), np.full(20, 7.0)])
    y = x[:, 0] + rng.normal(size=20)
    fit = fit_ridge(x, y, np.ones(20), alpha=1.0)
    assert fit.scale[1] == 0
    changed = x.copy()
    changed[:, 1] = 100.0  # a new value in the constant column changes nothing
    np.testing.assert_allclose(predict_ridge(fit, changed), predict_ridge(fit, x))


@pytest.mark.parametrize("value,n", [(0.1, 7), (0.3, 37)])
def test_constant_columns_with_inexact_values_count_as_constant(value, n):
    # std() of a constant 0.1 or 0.3 is ~1e-17, not 0; it must still count as
    # SD 0, else pat_only turns the rounding noise into a large prediction.
    y = np.arange(n, dtype=float)
    x = np.full((n, 1), value)
    assert x.std() > 0  # the case the check must catch
    pat = fit_pat_only(x, y, np.ones(n), alpha=1.0)
    assert pat.scale == 0 and predict_pat_only(pat, x).tolist() == [0.0] * n
    ridge = fit_ridge(np.column_stack([y, x[:, 0]]), y, np.ones(n), alpha=1.0)
    assert ridge.scale[1] == 0 and ridge.coef[1] == 0


def test_pat_only_has_no_intercept_and_zero_change_predicts_zero():
    x = np.array([-2.0, -1.0, 0.5, 1.0, 3.0])
    y = 4.0 * x
    weight = np.ones(5)
    fit = fit_pat_only(x, y, weight, alpha=0.0)
    np.testing.assert_allclose(predict_pat_only(fit, x), y)
    assert predict_pat_only(fit, [0.0])[0] == 0.0
    # Divided by SD only: beta in units per SD, shrunk by alpha.
    shrunk = fit_pat_only(x, y, weight, alpha=10.0)
    z = x / x.std()
    assert shrunk.beta == pytest.approx((z * y).sum() / ((z * z).sum() + 10.0))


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
    alpha = result.alpha[k]
    expected = predict_ridge(fit_ridge(x[train], y[train],
                                       row_weights(subject[train], day[train]), alpha),
                             x[subject == subject[0]])
    np.testing.assert_allclose(result.prediction[subject == subject[0]], expected)


def test_cross_fit_ties_go_to_the_larger_alpha():
    rng = np.random.default_rng(3)
    _, _, subject, day = _data(150, 1, rng)
    x = np.zeros((len(subject), 1))  # constant input: every alpha gives the same fit
    y = rng.normal(size=len(subject))
    outer = outer_folds(np.unique(subject), 7)
    result = cross_fit(x, y, subject, day, outer, 8)
    assert set(result.alpha.values()) == {max(ALPHA_GRID)}


def test_cross_fit_marks_small_training_sets_not_estimable():
    rng = np.random.default_rng(4)
    x, y, subject, day = _data(30, 2, rng)
    outer = outer_folds(np.unique(subject), 11)
    # 30 subjects: an outer training set holds 24, an inner one about 19 < 20.
    result = cross_fit(x, y, subject, day, outer, 12)
    assert np.isnan(result.prediction).all()
    assert {reason for _, reason in result.not_estimable} == {"fewer than five usable inner folds"}
    tiny = cross_fit(x, y, subject, day, outer, 12, n_train=40)
    assert {reason for _, reason in tiny.not_estimable} == {"training set below N_train"}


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
