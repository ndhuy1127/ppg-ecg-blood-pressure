"""Known-answer tests of software/evaluation/paper1_inference.py (SAP paper 1
sections 4.1, 6, 7, 8)."""

from fractions import Fraction

import numpy as np
import pytest
from scipy import stats

from software.evaluation.mean_intervals import interval
from software.evaluation.paper1_inference import (
    bootstrap_counts,
    holm_two,
    intersection_union,
    one_sided_p,
    one_sided_tests,
    row_weights,
    subject_mae,
)
from software.evaluation.rq1_sensitivity import draw_counts


def test_subject_mae_three_to_one_example():
    # SAP paper 1 section 4.1: three rows at D+7 and one at D+21 weigh 1/2 and
    # 1/2, not 3/4 and 1/4. Rows straight would give (1 + 1 + 1 + 5) / 4 = 2.
    subjects, mae = subject_mae(
        [1.0, -1.0, 1.0, 5.0], ["a", "a", "a", "a"], [7, 7, 7, 21]
    )
    assert subjects.tolist() == ["a"]
    assert mae.tolist() == [3.0]


def test_subject_mae_several_subjects_and_signs():
    error = [2.0, -4.0, 3.0, -1.0, 1.0]
    subject = ["b", "b", "a", "a", "a"]
    day = [1, 1, 1, 1, 2]
    subjects, mae = subject_mae(error, subject, day)
    assert subjects.tolist() == ["a", "b"]
    # a: day 1 mean(3, 1) = 2, day 2 = 1, subject (2 + 1) / 2; b: one day, 3.
    np.testing.assert_allclose(mae, [1.5, 3.0])


def test_subject_mae_one_day_per_subject_equals_row_mean():
    # Aurora-BP: one return visit, so MAE_s is the mean |e| of the subject's rows.
    rng = np.random.default_rng(0)
    error = rng.normal(size=12)
    subject = np.repeat(np.arange(4), 3)
    _, mae = subject_mae(error, subject, np.zeros(12))
    np.testing.assert_allclose(mae, np.abs(error).reshape(4, 3).mean(axis=1))


def test_subject_mae_of_several_columns_is_each_column_alone():
    rng = np.random.default_rng(1)
    subject = rng.integers(0, 6, 40)
    day = rng.integers(0, 3, 40)
    error = rng.normal(size=(40, 3))
    subjects, mae = subject_mae(error, subject, day)
    assert mae.shape == (len(subjects), 3)
    for column in range(3):
        one = subject_mae(error[:, column], subject, day)
        np.testing.assert_array_equal(one[0], subjects)
        np.testing.assert_allclose(mae[:, column], one[1], rtol=1e-14)
    assert subject_mae([], [], [])[1].shape == (0,)


def test_subject_mae_rejects_nan_and_bad_shapes():
    with pytest.raises(ValueError):
        subject_mae([1.0, np.nan], [0, 0], [0, 1])
    with pytest.raises(ValueError):
        subject_mae([1.0], [0, 0], [0, 1])
    with pytest.raises(ValueError):
        subject_mae([1.0, 2.0], [0, 0], [0])


def test_row_weights_follow_mae_weighting():
    weights = row_weights(["a", "a", "a", "a", "b"], [7, 7, 7, 21, 7])
    np.testing.assert_allclose(weights, [1 / 6, 1 / 6, 1 / 6, 1 / 2, 1.0])
    assert weights.sum() == pytest.approx(2.0)
    # A weighted mean of |e| with these weights per subject is MAE_s.
    error = np.array([1.0, -1.0, 1.0, 5.0, 2.0])
    _, mae = subject_mae(error, ["a", "a", "a", "a", "b"], [7, 7, 7, 21, 7])
    assert (np.abs(error[:4]) * weights[:4]).sum() == pytest.approx(mae[0])


def test_one_sided_p_student_part_matches_scipy():
    rng = np.random.default_rng(1)
    values = rng.normal(-0.5, 1.0, size=30)
    counts = draw_counts(2000, values.size, np.random.default_rng(2))
    result = one_sided_p(values, counts)
    expected = stats.ttest_1samp(values, 0.0, alternative="less").pvalue
    assert result.status == "ok"
    assert result.p_t == pytest.approx(expected, rel=1e-12)
    assert result.p == max(result.p_t, result.p_bt)


def test_one_sided_tests_of_several_samples_are_each_sample_alone():
    rng = np.random.default_rng(8)
    counts = draw_counts(500, 12, rng)
    samples = rng.normal(loc=[[-0.8], [0.0], [0.5]], size=(3, 12))
    samples = np.vstack([samples, np.full(12, -0.1), np.r_[np.zeros(11), -3.0]])
    together = one_sided_tests(samples, counts)
    for one, values in zip(together, samples, strict=True):
        alone = one_sided_p(values, counts)
        assert (one.n, one.p_bt, one.status) == (alone.n, alone.p_bt, alone.status)
        np.testing.assert_allclose([one.p_t, one.p], [alone.p_t, alone.p])
    assert [test.status for test in together] == ["ok"] * 3 + ["degenerate", "ok"]
    assert together[0].p < together[1].p < together[2].p
    assert one_sided_tests(np.ones((2, 1)), np.ones((5, 1)))[1].p == 1.0


def test_one_sided_p_bootstrap_part_by_hand():
    values = np.array([-3.0, -1.0, -2.0, 0.5, -1.5])
    counts = np.array(
        [[1, 1, 1, 1, 1], [2, 0, 1, 1, 1], [0, 0, 2, 2, 1], [1, 2, 0, 0, 2]]
    )
    result = one_sided_p(values, counts)
    n = values.size
    mean, se = values.mean(), values.std(ddof=1) / np.sqrt(n)
    t_star = []
    for row in counts:
        drawn = np.repeat(values, row)
        t_star.append((drawn.mean() - mean) / (drawn.std(ddof=1) / np.sqrt(n)))
    expected = (1 + sum(x <= mean / se for x in t_star)) / (len(t_star) + 1)
    assert result.p_bt == pytest.approx(expected)


def test_one_sided_p_direction():
    counts = draw_counts(2000, 25, np.random.default_rng(3))
    rng = np.random.default_rng(4)
    better = one_sided_p(rng.normal(-1.0, 1.0, 25), counts)
    worse = one_sided_p(rng.normal(1.0, 1.0, 25), counts)
    assert better.p < 0.01
    assert worse.p > 0.99


def test_one_sided_p_degenerate_samples():
    counts = draw_counts(200, 5, np.random.default_rng(5))
    equal = one_sided_p(np.full(5, -1.0), counts)
    assert equal.status == "degenerate" and equal.p == 1.0
    # Equal values whose mean rounds off the value (-0.1 x 3 / 3): the computed SE
    # is about 1e-17, not 0, and must not give t near -1e16 and p = 1 / (B + 1).
    for n in (3, 7, 20):
        counts_n = draw_counts(1000, n, np.random.default_rng(n))
        assert np.std(np.full(n, -0.1), ddof=1) > 0  # the case the check must catch
        rounded = one_sided_p(np.full(n, -0.1), counts_n)
        assert rounded.status == "degenerate" and rounded.p == 1.0
    single = one_sided_p([-2.0], np.ones((10, 1), dtype=int))
    assert single.status == "degenerate" and single.p == 1.0
    # Two subjects: every draw not of one value sits at the mean, so a draw of
    # one value away from it has no t* to stand for it (SAP paper 1 section 7).
    draws = np.array([[1, 1], [2, 0], [0, 2]])
    two = one_sided_p([-1.0, -3.0], draws)
    assert two.status == "degenerate" and two.p == 1.0


def test_two_people_never_get_an_interval():
    """Whatever their two values round to: the shift of the draw that takes both comes
    out near 1e-16 for a third of such pairs, and two values one digit apart hide the
    shift of a draw of one of them."""
    draws = np.array([[1, 1], [2, 0], [0, 2]])
    pairs = np.random.default_rng(0).normal(0.0, 5.0, size=(200, 2))
    middle = pairs.mean(axis=1, keepdims=True)
    assert ((pairs - middle).sum(axis=1) != 0).any()  # the case the check must catch
    pairs = np.vstack([pairs, [-1.0, -1.0 + 2.0**-52]])
    assert {test.status for test in one_sided_tests(pairs, draws)} == {"degenerate"}
    for method in ("bootstrap_t", "t_envelope"):
        assert np.isnan(interval(pairs, draws, 0.95, method)).all()
    # Two equal values stay a point, and three people are enough.
    point = interval(np.full((1, 2), -1.0), draws, 0.95, "bootstrap_t")
    assert (np.array(point) == -1.0).all()
    three = draw_counts(99, 3, np.random.default_rng(1))
    assert one_sided_p([-1.0, -2.0, -4.0], three).status == "ok"


def test_a_tie_with_the_sample_counts_on_its_side():
    """d_s of two values only: many draws have exactly the t of the sample, computed
    one digit above it. Which draws those are is found in whole numbers."""
    low, high, n = Fraction(-51, 16), Fraction(3, 2), 75
    values = np.r_[np.full(33, float(low)), np.full(42, float(high))]
    counts = bootstrap_counts(n, 10_000, 20261211)

    def signed_square(k, centre):
        """t |t| up to a factor common to every draw, with k people at ``low``."""
        mean = (k * low + (n - k) * high) / n
        variance = (k * low**2 + (n - k) * high**2) / n - mean**2
        return (mean - centre) * abs(mean - centre) / variance

    of_sample = signed_square(33, 0)
    middle = (33 * low + 42 * high) / n
    of_draw = [signed_square(int(k), middle) for k in counts[:, :33].sum(axis=1)]
    ties = sum(value == of_sample for value in of_draw)
    expected = sum(value <= of_sample for value in of_draw)
    assert ties > 100  # the case the check must catch
    assert one_sided_p(values, counts).p_bt == (1 + expected) / 10_001


def test_the_draws_are_the_registered_ones():
    counts = bootstrap_counts(7, 10_000, 20261211)
    drawn = np.random.Generator(np.random.PCG64(20261211)).integers(0, 7, (10_000, 7))
    for b in (0, 1, 9_999):
        assert counts[b].tolist() == np.bincount(drawn[b], minlength=7).tolist()
    assert counts.shape == (10_000, 7) and (counts.sum(axis=1) == 7).all()


def test_one_sided_p_agrees_with_envelope_upper_limit():
    # Away from the threshold, p <= alpha goes with the upper limit of the
    # two-sided 1 - 2 alpha envelope below 0 (SAP paper 1 section 7).
    counts = draw_counts(4000, 40, np.random.default_rng(6))
    rng = np.random.default_rng(7)
    for shift in (-1.0, -0.2, 0.3):
        values = rng.normal(shift, 1.0, 40)
        result = one_sided_p(values, counts)
        _, high = interval(values[None, :], counts, 0.95, "t_envelope")
        if abs(result.p - 0.025) > 0.01:
            assert (result.p <= 0.025) == (high[0] < 0)


def test_one_sided_p_rejects_mismatched_counts():
    with pytest.raises(ValueError):
        one_sided_p([1.0, 2.0, 3.0], np.ones((4, 2), dtype=int))


def test_intersection_union_and_holm():
    assert intersection_union(0.01, 0.03) == 0.03
    assert holm_two(0.01, 0.02) == {"sbp": True, "dbp": True}
    assert holm_two(0.02, 0.01) == {"sbp": True, "dbp": True}
    assert holm_two(0.01, 0.03) == {"sbp": True, "dbp": False}
    assert holm_two(0.013, 0.001) == {"sbp": True, "dbp": True}
    assert holm_two(0.0126, 0.02) == {"sbp": False, "dbp": False}
    assert holm_two(0.0125, 0.025) == {"sbp": True, "dbp": True}
    # A changed level after the type I check (alpha') moves both steps.
    assert holm_two(0.006, 0.015, alpha=0.015) == {"sbp": True, "dbp": True}
    assert holm_two(0.008, 0.01, alpha=0.015) == {"sbp": False, "dbp": False}
